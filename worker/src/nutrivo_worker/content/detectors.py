"""K01/K02 for structured detectors (D-46, T-218): candidate rows of `ref.particular_detectors`, read from a stored
official text, never from memory, a model's knowledge or label convention.

For each detector target in content/candidates/eu-core-detectors.yaml × stored source (one per language, or the
target's `languages` only):
1. The source passes the same checks as a rule extraction (`extract.check_source`, `extract.check_body`).
2. The units the target names are cut from that body; the model sees those units only.
3. Two independent keys: `detector_extraction_primary` (extraction class) and `detector_extraction_secondary`
   (judgement class, its own prompt, never the first answer). Each returns the values the kind takes, its article
   reference and an excerpt. The target fixes the kind; a model never chooses it.
4. A candidate is written only when both keys found it, every printed value (a unit, a prefix, an identifier's
   literal) is printed as whole words in the units, the two keys' params are identical, and at least one key's
   excerpt locates a passage of the units that is not cut before the closing mark of a quotation it opened
   (`articles.cut_at_quote`, incidents #691/#701: a straight double quote typed for a printed closing mark ends the
   model's string). The database refuses a row whose two extractions differ
   (private.particular_detector_guard). An identifier's segment lengths are not printed as such: the person who
   accepts the detector checks them against the excerpt.
5. Nothing here accepts or rejects a detector: that is `app.decide_detector`, a person's click (T-219).

A `language_bound` target writes a detector in the source's language (a prefix printed in that language's text); any
other target writes a language-neutral one (language null), and should name `languages` so it is read once.
Idempotent per (detector key, source): a detector from the same source in any status is `unchanged`. One whose
stored excerpt is cut before a closing quotation mark (stored before #701) is reported `unchanged` with reason
`excerpt_cut_at_quote` so a person sees it; it is never edited, and no new row supersedes it (detectors have no
superseded state the database or /admin/detectors would honour)."""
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

PROMPT_VERSION = "v2"   # v2: every printed quotation mark in the excerpt written as ' (incident #701)
PRIMARY, SECONDARY = "detector_extraction_primary", "detector_extraction_secondary"
KINDS = ("quantity_with_unit", "identifier_pattern", "presence_of_code")   # ref.particular_detectors.kind
_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
_VALUES_FIELD = {"quantity_with_unit": "units", "presence_of_code": "prefixes"}

Status = Literal["stored", "unchanged", "extracted", "skipped", "withheld", "failed"]


# ── the targets file ────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class DetectorTarget:
    key: str
    kind: str
    candidate_source: str
    find: str
    act: str | None
    units: tuple[str, ...]
    language_bound: bool
    languages: tuple[str, ...] | None = None

    @property
    def skip_reason(self) -> str | None:
        if REFUSED_SOURCES.search(self.candidate_source):
            return "source_refused"
        if not self.act:
            return "act_not_resolved"
        if not self.units:
            return "no_units_named"
        return None


