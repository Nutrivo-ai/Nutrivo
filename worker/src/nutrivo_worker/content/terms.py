"""K01/K02 for terms: candidate term register entries (`ref.term_entries`, status 'candidate') read from each stored
official language version, never translated (BE-11, D-31).

For each term group in content/candidates/eu-core-terms.yaml × stored source (one per language):
1. The source passes the same checks as a rule extraction (`extract.check_source`, `extract.check_body`): a stored
   EUR-Lex text of the group's act whose body matches its sha256. Otherwise it fails before any model is called.
2. The units the group names are cut from that body; the model sees those units only.
3. Two independent keys: `term_extraction_primary` (extraction class) and `term_extraction_secondary` (judgement
   class, its own prompt, never the first answer). Each returns, per requested term key, the term as printed, its
   article reference and an excerpt.
4. A candidate entry is written only when both keys found the term, each key's term is printed as whole words (up
   to whitespace) on one printed line of the units, the two terms are the same string, and at least one key's excerpt locates it there.
   The excerpt is a locator, matched up to the style of quotation marks and dashes, which models do not reliably
   copy; the term never is, and only the printed term is stored. Anything else is withheld with a reason and
   writes nothing: a person never sees a term only one key read, or one not printed in that language's own text.
5. A term that the act allows instead of another (Reg. 767/2009 Annex II: ‘protein’ for ‘crude protein’ in pet food,
   T-232) names the key it `replaces`, and its group the `condition` that limits it; a group whose unit lists
   expressions for several languages (Annex II point 3(b)) is `own_language`. Both keys then also return, verbatim,
   the replaced term, the printed condition and the words naming the language the term is given for. Each must be
   printed on the whole printed line(s) of the unit that the excerpt locating the term runs over (T-318: the excerpt
   is the shortest locator, the act's sentence is the line), the language words right beside the term, and the two
   keys must read the same, or the term is withheld (`link_not_printed`, `keys_disagree_on_link`). The link is the
   targets file's; the printed words are its evidence, reported with the result for the reviewer.
6. The units are read as rendered (`articles.split_units(rendered=True)`): the EUR-Lex consolidation markers are not
   words of the act and would split a term over three lines.
7. A stored entry keeps its evidence in the same transaction (`ref.term_evidence`, T-317): the passage that located
   the term, as printed (for a linked term its whole printed line(s), T-318), the unit it is in, and the printed link words, so the reviewer reads the term in its text.
   Candidates written before T-317 get theirs from `terms_evidence.backfill`, without a model.
8. Nothing here accepts or rejects a term: that is `app.decide_term`, a person's click in /admin/terms (K03), which
   accepts only a term with located evidence (P0058).

Idempotent per (term key, language, source): an entry from the same source in any status is `unchanged`, and a
group whose entries all exist calls no model. A rejected entry is never proposed again from the same text."""
from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import sentry_sdk
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .. import observability as obs
from ..errors import ModelError, SafeError
from ..logs import get_logger, kv
from ..models import Models
from . import articles
from .extract import SourceReader, SourceRefused, SourceRow, check_body, check_source
from .targets import REFUSED_SOURCES, TargetError, resolve

log = get_logger(__name__)

PROMPT_VERSION = "v3"   # v2: link words (T-232); v3: every printed quotation mark written as ' (incident #691)
PRIMARY, SECONDARY = "term_extraction_primary", "term_extraction_secondary"
KINDS = ("prescribed_designation", "heading", "analytical_constituent", "category", "claim_term")  # ref.term_entries
_TERM_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
# A trailing ellipsis is the act's placeholder for what follows on a label (‘best before …’ followed by the date):
# it is dropped, so the term is the printed words a label carries; what remains is still printed verbatim.
_ELLIPSIS = re.compile(r"\s*(?:…|\.\.\.)$")

Status = Literal["stored", "unchanged", "extracted", "skipped", "withheld", "failed"]


# ── the targets file ────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class TermSpec:
    key: str
    find: str
    replaces: str | None = None     # the term key this term may be used instead of (from the targets file)


@dataclass(frozen=True)
class TermGroup:
    group: str
    kind: str
    candidate_source: str
    act: str | None
    units: tuple[str, ...]
    terms: tuple[TermSpec, ...]
    condition: str | None = None    # an English pointer to the printed condition that limits the terms ('pet food')
    own_language: bool = False      # the unit lists expressions for several languages: only the text's own counts

    @property
    def linked(self) -> bool:
        """Whether a key must return, besides the term, the printed words that tie it to its use."""
        return bool(self.condition or self.own_language or any(t.replaces for t in self.terms))

    @property
    def skip_reason(self) -> str | None:
        if REFUSED_SOURCES.search(self.candidate_source):
            return "source_refused"
        if not self.act:
            return "act_not_resolved"
        if not self.units:
            return "no_units_named"
        return None


