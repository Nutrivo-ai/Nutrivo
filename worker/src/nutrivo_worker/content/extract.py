"""K01/K02: two independent extractions of a target from a stored official text, compared field by field.

For each target × stored source (one per language):
1. The source must be a stored EUR-Lex text: kind `eurlex`, a sha256 and a storage path, nothing naming FEDIAF or
   AAFCO, and a body whose sha256 matches the row. Otherwise it is refused before any model is called.
2. The units the target names (articles, annexes) are cut from that body; the model sees those units only.
3. K01: `extraction_primary` (extraction model class). Every verbatim field must be printed in the units; otherwise
   the result is withheld (`excerpt_not_in_source`) and no candidate is written. Where the model's copy differs from
   the print only in the style of quotation marks or dashes, the printed text is what the candidate keeps
   (`as_printed`, listed in `printed_fields`).
4. K02: `extraction_secondary` (judgement model class, its own prompt), with the same inputs and never the first
   result. `agree` holds only when both found the target, both are verbatim, and every field matches.
5. The candidate is `pending`, or `needs_review` on any disagreement and for every threshold and prescribed wording
   (D-10). Nothing here sets `accepted` or writes ref.rules or ref.rule_versions: acceptance is a person's (K03).

additive_condition (T-212) is extracted the same way, with its own prompts (`additive_extraction_*`) and the stored
EU Register of Feed Additives beside the act: `check` comes from the act's units, `species_wordings` from the species
strings of the latest imported register pull (ref.feed_additives), each of which must be one of those strings
exactly or the result is withheld (`species_not_in_register`). Without an imported register nothing is extracted
(`register_not_imported`). The candidate pins the pull (source_id, sha256 and the strings read), a resumed second key
reads those pinned strings, and the candidate always goes to a person. A target with `languages` runs on those stored
language versions only (EU.1831.ADDITIVE_AUTHORISED: `en`, #426 Q3); when the run's languages leave none of them, it is
skipped `language_not_in_run`.

Idempotent per (source_id, rule key): a candidate with both values is `unchanged`, one with the first value only
resumes at the second, and a decided one is never touched. A candidate a person rejected as a wrong extraction gets a
new row from the next run (`extract_again`, set by app.reject_candidate): both keys read the person's note as a pointer
beside the target's `extract`, never as a value, and the new row always goes to a person. After two such retries in a
row the pair is withheld (`retries_spent`); one rejected as not a rule is never extracted again from that text.
Every pair ends in a visible state with a reason code."""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from typing import Any, Literal, Protocol, get_args

import sentry_sdk

from .. import observability as obs
from ..errors import ModelError, SafeError
from ..logs import get_logger, kv
from ..markup import strip_markup
from ..models import ModelResult, Models
from ..sources.http import chunk_framed
from . import articles, contradictions
from .schemas import IN_UNITS, NUMBERS, OUTPUT_SCHEMAS, REGISTER, VERBATIM
from .targets import REFUSED_SOURCES, Target

log = get_logger(__name__)

PROMPT_VERSION = "v7"   # v2: bands per unit (#325); v3: verbatim quotes and runs (#326); v4: claim_judgement (T-213);
                        # v5: threshold conditions (T-215); v6: prescribed_wording applicability (T-231);
                        # v7: every printed quotation mark written as ' (incident #691)
PRIMARY, SECONDARY = "extraction_primary", "extraction_secondary"
# additive_condition reads the register snapshot beside the act, so it has its own prompts (T-212).
ADDITIVE_PRIMARY, ADDITIVE_SECONDARY, ADDITIVE_PROMPT_VERSION = (
    "additive_extraction_primary", "additive_extraction_secondary", "v3")   # v2: no excluding strings (T-231);
#                                                                              v3: printed marks written as ' (#701)
# The first prompt version of each K01/K02 purpose that asks for every printed quotation mark as ' (#691, #701): a
# found answer with `params` null from an older version is the shape a typed " left behind.
SINGLE_QUOTE_SINCE = {PRIMARY: 7, SECONDARY: 7, ADDITIVE_PRIMARY: 3, ADDITIVE_SECONDARY: 3}
# The unverified field naming an excerpt cut before a printed closing quotation mark (incident #691).
CUT_AT_QUOTE = "excerpt.cut_at_quote"
# What introduces a reviewer's note in the target's `extract` when a wrong extraction is made again.
REVIEWER_NOTE = "A reviewer rejected an earlier extraction of this target as wrong and noted:"
OPEN_DECISIONS = ("pending", "needs_review")          # the only decisions extraction ever writes
# Extracted twice and always reviewed: thresholds and prescribed wordings (D-10); additive_condition, whose species
# strings are a reading of the register a person must confirm (T-212); and the printed criteria a claim is judged
# against (T-213), which a person completes before the harness can measure them.
REVIEW_SHAPES = ("threshold", "prescribed_wording", "additive_condition", "claim_judgement")

