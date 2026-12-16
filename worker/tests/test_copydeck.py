"""T-308: reading a copy deck (.docx, .xlsx, PDF; all or nothing) and guarding the model's mapping (unplaced, never
guessed). The model is never called here; see test_copy_deck_handler.py and test_copy_deck_pg.py."""
import io
import zipfile
from pathlib import Path

import pytest
from copydeck_synth import DECK, blank_pdf_bytes, docx_bytes, pdf_bytes, xlsx_bytes

from nutrivo_worker.copydeck import (
    MIN_CONFIDENCE,
    SECTIONS,
    CopyDeckMapping,
    DeckText,
    ReadFailure,
    guard,
    read_deck,
    reader,
    sniff,
)
from nutrivo_worker.copydeck import mapping as mapping_mod
from nutrivo_worker.models import PURPOSES, load_prompt

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
ALL_TEXTS = [r[lang] for r in DECK["rows"] for lang in DECK["languages"]]


def failure(data: bytes) -> str:
    with pytest.raises(ReadFailure) as exc:
        read_deck(data)
    return exc.value.code


# ── Reading ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_T308_docx_reads_paragraphs_and_table_cells_with_their_headers():
    """[T-308] A .docx gives its title, every table cell (with its column header and row label) and its notes."""
    fmt, texts = read_deck(docx_bytes())
    assert fmt == "docx"
    got = [t.text for t in texts]
    assert got[0] == DECK["title"] and got[-1] == DECK["notes"][0]
    assert all(x in got for x in ALL_TEXTS)
    salmon_de = next(t for t in texts if t.text == "Lachs (26 %), Reis, Mais, Geflügelfett")
    assert salmon_de.location == {"kind": "table_cell", "table": 0, "row": 3, "column": 2, "column_header": "DE",
                                  "row_label": "Composition"}
    assert [t.ordinal for t in texts] == list(range(len(texts)))


def test_T308_xlsx_reads_every_sheet_cell_with_sheet_and_column_header():
    """[T-308] An .xlsx gives every non-empty cell of every sheet, with its sheet, cell, column header and row label."""
    fmt, texts = read_deck(xlsx_bytes())
    assert fmt == "xlsx"
    got = [t.text for t in texts]
    assert all(x in got for x in ALL_TEXTS)
    t = next(t for t in texts if t.text == "Riche en saumon")
    assert t.location == {"kind": "sheet_cell", "sheet": "FR", "cell": "B6", "column_header": "FR",
                          "row_label": "Claim"}


def test_T308_pdf_reads_each_line_of_the_text_layer():
    """[T-308] A PDF gives one text per line of its text layer, with page and line."""
    fmt, texts = read_deck(pdf_bytes())
    assert fmt == "pdf"
    assert [t.text for t in texts] == ALL_TEXTS
    assert texts[1].location == {"kind": "pdf_line", "page": 1, "line": 1}


def test_T308_the_bytes_decide_the_format_not_the_name():
    """[T-308] The format comes from the bytes: a .docx package is a docx whatever it was called."""
    assert sniff(docx_bytes()) == "docx" and sniff(xlsx_bytes()) == "xlsx" and sniff(pdf_bytes()) == "pdf"


def test_T308_could_not_read_reasons():
    """[T-308] Q4: each way a deck cannot be read is its own reason, and no text of it is kept."""
    assert failure(b"hello, world") == "unsupported_format"
    assert failure(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512) == "unsupported_format"     # a legacy .doc
    assert failure(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le")) == "encrypted"
    assert failure(pdf_bytes(encrypt="secret")) == "encrypted"
    assert failure(blank_pdf_bytes()) == "no_text"
    assert failure(b"%PDF-1.7\n" + b"\x00" * 64) == "corrupt"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "not an office file")
    assert failure(buf.getvalue()) == "unsupported_format"
    assert failure(b"PK\x03\x04" + b"\x00" * 64) == "corrupt"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<not xml")
    assert failure(buf.getvalue()) == "corrupt"


def test_T308_too_large_is_refused_before_parsing(monkeypatch):
    """[T-308] Q4: over 25 MiB, or a package that expands past the bound, is too_large."""
    assert reader.MAX_BYTES == 25 * 1024 * 1024
    monkeypatch.setattr(reader, "MAX_BYTES", 1024)
    assert failure(docx_bytes()) == "too_large"
    monkeypatch.setattr(reader, "MAX_BYTES", 25 * 1024 * 1024)
    monkeypatch.setattr(reader, "MAX_UNZIPPED_BYTES", 1024)
    assert failure(docx_bytes()) == "too_large"


