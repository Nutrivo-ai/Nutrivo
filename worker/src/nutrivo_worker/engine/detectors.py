"""Structured detectors (D-46, amending D-31; T-218, #418).

A detector is accepted reference data (`ref.particular_detectors`, accepted by a person through
`app.decide_detector`), never a code path or model output. Its `kind` selects one of the fixed matchers below; its
`params` only parameterise that matcher, with values copied verbatim from a stored official source by K01/K02. No
param is ever a pattern or code: `identifier_pattern` segments are compiled here from a closed vocabulary.

Kinds (docs/05 §Structured detectors):
  quantity_with_unit  {"units": [...]}: a number (ASCII digits, optionally one `,` or `.` decimal part), an optional
                      space, then one of the units exactly as given, as whole words.
  identifier_pattern  {"segments": [{"literal": s} | {"letters": [min, max]} | {"digits": [min, max]} |
                      {"alnum": [min, max]}]}: the segments in order, as one whole token.
  presence_of_code    {"prefixes": [...]}: a prefix (case-folded, whole words), an optional `:` or `.`, then a code
                      token of letters, digits, `-` or `/` holding at least one digit.

A match is evidence that the particular is printed. A miss proves nothing: the engine withholds it (`not_detected`),
never fails it. Matching reads one text object first (for its pin), then the panel's lines joined by one space, on
NFC text with whitespace collapsed, as `find_printed` does."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .core import Panel, TextLine, normalise

KINDS = ("quantity_with_unit", "identifier_pattern", "presence_of_code")
_B_BEFORE = r"(?<![^\W_])"     # no letter or digit right before
_B_AFTER = r"(?![^\W_])"       # no letter or digit right after


class InvalidDetector(ValueError):
    """Params not of the kind's form: the database refuses them, so this is a fault, withheld evaluator_error."""


@dataclass(frozen=True)
class Detector:
    detector_key: str
    kind: str
    params: dict[str, Any]
    language: str | None          # None: language-neutral, serves every panel language
    jurisdiction: str             # T-1154: the node it is accepted for; a panel reads its node and region only


def _strings(params: dict[str, Any], field: str) -> tuple[str, ...]:
    values = params.get(field)
    if set(params) != {field} or not isinstance(values, list) or not values \
            or not all(isinstance(v, str) and v.strip() for v in values):
        raise InvalidDetector(f"{field} is a non-empty list of strings")
    return tuple(normalise(v, fold=False) for v in values)


def _range(value: Any) -> tuple[int, int]:
    if (not isinstance(value, list) or len(value) != 2 or not all(type(v) is int for v in value)
            or value[0] < 1 or value[1] < value[0] or value[1] > 64):
        raise InvalidDetector("a segment length is [min, max] with 1 <= min <= max <= 64")
    return value[0], value[1]


_SEGMENT_CLASS = {"letters": r"[^\W\d_]", "digits": r"[0-9]", "alnum": r"[^\W_]"}


def _alternation(values: tuple[str, ...]) -> str:
    return "|".join(re.escape(v) for v in sorted(values, key=len, reverse=True))


def _compile(kind: str, params: dict[str, Any]) -> re.Pattern[str]:
    if kind == "quantity_with_unit":
        units = _alternation(_strings(params, "units"))
        return re.compile(rf"{_B_BEFORE}[0-9]+(?:[.,][0-9]+)? ?(?:{units}){_B_AFTER}")
    if kind == "presence_of_code":
        prefixes = _alternation(_strings(params, "prefixes"))
        return re.compile(rf"{_B_BEFORE}(?:{prefixes}){_B_AFTER} ?[:.]? ?(?=[\w/-]*[0-9])[^\W_][\w/-]*{_B_AFTER}",
                          re.IGNORECASE)
    if kind == "identifier_pattern":
        segments = params.get("segments")
        if set(params) != {"segments"} or not isinstance(segments, list) or not segments:
            raise InvalidDetector("segments is a non-empty list")
        parts = []
        for seg in segments:
            if not isinstance(seg, dict) or len(seg) != 1:
                raise InvalidDetector("a segment has one field")
            (name, value), = seg.items()
            if name == "literal":
                if not isinstance(value, str) or not value:
                    raise InvalidDetector("a literal is a non-empty string")
                parts.append(re.escape(normalise(value, fold=False)))
            elif name in _SEGMENT_CLASS:
                lo, hi = _range(value)
                parts.append(f"{_SEGMENT_CLASS[name]}{{{lo},{hi}}}")
            else:
                raise InvalidDetector(f"unknown segment {name}")
        return re.compile(_B_BEFORE + "".join(parts) + _B_AFTER)
    raise InvalidDetector(f"unknown detector kind {kind}")


