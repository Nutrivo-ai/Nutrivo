"""Incident #701: the detector and additive K01/K02 prompts carried the German quote risk of incident #691.

#691 (fixed in #699): on a text that prints „…“ (U+201E opens, U+201C closes) the model typed a straight double quote
(") for the closing “, which ends its JSON string, so the excerpt stopped at the opening mark and the rest of the answer
was lost (`"params": null`) or improvised. The cut excerpt is a prefix of the print, so it passed `contains`. #699
changed the rule and term prompts and added `articles.cut_at_quote`. This applies the same fix to the remaining prompts
that quote a source excerpt: `detector_extraction_*.v2` and `additive_extraction_*.v3` ask for every printed mark as a
straight single quote (restored from the stored text by `articles.locate`), a cut excerpt is withheld
`excerpt_cut_at_quote` with the failed checks named (ids, never text), and a stored additive candidate cut that way is
superseded by a new row.

The model answers below are replays in the shape #691 recorded on dev (the excerpt ends at the opening mark; for the
rule shapes `"params": null` follows), not live calls of these prompts. The German passage is the stored German
767/2009 body (60bea58479836339, as in #691), Art. 15(f). Its targets are synthetic TEST targets: test data, not
content. Nothing here is accepted."""
import gzip
import hashlib
import json

import pytest
from fakes import FakeProvider
from test_content_extract import Store as CandidateStore

from nutrivo_worker.config import WORKER_ROOT, Settings
from nutrivo_worker.content import articles, detectors, extract, targets
from nutrivo_worker.content.extract import Candidate, RegisterSnapshot, SourceRow
from nutrivo_worker.models import Models, load_prompt

ACT = "32009R0767"
BODY = gzip.decompress((WORKER_ROOT / "tests" / "recordings" / "eurlex" / "60bea58479836339.body.gz").read_bytes())
SHA = hashlib.sha256(BODY).hexdigest()
ROW = SourceRow(id="src-de", kind="eurlex", celex="02009R0767-20181226", language="de",
                title="Regulation (EC) No 767/2009 · consolidated text", url="https://publications.europa.eu/x",
                sha256=SHA, storage_path=f"eurlex/02009R0767-20181226/de/{SHA}.xhtml")
UNITS = articles.split_units(BODY)
ART_15F = ("die Liste der Futtermittelzusatzstoffe, vorangestellt dazu die Überschrift „Zusatzstoffe“, gemäß Kapitel I "
           "von Anhang VI oder VII, und unbeschadet der Kennzeichnungsbestimmungen gemäß dem Rechtsakt, mit dem der "
           "einzelne Futtermittelzusatzstoff zugelassen wurde;")
WHOLE = "vorangestellt dazu die Überschrift 'Zusatzstoffe', gemäß Kapitel I von Anhang VI oder VII"   # v2/v3: ' for „ “
CUT = "vorangestellt dazu die Überschrift „Zusatzstoffe"                       # the " typed for “ ended the string

HEADING = detectors.DetectorTarget("test_heading_de", "presence_of_code", "TEST Reg. 767/2009, Art. 15(f)",
                                   "the heading printed before the list", ACT, ("Art. 15",), True)
ADDITIVE = targets.Target("TEST.701.ADDITIVE", "additive_condition", "composition", "TEST Reg. 767/2009, Art. 15(f)",
                          "The declaration of additives", ACT, ("Art. 15",))
REGISTER = RegisterSnapshot("reg-pull-1", "f" * 64, ("All animal species", "Cats and dogs", "Dogs"))


class Reader:
    def __init__(self):
        self.reads = 0

    def sources(self, act, languages):
        return [ROW]

    def body(self, row):
        self.reads += 1
        return BODY

    def snapshot(self):
        return REGISTER