def load_targets(path: Path, listed_acts: set[str]) -> list[DetectorTarget]:
    """Each target resolved to its act and units like a rule target. A malformed file stops the run."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out, seen = [], set()
    for t in data.get("detectors") or []:
        key = str(t.get("key") or "")
        if (not _KEY.match(key) or key in seen or t.get("kind") not in KINDS or not t.get("candidate_source")
                or not t.get("find") or not isinstance(t.get("language_bound"), bool)):
            raise TargetError(f"detector target {key[:60]!r} lacks a snake_case key, a known kind, candidate_source, "
                              "find or language_bound, or is named twice")
        seen.add(key)
        langs = t.get("languages")
        if langs is not None and (not isinstance(langs, list) or not langs
                                  or not all(isinstance(x, str) for x in langs)):
            raise TargetError(f"detector target {key!r}: languages is a list of language codes")
        if not t["language_bound"] and not langs:
            # A language-neutral detector is read once: without `languages` every stored language would write one.
            raise TargetError(f"detector target {key!r}: a language-neutral target names its languages")
        act, units = resolve(str(t["candidate_source"]))
        out.append(DetectorTarget(key, str(t["kind"]), str(t["candidate_source"]), str(t["find"]),
                                  act if act in listed_acts else None, units, bool(t["language_bound"]),
                                  tuple(langs) if langs else None))
    return out


# ── what a key returns ──────────────────────────────────────────────────────────────────────────────
class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Segment(_Closed):
    type: Literal["literal", "letters", "digits", "alnum"] = Field(
        description="literal: characters printed as such; letters, digits or alnum: a run of that class")
    text: str = Field(description="For a literal, the characters exactly as printed; empty otherwise")
    min: int = Field(description="For letters, digits or alnum: the fewest characters the text allows; 0 for a literal")
    max: int = Field(description="For letters, digits or alnum: the most characters the text allows; 0 for a literal")


class DetectorAnswer(_Closed):
    found: bool = Field(description="False when the units do not state what is asked; never guess")
    values: list[str] = Field(description="For units or prefixes: each exactly as printed in the units; else empty")
    segments: list[Segment] = Field(description="For an identifier format: its parts in order; else empty")
    article_ref: str = Field(description="Exact to the paragraph and point; empty when not found")
    excerpt: str = Field(description="The shortest passage of the units that states it, copied exactly; empty when "
                                     "not found")


@dataclass(frozen=True)
class KeyRead:
    found: bool
    params: dict[str, Any] | None   # the kind's params, normalised; None when not found or malformed
    article_ref: str
    excerpt: str
    printed: bool                   # every printed value is printed as whole words in the units
    located: bool                   # the excerpt locates a passage of one unit, and that passage prints every value
    cut: bool = False               # the located excerpt stops before the closing mark of a quotation it opened (#701)


def params_of(kind: str, answer: DetectorAnswer) -> dict[str, Any] | None:
    """The params the database takes for the kind (private.valid_detector_params), or None when the answer cannot
    give them. Values lists are de-duplicated and sorted, so two keys' reads compare independent of order."""
    if kind in _VALUES_FIELD:
        values = sorted({articles.normalise(v) for v in answer.values if v and v.strip()})
        return {_VALUES_FIELD[kind]: values} if values and not answer.segments else None
    if answer.values or not answer.segments:
        return None
    segs: list[dict[str, Any]] = []
    for s in answer.segments:
        if s.type == "literal":
            text = articles.normalise(s.text)
            if not text:
                return None
            segs.append({"literal": text})
        else:
            if s.text or s.min < 1 or s.max < s.min or s.max > 64:
                return None
            segs.append({s.type: [s.min, s.max]})
    return {"segments": segs}


def _printed_values(params: dict[str, Any]) -> list[str]:
    if "segments" in params:
        return [s["literal"] for s in params["segments"] if "literal" in s]
    return next(iter(params.values()))


def verify(kind: str, answer: DetectorAnswer, units: list[str]) -> KeyRead:
    params = params_of(kind, answer) if answer.found else None
    found = params is not None
    ref = answer.article_ref.strip()
    printed = bool(found and ref and params is not None and all(
        any(articles.printed_as_words(line, v) for u in units for line in u.split("\n"))
        for v in _printed_values(params)))
    # The excerpt is a locator: what is kept is the passage as the official text prints it (articles.locate), never
    # the model's copy, and that passage must itself print every value, so the person checks the right lines.
    # A located passage cut before the closing mark of a quotation it opened is a prefix of the print, not what the
    # model meant to copy (a typed " ended its string, #691/#701): it locates nothing.
    passage, cut = None, False
    if printed and answer.excerpt.strip():
        unit = next((u for u in units if articles.locate(u, answer.excerpt)), None)
        if unit is not None:
            cut = articles.cut_at_quote(unit, answer.excerpt)
            passage = None if cut else articles.locate(unit, answer.excerpt)
    located = bool(passage and params is not None
                   and all(articles.printed_as_words(passage, v) for v in _printed_values(params)))
    return KeyRead(found, params, ref, passage or "", printed, located, cut)


def failed_checks(read: KeyRead | None) -> list[str]:
    """The checks of `verify` one key's read failed, as ids for the job log (#701); never any text."""
    if read is None or not read.found:
        return ["not_found"]
    out = [] if read.article_ref else ["article_ref_missing"]
    if not read.printed:
        out.append("value_not_printed")
    elif read.cut:
        out.append("excerpt_cut_at_quote")
    elif not read.located:
        out.append("excerpt_not_located")
    return out


