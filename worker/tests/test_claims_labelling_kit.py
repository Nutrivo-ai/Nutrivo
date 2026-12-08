"""The claims labelling kit (founder decision on #427): the sv and de sheets ship unlabelled, and the converter turns
only a person's labels into a set the harness reads. Test rows use placeholder texts, never a real claim with a label:
labels are a person's (CLAUDE.md 6 and 7)."""
import csv
import importlib.util
import json
import re
import sys

import pytest

from nutrivo_worker.config import WORKER_ROOT
from nutrivo_worker.evals import claims

KIT = WORKER_ROOT / "evals" / "claims" / "labelling"
_spec = importlib.util.spec_from_file_location("sheet_to_jsonl", KIT / "sheet_to_jsonl.py")
conv = importlib.util.module_from_spec(_spec)
sys.modules["sheet_to_jsonl"] = conv
_spec.loader.exec_module(conv)

PERSON = {"label": "allowed", "reason": "Placeholder reason.", "labelled_by": "A. Person", "labelled_on": "2026-12-08",
          "source": "placeholder source note"}


def row(i, lang="sv", **person):
    base = {c: "" for c in conv.COLUMNS}
    base.update(id=f"{lang}-{i:04d}", rule_key="EU.767.CLAIMS_GENERAL", lang=lang, theme="placeholder",
                text=f"Platshållartext {i}", text_origin="model_drafted_candidate_unlabelled")
    base.update(person)
    return base


def write_sheet(path, rows, delimiter=","):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=conv.COLUMNS, delimiter=delimiter)
        w.writeheader()
        w.writerows(rows)
    return path


# Properties of the shipped sheets, not their state today: a person labelling or extending them must keep CI green.
@pytest.mark.parametrize("lang", ["sv", "de"])
def test_the_shipped_sheets_stay_well_formed_as_people_label_them(lang):
    rows = conv.read_sheet((KIT / f"{lang}.csv").read_text(encoding="utf-8"))
    assert len(rows) >= 40
    ids = [r["id"] for r in rows]
    assert len(set(ids)) == len(ids) and all(re.fullmatch(rf"{lang}-\d{{4}}", i) for i in ids)
    assert len({" ".join(r["text"].split()).casefold() for r in rows}) == len(rows)
    for r in rows:
        assert r["lang"] == lang and r["rule_key"] and r["text"], r["id"]
        assert r["text_origin"] in conv.TEXT_ORIGINS, r["id"]
        if not any(r[k] for k in conv.PERSON_FIELDS) and r["text_origin"].startswith("model_drafted"):
            # An unlabelled drafted candidate says so plainly.
            assert r["text_origin"] == "model_drafted_candidate_unlabelled", r["id"]
    assert conv.convert(rows, lang).errors == []  # whatever a person has labelled so far is complete


def test_a_sheet_of_unlabelled_candidates_is_refused_and_nothing_is_written(tmp_path):
    """The kit as shipped (40 unlabelled drafted candidates per language), rebuilt under tmp_path so this test does
    not depend on how far a person has labelled the real sheets."""
    for lang in ("sv", "de"):
        sheet = write_sheet(tmp_path / f"{lang}.csv", [row(i, lang=lang) for i in range(1, 41)])
        out = tmp_path / f"{lang}.jsonl"
        assert conv.main([str(sheet), "--out", str(out)]) == 1
        assert not out.exists()


def test_a_persons_labels_convert_into_a_set_the_harness_reads(tmp_path):
    sheet = write_sheet(tmp_path / "sv.csv", [
        row(1, **PERSON),
        row(2, **{**PERSON, "label": "not_allowed", "note": "placeholder note"}),
        row(3, **{**PERSON, "label": "needs_evidence"}),
        row(4),  # not labelled yet: left out
    ])
    out = tmp_path / "sv.jsonl"
    assert conv.main([str(sheet), "--out", str(out)]) == 0
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert [x["label"] for x in lines] == ["permitted", "prohibited", "needs_evidence"]
    assert lines[0] == {"id": "sv-0001", "rule_key": "EU.767.CLAIMS_GENERAL", "lang": "sv", "text": "Platshållartext 1",
                        "text_origin": "model_drafted_candidate", "label": "permitted", "reason": "Placeholder reason.", "labelled_by": "A. Person",
                        "labelled_on": "2026-12-08", "source": "placeholder source note"}
    assert lines[1]["note"] == "placeholder note"
    cases = claims.load_cases(out, synthetic=False)
    assert [c.id for c in cases] == ["sv-0001", "sv-0002", "sv-0003"]


def test_a_sheet_saved_with_semicolons_converts(tmp_path):
    sheet = write_sheet(tmp_path / "de.csv", [row(1, lang="de", **PERSON)], delimiter=";")
    assert conv.main([str(sheet), "--out", str(tmp_path / "de.jsonl")]) == 0


