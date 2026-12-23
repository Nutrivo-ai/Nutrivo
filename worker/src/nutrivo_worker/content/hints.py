"""T-224 (D-45): the Nutrion reviewer hint sheet. A reviewer aid, never content, never a source, never a verdict input.

    nutrivo content nutrion-hints --nutrion /path/to/nutrion

Writes content/candidates/research/nutrion-hints.json and nothing else: no table, no row under ref.*, nothing under
content/accepted/. The /admin rule review (T-205) shows a target's hints in a collapsed section only once both K01 and
K02 have run for a candidate of that target. Nothing here is ever read by an extraction: content/extract.py and
content/terms.py never import this module, and no prompt carries a `nutrion:` tag ([T-224.no-prompt]).

A *shared target* is a target in content/candidates/eu-core.yaml that T-222's worklist
(content/candidates/research/nutrion-targets.md) ties to a Nutrion uid: the "Existing target" of the dropped rows,
the "Also named by" of the format and non-claim judgement rows, and a "Proposed targets" row whose act and locus a
target now names (T-223 added Reg. 767/2009 Art. 13(1) as EU.767.CLAIMS_SUBSTANTIATION). Term groups
(eu-core-terms.yaml) are left out: their review is /admin/terms, not the rule review this sheet serves.

Per uid, the sheet holds, each tagged `hint: nutrion:<uid>`:
- the quote: Nutrion's `source.cited_text`, re-checked against Nutrivo's stored consolidated text of the target's act
  in English (the language Nutrion quotes). `verbatim` when it is a substring of a stored unit in
  `articles.normalise` form (the comparison form K01/K02 use), `drift` when it is not, `not_checked` with a reason
  when there is no stored text or no quote. The stored text's consolidated CELEX id and sha256 are recorded.
- the conflict notes: per disagreeing field of conflicts/<uid>.conflict.json, the field name and the encoder's and
  verifier's notes. Never the rule's statement, params, values or severity.
- the REPORT notes: each paragraph or list item of factory/REPORT-*.md that names the uid, and of each table row
  naming it only the uid and its locus. A block carrying Nutrion's severity, tier or check type, or Nutrion's own
  encoding, verification or adjudication narrative (including its recommendations to its owner), is left out whole.

Nutrion's verification flags, statements, values, severities, tiers, check types and counts are never read into the
sheet (D-45). PARNUT and SUPPLEMENT copies (uids with a `-PARNUT-` or `-SUPPLEMENT-` part) are left out: D-45 keeps
PARNUT-specific labelling rules out of 1.0, and the per-class copies only repeat the base uid's quote.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..sources.http import chunk_framed
from . import articles
from .extract import SourceRow
from .targets import Target

TAG = "nutrion:"
LANGUAGE = "en"   # Nutrion quotes the English text; the re-check reads Nutrivo's stored English text of the same act
ABOUT = ("Reviewer hints from the Nutrion repository (Retzlik/nutrion). Research input only (D-45): not content, "
         "not a source, never a verdict input and never in a prompt. Nothing here is a rule, a term, a value or an "
         "acceptance, and nothing marks coverage. Shown on /admin only after both K01 and K02 have run. Do not edit "
         "by hand: regenerate with `nutrivo content nutrion-hints`.")

_UID = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
_CODE = re.compile(r"`([^`]+)`")
_COMMIT = re.compile(r"Nutrion commit `([0-9a-f]{40})`")
_KEY = re.compile(r"^EU\.[A-Z0-9._-]+$")
# Per-class copies left out of the 1.0 sheet (D-45: PARNUT-specific rules are not in 1.0).
_COPY = re.compile(r"(?:^|-)(?:PARNUT|SUPPLEMENT)(?:-|$)")
# What a REPORT note may never carry: Nutrion's severity, tier and check types, and its own encoding, verification
# and adjudication narrative. A block that matches is dropped whole, never edited.
SEVERITY = re.compile(r"\b(?:blocker|warning|T[0-9])\b|\bT[0-9]/", re.IGNORECASE)
CHECK_TYPES = re.compile(r"\b(?:presence|conditional|llm_judgement|numeric_threshold|language_coverage|format)\b",
                         re.IGNORECASE)
NARRATIVE = re.compile(r"encod|verif|adjudicat|recommendation|re-anchor|dual[- ]pass|agreement|subagent|\bWS-[A-Z]\b"
                       r"|\bPLAN\b|\bPR #|\bconflicts/|\bstatus\b|founder|\bAlex\b|\bqueued\b|\bbatch\b"
                       r"|\bshipped\b|duplicat",
                       re.IGNORECASE)


def forbidden(text: str) -> bool:
    return bool(SEVERITY.search(text) or CHECK_TYPES.search(text) or NARRATIVE.search(text))


def is_copy(uid: str) -> bool:
    return bool(_COPY.search(uid))


class HintError(Exception):
    pass


class SourceReader(Protocol):
    def sources(self, act: str, languages: list[str] | None) -> list[SourceRow]: ...
    def body(self, row: SourceRow) -> bytes: ...


# ── the worklist ───────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Link:
    target_key: str | None     # an existing target the worklist names, or None for a proposed row
    act: str                   # "Reg. 767/2009"
    locus: str                 # "Art. 13(1)"
    uids: tuple[str, ...]


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_worklist(md: str) -> tuple[str | None, list[Link]]:
    """(Nutrion commit, links) from T-222's worklist. Only tables with a "Nutrion uids" column are read."""
    commit = m.group(1) if (m := _COMMIT.search(md)) else None
    links: list[Link] = []
    section, header = "", None
    for line in md.splitlines():
        if line.startswith("## "):
            section, header = line[3:].strip().lower(), None
            continue
        if not line.startswith("|"):
            header = None
            continue
        cells = _cells(line)
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        row = dict(zip(header, cells, strict=False))
        uids = tuple(u for u in _CODE.findall(row.get("Nutrion uids", "")) if _UID.match(u))
        if not uids:
            continue
        act = re.sub(r"\s*\([^)]*\)\s*$", "", row.get("Act", "")).strip()
        locus = row.get("Article or paragraph", "")
        named = row.get("Existing target") or row.get("Also named by") or ""
        keys = [k.strip() for k in named.split(",") if _KEY.match(k.strip())]
        if section.startswith("proposed targets"):
            links.append(Link(None, act, locus, uids))
        for k in keys:
            links.append(Link(k, act, locus, uids))
    return commit, links


