"""The synthetic copy deck of fixtures/synth/copy_deck.json laid out as a customer might send it (T-308): .docx (a
title, a table with one row per field and one column per language, a note), .xlsx (one sheet per language) and PDF
(one line per text). Fixture text, not regulatory content. Deterministic: the texts, not the bytes, are what the
reader returns and what the model cassette is keyed on."""
from __future__ import annotations

import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DECK = json.loads((ROOT / "fixtures" / "synth" / "copy_deck.json").read_text(encoding="utf-8"))


def docx_bytes(deck: dict = DECK) -> bytes:
    import docx

    d = docx.Document()
    d.add_paragraph(deck["title"])
    langs = list(deck["languages"])
    table = d.add_table(rows=1 + len(deck["rows"]), cols=1 + len(langs))
    table.cell(0, 0).text = "Field"
    for c, lang in enumerate(langs, start=1):
        table.cell(0, c).text = deck["languages"][lang]
    for r, row in enumerate(deck["rows"], start=1):
        table.cell(r, 0).text = row["field"]
        for c, lang in enumerate(langs, start=1):
            table.cell(r, c).text = row[lang]
    for note in deck["notes"]:
        d.add_paragraph(note)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def xlsx_bytes(deck: dict = DECK, extra_cells: int = 0) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for lang, header in deck["languages"].items():
        ws = wb.create_sheet(header)
        ws.append(["Field", header])
        for row in deck["rows"]:
            ws.append([row["field"], row[lang]])
    if extra_cells:
        ws = wb.create_sheet("Bulk")
        for i in range(extra_cells):
            ws.cell(row=i + 1, column=1, value=f"Line {i}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pdf_bytes(deck: dict = DECK, *, lines: list[str] | None = None, encrypt: str | None = None) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, invariant=1, encrypt=encrypt)
    y = 800
    for text in lines if lines is not None else [r[lang] for r in deck["rows"] for lang in deck["languages"]]:
        c.drawString(40, y, text)
        y -= 18
    c.showPage()
    c.save()
    return buf.getvalue()


def blank_pdf_bytes() -> bytes:
    return pdf_bytes(lines=[])
