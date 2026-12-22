"""A stored EUR-Lex XHTML body split into units: `Art. 15`, `Annex VII`. Deterministic; no model sees the whole act.

Every language version CELLAR serves marks headings with the same classes, whatever its other markup:
`p.title-article-norm` ("Article 15", "Artikel 15", "15 artikla") and `p.title-annex-1` ("ANNEX VII", "BILAG VII").
An annex heading is one word and its numeral, labelled by the Roman numeral whichever numerals the language version
prints (the Swedish 76/211 prints "BILAGA 1"); an act's only annex heading, one word without a number ("ANNEX",
"BILAGA"), is labelled "Annex". Any other heading gives no unit rather than a guessed one.
A unit runs from its heading to the next heading. Text is kept as printed; only whitespace is collapsed, one line per
block element, so a verbatim excerpt can be checked with `contains`.

`split_units(body, rendered=True)` (term extraction, T-232) reads the text as a browser renders it instead: a line
break in the HTML source inside a paragraph is a space, not a new line, and the EUR-Lex consolidation markers
(`▼B`, `▼M3` before an amended passage, `►M4 … ◄` around an amended phrase) are dropped, because they are the
publisher's editorial notes and not words of the act. Without that, Annex II point 5 of 767/2009 prints the replaced
term over three lines (`‘` / `►M4` / `crude fat ◄ ’`) and no term in it can be read. Nothing else changes: the stored
body and its sha256 are untouched, and rule and detector extraction keep the default."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

_BLOCKS = {"p", "div", "tr", "td", "th", "li", "br", "h1", "h2", "h3", "h4", "table"}
_SKIP = {"script", "style", "head"}
_ARTICLE = re.compile(r"(\d+\s?[a-z]?)\b")
# An annex heading is one word and its numeral ("ANNEX VII", "BILAGA 1"), or one word alone for an act's only annex.
_ANNEX_NUMBERED = re.compile(r"^\S+\s+(?:([IVXLC]+)|(\d{1,2}))$")
_NUMERALS = ((90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
_ART, _ANX = "\x00art\x00", "\x00anx\x00"
# A consolidation marker as EUR-Lex prints it, alone in its element: ▼B, ▼M3, ►M4, ►C1, ◄.
_MARKER = re.compile(r"^\s*(?:[▼►][A-Z]{1,2}\d{0,3}|◄)\s*$")
_MARK = "\x01"
_OPENING = "‘‚“„«‹»”(["       # a quotation mark that opens when whitespace or nothing stands before it
_CLOSING = "’”“«»‹›\"'),.;:!?]"


@dataclass(frozen=True)
class Unit:
    label: str      # "Art. 15", "Annex VII"
    heading: str    # as printed: "Artikel 15"
    text: str       # heading line first, then one line per block


def normalise(text: str) -> str:
    """Whitespace collapsed, no-break spaces included: the comparison form for verbatim checks."""
    return " ".join(text.replace(" ", " ").replace(" ", " ").split())


class _Flatten(HTMLParser):
    def __init__(self, rendered: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.rendered = rendered

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self.skip += 1
            return
        if tag in _BLOCKS:
            self.parts.append("\n")
        classes = (dict(attrs).get("class") or "").split()
        if tag == "p" and "title-article-norm" in classes:
            self.parts.append(_ART)
        elif tag == "p" and "title-annex-1" in classes:
            self.parts.append(_ANX)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        if self.rendered:
            data = _MARK if _MARKER.match(data) else data.replace("\n", " ")
        self.parts.append(data)


def _drop_markers(line: str) -> str:
    """A line with its consolidation markers taken out, with the space a browser shows where the marker stood kept
    only between two words: ‘ ►M4 crude fat ◄ ’ is ‘crude fat’, 'Crude fat ◄ , if' is 'Crude fat, if'."""
    out = ""
    for i, piece in enumerate(line.split(_MARK)):
        if i == 0:
            out = piece
            continue
        left, right = out.rstrip(), piece.lstrip()
        opened = bool(left) and left[-1] in _OPENING and (len(left) == 1 or left[-2].isspace())
        joined = not left or not right or opened or right[0] in _CLOSING
        out = left + ("" if joined else " ") + right
    return out


def _label(kind: str, heading: str, only_annex: bool = False) -> str | None:
    if kind == _ART:
        m = _ARTICLE.search(heading)
        return f"Art. {m.group(1).replace(' ', '')}" if m else None
    heading = heading.strip()
    if m := _ANNEX_NUMBERED.match(heading):
        if m.group(1):
            return f"Annex {m.group(1)}"
        return f"Annex {_roman(int(m.group(2)))}" if 0 < int(m.group(2)) < 100 else None
    alone = len(heading.split()) == 1 and not any(ch.isdigit() for ch in heading)
    return "Annex" if alone and only_annex else None


def _roman(n: int) -> str:
    out = ""
    for value, numeral in _NUMERALS:
        while n >= value:
            out, n = out + numeral, n - value
    return out


def split_units(body: bytes, rendered: bool = False) -> dict[str, Unit]:
    """Articles and annexes by label. A label printed twice (a consolidated text repeating a heading) keeps the
    first; text before the first heading (title, citations, recitals) belongs to no unit. `rendered`: as a browser
    shows the text, without consolidation markers (module docstring)."""
    parser = _Flatten(rendered)
    parser.feed(body.decode("utf-8", "replace"))
    parser.close()
    flat = "".join(parser.parts)
    units: dict[str, Unit] = {}
    chunks = []
    for chunk in re.split(f"(?={_ART}|{_ANX})", flat):
        kind = chunk[:len(_ART)]
        lines = [line for line in (normalise(_drop_markers(x) if rendered else x)
                                   for x in chunk[len(_ART):].split("\n")) if line]
        if kind in (_ART, _ANX) and lines:
            chunks.append((kind, lines))
    only_annex = sum(1 for kind, _ in chunks if kind == _ANX) == 1
    for kind, lines in chunks:
        label = _label(kind, lines[0], only_annex)
        if label and label not in units:
            units[label] = Unit(label, lines[0], "\n".join(lines))
    return units


def contains(haystack: str, needle: str) -> bool:
    """Verbatim, up to whitespace: what an excerpt or a printed term must satisfy against the stored text."""
    n = normalise(needle)
    return bool(n) and n in normalise(haystack)


_QUOTES = "'\"‘’‚‛“”„‟«»‹›"
QUOTES = _QUOTES   # every quotation mark style a model may write for a printed one
_DASHES = "-‐‑‒–—―"


def _locator(n: str) -> str:
    parts = []
    for ch in n:
        if ch == " ":
            parts.append(r"\s+")
        elif ch in _QUOTES:
            parts.append(f"[{re.escape(_QUOTES)}]")
        elif ch in _DASHES:
            parts.append(f"[{re.escape(_DASHES)}]")
        else:
            parts.append(re.escape(ch))
    return "".join(parts)


def locate(haystack: str, needle: str) -> str | None:
    """The passage of `haystack` that `needle` copies, up to whitespace and the style of its quotation marks and
    dashes, returned exactly as printed (whitespace collapsed); None when it is not there. A model asked to copy a
    passage sometimes returns straight quotes for ‘ ’ or „ “: the passage is still found, and what is kept is the
    printed text, never the model's copy."""
    n = normalise(needle)
    if not n:
        return None
    m = re.search(_locator(n), normalise(haystack))
    return m.group(0) if m else None