@pytest.mark.parametrize("person, problem", [
    ({**PERSON, "labelled_by": ""}, "missing labelled_by"),
    ({**PERSON, "reason": ""}, "missing reason"),
    ({**PERSON, "source": ""}, "missing source"),
    ({**PERSON, "labelled_on": ""}, "missing labelled_on"),
    ({"label": "allowed"}, "partly labelled"),
    ({**PERSON, "label": "permitted"}, "label must be one of"),
    ({**PERSON, "label": "ok"}, "label must be one of"),
    ({**PERSON, "labelled_by": "Claude"}, "must name the person"),
    ({**PERSON, "labelled_by": "AI draft"}, "must name the person"),
    ({**PERSON, "labelled_by": "model"}, "must name the person"),
    ({**PERSON, "labelled_on": "8.12.2026"}, "YYYY-MM-DD"),
    ({**PERSON, "text_origin": ""}, "text_origin must be one of"),
    ({**PERSON, "text_origin": "unknown"}, "text_origin must be one of"),
])
def test_rows_without_a_persons_complete_label_refuse_the_whole_sheet(tmp_path, person, problem, capsys):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, **PERSON), row(2, **person)])
    out = tmp_path / "sv.jsonl"
    out.write_text("earlier set\n", encoding="utf-8")
    assert conv.main([str(sheet), "--out", str(out)]) == 1
    assert problem in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == "earlier set\n"  # untouched


def test_a_row_for_another_language_is_refused(tmp_path, capsys):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, lang="de", **PERSON)])
    assert conv.main([str(sheet), "--out", str(tmp_path / "sv.jsonl")]) == 1
    assert "differs from the sheet's language" in capsys.readouterr().err


def test_sheet_and_output_must_name_the_same_language(tmp_path):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, **PERSON)])
    assert conv.main([str(sheet), "--out", str(tmp_path / "de.jsonl")]) == 2


def test_duplicate_texts_are_refused_by_the_harness_check(tmp_path, capsys):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, **PERSON), {**row(2, **PERSON), "text": "Platshållartext 1"}])
    out = tmp_path / "sv.jsonl"
    assert conv.main([str(sheet), "--out", str(out)]) == 1
    assert "same text" in capsys.readouterr().err and not out.exists()


def test_duplicate_ids_are_refused_by_the_harness_check(tmp_path, capsys):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, **PERSON), {**row(2, **PERSON), "id": "sv-0001"}])
    out = tmp_path / "sv.jsonl"
    assert conv.main([str(sheet), "--out", str(out)]) == 1
    assert "duplicate id" in capsys.readouterr().err and not out.exists()


def test_the_target_is_replaced_atomically_and_no_temporary_file_is_left(tmp_path, monkeypatch):
    sheet = write_sheet(tmp_path / "sv.csv", [row(1, **PERSON)])
    out = tmp_path / "sets" / "sv.jsonl"
    out.parent.mkdir()
    out.write_text("earlier set\n", encoding="utf-8")
    replaced = []
    real = conv.os.replace
    monkeypatch.setattr(conv.os, "replace", lambda a, b: (replaced.append((a, b)), real(a, b)))
    assert conv.main([str(sheet), "--out", str(out)]) == 0
    assert replaced and replaced[0][1] == out and json.loads(out.read_text(encoding="utf-8"))["id"] == "sv-0001"
    assert sorted(p.name for p in out.parent.iterdir()) == ["sv.jsonl"]


def test_harness_reads_reason_and_labelled_on_and_checks_the_date(tmp_path):
    good = {"id": "h1", "rule_key": "K", "text": "Platshållare", "label": "permitted", "labelled_by": "A. Person",
            "source": "s", "reason": "r", "labelled_on": "2026-12-08"}
    path = tmp_path / "sv.jsonl"
    path.write_text(json.dumps(good) + "\n", encoding="utf-8")
    assert claims.load_cases(path, synthetic=False)[0].id == "h1"
    path.write_text(json.dumps({**good, "labelled_on": "yesterday"}) + "\n", encoding="utf-8")
    with pytest.raises(claims.EvalSetInvalid, match="YYYY-MM-DD"):
        claims.load_cases(path, synthetic=False)
    path.write_text(json.dumps({**good, "text_origin": "model_drafted_candidate"}) + "\n", encoding="utf-8")
    assert claims.load_cases(path, synthetic=False)[0].id == "h1"
    path.write_text(json.dumps({**good, "text_origin": "guessed"}) + "\n", encoding="utf-8")
    with pytest.raises(claims.EvalSetInvalid, match="text_origin"):
        claims.load_cases(path, synthetic=False)
    path.write_text(json.dumps({**good, "reason": 3}) + "\n", encoding="utf-8")
    with pytest.raises(claims.EvalSetInvalid, match="reason must be text"):
        claims.load_cases(path, synthetic=False)