@lru_cache(maxsize=256)
def _cached(kind: str, params_key: str) -> re.Pattern[str]:
    return _compile(kind, json.loads(params_key))


def pattern(d: Detector) -> re.Pattern[str]:
    return _cached(d.kind, json.dumps(d.params, sort_keys=True))


def find(panel: Panel, detectors: list[Detector]) -> tuple[bool, TextLine | None]:
    """Whether one of the detectors matches the panel's printed text: in one text object (returned, for its pin), or
    across its lines joined by one space."""
    if not detectors:
        return False, None
    patterns = [pattern(d) for d in detectors]
    for line in panel.lines:
        text = normalise(line.text, fold=False)
        if any(p.search(text) for p in patterns):
            return True, line
    joined = normalise(" ".join(line.text for line in panel.lines), fold=False)
    return any(p.search(joined) for p in patterns), None


def match(panel: Panel, d: Detector) -> tuple[str, TextLine | None]:
    """One detector on one panel: ("one", line), ("several", None) or ("none", None).

    quantity_with_unit (founder answer on #418, 15 Dec 2026, relayed by the coordinator session): a panel matches only
    when exactly one mass or volume quantity (a number with an accepted unit) is printed on it; two or more are
    ambiguous (the engine withholds them `detector_ambiguous`), never passed, because a feeding guide or a pack claim
    prints quantities too. The guard is structural only: no wording or context is consulted. The count is taken over
    the panel's lines joined by one space, so a quantity split across a line end counts once; the pin is the one text
    object that prints it, when one does. The other kinds match on any occurrence, as before."""
    if d.kind != "quantity_with_unit":
        found, line = find(panel, [d])
        return ("one", line) if found else ("none", None)
    p = pattern(d)
    joined = normalise(" ".join(line.text for line in panel.lines), fold=False)
    count = sum(1 for _ in p.finditer(joined))
    if count == 0:
        return "none", None
    if count > 1:
        return "several", None
    pins = [line for line in panel.lines if p.search(normalise(line.text, fold=False))]
    return "one", pins[0] if len(pins) == 1 else None


def for_language(detectors: dict[str, tuple[Detector, ...]], keys: list[str], language: str | None) -> list[Detector]:
    """The accepted detectors of the keys that serve a panel language: its own, or language-neutral. A panel whose
    language is undetermined gets none."""
    if not language:
        return []
    return [d for k in keys for d in detectors.get(k, ()) if d.language is None or d.language == language]


def accepted(conn: Any, ruleset_version: str) -> dict[str, tuple[Detector, ...]]:
    """The accepted detectors a ruleset reads, by key, each with the node it is accepted for (T-1154: the engine gives a
    panel only those of its node and region, jurisdiction.detectors_for). A released ruleset reads only its release snapshot
    (`ref.ruleset_detectors`, written in the release's transaction), never the live set, so two checks pinned to it
    always read the same detectors (non-negotiable 5). A draft reads the live accepted detectors: what its release
    would carry and what its fixture run judges."""
    rows = conn.execute(
        """with released as (select exists (select 1 from ref.ruleset_versions v where v.id = %s) as yes)
           select d.detector_key, d.kind, d.params, d.language, d.jurisdiction
             from ref.particular_detectors d
             join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
            where (not (select yes from released)
                   or exists (select 1 from ref.ruleset_detectors rd
                               where rd.ruleset_version = %s and rd.detector_id = d.id))
            order by d.detector_key, d.jurisdiction, d.language nulls first, d.id""",
        (ruleset_version, ruleset_version)).fetchall()
    out: dict[str, list[Detector]] = {}
    for r in rows:
        out.setdefault(r["detector_key"], []).append(
            Detector(r["detector_key"], r["kind"], dict(r["params"] or {}), r["language"], r["jurisdiction"]))
    return {k: tuple(v) for k, v in out.items()}


__all__ = ["KINDS", "Detector", "InvalidDetector", "accepted", "find", "for_language", "match", "pattern"]