def _is_mark(text: str, i: int) -> bool:
    """A quotation mark, not an apostrophe between two letters (operator’s, l'étiquette)."""
    inside = 0 < i < len(text) - 1 and text[i - 1].isalpha() and text[i + 1].isalpha()
    return text[i] in _QUOTES and not inside


def cut_at_quote(haystack: str, needle: str) -> bool:
    """The passage `locate` finds for `needle` stops right before a printed quotation mark, on the same line, while it
    holds an odd number of quotation marks: it opened a quotation and was cut before its closing mark. That is what a
    model's copy looks like when it typed a straight double quote for a printed closing mark (German „Rohprotein“ with
    U+201C closing): the " ends the JSON string, so the copy stops at „Rohprotein and the rest of the answer is lost or
    improvised (incident #691). Such a copy is a prefix of the print and passes `contains`, yet it is not the passage
    the model meant to copy, so the answer is withheld (`excerpt_cut_at_quote`). False when `needle` is not there."""
    n = normalise(needle)
    if not n:
        return False
    text = "\n".join(line for line in (normalise(raw) for raw in haystack.split("\n")) if line)
    # The occurrence `contains` accepts when the copy is exact, else the one `locate` finds (quote style aside).
    m = re.search(_words(n), text) or re.search(_locator(n), text)
    if not m:
        return False
    after = text[m.end():].lstrip(" ")
    if not after or after[0] not in _QUOTES:
        return False
    passage = m.group(0)
    return sum(1 for i in range(len(passage)) if _is_mark(passage, i)) % 2 == 1


def lines_holding(haystack: str, needle: str) -> list[str]:
    """The whole printed lines of `haystack` (each whitespace collapsed) that the passage `locate` finds for `needle`
    runs over: one line for an excerpt within a line, several when it crosses a line break; [] when it is not there.
    The excerpt a model returns is a locator, often shorter than the sentence it is cut from (T-318)."""
    n = normalise(needle)
    if not n:
        return []
    lines, spans, at = [], [], 0
    for raw in haystack.split("\n"):
        if line := normalise(raw):
            lines.append(line)
            spans.append((at, at + len(line)))
            at += len(line) + 1
    # The lines joined by one space are normalise(haystack): the offsets of a match there are offsets in the lines.
    m = re.search(_locator(n), " ".join(lines))
    if not m:
        return []
    return [line for line, (s, e) in zip(lines, spans) if s < m.end() and m.start() < e]


def _words(n: str) -> str:
    return r"\s+".join(re.escape(w) for w in n.split(" "))


def printed_as_words(haystack: str, needle: str) -> bool:
    """`needle` printed in `haystack` as whole words, up to whitespace: 'Crude fibre' is not printed in 'Crude
    fibres'. What a term must satisfy, line by line, so a term never spans two printed lines or table cells."""
    n = normalise(needle)
    if not n:
        return False
    pattern = r"(?<!\w)" + _words(n) + r"(?!\w)"
    return re.search(pattern, normalise(haystack)) is not None


def printed_beside(haystack: str, term: str, words: str) -> bool:
    """`words` printed as whole words right before or right after `term` in `haystack`, with nothing between them but
    whitespace, quotation marks and a colon (in English ‘pet food’; suomen kielellä ”lemmikkieläinten ruoka”). How
    the words naming a language tie to the one expression they give, on a line that lists many languages (Reg.
    767/2009 Annex II point 3(b), T-318)."""
    t, w = normalise(term), normalise(words)
    if not t or not w:
        return False
    gap = f"[\\s:{re.escape(_QUOTES)}]*"
    pattern = (rf"(?<!\w){_words(w)}{gap}{_words(t)}(?!\w)"
               rf"|(?<!\w){_words(t)}{gap}{_words(w)}(?!\w)")
    return re.search(pattern, normalise(haystack)) is not None