class ByKey(FakeProvider):
    """The raw text each key returns: eu.extract is the first key, eu.judge the second."""

    def __init__(self, first, second):
        super().__init__()
        self.texts = {"eu.extract": first, "eu.judge": second}

    def complete(self, model_id, system, user, schema, max_tokens):
        self.text = self.texts[model_id]
        return super().complete(model_id, system, user, schema, max_tokens)


def models(tmp_path, first, second):
    provider = ByKey(first, second)
    return Models(Settings(models_mode="live", cassette_dir=tmp_path / "cassettes"), [provider]), provider


def test_incident_701_the_stored_german_text_prints_the_heading_in_german_quotes():
    assert ART_15F in UNITS["Art. 15"].text.split("\n")
    text = UNITS["Art. 15"].text
    assert articles.contains(text, CUT) and articles.cut_at_quote(text, CUT)       # `contains` alone let it through
    assert articles.locate(text, WHOLE) is not None and not articles.cut_at_quote(text, WHOLE)


# ── the prompts ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("purpose, version", [
    (detectors.PRIMARY, detectors.PROMPT_VERSION), (detectors.SECONDARY, detectors.PROMPT_VERSION),
    (extract.ADDITIVE_PRIMARY, extract.ADDITIVE_PROMPT_VERSION),
    (extract.ADDITIVE_SECONDARY, extract.ADDITIVE_PROMPT_VERSION)])
def test_incident_701_prompts_ask_for_a_single_quote_for_every_printed_mark_and_never_a_double_quote(purpose, version):
    system = " ".join(load_prompt(purpose, version, WORKER_ROOT / "prompts").system.split())
    assert "„ “ ” » « ‘ ’ ‚ ‹ ›" in system and "straight single quote (')" in system
    assert 'straight double quote (")' in system or 'never as ",' in system
    assert "may be written as straight quotes" not in system     # detector v1's ' " invitation is gone
    assert "Copy printed quotation marks as printed" not in system


def test_incident_701_new_prompt_versions_leave_the_old_files_in_place():
    assert (detectors.PROMPT_VERSION, extract.ADDITIVE_PROMPT_VERSION) == ("v2", "v3")
    for name in ("detector_extraction_primary.v1", "detector_extraction_secondary.v1",
                 "additive_extraction_primary.v2", "additive_extraction_secondary.v2"):
        assert (WORKER_ROOT / "prompts" / f"{name}.md").is_file()


# ── detectors ──────────────────────────────────────────────────────────────────────────────────────────────────
def det(excerpt):
    # The excerpt is the last field of DetectorAnswer, so the cut answer still parses: only the excerpt is short.
    return json.dumps({"found": True, "values": ["Zusatzstoffe"], "segments": [], "article_ref": "Art. 15(f)",
                       "excerpt": excerpt}, ensure_ascii=False)


class DetectorStore:
    def __init__(self, rows=None):
        self.rows, self.model_calls = dict(rows or {}), []

    def locked(self, source_id, key):
        import contextlib
        return contextlib.nullcontext()

    def existing(self, source_id, key, node):
        r = self.rows.get((source_id, key))
        return r["id"] if r else None

    def excerpt(self, detector_id):
        return next(r["excerpt"] for r in self.rows.values() if r["id"] == detector_id)

    def insert(self, key, kind, params, language, source_id, article_ref, excerpt, extraction_a, extraction_b, node):
        rid = f"det-{len(self.rows) + 1}"
        self.rows[(source_id, key)] = {"id": rid, "params": params, "excerpt": excerpt, "a": extraction_a,
                                       "b": extraction_b}
        return rid

    def insert_model_call(self, r):
        self.model_calls.append(r)


def test_incident_701_detector_both_keys_cut_is_withheld_with_each_keys_failed_check_and_no_text(tmp_path):
    m, _ = models(tmp_path, det(CUT), det(CUT))
    store = DetectorStore()
    res = detectors.extract_target(HEADING, ROW, Reader(), store, m, "EU")
    assert (res.status, res.reason) == ("withheld", "excerpt_cut_at_quote") and store.rows == {}
    assert res.checks == ["first:excerpt_cut_at_quote", "second:excerpt_cut_at_quote"]
    assert "Zusatz" not in json.dumps(res.as_dict(), ensure_ascii=False)          # ids in the job log, never text
    assert {c["prompt_version"] for c in store.model_calls} == {"detector_extraction_primary.v2",
                                                                "detector_extraction_secondary.v2"}