def decide(first: KeyRead | None, second: KeyRead | None) -> str | None:
    """None when the detector may be written; otherwise why it is withheld."""
    if not (first and first.found) and not (second and second.found):
        return "not_found"
    if not (first and first.found) or not (second and second.found):
        return "keys_disagree"
    if not first.printed:
        return "first_not_verbatim"
    if not second.printed:
        return "second_not_verbatim"
    if first.params != second.params:
        return "keys_disagree"
    if not (first.located or second.located):
        return "excerpt_cut_at_quote" if first.cut or second.cut else "excerpt_not_in_source"
    return None


# ── persistence ─────────────────────────────────────────────────────────────────────────────────────
class DetectorStore(Protocol):
    def locked(self, source_id: str, key: str) -> contextlib.AbstractContextManager[None]: ...
    def existing(self, source_id: str, key: str, node: str) -> str | None: ...
    def excerpt(self, detector_id: str) -> str: ...
    def insert(self, key: str, kind: str, params: dict[str, Any], language: str | None, source_id: str,
               article_ref: str, excerpt: str, extraction_a: dict[str, Any], extraction_b: dict[str, Any],
               node: str) -> str: ...
    def insert_model_call(self, row: dict[str, Any]) -> None: ...


@dataclass
class Result:
    detector_key: str
    status: Status
    source_id: str | None = None
    celex: str | None = None
    language: str | None = None
    detector_id: str | None = None
    reason: str | None = None
    missing_units: list[str] | None = None
    first: dict[str, Any] | None = None    # each key's params, shown only when the keys disagree (official text)
    second: dict[str, Any] | None = None
    checks: list[str] | None = None        # with withheld: each key's failed checks, "first:<id>" (ids, never text)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


# ── the run ─────────────────────────────────────────────────────────────────────────────────────────
def _inputs(t: DetectorTarget, row: SourceRow, units: dict[str, articles.Unit]) -> dict[str, Any]:
    return {"detector": {"key": t.key, "kind": t.kind, "named_in": t.candidate_source, "find": t.find,
                         "language_bound": t.language_bound},
            "language": row.language or "",
            "units": "\n\n".join(f"[{u.label}]\n{u.text}" for u in units.values())}


def _read(models: Models, purpose: str, kind: str, inputs: dict[str, Any], store: DetectorStore | None,
          texts: list[str]) -> tuple[KeyRead, dict[str, Any]]:
    res = models.call_full(purpose, PROMPT_VERSION, inputs, DetectorAnswer, store=store)
    answer = DetectorAnswer.model_validate(res.raw_output)
    read = verify(kind, answer, texts)
    record = {"kind": kind, "params": read.params, "article_ref": read.article_ref, "excerpt": answer.excerpt,
              "found": answer.found, "verified": read.printed and not read.cut,
              "prompt_version": f"{purpose}.{PROMPT_VERSION}"}
    return read, record


@contextlib.contextmanager
def _trace(t: DetectorTarget, row: SourceRow) -> Iterator[None]:
    with obs.content_observation(f"content:detectors:{t.key}:{row.id}",
                                 {"detector": t.key, "source_id": row.id, "language": row.language or "",
                                  "celex": row.celex or ""}):
        yield


