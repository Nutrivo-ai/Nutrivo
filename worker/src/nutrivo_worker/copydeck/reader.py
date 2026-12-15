"""Reading a customer's copy deck (T-308): its texts, in file order, with where each sits. Nothing is interpreted here.

- **The bytes decide the format**, never the name or the MIME type the browser sent: a PDF by its header, a .docx or
  .xlsx by the parts inside the zip. A legacy .doc or .xls is `unsupported_format`; an encrypted Office file (a
  compound file holding an EncryptedPackage) or a password-protected PDF is `encrypted`.
- **All or nothing (Q4 on #584).** A file over 25 MiB (or expanding past MAX_UNZIPPED_BYTES, or a workbook spanning
  more than MAX_SHEET_CELLS cells, or holding a text over MAX_TEXT_CHARS) is `too_large`, one
  with more than 2,000 texts is `too_many_texts`, one with none is `no_text`, one that cannot be parsed is `corrupt`.
  A failure is a ReadFailure with its code; no text of a failed read is kept.
- **Texts.** Each non-empty paragraph, table cell (a merged cell once), content control, text box and nested table
  cell of a .docx body (headers, footers and comments are not the deck), each non-empty cell of every
  sheet of an .xlsx (cached values, never formulas), and each non-empty line of a PDF's text layer (no OCR in 1.0:
  a scan has no text). Text is NFC with runs of whitespace collapsed.
- **Location** says where the text is (paragraph, table cell, sheet cell, page line) and, for tables and sheets, the
  header of its column and the label of its row, which is how a copy deck usually says the language and the field.
  The model reads them as context; nothing else uses them."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any

READER_VERSION = "copydeck.r1"
MAX_BYTES = 25 * 1024 * 1024
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_TEXTS = 2000
MAX_TEXT_CHARS = 20000          # app.copy_deck_texts.text: a longer text fails the read (too_large), never cut
MAX_SHEET_CELLS = 1_000_000     # cells a workbook may span (empty ones included): a sparse sheet is bounded too
MAX_CONTEXT_CHARS = 120

READ_FAILURES = ("unsupported_format", "too_large", "encrypted", "no_text", "corrupt", "too_many_texts")

_CFB = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ENCRYPTED_PACKAGE = "EncryptedPackage".encode("utf-16-le")
_WS = re.compile(r"\s+")


class ReadFailure(Exception):
    """The deck could not be read; `code` is one of READ_FAILURES."""

    def __init__(self, code: str):
        assert code in READ_FAILURES, code
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class DeckText:
    ordinal: int
    text: str
    location: dict[str, Any] = field(default_factory=dict)


def clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        s = "TRUE" if value else "FALSE"
    elif isinstance(value, float) and value.is_integer():
        s = str(int(value))
    elif isinstance(value, datetime | date | time):
        s = value.isoformat()
    else:
        s = str(value)
    return _WS.sub(" ", unicodedata.normalize("NFC", s)).strip()


def _short(value: Any) -> str | None:
    s = clean(value)
    return s[:MAX_CONTEXT_CHARS] if s else None


def sniff(data: bytes) -> str:
    """'docx', 'xlsx' or 'pdf', from the bytes; otherwise a ReadFailure."""
    if len(data) > MAX_BYTES:
        raise ReadFailure("too_large")
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data.startswith(_CFB):
        raise ReadFailure("encrypted" if _ENCRYPTED_PACKAGE in data else "unsupported_format")
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                names = {i.filename for i in infos}
        except (zipfile.BadZipFile, ValueError):
            raise ReadFailure("corrupt") from None
        if sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
            raise ReadFailure("too_large")
        if "word/document.xml" in names:
            return "docx"
        if "xl/workbook.xml" in names:
            return "xlsx"
    raise ReadFailure("unsupported_format")


class _Collector:
    def __init__(self) -> None:
        self.texts: list[DeckText] = []

    def add(self, value: Any, location: dict[str, Any]) -> None:
        s = clean(value)
        if not s:
            return
        if len(self.texts) >= MAX_TEXTS:
            raise ReadFailure("too_many_texts")
        if len(s) > MAX_TEXT_CHARS:           # never read in part: a cut text would read as "changed" later (T-309)
            raise ReadFailure("too_large")
        self.texts.append(DeckText(len(self.texts), s,
                                   {k: v for k, v in location.items() if v is not None}))


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_WRAPPERS = (_W + "sdt", _W + "sdtContent", _W + "customXml", _W + "smartTag", _W + "ins")
_TEXT: dict[str, str | None] = {_W + "t": None, _W + "tab": " ", _W + "br": " ", _W + "cr": " ", _W + "noBreakHyphen": "-"}


def _within(el: Any, stop: Any, tags: tuple[str, ...]) -> bool:
    """Whether `el` sits inside one of `tags` below `stop`."""
    for a in el.iterancestors():
        if a is stop:
            return False
        if a.tag in tags:
            return True
    return False


def _paragraph_text(p: Any) -> str:
    """A paragraph's own text: its runs (inline content controls, hyperlinks and fields included), never the text
    boxes anchored in it, which are texts of their own."""
    parts: list[str] = []
    for el in p.iter(*_TEXT):
        if _within(el, p, (_W + "txbxContent", _MC_FALLBACK)):
            continue
        fixed = _TEXT[el.tag]
        parts.append(fixed if fixed is not None else (el.text or ""))
    return "".join(parts)


def _text_boxes(p: Any) -> list[Any]:
    """The text boxes anchored in a paragraph, once each: Word stores a text box twice (mc:Choice and an mc:Fallback
    copy), so the fallback copy is skipped; a box inside a box is reached from its own box."""
    return [b for b in p.iter(_W + "txbxContent")
            if not _within(b, p, (_MC_FALLBACK, _W + "txbxContent"))]


def _children(el: Any, tag: str) -> list[Any]:
    """Direct children with `tag`, looking through content controls and other wrappers (a row or cell may be one)."""
    out = []
    for child in el:
        if child.tag == tag:
            out.append(child)
        elif child.tag in _WRAPPERS:
            out.extend(_children(child, tag))
    return out


class _DocxWalker:
    """Every text of a .docx body in document order (Q4: never in part): paragraphs, table cells (a merged cell once:
    a vertically merged continuation cell is empty), block content controls, text boxes and tables nested in cells."""

    def __init__(self, out: _Collector):
        self.out = out
        self.paragraph = 0
        self.box = 0
        self.table = 0

    def block(self, el: Any, where: dict[str, Any]) -> None:
        for child in el:
            if child.tag == _W + "p":
                kind = where.get("kind", "paragraph")
                index = self.box if kind == "text_box" else self.paragraph
                self.out.add(_paragraph_text(child), {**where, "kind": kind, "index": index})
                if kind == "text_box":
                    self.box += 1
                else:
                    self.paragraph += 1
                self.boxes(child)
            elif child.tag == _W + "tbl":
                self.tbl(child)
            elif child.tag in _WRAPPERS:
                self.block(child, where)

    def boxes(self, p: Any) -> None:
        for box in _text_boxes(p):
            self.block(box, {"kind": "text_box"})

    def tbl(self, tbl: Any) -> None:
        table = self.table
        self.table += 1
        rows = [_children(tr, _W + "tc") for tr in _children(tbl, _W + "tr")]
        own = [[" ".join(_paragraph_text(p) for p in _children(tc, _W + "p")) for tc in cells] for cells in rows]
        headers = [_short(t) for t in own[0]] if own else []
        for r, cells in enumerate(rows):
            row_label = _short(own[r][0]) if own[r] else None
            for c, tc in enumerate(cells):
                self.out.add(own[r][c], {"kind": "table_cell", "table": table, "row": r, "column": c,
                                         "column_header": headers[c] if r and c < len(headers) else None,
                                         "row_label": row_label if c else None})
                for p in _children(tc, _W + "p"):      # the cell's paragraphs, content controls included, are its text
                    self.boxes(p)
                for nested in _children(tc, _W + "tbl"):
                    self.tbl(nested)


def _docx(data: bytes) -> list[DeckText]:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - python-docx raises many types for a damaged package; all mean corrupt
        raise ReadFailure("corrupt") from None
    out = _Collector()
    _DocxWalker(out).block(document.element.body, {"kind": "paragraph"})
    return out.texts


def _xlsx(data: bytes) -> list[DeckText]:
    import openpyxl  # type: ignore[import-untyped]
    from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - a parser error of any type means the file cannot be read
        raise ReadFailure("corrupt") from None
    out = _Collector()
    cells = 0
    try:
        for ws in wb.worksheets:
            # A sheet's declared extent counts empty cells too: one cell at A1 and one at XFD1048576 span 17 billion,
            # which iterating would never finish. Over the bound the read fails at once, as too_large.
            if (ws.max_row or 0) * (ws.max_column or 0) > MAX_SHEET_CELLS - cells:
                raise ReadFailure("too_large")
            headers: list[str | None] = []
            header_row = 0
            for r, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = list(row)
                cells += max(len(values), 1)  # the bound holds even when the declared extent is missing or wrong
                if cells > MAX_SHEET_CELLS:
                    raise ReadFailure("too_large")
                if not headers and any(clean(v) for v in values):
                    headers = [_short(v) for v in values]
                    header_row = r
                row_label = _short(values[0]) if values else None
                for c, value in enumerate(values, start=1):
                    out.add(value, {"kind": "sheet_cell", "sheet": ws.title, "cell": f"{get_column_letter(c)}{r}",
                                    "column_header": headers[c - 1] if headers and r != header_row
                                    and c - 1 < len(headers) else None,
                                    "row_label": row_label if c > 1 else None})
    except ReadFailure:
        raise
    except Exception:  # noqa: BLE001 - a parser error of any type means the file cannot be read
        raise ReadFailure("corrupt") from None
    finally:
        wb.close()
    return out.texts


def _pdf(data: bytes) -> list[DeckText]:
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise ReadFailure("encrypted" if getattr(exc, "err_code", None) == pdfium.raw.FPDF_ERR_PASSWORD
                          else "corrupt") from None
    out = _Collector()
    try:
        for p in range(len(pdf)):
            page = pdf[p]
            textpage = page.get_textpage()
            try:
                lines = textpage.get_text_range().replace("\r\n", "\n").replace("\r", "\n").split("\n")
            finally:
                textpage.close()
                page.close()
            for n, line in enumerate(x for x in lines if clean(x)):
                out.add(line, {"kind": "pdf_line", "page": p + 1, "line": n})
    except ReadFailure:
        raise
    except Exception:  # noqa: BLE001 - a parser error of any type means the file cannot be read
        raise ReadFailure("corrupt") from None
    finally:
        pdf.close()
    return out.texts


def read_deck(data: bytes) -> tuple[str, list[DeckText]]:
    """(format, texts) of a copy deck, or a ReadFailure. At least one text, at most MAX_TEXTS."""
    fmt = sniff(data)
    texts = {"docx": _docx, "xlsx": _xlsx, "pdf": _pdf}[fmt](data)
    if not texts:
        raise ReadFailure("no_text")
    return fmt, texts