def _names(target: Target, act: str, locus: str) -> bool:
    """A proposed row a target now names: its candidate_source is that act and locus, nothing narrower or wider."""
    s = target.candidate_source
    head = f"{act}, {locus}"
    return s == head or (s.startswith(head) and s[len(head):len(head) + 1] in (" ", ",", ";"))


def shared_targets(links: list[Link], targets: list[Target]) -> dict[str, list[str]]:
    by_key = {t.key: t for t in targets}
    out: dict[str, list[str]] = {}
    for link in links:
        keys = [link.target_key] if link.target_key else [t.key for t in targets if _names(t, link.act, link.locus)]
        for k in keys:
            if k in by_key:
                seen = out.setdefault(k, [])
                seen.extend(u for u in link.uids if u not in seen and not is_copy(u))
    return {k: sorted(v) for k, v in sorted(out.items()) if v}


# ── Nutrion ────────────────────────────────────────────────────────────────────────────────────────────────────────
RULES = Path("packages/rules/rules")
CONFLICTS = Path("packages/rules/conflicts")
FACTORY = Path("packages/rules/factory")


def _json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def quote_of(nutrion: Path, uid: str) -> str | None:
    rule = _json(nutrion / RULES / f"{uid}.json") or {}
    src = rule.get("source")
    text = src.get("cited_text") if isinstance(src, dict) else None
    return text if isinstance(text, str) and text.strip() else None


def conflict_notes(nutrion: Path, uid: str) -> list[dict[str, str | None]]:
    """The disagreeing field names with the encoder's and verifier's notes; never the values a field held."""
    data = _json(nutrion / CONFLICTS / f"{uid}.conflict.json") or {}
    out = []
    for d in data.get("disagreements") or []:
        if not isinstance(d, dict) or not isinstance(d.get("field"), str):
            continue
        notes = {k: (d.get(k) if isinstance(d.get(k), str) else None) for k in ("encoder_note", "verifier_note")}
        out.append({"field": d["field"], **notes})
    return out


def report_blocks(md: str) -> list[str]:
    """Paragraphs, list items (with their continuation lines) and table rows, as written."""
    blocks: list[list[str]] = []
    cur: list[str] = []

    def flush() -> None:
        nonlocal cur
        if cur:
            blocks.append(cur)
        cur = []
    for line in md.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            flush()
        elif s.startswith("|"):
            flush()
            blocks.append([s])
        elif re.match(r"^([-*]|\d+\.)\s", s):
            flush()
            cur = [s]
        else:
            cur.append(s)
    flush()
    return [" ".join(b) for b in blocks]