def test_incident_701_detector_a_cut_first_key_keeps_the_second_keys_printed_passage(tmp_path):
    m, _ = models(tmp_path, det(CUT), det(WHOLE))
    store = DetectorStore()
    res = detectors.extract_target(HEADING, ROW, Reader(), store, m, "EU")
    assert res.status == "stored"
    row = store.rows[("src-de", HEADING.key)]
    assert "„Zusatzstoffe“" in row["excerpt"] and not articles.cut_at_quote(UNITS["Art. 15"].text, row["excerpt"])
    assert row["a"]["verified"] is False and row["b"]["verified"] is True        # the cut read is never verified


def test_incident_701_detector_single_quotes_store_the_printed_german_quotes(tmp_path):
    m, _ = models(tmp_path, det(WHOLE), det(WHOLE))
    store = DetectorStore()
    res = detectors.extract_target(HEADING, ROW, Reader(), store, m, "EU")
    assert res.status == "stored" and store.rows[("src-de", HEADING.key)]["excerpt"] == (
        "vorangestellt dazu die Überschrift „Zusatzstoffe“, gemäß Kapitel I von Anhang VI oder VII")


@pytest.mark.parametrize("stored, reason, reads", [
    (CUT, "excerpt_cut_at_quote", 1),                          # stored before #701: named, never edited
    ("vorangestellt dazu die Überschrift „Zusatzstoffe“, gemäß", None, 1),
    ("die Liste der Futtermittelzusatzstoffe", None, 0),       # no quotation mark: the body is not read
])
def test_incident_701_a_stored_detector_is_unchanged_and_a_cut_one_is_named(tmp_path, stored, reason, reads):
    m, provider = models(tmp_path, "{}", "{}")
    store = DetectorStore({("src-de", HEADING.key): {"id": "det-old", "excerpt": stored}})
    reader = Reader()
    res = detectors.extract_target(HEADING, ROW, reader, store, m, "EU")
    assert (res.status, res.detector_id, res.reason) == ("unchanged", "det-old", reason)
    assert provider.calls == [] and reader.reads == reads and store.rows[("src-de", HEADING.key)]["excerpt"] == stored


def test_incident_701_detector_failed_checks_name_each_check_and_no_text():
    assert detectors.failed_checks(None) == ["not_found"]
    assert detectors.failed_checks(detectors.KeyRead(True, {"prefixes": ["x"]}, "", "", False, False)) == [
        "article_ref_missing", "value_not_printed"]
    assert detectors.failed_checks(detectors.KeyRead(True, {"prefixes": ["x"]}, "A", "", True, False, True)) == [
        "excerpt_cut_at_quote"]
    assert detectors.failed_checks(detectors.KeyRead(True, {"prefixes": ["x"]}, "A", "", True, False)) == [
        "excerpt_not_located"]


# ── additive_condition ─────────────────────────────────────────────────────────────────────────────────────────
def add(excerpt, params=True):
    p = {"check": "declaration_required", "species_wordings": {"dog": ["Dogs"], "cat": ["Cats and dogs"]}}
    return {"found": True, "article_ref": "Art. 15(f)", "excerpt": excerpt, "abstain_reason": None,
            "params": p if params else None}


CUT_ANSWER = ('{"found":true,"article_ref":"Art. 15(f)","excerpt":"vorangestellt dazu die Überschrift „Zusatzstoffe", '
              '"abstain_reason": null, "params": null}')


