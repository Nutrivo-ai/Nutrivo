"""Artwork vs copy deck (T-309; #194 build order 2; answers on #585): a confirmed copy deck compared with the printed
text of an extraction run, per language. Deterministic, with no model (Q1).

The result is quality notes, never a legal verdict: nothing here reads or writes a check, so a note never changes Clear
or Action required, and copy-deck text is never judged (non-negotiable 4).

- **Languages (Q2).** Only the languages that are both in the confirmed deck and on a read (`extracted`) panel with a
  detected language are compared. Panel languages compare by their primary subtag ("en-GB" is "en"). A deck language
  that no read panel carries is listed in `deck_only_languages` and gets no notes.
- **Normalisation.** NFC and whitespace only: every run of whitespace is one space, with none at either end. Case,
  punctuation and hyphenation stay as they are, because they are printed.
- **Matched.** A deck text that appears verbatim in one read panel's printed text (its lines in reading order, joined
  by one space; never across two panels) is matched. It must not start or end inside a printed word. The characters it
  spans are covered at every place it is printed, on every panel of the language (a text printed on the front and the
  back is in the deck on both); a line it touches is not offered as a 'changed' run.
- **Changed.** Otherwise the deck text is set against runs of whole, still uncovered lines of one panel: from each
  line, the shortest run at least as long as the deck text, and the longest run shorter than it. The run with the highest
  character ratio (difflib, no autojunk; the first one on a tie) at THRESHOLD or above makes a 'changed' note with both
  strings, and its lines are covered. Deck texts are taken in file order, so two deck texts never share a printed run.
- **Missing on the artwork.** A deck text with no such run.
- **Not in the copy deck.** Each printed line of a compared language with a letter or digit that no match covers and
  that no 'changed' run took, one note per line with the whole line: printed words beside a matched deck text on the
  same line are reported, never hidden by the match."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

COMPARATOR_VERSION = "copy_deck_compare.v1"
THRESHOLD = 0.8
KINDS = ("missing_on_artwork", "not_in_copy_deck", "changed")

_WS = re.compile(r"\s+")


def normalise(text: str) -> str:
    """NFC, and every run of whitespace one space, with none at either end."""
    return _WS.sub(" ", unicodedata.normalize("NFC", text)).strip()


def primary(language: str | None) -> str | None:
    """A detected language's primary subtag, lower case; None for none or 'und' (not detected)."""
    if not language or language.lower() == "und":
        return None
    return re.split(r"[-_]", language)[0].lower()


@dataclass(frozen=True)
class DeckEntry:
    """A text of the deck as the person confirmed it: placed in a language and a section (texts left out are not
    entries)."""

    id: str
    ordinal: int
    language: str
    section: str
    text: str


@dataclass(frozen=True)
class PrintedLine:
    id: str
    text: str


@dataclass(frozen=True)
class PrintedPanel:
    id: str
    index: int
    language: str | None
    status: str                           # 'extracted' or 'not_assessable'
    lines: tuple[PrintedLine, ...]        # in reading order


@dataclass(frozen=True)
class Note:
    kind: str
    language: str
    section: str | None = None
    deck_text_id: str | None = None
    deck_text: str | None = None
    printed_text: str | None = None
    panel_ids: tuple[str, ...] = ()
    text_object_ids: tuple[str, ...] = ()
    similarity: float | None = None


@dataclass
class Comparison:
    languages: list[str]
    deck_only_languages: list[str]
    matched: int = 0
    notes: list[Note] = field(default_factory=list)

    def count(self, kind: str) -> int:
        return sum(1 for n in self.notes if n.kind == kind)


@dataclass
class _Line:
    panel_id: str
    id: str
    text: str                              # normalised
    start: int = 0                         # its span in its panel's printed stream
    end: int = 0
    covered: bool = False                  # touched by a verbatim match or taken by a 'changed' run
    hit: bytearray = field(default_factory=bytearray)   # per character: 1 where a verbatim match covers it

    def leftover(self) -> bool:
        """Whether a letter or digit of the line is covered by nothing."""
        return any(ch.isalnum() and not self.hit[i] for i, ch in enumerate(self.text))


def _starts_word(s: str, i: int) -> bool:
    return i > 0 and s[i].isalnum() and s[i - 1].isalnum()


def _verbatim(stream: str, needle: str) -> list[int]:
    """Every occurrence of needle in stream that neither starts nor ends inside a word."""
    out: list[int] = []
    pos = stream.find(needle)
    while pos >= 0:
        end = pos + len(needle)
        if not _starts_word(stream, pos) and not (end < len(stream) and _starts_word(stream, end)):
            out.append(pos)
        pos = stream.find(needle, pos + 1)
    return out