def extract_target(t: DetectorTarget, row: SourceRow, reader: SourceReader, store: DetectorStore | None,
                   models: Models, node: str) -> Result:
    """K01/K02 for one detector from one stored source, for one node (T-1154): the candidate is held for that node,
    whatever the source's own jurisdiction."""
    base = {"detector_key": t.key, "source_id": row.id, "celex": row.celex, "language": row.language}
    try:
        check_source(row, t.act or "")
    except SourceRefused as exc:
        return Result(**base, status="failed", reason=exc.reason)  # type: ignore[arg-type]
    lock = store.locked(row.id, t.key) if store else contextlib.nullcontext()
    with lock:
        have = store.existing(row.id, t.key, node) if store else None
        body: bytes | None = None
        if have:
            assert store is not None
            stored = store.excerpt(have)
            if not any(ch in articles.QUOTES for ch in stored):
                return Result(**base, status="unchanged", detector_id=have)  # type: ignore[arg-type]
            # #701: a stored excerpt holding a quotation mark is checked against the units for a cut before its
            # closing mark. The row is never edited and nothing supersedes it: the result names it for a person.
            body = reader.body(row)
            check_body(row, body)
            stored_units = articles.split_units(body)
            cut = any(articles.cut_at_quote(stored_units[u].text, stored) for u in t.units if u in stored_units)
            if cut:
                log.warning("stored detector excerpt cut at quote", extra=kv(detector_key=t.key, source_id=row.id,
                                                                            detector_id=have))
            return Result(**base, status="unchanged", detector_id=have,  # type: ignore[arg-type]
                          reason="excerpt_cut_at_quote" if cut else None)
        body = reader.body(row)
        check_body(row, body)
        all_units = articles.split_units(body)
        if missing := [label for label in t.units if label not in all_units]:
            return Result(**base, status="withheld", reason="units_not_in_source",  # type: ignore[arg-type]
                          missing_units=missing)
        units = {label: all_units[label] for label in t.units}
        texts = [u.text for u in units.values()]
        inputs = _inputs(t, row, units)
        with _trace(t, row):
            first, rec_a = _read(models, PRIMARY, t.kind, inputs, store, texts)
            second, rec_b = _read(models, SECONDARY, t.kind, inputs, store, texts)
        reason = decide(first, second)
        if reason:
            # As terms: a disagreement shows both keys' reads, so a person can see what to correct before a re-run.
            shown = ({"first": first.params, "second": second.params}
                     if reason == "keys_disagree" and first.found and second.found else {})
            # The failed checks are ids, never text (#701): the job log says which key and check to look at.
            checks = ([f"first:{c}" for c in failed_checks(first)] + [f"second:{c}" for c in failed_checks(second)])
            log.warning("detector withheld", extra=kv(detector_key=t.key, source_id=row.id, reason=reason,
                                                      checks=",".join(checks)))
            return Result(**base, status="withheld", reason=reason, checks=checks or None,  # type: ignore[arg-type]
                          **shown)
        if store is None:
            return Result(**base, status="extracted")  # type: ignore[arg-type]
        assert first.params is not None
        # The excerpt kept is the printed passage a key's excerpt located (the first key's when both do). The two keys'
        # article references are not compared: the kept one is shown to the accepting person beside the excerpt.
        keep = first if first.located else second
        detector_id = store.insert(t.key, t.kind, first.params, row.language if t.language_bound else None, row.id,
                                   keep.article_ref, keep.excerpt, rec_a, rec_b, node)
        return Result(**base, status="stored", detector_id=detector_id)  # type: ignore[arg-type]


def run(targets: Iterable[DetectorTarget], reader: SourceReader, store: DetectorStore | None, models: Models, *,
        node: str, languages: list[str] | None = None) -> list[Result]:
    """Every detector target × its stored sources, extracted for one node (T-1154). A failure is reported and the run
    goes on."""
    if not node:
        raise ValueError("T-1154: K01 extracts detectors for one node; name it")
    results: list[Result] = []
    for t in targets:
        if t.skip_reason:
            results.append(Result(t.key, "skipped", reason=t.skip_reason))
            continue
        langs = languages
        if t.languages:
            langs = [x for x in (languages or t.languages) if x in t.languages]
            if not langs:
                results.append(Result(t.key, "skipped", reason="language_not_requested"))
                continue
        try:
            rows = reader.sources(t.act or "", langs)
        except Exception as exc:  # noqa: BLE001  visible, reported, the run goes on
            results.append(_failed(Result(t.key, "failed"), exc))
            continue
        if not rows:
            results.append(Result(t.key, "withheld", reason="source_not_stored"))
            continue
        for row in rows:
            try:
                results.append(extract_target(t, row, reader, store, models, node))
            except Exception as exc:  # noqa: BLE001
                results.append(_failed(Result(t.key, "failed", source_id=row.id, celex=row.celex,
                                              language=row.language), exc))
    return results


def _failed(result: Result, exc: Exception) -> Result:
    reason = getattr(exc, "reason", None) if isinstance(exc, SafeError | ModelError) else None
    result.reason = reason or f"error:{type(exc).__name__}"
    with sentry_sdk.isolation_scope() as scope:
        scope.set_tag("detector_key", result.detector_key)
        scope.set_tag("source_id", result.source_id or "")
        scope.set_tag("reason", result.reason)
        sentry_sdk.capture_exception(exc)
    log.error("detector extraction failed", extra=kv(detector_key=result.detector_key, source_id=result.source_id,
                                                     reason=result.reason))
    return result