def test_incident_701_additive_a_cut_first_key_is_withheld_with_the_failed_check_named(tmp_path):
    m, _ = models(tmp_path, CUT_ANSWER, CUT_ANSWER)
    store = CandidateStore()
    res = extract.extract_pair(ADDITIVE, ROW, Reader(), store, m, REGISTER)
    assert (res.status, res.reason, res.checks) == ("withheld", "excerpt_cut_at_quote", [extract.CUT_AT_QUOTE])
    assert "Zusatz" not in json.dumps(res.as_dict(), ensure_ascii=False)
    assert {c["prompt_version"] for c in store.model_calls} == {"additive_extraction_primary.v3"}


def test_incident_701_additive_a_cut_second_key_is_unverified(tmp_path):
    m, _ = models(tmp_path, json.dumps(add(WHOLE), ensure_ascii=False), CUT_ANSWER)
    res = extract.extract_pair(ADDITIVE, ROW, Reader(), None, m, REGISTER)
    assert res.status == "extracted" and res.agree is False and "second.unverified" in res.disagreements


def test_incident_701_additive_single_quotes_store_the_printed_german_quotes(tmp_path):
    answer = json.dumps(add(WHOLE), ensure_ascii=False)
    m, _ = models(tmp_path, answer, answer)
    store = CandidateStore()
    res = extract.extract_pair(ADDITIVE, ROW, Reader(), store, m, REGISTER)
    assert res.status == "stored" and res.decision == "needs_review"     # additive candidates always go to a person
    first = store.rows[("src-de", ADDITIVE.key)]["first_value"]
    assert "„Zusatzstoffe“" in first["extraction"]["excerpt"] and first["printed_fields"] == ["excerpt"]
    assert first["prompt_version"] == "additive_extraction_primary.v3"


def stored(value_first, value_second, prompt="v2"):
    first = {"extraction": value_first, "verified": True, "unverified_fields": [], "contradictions": [],
             "prompt_version": f"additive_extraction_primary.{prompt}"}
    second = ({**first, "extraction": value_second, "prompt_version": f"additive_extraction_secondary.{prompt}"}
              if value_second else None)
    return first, second


@pytest.mark.parametrize("first, second, prompt, cut", [
    (add(CUT, params=False), None, "v2", True),                     # cut excerpt (and params null)
    (add(CUT), None, "v2", True),                                   # cut excerpt alone
    (add(ART_15F, params=False), None, "v2", True),                 # params null under v2
    (add(ART_15F, params=False), None, "v3", False),                # v3 is not judged on params alone
    (add(ART_15F), add(CUT, params=False), "v2", True),             # the second key was cut
    (add(ART_15F), add(ART_15F), "v2", False),                      # whole answers stay as they are
])
def test_incident_701_stale_names_a_cut_additive_answer(first, second, prompt, cut):
    a, b = stored(first, second, prompt)
    assert extract.stale("additive_condition", Candidate("c", a, b, "needs_review"), UNITS["Art. 15"].text) is cut


def test_incident_701_a_stored_cut_additive_candidate_is_superseded_never_edited(tmp_path):
    store = CandidateStore()
    a, b = stored(add(CUT, params=False), add(CUT, params=False))
    old_id = store.insert_first("src-de", ADDITIVE.key, "Art. 15", "02009R0767-20181226 de Art. 15(f)", a)
    store.set_second(old_id, b, True, "needs_review")
    answer = json.dumps(add(WHOLE), ensure_ascii=False)
    m, _ = models(tmp_path, answer, answer)
    res = extract.extract_pair(ADDITIVE, ROW, Reader(), store, m, REGISTER)
    assert (res.status, res.reason) == ("stored", f"supersedes:{old_id}")
    new = store.rows[("src-de", ADDITIVE.key)]
    assert new["id"] != old_id and new["first_value"]["supersedes"] == old_id
    assert "„Zusatzstoffe“" in new["first_value"]["extraction"]["excerpt"]
    assert store.all_rows[0]["first_value"]["extraction"]["excerpt"] == CUT   # the old row is never edited