def _ratio(a: str, b: str, floor: float) -> float:
    """difflib's ratio of a and b, or 0 when its cheap upper bounds already fall below floor."""
    m = SequenceMatcher(None, a, b, autojunk=False)
    if m.real_quick_ratio() < floor or m.quick_ratio() < floor:
        return 0.0
    return m.ratio()


def _candidates(panel_lines: list[_Line], length: int) -> list[list[_Line]]:
    """From each uncovered line, the shortest run of consecutive uncovered lines at least `length` long, and the
    longest one shorter than it."""
    out: list[list[_Line]] = []
    for i in range(len(panel_lines)):
        if panel_lines[i].covered:
            continue
        run: list[_Line] = []
        size = -1                          # the joined length of run: its lines and one space between each
        for line in panel_lines[i:]:
            if line.covered:
                break
            run.append(line)
            size += 1 + len(line.text)
            if size >= length:
                break
        if size >= length:
            out.append(run)                # the shortest run at least as long as the deck text
            if len(run) > 1:
                out.append(run[:-1])       # the longest run shorter than it
        elif run:
            out.append(run)                # every uncovered line from here on is still shorter
    return out


def _compare_language(lang: str, entries: list[DeckEntry], panels: list[PrintedPanel], result: Comparison,
                      threshold: float) -> None:
    lines: list[_Line] = []
    by_panel: dict[str, list[_Line]] = {}
    for p in panels:
        for pl in p.lines:
            text = normalise(pl.text)
            if text:
                line = _Line(p.id, pl.id, text)
                lines.append(line)
                by_panel.setdefault(p.id, []).append(line)
    streams: dict[str, str] = {}
    for pid, panel_lines in by_panel.items():
        pos = 0
        for line in panel_lines:
            line.start, line.end = pos, pos + len(line.text)
            line.hit = bytearray(len(line.text))
            pos = line.end + 1
        streams[pid] = " ".join(line.text for line in panel_lines)

    deck = [(e, normalise(e.text)) for e in sorted(entries, key=lambda e: e.ordinal)]
    unmatched: list[tuple[DeckEntry, str]] = []
    for e, text in deck:
        if not text:
            continue
        # Every place it is printed is covered: a text printed on the front and the back panel, or listed twice in
        # the deck, is in the copy deck wherever it appears (review on #623).
        places = [(pid, at) for pid, stream in streams.items() for at in _verbatim(stream, text)]
        if not places:
            unmatched.append((e, text))
            continue
        result.matched += 1
        for pid, at in places:
            for line in by_panel[pid]:
                lo, hi = max(at, line.start), min(at + len(text), line.end)
                if lo < hi:
                    line.covered = True
                    line.hit[lo - line.start:hi - line.start] = b"\x01" * (hi - lo)

    for e, text in unmatched:
        best: list[_Line] | None = None
        best_ratio = 0.0
        for panel_lines in by_panel.values():
            for run in _candidates(panel_lines, len(text)):
                r = _ratio(text, " ".join(line.text for line in run), max(best_ratio, threshold))
                if r > best_ratio:
                    best, best_ratio = run, r
        if best is not None and best_ratio >= threshold and best_ratio < 1:
            for line in best:
                line.covered = True
                line.hit[:] = b"\x01" * len(line.text)
            # Rounded for storage, never up to 1: a ratio of 1 is a verbatim match (app: similarity < 1).
            similarity = min(round(best_ratio, 4), 0.9999)
            result.notes.append(Note("changed", lang, e.section, e.id, e.text,
                                     " ".join(line.text for line in best),
                                     (best[0].panel_id,), tuple(line.id for line in best), similarity))
        else:
            result.notes.append(Note("missing_on_artwork", lang, e.section, e.id, e.text))

    for line in lines:
        if line.leftover():
            result.notes.append(Note("not_in_copy_deck", lang, printed_text=line.text, panel_ids=(line.panel_id,),
                                     text_object_ids=(line.id,)))


def compare(entries: Sequence[DeckEntry], panels: Sequence[PrintedPanel], threshold: float = THRESHOLD) -> Comparison:
    """The confirmed deck's entries against the run's panels."""
    read = sorted((p for p in panels if p.status == "extracted" and primary(p.language)), key=lambda p: p.index)
    printed = {primary(p.language) for p in read}
    deck_langs = {e.language.lower() for e in entries}
    result = Comparison(languages=sorted(deck_langs & printed), deck_only_languages=sorted(deck_langs - printed))
    for lang in result.languages:
        _compare_language(lang, [e for e in entries if e.language.lower() == lang],
                          [p for p in read if primary(p.language) == lang], result, threshold)
    return result
