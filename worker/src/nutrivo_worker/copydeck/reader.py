"""Reading a customer's copy deck (T-308): its texts, in file order, with where each sits. Nothing is interpreted here.

- **The bytes decide the format**, never the name or the MIME type the browser sent: a PDF by its header, a .docx or
  .xlsx by the parts inside the zip. A legacy .doc or .xls is `unsupported_format`; an encrypted Office file (a
  compound file holding an EncryptedPackage) or a password-protected PDF is `encrypted`.
- **All or nothing (Q4 on #584).** A file over 25 MiB (or expanding past MAX_UNZIPPED_BYTES) is `too_large`, one
  with more than 2,000 texts is `too_many_texts`, one with none is `no_text`, one that cannot be parsed is `corrupt`.
  A failure is a ReadFailure with its code; no text of a failed read is kept.
- **Texts.** Each non-empty paragraph and table cell of a .docx (a merged cell once), each non-empty cell of every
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
MAX_TEXT_CHARS = 20000          # app.copy_deck_texts.text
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
        self.texts.append(DeckText(len(self.texts), s[:MAX_TEXT_CHARS],
                                   {k: v for k, v in location.items() if v is not None}))


def _docx(data: bytes) -> list[DeckText]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - python-docx raises many types for a damaged package; all mean corrupt
        raise ReadFailure("corrupt") from None
    out = _Collector()
    paragraph = table_no = 0
    for el in document.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            out.add(Paragraph(el, document).text, {"kind": "paragraph", "index": paragraph})
            paragraph += 1
        elif tag == "tbl":
            table = Table(el, document)
            rows = [row.cells for row in table.rows]
            headers = [_short(c.text) for c in rows[0]] if rows else []
            seen: set[int] = set()
            for r, cells in enumerate(rows):
                row_label = _short(cells[0].text) if cells else None
                for c, cell in enumerate(cells):
                    if id(cell._tc) in seen:        # a merged cell repeats in every grid position it spans
                        continue
                    seen.add(id(cell._tc))
                    out.add(cell.text, {"kind": "table_cell", "table": table_no, "row": r, "column": c,
                                        "column_header": headers[c] if r and c < len(headers) else None,
                                        "row_label": row_label if c else None})
            table_no += 1
    return out.texts


def _xlsx(data: bytes) -> list[DeckText]:
    import openpyxl  # type: ignore[import-untyped]
    from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - a parser error of any type means the file cannot be read
        raise ReadFailure("corrupt") from None
    out = _Collector()
    try:
        for ws in wb.worksheets:
            headers: list[str | None] = []
            header_row = 0
            for r, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = list(row)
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