Status = Literal["stored", "updated", "unchanged", "extracted", "skipped", "withheld", "failed"]


class SourceRefused(SafeError):
    reason = "source_refused"

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class SourceRow:
    id: str
    kind: str
    celex: str | None
    language: str | None
    title: str
    url: str
    sha256: str | None
    storage_path: str | None


@dataclass(frozen=True)
class RegisterSnapshot:
    """The species strings of ref.feed_additives rows written from one stored register entries pull (T-202)."""
    source_id: str
    sha256: str | None
    species: tuple[str, ...]
    name: str = "EU Register of Feed Additives"


@dataclass(frozen=True)
class Candidate:
    id: str
    first_value: dict[str, Any] | None
    second_value: dict[str, Any] | None
    decision: str
    reject_reason: str | None = None     # with decision rejected: wrong_extraction or not_a_rule
    reject_note: str | None = None       # what the person wrote about it
    extract_again: bool = False          # app.reject_candidate's answer: the next run extracts the target again
    retry_note: str | None = None        # the note on the rejected row this one is a retry of


class SourceReader(Protocol):
    def sources(self, act: str, languages: list[str] | None) -> list[SourceRow]: ...
    def body(self, row: SourceRow) -> bytes: ...


class RegisterReader(Protocol):
    def snapshot(self) -> RegisterSnapshot | None: ...


class CandidateStore(Protocol):
    def locked(self, source_id: str, rule_key: str) -> contextlib.AbstractContextManager[None]: ...
    def find(self, source_id: str, rule_key: str) -> Candidate | None: ...
    def insert_first(self, source_id: str, rule_key: str, article: str, source_ref: str,
                     first_value: dict[str, Any]) -> str: ...
    def set_second(self, candidate_id: str, second_value: dict[str, Any], agree: bool, decision: str) -> bool: ...
    def insert_model_call(self, row: dict[str, Any]) -> None: ...


@dataclass
class Result:
    target: str
    status: Status
    source_id: str | None = None
    celex: str | None = None
    language: str | None = None
    candidate_id: str | None = None
    agree: bool | None = None
    decision: str | None = None
    disagreements: list[str] | None = None
    reason: str | None = None
    missing_units: list[str] | None = None   # with units_not_in_source: the named units the stored text lacks
    contradictions: list[str] | None = None  # T-231: "<key>:<reason>:<field>" for each key's contradiction
    checks: list[str] | None = None          # #691: with a withheld first key, the checks it failed (field ids)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


# ── checks ──────────────────────────────────────────────────────────────────────────────────────────
def check_source(row: SourceRow, act: str) -> None:
    """K01.must.1: only a stored EUR-Lex text of the target's act; FEDIAF and AAFCO are never sources."""
    if REFUSED_SOURCES.search(" ".join(filter(None, (row.title, row.url, row.celex)))):
        raise SourceRefused(f"source {row.id} names a copyrighted industry text", "source_refused")
    if row.kind != "eurlex":
        raise SourceRefused(f"source {row.id} is kind {row.kind}, not eurlex", "source_kind_refused")
    if not (row.sha256 and row.storage_path):
        raise SourceRefused(f"source {row.id} has no stored body", "source_not_stored")
    if not row.celex or not (row.celex == act or row.celex.startswith("0" + act[1:] + "-")):
        raise SourceRefused(f"source {row.id} is not act {act}", "source_act_mismatch")


def check_body(row: SourceRow, body: bytes) -> None:
    if hashlib.sha256(body).hexdigest() != row.sha256:
        raise SourceRefused(f"source {row.id} body does not match its sha256", "source_hash_mismatch")
    if chunk_framed(body):      # stored with its HTTP chunk framing by the reader fault of incident #720
        raise SourceRefused(f"source {row.id} body carries HTTP chunk framing", "source_chunk_framed")