def test_T308_more_than_2000_texts_is_not_read_in_part():
    """[T-308] Q4: at most 2,000 texts; above that the read fails with too_many_texts, never a partial read."""
    assert reader.MAX_TEXTS == 2000
    _, texts = read_deck(xlsx_bytes(extra_cells=2000 - 2 * (1 + len(DECK["rows"])) * 2))
    assert len(texts) == 2000
    assert failure(xlsx_bytes(extra_cells=2001)) == "too_many_texts"


def test_T308_text_is_nfc_with_whitespace_collapsed():
    assert reader.clean("  Lachs  \n Reis ") == "Lachs Reis"
    assert reader.clean("Geflügel") == "Geflügel"
    assert reader.clean(26.0) == "26" and reader.clean(None) == ""


# ── The mapping guard ───────────────────────────────────────────────────────────────────────────────────────────────
TEXTS = [DeckText(i, f"text {i}") for i in range(8)]
LANGS = ["de", "fr"]


def answer(*placements):
    return CopyDeckMapping.model_validate({"placements": [
        {"text_id": i, "abstain": lang is None, "language": lang, "section": sec, "confidence": conf}
        for i, lang, sec, conf in placements]})


def test_T308_a_text_the_model_cannot_place_is_unplaced_never_guessed():
    """[T-308] Q3: placed only when not abstained, in a market language and a listed section, with confidence
    0.7 to 1, answered once; anything else is unplaced with its reason."""
    out = guard(answer((0, "fr", "composition", 0.95),
                       (1, None, None, 0),
                       (2, "fr", "claims", MIN_CONFIDENCE - 0.01),
                       (3, "xx", "claims", 0.9),
                       (4, "de", "slogans", 0.9),
                       (6, "de", "claims", 0.9), (6, "fr", "claims", 0.9),
                       (7, "DE ", "storage", 1.5)), TEXTS, LANGS)
    assert out[0].placed and (out[0].language, out[0].section, out[0].confidence) == ("fr", "composition", 0.95)
    assert {i: out[i].unplaced_reason for i in range(1, 8)} == {
        1: "abstained", 2: "low_confidence", 3: "language_not_allowed", 4: "section_not_allowed",
        5: "not_answered", 6: "not_answered", 7: "low_confidence"}
    assert all(p.language is None and p.section is None for p in out.values() if not p.placed)


def test_T308_at_the_threshold_a_text_is_placed_and_a_language_code_is_normalised():
    out = guard(answer((0, " FR", "claims", MIN_CONFIDENCE)), TEXTS[:1], LANGS)
    assert out[0].placed and out[0].language == "fr"


def test_T308_an_answer_for_a_text_not_sent_places_nothing():
    out = guard(answer((99, "fr", "claims", 0.9)), TEXTS[:1], LANGS)
    assert out[0].unplaced_reason == "not_answered"


def test_T308_texts_go_to_the_model_in_batches(monkeypatch):
    """[T-308] Each batch is one call through nutrivo_worker.models; every text gets a placement."""
    calls = []

    def fake_call(purpose, version, inputs, schema, **kw):
        calls.append((purpose, version, len(inputs["texts"]), inputs["languages"], inputs["sections"]))
        return answer(*[(t["text_id"], "fr", "other", 0.9) for t in inputs["texts"]])

    monkeypatch.setattr(mapping_mod.models, "call", fake_call)
    texts = [DeckText(i, f"t{i}") for i in range(mapping_mod.BATCH_SIZE + 5)]
    out = mapping_mod.map_texts(texts, ["fr", "de"])
    assert [c[2] for c in calls] == [mapping_mod.BATCH_SIZE, 5]
    assert calls[0][:2] == ("copy_deck_mapping", "v1") and calls[0][3] == ["de", "fr"] and calls[0][4] == list(SECTIONS)
    assert len(out) == len(texts) and all(p.placed for p in out.values())