def load_groups(path: Path, listed_acts: set[str]) -> list[TermGroup]:
    """Each group resolved to its act and units like a rule target (targets.resolve). A malformed file stops the
    run: an unknown kind, a term key that is not snake_case, or a key named twice."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out, seen = [], set()
    replaces: list[tuple[str, str]] = []
    for g in data.get("groups") or []:
        name = str(g.get("group") or "")
        if not name or not g.get("candidate_source") or g.get("kind") not in KINDS or not g.get("terms"):
            raise TargetError(f"term group {name[:60]!r} lacks group, a known kind, candidate_source or terms")
        specs = []
        for t in g["terms"]:
            key = str(t.get("key") or "")
            if not _TERM_KEY.match(key) or not t.get("find") or key in seen:
                raise TargetError(f"term group {name[:60]!r}: term key {key[:60]!r} is invalid or named twice")
            seen.add(key)
            if t.get("replaces") is not None:
                replaces.append((key, str(t["replaces"])))
            specs.append(TermSpec(key, str(t["find"]), str(t["replaces"]) if t.get("replaces") is not None else None))
        if g.get("condition") is not None and not str(g["condition"]).strip():
            raise TargetError(f"term group {name[:60]!r}: condition is empty")
        if not isinstance(g.get("own_language", False), bool):
            raise TargetError(f"term group {name[:60]!r}: own_language is true or false")
        act, units = resolve(str(g["candidate_source"]))
        out.append(TermGroup(name, str(g["kind"]), str(g["candidate_source"]), act if act in listed_acts else None,
                             units, tuple(specs), str(g["condition"]) if g.get("condition") else None,
                             bool(g.get("own_language", False))))
    # A link names a term key of the same file, never the term itself.
    for key, target in replaces:
        if target == key or target not in seen:
            raise TargetError(f"term {key[:60]!r} replaces {target[:60]!r}, which is not another key of the file")
    return out


# ── what a key returns ──────────────────────────────────────────────────────────────────────────────
class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TermAnswer(_Closed):
    key: str = Field(description="The term key exactly as given in `terms`")
    found: bool = Field(description="False when the units do not print this term; never guess")
    term: str = Field(description="The term exactly as printed in the units, without surrounding quotation marks; "
                                  "empty when not found")
    article_ref: str = Field(description="Exact to the paragraph and point: 'Art. 15(a)' or 'Annex VII Chapter II "
                                         "point 1'; empty when not found")
    excerpt: str = Field(description="The shortest passage of the units that prints the term, copied exactly, "
                                     "quotation marks included; empty when not found")
    replaced_term: str = Field("", description="When the term has `replaces`: the term it may be used instead of, "
                                               "exactly as printed in the excerpt; otherwise empty")
    condition: str = Field("", description="When the group has `condition`: the printed words of the excerpt that "
                                           "limit the term, exactly as printed; otherwise empty")
    language_named: str = Field("", description="When the group is `own_language`: the printed words of the "
                                                "excerpt naming the language the term is given for; otherwise empty")


class TermsExtraction(_Closed):
    answers: list[TermAnswer] = Field(description="One answer per requested term key")


@dataclass(frozen=True)
class KeyRead:
    found: bool
    term: str
    article_ref: str
    printed: bool       # the term is printed in the units, verbatim up to whitespace
    located: bool       # and inside the passage this key's excerpt locates
    replaced_term: str = ""
    condition: str = ""
    language_named: str = ""
    linked: bool = False  # every link word asked for is printed in the passage that locates the term
    passage: str = ""     # the passage that locates the term, as printed (whitespace collapsed); for a linked term
    #                       the whole printed line(s) of the unit the excerpt runs over, one per line (T-318)
    unit: int = -1        # the index of the unit it is in
    cut: bool = False     # the excerpt stops before a printed closing quotation mark it opened (#691)


def verify(answer: TermAnswer, units: list[str], needs: tuple[bool, bool, bool] = (False, False, False)) -> KeyRead:
    """A key's read of one term, against the text of each unit. The term must be printed as whole words, up to
    whitespace, on one printed line of a unit ('Crude fibre' is not printed in 'Crude fibres'), with an article
    reference for the person to check it against. The excerpt is a locator only: it is found within one unit up to
    the style of its quotation marks and dashes (`articles.locate`), which models do not reliably copy; the term never
    is, and only the printed term is ever stored. A trailing ellipsis (the act's placeholder for a date) is dropped
    first. A linked term's link words (`needs`) are looked for on the whole printed line(s) the excerpt runs over, the
    language words right beside the term (T-318). An excerpt cut before the closing quotation mark of one it opened
    (`articles.cut_at_quote`: a straight double quote typed for a printed closing mark ended the string, #691) marks
    the read `cut`, and `decide` withholds it."""
    term = _ELLIPSIS.sub("", articles.normalise(answer.term))
    found = bool(answer.found and term)
    printed = bool(found and answer.article_ref.strip()
                   and any(articles.printed_as_words(line, term) for u in units for line in u.split("\n")))
    located = linked = False
    passage, unit = "", -1
    words = [articles.normalise(answer.replaced_term), articles.normalise(answer.condition),
             articles.normalise(answer.language_named)]
    if printed:
        for i, u in enumerate(units):
            found_at = articles.locate(u, answer.excerpt)
            if found_at and articles.printed_as_words(found_at, term):
                located, passage, unit = True, found_at, i
                if any(needs):
                    # T-318: a linked term's link words are looked for on the whole printed line(s) the excerpt runs
                    # over, which are its passage: the excerpt is the shortest locator, the act's sentence is the line.
                    lines = articles.lines_holding(u, answer.excerpt)
                    passage = "\n".join(lines)
                    replaced, condition, language = needs
                    linked = (
                        (not replaced or any(articles.printed_as_words(line, words[0]) for line in lines))
                        and (not condition or any(articles.printed_as_words(line, words[1]) for line in lines))
                        # On a line listing many languages, the words naming one tie only to the term beside them.
                        and (not language or any(articles.printed_beside(line, term, words[2]) for line in lines)))
                break
    # The unit whose text located the excerpt, else any unit the excerpt may be in.
    cut = bool(found and answer.excerpt and any(articles.cut_at_quote(u, answer.excerpt)
                                                for u in ([units[unit]] if unit >= 0 else units)))
    return KeyRead(found, term, answer.article_ref.strip(), printed, located, words[0], words[1], words[2], linked,
                   passage, unit, cut)


# ── persistence ─────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Evidence:
    """A `ref.term_evidence` row (T-317): where in its own stored source the term is printed. Review-only: no verdict
    path reads it. The link fields say what the term's group asks for (the targets file's); the printed words are
    the ones read from the passage, None where they were not read (a backfill has no model)."""
    unit_label: str
    passage: str
    located_by: Literal["extraction", "backfill"]
    replaces: str | None = None
    condition_required: bool = False
    language_required: bool = False
    replaced_term: str | None = None
    condition: str | None = None
    language_named: str | None = None


class TermStore(Protocol):
    def locked(self, source_id: str, group: str) -> contextlib.AbstractContextManager[None]: ...
    def existing(self, source_id: str, language: str, term_keys: list[str], node: str) -> dict[str, tuple[str, str]]: ...
    def insert(self, term_key: str, language: str, term: str, kind: str, article_ref: str, source_id: str,
               evidence: Evidence, node: str) -> str: ...
    def insert_model_call(self, row: dict[str, Any]) -> None: ...


@dataclass
class Result:
    group: str
    status: Status
    term_key: str | None = None
    source_id: str | None = None
    celex: str | None = None
    language: str | None = None
    term_entry_id: str | None = None
    reason: str | None = None
    first: str | None = None      # the two printed terms, shown only when the keys disagree (official text, no PII)
    second: str | None = None
    replaces: str | None = None        # the term key this one may be used instead of (the targets file's link)
    replaced_term: str | None = None   # and the printed words both keys read for it (official text)
    condition: str | None = None
    language_named: str | None = None
    missing_units: list[str] | None = None   # with units_not_in_source: the named units the stored text lacks
    unit: str | None = None            # the unit whose passage located the term (its evidence, T-317)
    checks: list[str] | None = None    # with withheld: each key's failed checks, "first:<id>" (ids, never text, #691)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


# ── the run ─────────────────────────────────────────────────────────────────────────────────────────
def _inputs(group: TermGroup, row: SourceRow, units: dict[str, articles.Unit], specs: list[TermSpec]) -> dict:
    def term(s: TermSpec) -> dict:
        return {"key": s.key, "find": s.find, **({"replaces": s.replaces} if s.replaces else {})}
    named = {"key": group.group, "kind": group.kind, "named_in": group.candidate_source}
    if group.condition:
        named["condition"] = group.condition
    if group.own_language:
        named["own_language"] = True
    return {"group": named,
            "terms": [term(s) for s in specs],
            "language": row.language or "",
            "units": "\n\n".join(f"[{u.label}]\n{u.text}" for u in units.values())}


def _needs(group: TermGroup, spec: TermSpec) -> tuple[bool, bool, bool]:
    return bool(spec.replaces), bool(group.condition), group.own_language


def _read(models: Models, purpose: str, inputs: dict, store: TermStore | None, texts: list[str],
          group: TermGroup) -> dict[str, KeyRead]:
    res = models.call_full(purpose, PROMPT_VERSION, inputs, TermsExtraction, store=store)
    specs = {s.key: s for s in group.terms}
    out: dict[str, KeyRead] = {}
    for a in TermsExtraction.model_validate(res.raw_output).answers:
        if a.key not in out and a.key in specs:  # the first answer for a key counts; unknown keys are ignored
            out[a.key] = verify(a, texts, _needs(group, specs[a.key]))
    return out


def failed_checks(read: KeyRead | None, needs: tuple[bool, bool, bool] = (False, False, False)) -> list[str]:
    """The checks of `verify` one key's read failed, as ids for the job log (#691); never any text."""
    if read is None or not read.found:
        return ["not_found"]
    out = []
    if not read.article_ref:
        out.append("article_ref_missing")
    elif not read.printed:
        out.append("term_not_printed")
    if read.cut:
        out.append("excerpt_cut_at_quote")
    if read.printed and not read.located:
        out.append("excerpt_not_located")
    if any(needs) and read.located and not read.linked:
        out.append("link_not_printed")
    return out


def decide(first: KeyRead | None, second: KeyRead | None, needs: tuple[bool, bool, bool] = (False, False, False)
           ) -> str | None:
    """None when the term may be written: both keys found it, each read is printed verbatim in the units, the two are
    the same string, and at least one key's excerpt locates it. A linked term (`needs`) also needs each key's link
    words printed in the passage that locates its term, and the same words from both keys. Otherwise the reason it
    is withheld."""
    if not (first and first.found) and not (second and second.found):
        return "not_found"
    if not (first and first.found) or not (second and second.found):
        return "keys_disagree"
    if first.cut or second.cut:
        return "excerpt_cut_at_quote"   # #691: the answer was cut short where a " ended the string
    if not first.printed:
        return "excerpt_not_in_source"
    if not second.printed:
        return "second_not_verbatim"
    if first.term != second.term:
        return "keys_disagree"
    if not (first.located or second.located):
        return "excerpt_not_in_source"
    if any(needs):
        if not (first.located and first.linked and second.located and second.linked):
            return "link_not_printed"
        asked = [i for i, need in enumerate(needs) if need]
        a = (first.replaced_term, first.condition, first.language_named)
        b = (second.replaced_term, second.condition, second.language_named)
        if any(a[i] != b[i] for i in asked):
            return "keys_disagree_on_link"
    return None


@contextlib.contextmanager
def _trace(group: TermGroup, row: SourceRow) -> Iterator[None]:
    with obs.content_observation(f"content:terms:{group.group}:{row.id}",
                                 {"group": group.group, "source_id": row.id, "language": row.language or "",
                                  "celex": row.celex or ""}):
        yield


def extract_group(group: TermGroup, row: SourceRow, reader: SourceReader, store: TermStore | None,
                  models: Models, node: str) -> list[Result]:
    """K01/K02 for one group from one stored source, for one node (T-1154): every candidate is held for the node it is
    extracted for, whatever the source's own jurisdiction (UK-NI and CH read EUR-Lex texts)."""
    base = {"group": group.group, "source_id": row.id, "celex": row.celex, "language": row.language}
    try:
        check_source(row, group.act or "")
    except SourceRefused as exc:
        return [Result(**base, status="failed", reason=exc.reason)]  # type: ignore[arg-type]
    lock = store.locked(row.id, group.group) if store else contextlib.nullcontext()
    with lock:
        keys = [s.key for s in group.terms]
        have = store.existing(row.id, row.language or "", keys, node) if store else {}
        results = [Result(**base, status="unchanged", term_key=k, term_entry_id=have[k][0],  # type: ignore[arg-type]
                          reason=f"already_{have[k][1]}") for k in keys if k in have]
        todo = [s for s in group.terms if s.key not in have]
        if not todo:
            return results
        body = reader.body(row)
        check_body(row, body)
        all_units = articles.split_units(body, rendered=True)
        # Every unit the group names, or none: terms are never read from part of what the group names.
        if missing := [label for label in group.units if label not in all_units]:
            return results + [Result(**base, status="withheld", term_key=s.key,  # type: ignore[arg-type]
                                     reason="units_not_in_source", missing_units=missing) for s in todo]
        units = {label: all_units[label] for label in group.units}
        texts = [u.text for u in units.values()]
        inputs = _inputs(group, row, units, todo)
        with _trace(group, row):
            first = _read(models, PRIMARY, inputs, store, texts, group)
            second = _read(models, SECONDARY, inputs, store, texts, group)
        for spec in todo:
            a, b = first.get(spec.key), second.get(spec.key)
            needs = _needs(group, spec)
            reason = decide(a, b, needs)
            if reason == "keys_disagree" and not (a and a.found):
                reason = "first_missing"      # T-318: name the key that returned no term, not a bare disagreement
            elif reason == "keys_disagree" and not (b and b.found):
                reason = "second_missing"
            if reason:
                shown = {"first": a.term, "second": b.term} if reason == "keys_disagree" and a and b else {}
                checks = [f"{name}:{c}" for name, read in (("first", a), ("second", b))
                          for c in failed_checks(read, needs)]
                log.info("term withheld", extra=kv(term_group=group.group, term_key=spec.key, source_id=row.id,
                                                   language=row.language, reason=reason, checks=",".join(checks)))
                results.append(Result(**base, status="withheld", term_key=spec.key,  # type: ignore[arg-type]
                                      reason=reason, checks=checks or None, **shown))
                continue
            assert a is not None and b is not None
            # The evidence is the first key's located passage, else the second's (a linked term needs both located).
            at = a if a.located else b
            labels = list(units)
            evidence = Evidence(labels[at.unit], at.passage, "extraction", spec.replaces, needs[1], needs[2],
                                at.replaced_term if needs[0] else None, at.condition if needs[1] else None,
                                at.language_named if needs[2] else None)
            link = {"replaces": spec.replaces, "replaced_term": a.replaced_term if needs[0] else None,
                    "condition": a.condition if needs[1] else None,
                    "language_named": a.language_named if needs[2] else None}
            if store is None:
                results.append(Result(**base, status="extracted", term_key=spec.key,  # type: ignore[arg-type]
                                      unit=evidence.unit_label, **link))
                continue
            entry = store.insert(spec.key, row.language or "", a.term, group.kind, a.article_ref, row.id, evidence,
                                 node)
            results.append(Result(**base, status="stored", term_key=spec.key,  # type: ignore[arg-type]
                                  term_entry_id=entry, unit=evidence.unit_label, **link))
        return results


def run(groups: Iterable[TermGroup], reader: SourceReader, store: TermStore | None, models: Models, *,
        node: str, languages: list[str] | None = None) -> list[Result]:
    """Every term group × its stored sources, extracted for one node (T-1154). A failure is reported and the run goes
    on."""
    if not node:
        raise ValueError("T-1154: K01 extracts terms for one node; name it")
    results: list[Result] = []
    for group in groups:
        if group.skip_reason:
            results.append(Result(group.group, "skipped", reason=group.skip_reason))
            continue
        try:
            rows = reader.sources(group.act or "", languages)
        except Exception as exc:  # noqa: BLE001  visible, reported, the run goes on
            results.append(_failed(Result(group.group, "failed"), exc))
            continue
        if not rows:
            results.append(Result(group.group, "withheld", reason="source_not_stored"))
            continue
        for row in rows:
            try:
                results.extend(extract_group(group, row, reader, store, models, node))
            except Exception as exc:  # noqa: BLE001
                results.append(_failed(Result(group.group, "failed", source_id=row.id, celex=row.celex,
                                              language=row.language), exc))
    return results


def _failed(result: Result, exc: Exception) -> Result:
    reason = getattr(exc, "reason", None) if isinstance(exc, SafeError | ModelError) else None
    result.reason = reason or f"error:{type(exc).__name__}"
    with sentry_sdk.isolation_scope() as scope:
        scope.set_tag("term_group", result.group)
        scope.set_tag("source_id", result.source_id or "")
        scope.set_tag("reason", result.reason)
        sentry_sdk.capture_exception(exc)
    log.error("term extraction failed", extra=kv(term_group=result.group, source_id=result.source_id,
                                                 reason=result.reason))
    return result