def _row_note(row: str, pat: re.Pattern[str]) -> str | None:
    """A table row reduced to the uid and the cell after it (the locus), when that cell is a locus and clean."""
    cells = [c.strip().strip("`*").strip() for c in row.strip().strip("|").split("|")]
    at = next((i for i, c in enumerate(cells) if pat.fullmatch(c)), None)
    if at is None:
        return None
    uid = cells[at]
    locus = re.sub(r"\*+", "", cells[at + 1]).strip() if at + 1 < len(cells) else ""
    if locus and re.search(r"\d|\b(?:Art|Annex|point)\b", locus) and not forbidden(locus):
        return f"{uid} · {locus}"
    return uid


def report_notes(nutrion: Path, uid: str) -> list[dict[str, str]]:
    pat = re.compile(rf"(?<![A-Z0-9-]){re.escape(uid)}(?![A-Z0-9-])")
    out = []
    for path in sorted((nutrion / FACTORY).glob("REPORT-*.md")):
        for block in report_blocks(path.read_text(encoding="utf-8")):
            if not pat.search(block):
                continue
            text = _row_note(block, re.compile(re.escape(uid))) if block.startswith("|") else block
            if text and not forbidden(text):
                out.append({"file": path.name, "text": text})
    return out


def nutrion_commit(nutrion: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(nutrion), "rev-parse", "HEAD"], check=True, capture_output=True,
                              text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise HintError(f"{nutrion} is not a git checkout of Nutrion") from exc


# ── the re-check against Nutrivo's stored text ───────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Stored:
    celex: str | None
    sha256: str | None
    units: dict[str, articles.Unit]
    refused: str | None = None      # a reason the stored text cannot be checked against, e.g. source_chunk_framed


def stored_text(reader: SourceReader, act: str | None) -> Stored | None:
    if not act:
        return None
    rows = [r for r in reader.sources(act, [LANGUAGE]) if r.language == LANGUAGE and r.storage_path]
    if not rows:
        return None
    row = rows[0]
    body = reader.body(row)
    if chunk_framed(body):      # stored with its HTTP chunk framing (incident #720): nothing to recheck against
        return Stored(row.celex, row.sha256, {}, refused="source_chunk_framed")
    return Stored(row.celex, row.sha256, articles.split_units(body))


def recheck(quote: str | None, stored: Stored | None, target_units: tuple[str, ...]) -> dict[str, Any]:
    if quote is None:
        return {"text": None, "language": LANGUAGE, "status": "not_checked", "reason": "no_quote"}
    base: dict[str, Any] = {"text": quote, "language": LANGUAGE}
    if stored is None:
        return {**base, "status": "not_checked", "reason": "no_stored_text"}
    if stored.refused:
        return {**base, "status": "not_checked", "reason": stored.refused}
    needle = articles.normalise(quote)
    found = [label for label, u in stored.units.items() if needle in articles.normalise(u.text)]
    if not found:
        return {**base, "status": "drift", "found_in": [],
                "reason": "not a verbatim substring of the stored consolidated text"}
    return {**base, "status": "verbatim", "found_in": found,
            "in_target_units": any(label in target_units for label in found)}


# ── the sheet ──────────────────────────────────────────────────────────────────────────────────────────────────────
def build(nutrion: Path, worklist_md: str, targets: list[Target], reader: SourceReader,
          commit: str | None = None) -> dict[str, Any]:
    listed_commit, links = parse_worklist(worklist_md)
    commit = commit or nutrion_commit(nutrion)
    if listed_commit and listed_commit != commit:
        raise HintError(f"the worklist was generated from Nutrion {listed_commit}, the checkout is at {commit}: "
                        "regenerate the worklist first (T-222)")
    by_key = {t.key: t for t in targets}
    stored_by_act: dict[str | None, Stored | None] = {}
    out: dict[str, Any] = {}
    for key, uids in shared_targets(links, targets).items():
        t = by_key[key]
        if t.act not in stored_by_act:
            stored_by_act[t.act] = stored_text(reader, t.act)
        stored = stored_by_act[t.act]
        hints = []
        for uid in uids:
            hints.append({
                "hint": f"{TAG}{uid}",
                "quote": recheck(quote_of(nutrion, uid), stored, t.units),
                "conflict_notes": conflict_notes(nutrion, uid),
                "report_notes": report_notes(nutrion, uid),
            })
        out[key] = {
            "candidate_source": t.candidate_source,
            "checked_against": ({"celex": stored.celex, "language": LANGUAGE, "sha256": stored.sha256}
                                if stored and not stored.refused else None),
            "hints": hints,
        }
    return {"about": ABOUT, "nutrion_commit": commit,
            "worklist": "content/candidates/research/nutrion-targets.md", "targets": out}


def write(sheet: dict[str, Any], out: Path) -> None:
    out.write_text(json.dumps(sheet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