def test_T308_the_prompt_is_the_purpose_s_and_names_every_section():
    """[T-308] Q3: copy_deck_mapping is a judgement-class purpose with its own versioned prompt."""
    p = load_prompt("copy_deck_mapping", "v1", PROMPTS)
    assert PURPOSES["copy_deck_mapping"] == p.header["model class"] == "judgement"
    assert all(f"- {s}:" in p.system for s in SECTIONS)


def _docx_with_every_structure() -> bytes:
    """A .docx holding what copy-deck templates use besides plain paragraphs and tables: a block content control, a text
    box (stored by Word twice, as mc:Choice and an mc:Fallback copy), a content control and a table nested in a cell,
    and a vertically merged cell."""
    import docx
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    d = docx.Document()
    d.add_paragraph("Intro")
    body = d.element.body
    sect = body[-1]                                   # w:sectPr stays last
    sect.addprevious(parse_xml(
        f'<w:sdt {nsdecls("w")}><w:sdtPr/><w:sdtContent><w:p><w:r><w:t>Controlled text</w:t></w:r></w:p>'
        f'</w:sdtContent></w:sdt>'))
    sect.addprevious(parse_xml(
        f'<w:p {nsdecls("w")} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
        f' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
        f' xmlns:v="urn:schemas-microsoft-com:vml"><w:r><w:t>Anchor</w:t></w:r><w:r><mc:AlternateContent>'
        f'<mc:Choice Requires="wps"><w:drawing><wps:txbx><w:txbxContent><w:p><w:r><w:t>Boxed text</w:t></w:r></w:p>'
        f'</w:txbxContent></wps:txbx></w:drawing></mc:Choice>'
        f'<mc:Fallback><w:pict><v:textbox><w:txbxContent><w:p><w:r><w:t>Boxed text</w:t></w:r></w:p></w:txbxContent>'
        f'</v:textbox></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>'))
    table = d.add_table(rows=3, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Field", "FR"
    table.cell(1, 0).merge(table.cell(2, 0)).text = "Merged label"
    table.cell(1, 1).text = "Saumon"
    inner = table.cell(2, 1)._tc
    inner.append(parse_xml(f'<w:sdt {nsdecls("w")}><w:sdtContent><w:p><w:r><w:t>Riz</w:t></w:r></w:p></w:sdtContent>'
                           f'</w:sdt>'))
    nested = table.cell(2, 1).add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "Nested cell"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_T308_docx_content_controls_text_boxes_and_nested_tables_are_read_never_skipped():
    """[T-308] Q4, never in part: block and cell content controls, text boxes and nested tables are read, each once
    (a text box is not read twice from its fallback copy, a merged cell not once per row)."""
    _, texts = read_deck(_docx_with_every_structure())
    got = [t.text for t in texts]
    for text in ("Intro", "Controlled text", "Anchor", "Boxed text", "Merged label", "Saumon", "Nested cell"):
        assert got.count(text) == 1, (text, got)
    assert any("Riz" in t for t in got) and sum("Riz" in t for t in got) == 1
    box = next(t for t in texts if t.text == "Boxed text")
    assert box.location["kind"] == "text_box"
    nested = next(t for t in texts if t.text == "Nested cell")
    assert nested.location["kind"] == "table_cell" and nested.location["table"] == 1


def test_T308_a_sparse_workbook_is_bounded_not_walked_cell_by_cell():
    """[T-308] A workbook whose extent spans more cells than the bound (one cell at A1, one at XFD1048576) fails at
    once as too_large: the read stays bounded (docs/18) and is never partial."""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Saumon"
    ws["XFD1048576"] = "far away"
    buf = io.BytesIO()
    wb.save(buf)
    assert len(buf.getvalue()) < 64 * 1024
    assert failure(buf.getvalue()) == "too_large"


def test_T308_a_text_too_long_to_store_fails_the_read_never_cut():
    """[T-308] Q4, never in part: a text over 20,000 characters is not cut (a cut text would later read as changed);
    the read fails as too_large."""
    assert reader.MAX_TEXT_CHARS == 20000
    assert failure(xlsx_bytes({**DECK, "rows": [{"field": "Feeding", "fr": "x" * 20001, "de": "kurz"}]})) == "too_large"
    _, texts = read_deck(xlsx_bytes({**DECK, "rows": [{"field": "Feeding", "fr": "x" * 20000, "de": "kurz"}]}))
    assert any(len(t.text) == 20000 for t in texts)