def _verbatim_values(params: Any, path: str) -> list[str]:
    head, _, rest = path.partition(".")
    value = params.get(head) if isinstance(params, dict) else None
    items = value if isinstance(value, list) else [value]
    if rest:
        return [v for item in items for v in _verbatim_values(item, rest)]
    return [v for v in items if isinstance(v, str)]


_NUMBER = re.compile(r"\d+(?:[ .,\u00a0\u202f]\d+)*")


def printed_numbers(text: str) -> set[float]:
    """Every reading of the numbers printed in `text`: '2,2' and '2.2' are 2.2; '1 000' and '1.000' are 1000."""
    out: set[float] = set()
    for m in _NUMBER.findall(text):
        compact = re.sub(r"[ \u00a0\u202f]", "", m)
        for reading in (compact.replace(",", "."), compact.replace(",", ""), compact.replace(".", "").replace(",", ".")):
            with contextlib.suppress(ValueError):
                out.add(float(reading))
    return out


def _printed(value: Any, path: str, passage: str, field: str, recovered: list[str]) -> Any:
    """`value` with every string at `path` replaced by the passage of `passage` it copies (articles.locate), where the
    copy differs from the print only in the style of its quotation marks or dashes."""
    head, _, rest = path.partition(".")
    if isinstance(value, list):
        return [_printed(v, path, passage, field, recovered) for v in value]
    if not isinstance(value, dict) or head not in value:
        return value
    out = dict(value)
    if rest:
        out[head] = _printed(value[head], rest, passage, field, recovered)
        return out
    items = value[head]
    new = []
    for v in items if isinstance(items, list) else [items]:
        found = articles.locate(passage, v) if isinstance(v, str) and not articles.contains(passage, v) else None
        if found is not None and articles.normalise(found) != articles.normalise(v):
            new.append(found)
            if field not in recovered:
                recovered.append(field)
        else:
            new.append(v)
    out[head] = new if isinstance(items, list) else new[0]
    return out


def as_printed(shape: str, output: dict[str, Any], text: str) -> tuple[dict[str, Any], list[str]]:
    """The answer with its excerpt, and each verbatim param inside it, taken from the stored text where the model's
    copy differs from the print only in the style of quotation marks or dashes (it returns ' for ‘ ’ unreliably).
    What a candidate keeps is then the printed text, never the model's copy; the model's own output stays in
    app.model_calls. Returns the answer and the fields replaced; anything else is left for unverified_fields."""
    excerpt = output.get("excerpt") or ""
    if not output.get("found") or not excerpt or articles.contains(text, excerpt):
        passage = excerpt
        out, recovered = dict(output), []
    else:
        found = articles.locate(text, excerpt)
        if found is None:
            return output, []
        passage, out, recovered = found, {**output, "excerpt": found}, ["excerpt"]
    params = out.get("params")
    if isinstance(params, dict):
        for path in VERBATIM[shape]:
            within = text if path in IN_UNITS.get(shape, ()) else passage
            params = _printed(params, path, within, f"params.{path}", recovered)
        out["params"] = params
    return out, recovered


def unverified_fields(shape: str, output: dict[str, Any], text: str) -> list[str]:
    """The fields the stored text does not bear out: empty means every value was read from it. The excerpt must be
    printed in the units, every verbatim param inside the excerpt (or, for IN_UNITS fields, inside the units), at least
    one claim_judgement criterion, one applicability entry per prescribed wording and alternative, and every number among the numbers printed in its
    own verbatim field. The comparison (`operator`) is worded differently in every language and is not checked here;
    the second key compares it and thresholds always go to a person."""
    excerpt = output.get("excerpt") or ""
    missing = [] if articles.contains(text, excerpt) else ["excerpt"]
    if not missing and articles.cut_at_quote(text, excerpt):
        missing.append(CUT_AT_QUOTE)   # incident #691: a prefix of the print, cut where a " ended the string
    params = output.get("params") or {}
    for path in VERBATIM[shape]:
        within = text if path in IN_UNITS.get(shape, ()) else excerpt
        if any(not articles.contains(within, v) for v in _verbatim_values(params, path)):
            missing.append(f"params.{path}")
    if shape == "threshold" and "params.conditions" not in missing and not _one_item(params, excerpt):
        missing.append("params.conditions")
    if (shape == "prescribed_wording" and "params.applicability" not in missing
            and not contradictions.applicability_complete(params)):
        missing.append("params.applicability")  # T-231: one entry per wording and alternative, naming nothing else
    if shape == "claim_judgement" and not params.get("criteria"):
        missing.append("params.criteria")   # the harness refuses a rule with nothing to judge against
    for items_key, number, printed in NUMBERS.get(shape, ()):
        items = params.get(items_key) if items_key else [params]
        for item in items if isinstance(items, list) else []:
            value = item.get(number) if isinstance(item, dict) else None
            if value is not None and float(value) not in printed_numbers(str(item.get(printed) or "")):
                path = f"params.{items_key + '.' if items_key else ''}{number}"
                if path not in missing:
                    missing.append(path)
    return missing


