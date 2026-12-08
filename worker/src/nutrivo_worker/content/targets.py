"""Extraction targets: content/candidates/eu-core.yaml, each resolved to its act and the units it names.

`candidate_source` reads like "Reg. 767/2009, Art. 15(f) with Annex VII Chapter I, as amended by Reg. 2017/2279".
The first act named is the one extracted from, and it must be listed in content/sources.yaml (EU primary law only,
D-10): anything else is refused, never guessed. Parenthesised descriptions are dropped before units are read, so an
aside such as "(with Reg. 183/2005 Art. 10)" does not add another act's article. "Annex" with no numeral after it
("Reg. 68/2013, Annex Part C") names the unit `Annex`, the label articles.py gives an act's only, unnumbered annex.
It does so only where a unit list puts it: at the start, or after a comma, semicolon, colon, "with", "and" or "in".
After any other word ("the Annex to Reg. 68/2013", "the relevant Annex") it is prose and names nothing, and an annex
numbered or lettered in any other way ("Annex 1", "Annex No 1", "Annex-1", "Annex (1)", "Annex A") is never read as
that bare unit. A target names a unit; its values always come from the extraction, never from this
file. `languages` (optional) limits a target to the stored sources in those languages: EU.1831.ADDITIVE_AUTHORISED
runs on `en` only, because the register's species strings are English (founder decision on #426, Q3)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..errors import SafeError

# Shapes extracted here. additive_condition is extracted from its act with the stored EU Register of Feed Additives
# snapshot beside it (T-212). claim_judgement extracts only the printed question and criteria (T-213); its labelled
# examples and min_confidence are never extracted.
EXTRACTED_SHAPES = ("mandatory_particular", "prescribed_wording", "threshold", "character_height",
                    "additive_condition", "claim_judgement")
NOT_EXTRACTED: dict[str, str] = {}
# Copyrighted industry texts (docs/12, D-10): never a source, whatever a file says.
REFUSED_SOURCES = re.compile(r"\b(fediaf|aafco)\b", re.IGNORECASE)

_ACT = re.compile(r"\b(Reg|Dir)\.\s*(?:\((?:EC|EU|EEC)\)\s*No\s*)?(\d+)/(\d+)(?:/(?:EEC|EC|EU))?")
_UNIT = re.compile(r"(?:\bArt\.\s*|\band\s+)(\d+[a-z]?)(?=\(|\b)|\bAnnex\s+([IVXLC]+)\b"
                   r"|\b(Annex)\b(?!\s+[IVXLC]+\b|\s*(?:No\.?\s*|-\s*|\(\s*)?\d|\s+[A-Z]\b)")
# Where a unit list names the bare annex: "…, Annex Part C", "Art. 1 and Annex". After any other word ("the Annex to
# …", "the relevant Annex") it is prose about an annex, not a unit this target names.
_LIST_POSITION = re.compile(r"(?:^|[,;:]|\b(?:with|and|in))\s*$", re.IGNORECASE)
_PARENS = re.compile(r"\([^()]*\s[^()]*\)")


class TargetError(SafeError):
    reason = "target_invalid"


@dataclass(frozen=True)
class Target:
    key: str
    shape: str
    domain: str
    candidate_source: str
    extract: str | None
    act: str | None            # the act's CELEX id, e.g. 32009R0767
    units: tuple[str, ...]     # "Art. 15", "Annex VII"
    languages: tuple[str, ...] | None = None   # only these stored language versions; None: every language

    @property
    def skip_reason(self) -> str | None:
        if self.shape in NOT_EXTRACTED:
            return NOT_EXTRACTED[self.shape]
        if self.shape not in EXTRACTED_SHAPES:
            return "shape_unknown"
        if REFUSED_SOURCES.search(self.candidate_source):
            return "source_refused"
        if not self.act:
            return "act_not_resolved"
        if not self.units:
            return "no_units_named"
        return None


def _is_year(s: str) -> bool:
    return len(s) == 2 or (len(s) == 4 and 1950 <= int(s) <= 2100)


def act_celex(kind: str, a: str, b: str) -> str:
    """Reg. 767/2009 → 32009R0767; Reg. 2017/2279 → 32017R2279; Dir. 76/211/EEC → 31976L0211; Dir. 2002/32 →
    32002L0032. Older acts print number/year, Directives and acts since 2015 year/number: whichever is the year."""
    year, number = (a, b) if _is_year(a) and not (_is_year(b) and kind == "Reg" and len(a) < 4) else (b, a)
    if len(year) == 2:
        year = ("19" if int(year) > 50 else "20") + year
    return f"3{year}{'R' if kind == 'Reg' else 'L'}{int(number):04d}"


def resolve(candidate_source: str) -> tuple[str | None, tuple[str, ...]]:
    text = candidate_source
    while _PARENS.search(text):
        text = _PARENS.sub("", text)
    m = _ACT.search(text)
    if not m:
        return None, ()
    act = act_celex(m.group(1), m.group(2), m.group(3))
    rest = text[m.end():]
    nxt = _ACT.search(rest)                  # units belong to the first act only
    rest = rest[:nxt.start()] if nxt else rest
    units: list[str] = []
    for u in _UNIT.finditer(rest):
        if u.group(3) and not _LIST_POSITION.search(rest[:u.start()]):
            continue
        label = f"Art. {u.group(1)}" if u.group(1) else f"Annex {u.group(2)}" if u.group(2) else "Annex"
        if label not in units:
            units.append(label)
    return act, tuple(units)


def load_targets(path: Path, listed_acts: set[str]) -> list[Target]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for t in data.get("targets") or []:
        if not t.get("key") or not t.get("shape") or not t.get("candidate_source"):
            raise TargetError(f"target {str(t.get('key'))[:60]!r} lacks key, shape or candidate_source")
        act, units = resolve(str(t["candidate_source"]))
        langs = t.get("languages")
        if langs is not None and (not isinstance(langs, list) or not langs
                                  or not all(isinstance(x, str) and re.fullmatch(r"[a-z]{2}", x) for x in langs)):
            raise TargetError(f"target {str(t['key'])[:60]!r}: languages must be a non-empty list of language codes")
        out.append(Target(str(t["key"]), str(t["shape"]), str(t.get("domain") or ""), str(t["candidate_source"]),
                          t.get("extract"), act if act in listed_acts else None, units,
                          tuple(langs) if langs is not None else None))
    return out
