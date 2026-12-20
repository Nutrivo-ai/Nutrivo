"""T-317: the no-model backfill of term evidence (`nutrivo content terms-evidence`, a content-staging step).

Every candidate `ref.term_entries` row without evidence (written before T-317) is located again in its own stored
source, by the extraction's own matching rules (`terms.verify`, T-232): the source passes `extract.check_source` and
`extract.check_body`; the units its term group names are cut from the body as rendered; and the term must be printed
as whole words, up to whitespace, on one printed line of those units. That line is the passage, as printed.

No model is called. The term was read by the two keys when it was written; this only finds where it is printed. So:
- the printed condition and the words naming the language are not known (a model read them): they stay None, and the
  card says they were not recorded. For such a linked term the passage is the whole unit that holds the located line
  (the point or paragraph and its neighbours, line breaks kept), so the reviewer sees with their own eyes whether the
  condition is printed (founders' answer on #671, 20 Dec 2026);
- the replaced term of a linked term (T-232 `replaces`) is the printed term of the replaced key read from the same
  source, kept only if it is printed in the passage; a line printing both is preferred;
- otherwise, the first printed line in the order of the group's units.

It writes `ref.term_evidence` rows only: never a term, a status or a decision (the database lets the worker do
nothing else to evidence, and `app.decide_term` is a person's click). Every candidate it cannot locate is reported with
its reason, so a person can reject it and have it extracted again (docs/12). Idempotent: an entry with evidence is
not read again."""
from __future__ import annotations

import contextlib
from dataclasses import asdict, dataclass
from typing import Any, Literal, Protocol

import sentry_sdk

from ..errors import SafeError
from ..logs import get_logger, kv
from . import articles
from .extract import SourceRefused, SourceRow, check_body, check_source
from .terms import Evidence, TermGroup, TermSpec

log = get_logger(__name__)

Status = Literal["located", "unchanged", "not_located", "failed"]


class Reader(Protocol):
    def source(self, source_id: str) -> SourceRow | None: ...
    def body(self, row: SourceRow) -> bytes: ...


class Store(Protocol):
    def locked(self, source_id: str, group: str) -> contextlib.AbstractContextManager[None]: ...
    def unevidenced(self) -> list[dict[str, Any]]: ...
    def sibling_term(self, source_id: str, language: str, term_key: str) -> str | None: ...
    def add_evidence(self, entry_id: str, source_id: str, evidence: Evidence) -> bool: ...


@dataclass
class Result:
    term_entry_id: str
    term_key: str
    language: str
    status: Status
    source_id: str | None = None
    group: str | None = None
    unit: str | None = None
    lines: int | None = None       # how many printed lines of the units print the term (the first is kept)
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


def locate(term: str, group: TermGroup, spec: TermSpec, units: dict[str, articles.Unit],
           replaced: str | None) -> tuple[Evidence, int] | None:
    """The evidence for `term` in the group's units, and how many lines print it; None when no line does."""
    lines = [(label, line) for label in group.units for line in units[label].text.split("\n")
             if articles.printed_as_words(line, term)]
    if not lines:
        return None
    both = [x for x in lines if replaced and articles.printed_as_words(x[1], replaced)]
    label, line = (both or lines)[0]
    linked = bool(spec.replaces or group.condition or group.own_language)
    # A linked term's condition was read by a model; without one, the reviewer reads it in the whole unit.
    passage = units[label].text if linked else articles.normalise(line)
    return Evidence(label, passage, "backfill", spec.replaces, bool(group.condition), group.own_language,
                    replaced if both and articles.printed_as_words(passage, replaced or "") else None), len(lines)


def backfill(groups: list[TermGroup], reader: Reader, store: Store, *, dry_run: bool = False) -> list[Result]:
    by_key = {s.key: (g, s) for g in groups for s in g.terms}
    out: list[Result] = []
    for e in store.unevidenced():
        res = Result(e["id"], e["term_key"], e["language"], "not_located", e["source_id"])
        try:
            _one(e, res, by_key, reader, store, dry_run)
        except Exception as exc:  # noqa: BLE001  visible, reported, the run goes on
            res.status = "failed"
            res.reason = (getattr(exc, "reason", None) if isinstance(exc, SafeError) else None) \
                or f"error:{type(exc).__name__}"
            with sentry_sdk.isolation_scope() as scope:
                scope.set_tag("term_entry_id", res.term_entry_id)
                scope.set_tag("reason", res.reason)
                sentry_sdk.capture_exception(exc)
            log.error("term evidence backfill failed", extra=kv(term_entry_id=res.term_entry_id, reason=res.reason))
        out.append(res)
    return out


def _one(e: dict[str, Any], res: Result, by_key: dict[str, tuple[TermGroup, TermSpec]], reader: Reader, store: Store,
         dry_run: bool) -> None:
    if e["term_key"] not in by_key:
        res.reason = "no_term_group"
        return
    group, spec = by_key[e["term_key"]]
    res.group = group.group
    if group.skip_reason:
        res.reason = group.skip_reason
        return
    row =reader.source(e["source_id"]) if e["source_id"] else None
    if row is None:
        res.reason = "source_not_stored"
        return
    if row.language != e["language"]:
        res.reason = "source_language_differs"     # BE-11: never located in another language's text
        return
    try:
        check_source(row, group.act or "")
    except SourceRefused as exc:
        res.reason = exc.reason
        return
    body = reader.body(row)
    check_body(row, body)
    units = articles.split_units(body, rendered=True)
    if any(label not in units for label in group.units):
        res.reason = "units_not_in_source"
        return
    replaced = store.sibling_term(row.id, e["language"], spec.replaces) if spec.replaces else None
    found = locate(e["term"], group, spec, units, replaced)
    if found is None:
        res.reason = "not_printed"
        return
    evidence, res.lines = found
    res.unit = evidence.unit_label
    if dry_run:
        res.status = "located"
        return
    with store.locked(row.id, group.group):
        res.status = "located" if store.add_evidence(e["id"], row.id, evidence) else "unchanged"