_ITEM = re.compile(r"\n|[—–]|;|(?<!\w)(?:[a-z]|[ivx]+)\)")


def _one_item(params: dict[str, Any], excerpt: str) -> bool:
    """A threshold's printed value and its conditions read from one list item of the excerpt (T-215): some item that
    prints `value_text` holds at least one condition, and every other condition lies in that item or in the lead-in
    before the first list marker (where a proviso is printed). So one tier's value cannot verify with another tier's
    case, nor with its own case plus another's. An excerpt with no list marker this knows (newline, dash, semicolon,
    a) or (i)) is one item, and there the check only finds both printed in it; a person reviews every threshold."""
    conditions = [c for c in params.get("conditions") or [] if isinstance(c, str) and c.strip()]
    value_text = params.get("value_text")
    if not conditions or not isinstance(value_text, str):
        return True
    items = [i for i in _ITEM.split(excerpt) if i.strip()]
    # The lead-in is text before the first marker; an excerpt that starts at a marker has none (its first item is a
    # tier, not a proviso).
    lead = items[0] if len(items) > 1 and not _ITEM.match(excerpt.lstrip()) else ""
    for item in items:
        if not articles.contains(item, value_text):
            continue
        inside = [articles.contains(item, c) for c in conditions]
        if any(inside) and all(ok or (lead and articles.contains(lead, c)) for ok, c in zip(inside, conditions,
                                                                                          strict=True)):
            return True
    return False


def _cut_by_quote(value: dict[str, Any] | None, text: str | None) -> bool:
    """A stored key's answer that a " typed for a printed closing mark cut short (incident #691): its excerpt is cut
    before the closing quotation mark (`articles.cut_at_quote`), or it was found with `params` null by a K01/K02 prompt
    older than the one asking for printed marks as ' (`SINGLE_QUOTE_SINCE`: extraction v7, additive v3 since #701; the
    shape the cut answers had: `"params": null` after the cut string)."""
    value = value or {}
    answer = value.get("extraction") or {}
    if not answer.get("found"):
        return False
    if text is not None and answer.get("excerpt") and articles.cut_at_quote(text, answer["excerpt"]):
        return True
    purpose, _, version = str(value.get("prompt_version") or "").rpartition(".v")
    return (answer.get("params") is None and purpose in SINGLE_QUOTE_SINCE and version.isdigit()
            and int(version) < SINGLE_QUOTE_SINCE[purpose])


def retries(candidate: Candidate) -> int:
    """How many rejections in a row led to this extraction (0 for a first one); app.reject_candidate limits it."""
    value = (candidate.first_value or {}).get("retries")
    return value if isinstance(value, int) else 0


def may_be_cut(candidate: Candidate) -> bool:
    """Whether a stored key's excerpt holds a quotation mark, so `stale` needs the unit text to tell (#691)."""
    return any(any(ch in articles.QUOTES for ch in ((v or {}).get("extraction") or {}).get("excerpt") or "")
               for v in (candidate.first_value, candidate.second_value))


def stale(shape: str, candidate: Candidate, text: str | None = None) -> bool:
    """A candidate whose first extraction lacks a param the shape's current schema requires (e.g. a threshold from
    before `conditions`, T-215), or, for a shape the contradiction check reads, was stored before that check ran (no
    `contradictions` key, T-231: an additive candidate from `additive_extraction_*.v1` may file "… except dogs" under
    dog, or carry raw HTML), or whose first or second answer a typed " cut short (incident #691, `_cut_by_quote`;
    `text` is the target's units, needed for the excerpt check): superseded by a new candidate row, never edited
    (corrections are rows)."""
    if _cut_by_quote(candidate.first_value, text) or _cut_by_quote(candidate.second_value, text):
        return True
    first = (candidate.first_value or {}).get("extraction") or {}
    params = first.get("params")
    if not first.get("found") or not isinstance(params, dict):
        return False
    if shape in contradictions.CHECKED_SHAPES and "contradictions" not in (candidate.first_value or {}):
        return True
    model = next(a for a in get_args(OUTPUT_SCHEMAS[shape].model_fields["params"].annotation) if a is not type(None))
    return any(name not in params for name, field in model.model_fields.items() if field.is_required())


def register_unverified(shape: str, output: dict[str, Any], register: RegisterSnapshot | None) -> list[str]:
    """The REGISTER fields holding a string that is not one of the stored snapshot's species strings exactly."""
    paths = REGISTER.get(shape, ())
    if not paths:
        return []
    known = set(register.species) if register else set()
    params = output.get("params") or {}
    return [f"params.{path}" for path in paths
            if any(v not in known for v in _verbatim_values(params, path))
            or _non_strings(params, path)]


def _non_strings(params: Any, path: str) -> bool:
    head, _, rest = path.partition(".")
    value = params.get(head) if isinstance(params, dict) else None
    if rest:
        return _non_strings(value, rest) if isinstance(value, dict) else value is not None
    items = value if isinstance(value, list) else [value]
    return any(not isinstance(v, str) for v in items if v is not None)


# ── comparison (K02) ────────────────────────────────────────────────────────────────────────────────
def _norm(v: Any) -> Any:
    if isinstance(v, str):
        return articles.normalise(v).casefold()
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, list):
        return sorted((_norm(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True, default=str))
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    return v


def _flatten(prefix: str, v: Any, out: dict[str, Any]) -> None:
    if isinstance(v, dict) and v:
        for k, x in v.items():
            _flatten(f"{prefix}.{k}" if prefix else k, x, out)
    else:
        out[prefix] = v


def _article_key(ref: str) -> str:
    return "".join(ch for ch in ref.casefold() if ch.isalnum() or ch in "()")


def _by_wording(params: Any) -> Any:
    """prescribed_wording's `applicability` keyed by its wording (T-231 (a)), so each wording's species, feed types and
    replaced designations are compared field by field with the other key's for the same wording: a difference in any
    one of them is a disagreement named `params.applicability[<wording>].<field>`, and a wording only one key gives
    conditions for is one too."""
    if not isinstance(params, dict) or not isinstance(params.get("applicability"), list):
        return params
    table: dict[str, Any] = {}
    for entry in params["applicability"]:
        if isinstance(entry, dict) and isinstance(entry.get("wording"), str):
            rest = {k: v for k, v in entry.items() if k != "wording"}
            if isinstance(rest.get("replaces"), list):
                rest["replaces"] = [contradictions.bare(r) if isinstance(r, str) else r for r in rest["replaces"]]
            table[f"[{contradictions.bare(entry['wording'])}]"] = rest
    return {**params, "applicability": table}


def compare(first: dict[str, Any], second: dict[str, Any]) -> dict[str, bool]:
    """Field by field: found, the article reference and every param (lists compared as sets, case-folded), with each
    wording's applicability compared per wording. The excerpts are not compared: two correct excerpts may differ in
    extent; both are checked against the text."""
    a: dict[str, Any] = {"found": first.get("found"), "article_ref": _article_key(first.get("article_ref") or "")}
    b: dict[str, Any] = {"found": second.get("found"), "article_ref": _article_key(second.get("article_ref") or "")}
    _flatten("params", _norm(_by_wording(first.get("params"))), a)
    _flatten("params", _norm(_by_wording(second.get("params"))), b)
    return {k: a.get(k) == b.get(k) for k in sorted(set(a) | set(b))}


# ── the run ─────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Extracted:
    value: dict[str, Any]        # what the candidate row stores
    output: dict[str, Any]       # the model's validated answer
    verified: bool
    contradicted: bool = False   # verified but for its contradictions (T-231): stored, never acceptable


def _inputs(target: Target, row: SourceRow, units: dict[str, articles.Unit],
            register: RegisterSnapshot | None, note: str | None = None) -> dict[str, Any]:
    # The prompts read `extract` as an unverified pointer and never take a value from it, so a reviewer's note joins it
    # there; without a note the inputs, and so their hash, are what they were.
    extract = target.extract or ""
    if note:
        extract = f"{extract}\n{REVIEWER_NOTE} {note}".strip()
    inputs: dict[str, Any] = {
        "target": {"key": target.key, "shape": target.shape, "domain": target.domain,
                   "named_in": target.candidate_source, "extract": extract},
        "language": row.language or "",
        "units": "\n\n".join(f"[{u.label}]\n{u.text}" for u in units.values())}
    if target.shape in REGISTER and register is not None:
        inputs["register"] = {"name": register.name, "source_id": register.source_id,
                              "species": list(register.species)}
    return inputs


def prompts_for(shape: str, key: Literal["primary", "secondary"]) -> tuple[str, str]:
    """(purpose, prompt version) of the first or second key for a shape."""
    if shape == "additive_condition":
        return (ADDITIVE_PRIMARY if key == "primary" else ADDITIVE_SECONDARY), ADDITIVE_PROMPT_VERSION
    return (PRIMARY if key == "primary" else SECONDARY), PROMPT_VERSION


def _extract(models: Models, key: Literal["primary", "secondary"], target: Target, row: SourceRow,
             units: dict[str, articles.Unit], store: CandidateStore | None,
             register: RegisterSnapshot | None = None, note: str | None = None) -> Extracted:
    purpose, version = prompts_for(target.shape, key)
    res: ModelResult = models.call_full(purpose, version, _inputs(target, row, units, register, note),
                                        OUTPUT_SCHEMAS[target.shape], store=store)
    text = "\n".join(u.text for u in units.values())
    output, recovered = as_printed(target.shape, without_markup(res.raw_output), text)
    missing = (unverified_fields(target.shape, output, text) + register_unverified(target.shape, output, register)
               if output.get("found") else [])
    found = (contradictions.find(target.shape, output.get("params"), row.language) if output.get("found") else [])
    # Computed before the contradiction fields join `missing`: an answer that is also not verbatim stays withheld as
    # not verbatim and is never stored; only an otherwise verified answer is stored with its contradictions.
    contradicted = bool(found) and not missing
    for c in found:
        if c["field"] not in missing:
            missing.append(c["field"])
    value = {"extraction": output, "verified": not missing, "unverified_fields": missing,
             "printed_fields": recovered, "contradictions": found,
             "prompt_version": f"{purpose}.{version}", "model_id": res.model_id, "provider": res.provider,
             "input_hash": res.input_hash, "source_sha256": row.sha256, "units": list(units)}
    if target.shape in REGISTER and register is not None:
        # The strings the key read, pinned whole: a resumed second key reads these, never a newer import.
        value["register"] = {"source_id": register.source_id, "sha256": register.sha256,
                             "species": list(register.species)}
    return Extracted(value, output, not missing, contradicted)


def without_markup(value: Any) -> Any:
    """Every string of a model's answer with raw HTML removed (T-231 (c)), the rest of it as given."""
    if isinstance(value, str):
        return strip_markup(value)
    if isinstance(value, list):
        return [without_markup(v) for v in value]
    if isinstance(value, dict):
        return {k: without_markup(v) for k, v in value.items()}
    return value


@contextlib.contextmanager
def _trace(target: Target, row: SourceRow) -> Iterator[None]:
    with obs.content_observation(f"content:extract:{target.key}:{row.id}",
                                 {"rule_key": target.key, "source_id": row.id, "language": row.language or "",
                                  "celex": row.celex or ""}):
        yield


def extract_pair(target: Target, row: SourceRow, reader: SourceReader, store: CandidateStore | None,
                 models: Models, register: RegisterSnapshot | None = None) -> Result:
    base = {"target": target.key, "source_id": row.id, "celex": row.celex, "language": row.language}
    try:
        check_source(row, target.act or "")
    except SourceRefused as exc:
        return Result(**base, status="failed", reason=exc.reason)   # type: ignore[arg-type]
    lock = store.locked(row.id, target.key) if store else contextlib.nullcontext()
    with lock:
        existing = store.find(row.id, target.key) if store else None
        supersedes = None
        # The note stays on the rejected row and never joins first_value: accepting copies that into ref.rule_versions,
        # which every signed-in person reads.
        retry, note = 0, None
        if existing and existing.extract_again:
            retry, note = retries(existing) + 1, existing.reject_note
            supersedes, existing = existing.id, None    # a new row; the rejected one stays, never edited
        elif existing and existing.reject_reason == "not_a_rule":
            return Result(**base, status="unchanged", candidate_id=existing.id,  # type: ignore[arg-type]
                          decision=existing.decision, reason="not_a_rule")
        body: bytes | None = None
        all_units: dict[str, articles.Unit] = {}
        if existing and may_be_cut(existing):
            # #691: whether a stored excerpt was cut before a closing quotation mark is read against the units, so
            # the body is read here; only a candidate whose excerpt holds a quotation mark needs it.
            body = reader.body(row)
            check_body(row, body)
            all_units = articles.split_units(body)
        if existing and stale(target.shape, existing,
                              "\n".join(all_units[u].text for u in target.units if u in all_units) or None):
            supersedes, existing = existing.id, None    # a new row; the old one stays, never edited
        if existing and existing.reject_reason == "wrong_extraction":
            return Result(**base, status="withheld", reason="retries_spent",  # type: ignore[arg-type]
                          candidate_id=existing.id, decision=existing.decision)
        if existing and (existing.decision not in OPEN_DECISIONS or existing.second_value is not None):
            return Result(**base, status="unchanged", candidate_id=existing.id,  # type: ignore[arg-type]
                          decision=existing.decision)
        if body is None:
            body = reader.body(row)
            check_body(row, body)
            all_units = articles.split_units(body)
        # Every unit the target names, or none: a target is never extracted from part of what it names.
        if missing := [label for label in target.units if label not in all_units]:
            return Result(**base, status="withheld", reason="units_not_in_source",  # type: ignore[arg-type]
                          missing_units=missing)
        units = {label: all_units[label] for label in target.units}
        with _trace(target, row):
            candidate_id: str | None = existing.id if existing else None
            if existing:
                first_value = existing.first_value or {}
                first = first_value.get("extraction") or {}
                # Only a retry has a note: a row that replaced a stale one also names an older row, whose note the first
                # key never read.
                retry = retries(existing)
                note = existing.retry_note if retry else None
                if target.shape in REGISTER:
                    # Both keys read one register pull: a resumed second key reads the strings the first key
                    # read, pinned in its value, whatever has been imported since.
                    register = pinned_register(first_value)
                    if register is None:
                        return Result(**base, status="withheld",  # type: ignore[arg-type]
                                      reason="register_not_pinned", candidate_id=existing.id)
                status: Status = "updated"
            else:
                one = _extract(models, "primary", target, row, units, store, register, note)
                if not one.output.get("found"):
                    return Result(**base, status="withheld", reason="not_found")  # type: ignore[arg-type]
                if not one.verified and not one.contradicted:
                    checks = list(one.value["unverified_fields"])
                    reason = ("excerpt_cut_at_quote" if CUT_AT_QUOTE in checks
                              else "species_not_in_register" if all(f in _register_paths(target.shape)
                                                                    for f in checks)
                              else "excerpt_not_in_source")
                    # The failed checks are field ids, never text (#691): the job log says which one to look at.
                    log.warning("extraction not verbatim", extra=kv(rule_key=target.key, source_id=row.id,
                                                                     reason=reason, fields=",".join(checks)))
                    return Result(**base, status="withheld", reason=reason,  # type: ignore[arg-type]
                                  checks=checks)
                if one.contradicted:
                    log.info("extraction contradicted", extra=kv(
                        rule_key=target.key, source_id=row.id,
                        reasons=",".join(sorted({c["reason"] for c in one.value["contradictions"]}))))
                first, first_value, status = one.output, one.value, "stored"
                if supersedes:      # stored on the new row, so the review queue can show which row is stale
                    first_value = {**first_value, "supersedes": supersedes, **({"retries": retry} if retry else {})}
                if store is not None:   # stored before the second key, so a failed second call resumes there
                    candidate_id = store.insert_first(
                        row.id, target.key, unit_of(first, units),
                        f"{row.celex} {row.language} {first.get('article_ref', '')}".strip(), first_value)
            two = _extract(models, "secondary", target, row, units, store, register, note)
        fields = compare(first, two.output)
        agree = bool(first_value.get("verified")) and two.verified and all(fields.values())
        # Both keys of a retry read the same note, so their agreement is worth less: always to a person's review.
        decision = "needs_review" if (not agree or retry or target.shape in REVIEW_SHAPES) else "pending"
        second_value = {**two.value, "fields": fields}
        disagreements = [k for k, ok in fields.items() if not ok] + (["second.unverified"] if not two.verified else [])
        found = [f"{name}:{c['reason']}:{c['field']}" for name, v in (("first", first_value), ("second", two.value))
                 for c in v.get("contradictions") or []]
        if store is None or candidate_id is None:
            return Result(**base, status="extracted", agree=agree, decision=decision,  # type: ignore[arg-type]
                          disagreements=disagreements or None, contradictions=found or None)
        if not store.set_second(candidate_id, second_value, agree, decision):
            return Result(**base, status="unchanged", candidate_id=candidate_id,  # type: ignore[arg-type]
                          reason="decided_meanwhile")
        return Result(**base, status=status, candidate_id=candidate_id, agree=agree,  # type: ignore[arg-type]
                      decision=decision, disagreements=disagreements or None, contradictions=found or None,
                      reason=f"supersedes:{supersedes}" if supersedes else None)


def pinned_register(value: dict[str, Any]) -> RegisterSnapshot | None:
    """The register snapshot a stored first value was extracted with, or None when it does not carry one whole."""
    pinned = value.get("register")
    if not isinstance(pinned, dict) or not isinstance(pinned.get("source_id"), str):
        return None
    species = pinned.get("species")
    if not isinstance(species, list) or not species or not all(isinstance(x, str) for x in species):
        return None
    sha = pinned.get("sha256")
    # a pin from before T-231 may hold raw HTML: read as the snapshot now serves it
    return RegisterSnapshot(pinned["source_id"], sha if isinstance(sha, str) else None,
                            tuple(dict.fromkeys(strip_markup(x) for x in species)))


def _register_paths(shape: str) -> set[str]:
    return {f"params.{p}" for p in REGISTER.get(shape, ())}


def unit_of(first: dict[str, Any], units: dict[str, articles.Unit]) -> str:
    """The unit the excerpt was found in ("Art. 15"): ref.rule_candidates.article."""
    excerpt = first.get("excerpt") or ""
    return next((label for label, u in units.items() if articles.contains(u.text, excerpt)), next(iter(units)))


def run(targets: Iterable[Target], reader: SourceReader, store: CandidateStore | None, models: Models, *,
        languages: list[str] | None = None, register: RegisterReader | None = None) -> list[Result]:
    """Every extractable target × its stored sources. A failure is reported and the run goes on. The register
    snapshot is read once, and only for a target whose shape needs it."""
    results: list[Result] = []
    snapshot: RegisterSnapshot | None = None
    snapshot_read = False
    for target in targets:
        if target.skip_reason:
            results.append(Result(target.key, "skipped", reason=target.skip_reason))
            continue
        wanted = target_languages(target, languages)
        if wanted == []:
            results.append(Result(target.key, "skipped", reason="language_not_in_run"))
            continue
        if target.shape in REGISTER:
            if not snapshot_read:
                try:
                    snapshot = register.snapshot() if register is not None else None
                except Exception as exc:  # noqa: BLE001  visible, reported, the run goes on
                    results.append(_failed(Result(target.key, "failed"), exc))
                    continue
                snapshot_read = True
            if snapshot is None or not snapshot.species:
                results.append(Result(target.key, "withheld", reason="register_not_imported"))
                continue
        try:
            rows = reader.sources(target.act or "", wanted)
        except Exception as exc:  # noqa: BLE001  visible, reported, the run goes on
            results.append(_failed(Result(target.key, "failed"), exc))
            continue
        if not rows:
            results.append(Result(target.key, "withheld", reason="source_not_stored"))
            continue
        for row in rows:
            try:
                results.append(extract_pair(target, row, reader, store, models,
                                            snapshot if target.shape in REGISTER else None))
            except Exception as exc:  # noqa: BLE001
                results.append(_failed(Result(target.key, "failed", source_id=row.id, celex=row.celex,
                                              language=row.language), exc))
    return results


def target_languages(target: Target, languages: list[str] | None) -> list[str] | None:
    """The languages a target runs in: the run's, narrowed to the target's own where it names them (None: all)."""
    if target.languages is None:
        return languages
    return [x for x in target.languages if languages is None or x in languages]


def _failed(result: Result, exc: Exception) -> Result:
    reason = getattr(exc, "reason", None) if isinstance(exc, SafeError | ModelError) else None
    result.reason = reason or f"error:{type(exc).__name__}"
    with sentry_sdk.isolation_scope() as scope:
        scope.set_tag("rule_key", result.target)
        scope.set_tag("source_id", result.source_id or "")
        scope.set_tag("reason", result.reason)
        sentry_sdk.capture_exception(exc)
    log.error("content extraction failed", extra=kv(rule_key=result.target, source_id=result.source_id,
                                                    reason=result.reason))
    return result
