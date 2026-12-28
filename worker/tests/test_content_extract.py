"""T-203 · K01/K02 dual extraction over stored sources, with a scripted fake model (no real model is ever called).

The source body is the recorded T-201 English consolidated text of Reg. 767/2009; the fake answers quote it, so the
verbatim checks run against real stored text. Nothing here is regulatory content: it is test data."""
import contextlib
import gzip
import hashlib
import json
import re
from pathlib import Path

import pytest
from fakes import FakeProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from nutrivo_worker import observability as obs
from nutrivo_worker.config import WORKER_ROOT, Settings
from nutrivo_worker.content import articles, extract, targets
from nutrivo_worker.content.extract import Candidate, SourceRow
from nutrivo_worker.content.store import PgCandidateStore
from nutrivo_worker.models import Models

TESTS = Path(__file__).parent
EN_767 = gzip.decompress((TESTS / "recordings" / "eurlex" / "c1df7a69bdf2de16.body.gz").read_bytes())
SHA = hashlib.sha256(EN_767).hexdigest()
ACT = "32009R0767"

BATCH = targets.Target("EU.767.BATCH", "mandatory_particular", "mandatory_particulars",
                       "Reg. 767/2009, Art. 15(d) (batch or lot reference number)", None, ACT, ("Art. 15",))
MOISTURE = targets.Target("EU.767.MOISTURE", "threshold", "composition",
                          "Reg. 767/2009, Art. 15(g) with Annex I point 6 (moisture content declaration)",
                          "The moisture level above which declaration is required", ACT, ("Art. 15", "Annex I"))


def answer(found=True, ref="Art. 15(d)", excerpt="the batch or lot reference number;", params=None):
    if params is None and found:
        params = {"particular": "the batch or lot reference number", "conditions": []}
    return {"found": found, "article_ref": ref if found else "", "excerpt": excerpt if found else "",
            "abstain_reason": None if found else "not in the units", "params": params}


ANNEX_I = articles.split_units(EN_767)["Annex I"].text
POINT_6 = ANNEX_I[ANNEX_I.index("6. Provided"):ANNEX_I.index("other feed.") + len("other feed.")]
MOISTURE_14 = answer(ref="Annex I point 6", excerpt=POINT_6, params={
    "quantity": "moisture content", "operator": "gt", "value": 14, "value_text": "14 %", "unit": "%",
    "then": "the moisture content of the feed must be stated", "conditions": []})


class Scripted(FakeProvider):
    """Answers by model id (eu.extract = first key, eu.judge = second key) and the target key in the input."""

    def __init__(self, answers, **kw):
        super().__init__(**kw)
        self.answers = answers

    def complete(self, model_id, system, user, schema, max_tokens):
        key = re.search(r'"key":"([^"]+)"', user).group(1)
        self.text = json.dumps(self.answers[(model_id, key)])
        return super().complete(model_id, system, user, schema, max_tokens)


class Reader:
    def __init__(self, rows=None, body=EN_767):
        self.rows = rows if rows is not None else [row()]
        self.body_bytes, self.reads = body, 0

    def sources(self, act, languages):
        return [r for r in self.rows if languages is None or r.language in languages]

    def body(self, r):
        self.reads += 1
        return self.body_bytes


def row(**kw):
    base = {"id": "src-en", "kind": "eurlex", "celex": "02009R0767-20181226", "language": "en",
            "title": "Regulation (EC) No 767/2009 · consolidated text", "url": "https://publications.europa.eu/x",
            "sha256": SHA, "storage_path": f"eurlex/02009R0767-20181226/en/{SHA}.xhtml"}
    return SourceRow(**{**base, **kw})


class Store:
    """ref.rule_candidates in memory, with the same write limits as PgCandidateStore."""

    def __init__(self):
        self.rows, self.model_calls, self.locks = {}, [], []
        self.all_rows = []      # every row ever inserted: rows holds the newest per (source, key), as find reads it

    @contextlib.contextmanager
    def locked(self, source_id, rule_key):
        self.locks.append((source_id, rule_key))
        yield

    def find(self, source_id, rule_key):
        r = self.rows.get((source_id, rule_key))
        if r is None:
            return None
        old = next((p for p in self.all_rows if p["id"] == r["first_value"].get("supersedes")), {})
        return Candidate(r["id"], r["first_value"], r["second_value"], r["decision"], r.get("reject_reason"),
                         r.get("reject_note"), r.get("extract_again", False), old.get("reject_note"))

    def insert_first(self, source_id, rule_key, article, source_ref, first_value):
        rid = f"cand-{len(self.all_rows) + 1}"
        self.rows[(source_id, rule_key)] = {"id": rid, "source_id": source_id, "proposed_rule_key": rule_key,
                                            "article": article, "source_ref": source_ref, "first_value": first_value,
                                            "second_value": None, "agree": None, "decision": "pending"}
        self.all_rows.append(self.rows[(source_id, rule_key)])
        return rid

    def set_second(self, candidate_id, second_value, agree, decision):
        if decision not in extract.OPEN_DECISIONS:
            raise ValueError(decision)
        r = next(r for r in self.all_rows if r["id"] == candidate_id)
        if r["second_value"] is not None or r["decision"] not in extract.OPEN_DECISIONS:
            return False
        r.update(second_value=second_value, agree=agree, decision=decision)
        return True

    def insert_model_call(self, r):
        self.model_calls.append(r)


def models(tmp_path, answers, **kw):
    provider = Scripted(answers, **kw)
    return Models(Settings(models_mode="live", cassette_dir=tmp_path / "cassettes"), [provider]), provider


def test_K01_main_first_extraction_from_the_stored_text_writes_a_candidate_with_article_and_verbatim_excerpt(
        tmp_path):
    m, _ = models(tmp_path, {("eu.extract", BATCH.key): answer(),
                             ("eu.judge", BATCH.key): answer(ref="Art. 15 (d)")})
    store = Store()
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert res.status == "stored" and res.agree is True and res.decision == "pending"
    cand = store.rows[("src-en", BATCH.key)]
    assert cand["article"] == "Art. 15" and cand["source_ref"] == "02009R0767-20181226 en Art. 15(d)"
    first = cand["first_value"]
    assert first["extraction"]["excerpt"] == "the batch or lot reference number;" and first["verified"] is True
    assert first["source_sha256"] == SHA and first["prompt_version"] == "extraction_primary.v7"
    assert first["model_id"] == "eu.extract" and first["units"] == ["Art. 15"]
    # One app.model_calls row per call, with the prompt file that produced it.
    assert [c["prompt_version"] for c in store.model_calls] == ["extraction_primary.v7", "extraction_secondary.v7"]
    assert store.locks == [("src-en", BATCH.key)]


def test_K01_must_1_never_from_memory_FEDIAF_and_AAFCO_are_never_sources(tmp_path):
    m, provider = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    refused = {
        "source_refused": row(id="fediaf", title="FEDIAF Nutritional Guidelines"),
        "source_kind_refused": row(id="guide", kind="guidance"),
        "source_not_stored": row(id="unstored", sha256=None),
        "source_act_mismatch": row(id="other-act", celex="02002L0032-20191128"),
    }
    for reason, r in refused.items():
        (res,) = extract.run([BATCH], Reader([r]), Store(), m)
        assert (res.status, res.reason) == ("failed", reason)
    aafco = row(id="aafco", url="https://www.aafco.org/model-bill")
    assert extract.run([BATCH], Reader([aafco]), Store(), m)[0].reason == "source_refused"
    # A body that is not the stored one (its sha256 differs) is never read as the source.
    (res,) = extract.run([BATCH], Reader(body=EN_767 + b" "), Store(), m)
    assert (res.status, res.reason) == ("failed", "source_hash_mismatch")
    assert provider.calls == []                       # refused before any model saw anything
    # A target pointing at an industry code, or at an act not in content/sources.yaml, is never extracted.
    fediaf_target = targets.Target("X.FEDIAF", "threshold", "composition", "FEDIAF guidelines, table 3", None,
                                   None, ())
    assert extract.run([fediaf_target], Reader(), Store(), m)[0].reason == "source_refused"
    listed = targets.load_targets(WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml", set())
    assert all(t.skip_reason in ("act_not_resolved", *targets.NOT_EXTRACTED.values()) for t in listed)
    # The model sees the stored units only, and a value the stored text does not print is withheld, never stored.
    invented = answer(excerpt="the batch number and the date of manufacture")
    m2, provider2 = models(tmp_path, {("eu.extract", BATCH.key): invented, ("eu.judge", BATCH.key): answer()})
    store = Store()
    (res,) = extract.run([BATCH], Reader(), store, m2)
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}
    user = provider2.calls[0]["user"]
    assert "[Art. 15]\nArticle 15" in user and "Article 16" not in user and "[Annex" not in user
    translated = answer(params={"particular": "partinummer", "conditions": []})
    m3, _ = models(tmp_path, {("eu.extract", BATCH.key): translated, ("eu.judge", BATCH.key): answer()})
    assert extract.run([BATCH], Reader(), Store(), m3)[0].reason == "excerpt_not_in_source"


def test_K02_main_second_extraction_is_independent_and_agreement_is_computed_field_by_field(tmp_path):
    second = {**MOISTURE_14, "params": {**MOISTURE_14["params"], "value": 10, "value_text": "10 %"}}
    m, provider = models(tmp_path, {("eu.extract", MOISTURE.key): MOISTURE_14, ("eu.judge", MOISTURE.key): second})
    store = Store()
    (res,) = extract.run([MOISTURE], Reader(), store, m)
    assert res.status == "stored" and res.agree is False and res.decision == "needs_review"
    assert res.disagreements == ["params.value", "params.value_text"]
    first_call, second_call = provider.calls
    # Independent: a different model class and prompt, the same stored units, and never the first answer.
    assert (first_call["model_id"], second_call["model_id"]) == ("eu.extract", "eu.judge")
    assert first_call["system"] != second_call["system"]
    assert "[Annex I]" in second_call["user"] and second_call["user"] == first_call["user"]
    cand = store.rows[("src-en", MOISTURE.key)]
    assert cand["article"] == "Annex I" and cand["agree"] is False
    fields = cand["second_value"]["fields"]
    assert fields["params.value"] is False and fields["params.operator"] is True and fields["article_ref"] is True
    assert cand["second_value"]["prompt_version"] == "extraction_secondary.v7"
    # An abstaining second key disagrees on `found` and goes to a person.
    m2, _ = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer(found=False)})
    (res,) = extract.run([BATCH], Reader(), Store(), m2)
    assert (res.agree, res.decision) == (False, "needs_review") and "found" in res.disagreements


def test_K02_must_1_nothing_reaches_the_rules_on_extraction_alone(tmp_path):
    m, _ = models(tmp_path, {("eu.extract", MOISTURE.key): MOISTURE_14, ("eu.judge", MOISTURE.key): MOISTURE_14,
                             ("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    store = Store()
    results = extract.run([MOISTURE, BATCH], Reader(), store, m)
    # Full agreement still leaves a candidate for a person: thresholds always to review, never accepted.
    assert {r.target: (r.agree, r.decision) for r in results} == {
        MOISTURE.key: (True, "needs_review"), BATCH.key: (True, "pending")}
    assert all(r["decision"] in ("pending", "needs_review") for r in store.rows.values())
    with pytest.raises(ValueError):
        PgCandidateStore(conn=None).set_second("cand-1", {}, True, "accepted")
    # The extraction code writes candidates only: one insert and one update on ref.rule_candidates, one insert of
    # a candidate term entry, one of its evidence (T-317, insert-only) and one of a candidate structured detector (D-46;
    # never ref.rules, ref.rule_versions, a ruleset, a term or detector decision, and no term, evidence or detector is
    # ever updated), and nothing sets a person's decision.
    src = WORKER_ROOT / "src" / "nutrivo_worker" / "content"
    code = "\n".join(p.read_text() for p in sorted(src.glob("*.py")))
    writes = re.findall(r"(?i)(insert\s+into|update|delete\s+from|truncate)\s+(ref\.\w+|app\.\w+)", code)
    assert sorted((verb.split()[0].lower(), table) for verb, table in writes) == [
        ("insert", "ref.particular_detectors"), ("insert", "ref.rule_candidates"), ("insert", "ref.term_entries"),
        ("insert", "ref.term_evidence"), ("update", "ref.rule_candidates")]
    for forbidden in ("decided_by", "decided_at", "'accepted'", '"accepted"'):
        assert forbidden not in code, forbidden


def test_a_rerun_is_unchanged_and_a_failed_second_key_resumes_there(tmp_path):
    answers = {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()}
    m, provider = models(tmp_path, answers, fail=0)
    store = Store()
    # The second key's provider is down: the first value is kept, the pair fails visibly.
    m.providers[0].models = {"extraction": "eu.extract"}
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert (res.status, res.reason) == ("failed", "model_unavailable")
    cand = store.rows[("src-en", BATCH.key)]
    assert cand["first_value"] and cand["second_value"] is None and cand["agree"] is None
    # Next run: only the second key is called.
    m.providers[0].models = {"extraction": "eu.extract", "judgement": "eu.judge"}
    provider.calls.clear()
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert res.status == "updated" and res.agree is True and [c["model_id"] for c in provider.calls] == ["eu.judge"]
    # And again: nothing to do, no model call, no read of the body.
    provider.calls.clear()
    reader = Reader()
    (res,) = extract.run([BATCH], reader, store, m)
    assert res.status == "unchanged" and provider.calls == [] and reader.reads == 0
    # A decided candidate is never touched.
    cand["decision"], cand["second_value"] = "rejected", None
    assert extract.run([BATCH], Reader(), store, m)[0].status == "unchanged" and provider.calls == []


def test_a_target_with_any_named_unit_missing_is_withheld_whole_and_no_model_is_called(tmp_path):
    m, provider = models(tmp_path, {})
    # Reg. 767/2009 numbers its annexes, so it has no bare "Annex": Art. 17 alone is never extracted from.
    mixed = targets.Target("EU.767.MIXED", "mandatory_particular", "x", "Reg. 767/2009, Art. 17 and Annex", None, ACT,
                           ("Art. 17", "Annex"))
    (res,) = extract.run([mixed], Reader(), Store(), m)
    assert (res.status, res.reason, res.missing_units) == ("withheld", "units_not_in_source", ["Annex"])
    assert res.as_dict()["missing_units"] == ["Annex"] and provider.calls == []


def test_every_pair_ends_in_a_visible_state(tmp_path):
    m, _ = models(tmp_path, {("eu.extract", BATCH.key): answer(found=False)})
    additive = targets.Target("EU.1831.ADDITIVE_AUTHORISED", "additive_condition", "composition",
                              "Reg. 1831/2003 and the EU Register of Feed Additives", None, "32003R1831", ())
    missing_unit = targets.Target("EU.767.NOPE", "mandatory_particular", "x", "Reg. 767/2009, Art. 99", None, ACT,
                                  ("Art. 99",))
    results = extract.run([additive, BATCH, missing_unit], Reader(), Store(), m)
    assert [(r.status, r.reason) for r in results] == [
        ("skipped", "no_units_named"), ("withheld", "not_found"), ("withheld", "units_not_in_source")]
    assert extract.run([BATCH], Reader(rows=[]), Store(), m)[0].reason == "source_not_stored"
    # Dry run: both keys, compared, nothing written.
    m2, _ = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    (res,) = extract.run([BATCH], Reader(), None, m2)
    assert (res.status, res.agree) == ("extracted", True)


def test_each_target_and_source_is_one_langfuse_trace_with_a_generation_per_model_call(tmp_path):
    exporter = InMemorySpanExporter()
    obs.init_langfuse(Settings(langfuse_public_key="pk-lf-content", langfuse_secret_key="sk-lf-content"),
                      span_exporter=exporter)
    try:
        m, _ = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
        extract.run([BATCH], Reader(), Store(), m)
        obs.langfuse().flush()
        spans = exporter.get_finished_spans()
        trace = next(s for s in spans if s.name == f"content:extract:{BATCH.key}:src-en")
        gens = [s for s in spans if s.name in (extract.PRIMARY, extract.SECONDARY)]
        assert len(gens) == 2 and all(g.context.trace_id == trace.context.trace_id for g in gens)
        assert all(g.attributes["langfuse.observation.type"] == "generation" for g in gens)
        assert {g.attributes["langfuse.observation.model.name"] for g in gens} == {"eu.extract", "eu.judge"}
    finally:
        obs.init_langfuse(Settings())


def test_compare_ignores_case_whitespace_and_list_order_but_not_values():
    a = {"found": True, "article_ref": "Art. 15(d)", "params": {"particular": "The  batch", "conditions": ["x", "y"]}}
    b = {"found": True, "article_ref": "art 15 (d)", "params": {"particular": "the batch", "conditions": ["y", "x"]}}
    assert all(extract.compare(a, b).values())
    c = {**b, "params": {"particular": "the lot", "conditions": ["y", "x"]}}
    assert extract.compare(a, c) == {"article_ref": True, "found": True, "params.conditions": True,
                                     "params.particular": False}


def test_K01_must_1_threshold_params_are_read_from_the_excerpt_in_the_texts_own_language(tmp_path):
    """The reviewer's probe: on the Danish text, an excerpt and value_text that are printed ('14 %') do not carry an
    English quantity, a value that is not the printed one, or a param found elsewhere in the units."""
    da = gzip.decompress((TESTS / "recordings" / "eurlex" / "7585be7f2e9f3ae1.body.gz").read_bytes())
    da_row = row(id="src-da", language="da", sha256=hashlib.sha256(da).hexdigest())
    probe = answer(ref="Annex I point 6", excerpt="14 %", params={
        "quantity": "moisture content", "operator": "lt", "value": 41, "value_text": "14 %", "unit": "%",
        "then": "the moisture content of the feed must be stated", "conditions": []})
    m, _ = models(tmp_path, {("eu.extract", MOISTURE.key): probe, ("eu.judge", MOISTURE.key): probe})
    store = Store()
    (res,) = extract.run([MOISTURE], Reader([da_row], body=da), store, m)
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}
    assert extract.unverified_fields("threshold", probe, articles.split_units(da)["Annex I"].text) == [
        "params.quantity", "params.then", "params.value"]
    # In English: every param inside the excerpt, the value one of the numbers its printed text carries.
    assert extract.unverified_fields("threshold", MOISTURE_14, ANNEX_I) == []
    elsewhere = {**MOISTURE_14, "excerpt": "14 % in the case of other feed."}
    assert extract.unverified_fields("threshold", elsewhere, ANNEX_I) == ["params.quantity", "params.then"]
    assert extract.printed_numbers("2,2 % · 1 000 kg · 2.5") >= {2.2, 1000.0, 2.5}


COMPOSITION = targets.Target("EU.767.COMPOSITION", "mandatory_particular", "composition",
                             "Reg. 767/2009, Art. 17(1)(e)", None, ACT, ("Art. 17",))
PRINTED_E = ("a list of the feed materials of which the feed is composed, bearing the heading ‘composition’ and "
             "indicating the name of each feed material")


def test_K01_must_1_a_copy_differing_only_in_quote_style_keeps_the_printed_text_never_the_models(tmp_path):
    straight = PRINTED_E.replace("‘", "'").replace("’", "'")
    copy = answer(ref="Art. 17(1)(e)", excerpt=straight, params={"particular": straight, "conditions": []})
    m, _ = models(tmp_path, {("eu.extract", COMPOSITION.key): copy, ("eu.judge", COMPOSITION.key): copy})
    store = Store()
    (res,) = extract.run([COMPOSITION], Reader(), store, m)
    assert res.status == "stored" and res.agree is True
    cand = store.rows[("src-en", COMPOSITION.key)]
    for value in (cand["first_value"], cand["second_value"]):
        assert value["extraction"]["excerpt"] == PRINTED_E and value["extraction"]["params"]["particular"] == PRINTED_E
        assert value["printed_fields"] == ["excerpt", "params.particular"] and value["verified"] is True
    # Any other difference is not a copy: withheld, nothing written.
    reworded = answer(ref="Art. 17(1)(e)", excerpt=straight.replace("composed", "made"),
                      params={"particular": "the heading 'composition'", "conditions": []})
    m, _ = models(tmp_path, {("eu.extract", COMPOSITION.key): reworded, ("eu.judge", COMPOSITION.key): copy})
    store = Store()
    (res,) = extract.run([COMPOSITION], Reader(), store, m)
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}


def test_as_printed_replaces_only_quote_and_dash_style_inside_the_printed_excerpt():
    text = articles.split_units(EN_767)["Art. 17"].text
    out, recovered = extract.as_printed("mandatory_particular", answer(excerpt=PRINTED_E, params={
        "particular": "bearing the heading 'composition'", "conditions": ["the name of each feed material"]}), text)
    assert out["params"]["particular"] == "bearing the heading ‘composition’" and recovered == ["params.particular"]
    assert out["params"]["conditions"] == ["the name of each feed material"]
    untouched = answer(excerpt="nowhere in the text 'x'")
    assert extract.as_printed("mandatory_particular", untouched, text) == (untouched, [])


def test_incident_325_a_height_band_bounded_in_g_and_cl_is_one_band_per_unit_with_its_inclusive_ends():
    """#325: the schema carries each band's inclusive ends and one unit per band; a line bounded in two units is two
    bands with the same printed line, each verified against it. Synthetic text, not regulatory content."""
    from nutrivo_worker.content.schemas import CharacterHeightExtraction
    text = "Test figures: 4 mm if from 900 g or 90 cl inclusive down to but not including 150 g or 15 cl."
    band = {"text": text, "from_inclusive": False, "to_inclusive": True, "min_height_mm": 4}
    out = answer(ref="Annex I point 3.1", excerpt=text, params={"target": "Test figures", "bands": [
        {**band, "quantity_from": 150, "quantity_to": 900, "quantity_unit": "g"},
        {**band, "quantity_from": 15, "quantity_to": 90, "quantity_unit": "cl"}]})
    CharacterHeightExtraction.model_validate(out)
    assert extract.unverified_fields("character_height", out, text) == []
    with pytest.raises(ValueError):           # the ends are required, never left to a convention
        CharacterHeightExtraction.model_validate({**out, "params": {"target": "Test figures", "bands": [
            {k: v for k, v in out["params"]["bands"][0].items() if k != "to_inclusive"}]}})
    wrong = {**out, "params": {**out["params"], "bands": [{**out["params"]["bands"][1], "quantity_unit": "ml"}]}}
    assert extract.unverified_fields("character_height", wrong, text) == ["params.bands.quantity_unit"]


# ── T-213 · claim_judgement (EU.767.CLAIMS_GENERAL): the printed question and criteria, never examples or confidence ──
CLAIMS = targets.Target("EU.767.CLAIMS_GENERAL", "claim_judgement", "claims_wording",
                        "Reg. 767/2009, Art. 11(1) (no misleading labelling) and Art. 13(3)(a) (no prevention, "
                        "treatment or cure claims, with the exceptions in that paragraph)", None, ACT,
                        ("Art. 11", "Art. 13"))
DA_767 = gzip.decompress((TESTS / "recordings" / "eurlex" / "7585be7f2e9f3ae1.body.gz").read_bytes())


def _after(lines, marker, start=0):
    """The printed text of the paragraph or point numbered `marker` ("1.", "a)"), from line `start` on: the rest of its
    line, or the next line where the number stands alone (the English layout prints "(a)" on its own line)."""
    num = re.compile(rf"^\(?{re.escape(marker)}\s*(.*)$")
    for i in range(start, len(lines)):
        if m := num.match(lines[i]):
            return (m.group(1) or lines[i + 1]), i + 1
    raise ValueError(marker)


def claims_answer(body):
    """An answer built only by slicing the stored text: Art. 11(1)'s lead-in as the question, then Art. 11(1)(a) and
    Art. 13(3)(a) as printed. Test data cut from the recording, in its own language; nothing typed from memory."""
    units = articles.split_units(body)
    a11 = [ln.strip() for ln in units["Art. 11"].text.splitlines()]
    a13 = [ln.strip() for ln in units["Art. 13"].text.splitlines()]
    question, i = _after(a11, "1.")
    point_a, _ = _after(a11, "a)", i)
    _, j = _after(a13, "3.")
    point_13_3_a, _ = _after(a13, "a)", j)
    flat = articles.normalise(units["Art. 11"].text)
    excerpt = flat[flat.index(question):flat.index(point_a) + len(point_a)]
    return answer(ref="Art. 11(1)", excerpt=excerpt,
                  params={"question": question, "criteria": [point_a, point_13_3_a]}), question, point_13_3_a


@pytest.mark.parametrize("lang,body", [("en", EN_767), ("da", DA_767)])
def test_T213_K01_main_claim_judgement_extracts_the_printed_question_and_criteria_from_each_named_article(
        tmp_path, lang, body):
    ans, question, point_13_3_a = claims_answer(body)
    m, provider = models(tmp_path, {("eu.extract", CLAIMS.key): ans, ("eu.judge", CLAIMS.key): ans})
    store = Store()
    src = row(id=f"src-{lang}", language=lang, sha256=hashlib.sha256(body).hexdigest())
    (res,) = extract.run([CLAIMS], Reader(rows=[src], body=body), store, m)
    assert (res.status, res.agree) == ("stored", True)
    # Both named units, and nothing else, were sent to the model.
    assert all("[Art. 11]" in c["user"] and "[Art. 13]" in c["user"] and "[Art. 15]" not in c["user"]
               for c in provider.calls)
    first = store.rows[(src.id, CLAIMS.key)]["first_value"]
    params = first["extraction"]["params"]
    # Art. 13(3)(a) lies outside the excerpt, which cannot span two articles, yet it is printed in the units.
    assert not articles.contains(first["extraction"]["excerpt"], point_13_3_a)
    assert first["verified"] is True and params["question"] == question and point_13_3_a in params["criteria"]
    assert first["units"] == ["Art. 11", "Art. 13"] and first["prompt_version"] == "extraction_primary.v7"


def test_T213_K01_must_1_a_question_or_criterion_not_printed_in_the_stored_text_is_withheld(tmp_path):
    ans, question, _ = claims_answer(EN_767)
    # A criterion in the model's own words (here, one taken from another language version) is not in the text.
    _, _, da_point = claims_answer(DA_767)
    reworded = {**ans, "params": {"question": question, "criteria": [*ans["params"]["criteria"], da_point]}}
    m, _ = models(tmp_path, {("eu.extract", CLAIMS.key): reworded})
    store = Store()
    (res,) = extract.run([CLAIMS], Reader(), store, m)
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}
    # A question from outside the excerpt, and an empty criteria list, are not verified either.
    text = "\n".join(u.text for label, u in articles.split_units(EN_767).items() if label in CLAIMS.units)
    outside = {**ans, "params": {"question": ans["params"]["criteria"][1], "criteria": ans["params"]["criteria"]}}
    assert extract.unverified_fields("claim_judgement", outside, text) == ["params.question"]
    empty = {**ans, "params": {"question": question, "criteria": []}}
    assert extract.unverified_fields("claim_judgement", empty, text) == ["params.criteria"]


def test_T213_K02_must_1_a_claim_candidate_always_goes_to_review_and_never_carries_examples_or_confidence(tmp_path):
    ans, _, _ = claims_answer(EN_767)
    m, _ = models(tmp_path, {("eu.extract", CLAIMS.key): ans, ("eu.judge", CLAIMS.key): ans})
    store = Store()
    (res,) = extract.run([CLAIMS], Reader(), store, m)
    # Full agreement still goes to a person.
    assert (res.agree, res.decision) == (True, "needs_review")
    cand = store.rows[("src-en", CLAIMS.key)]
    # The act prints no labelled examples and no confidence: the schema has no place for either, so the model can
    # never supply them.
    for value in (cand["first_value"], cand["second_value"]):
        assert set(value["extraction"]["params"]) == {"question", "criteria"}
    schema = extract.OUTPUT_SCHEMAS["claim_judgement"].model_json_schema()
    assert set(schema["$defs"]["ClaimJudgement"]["properties"]) == {"question", "criteria"}


def test_T213_an_extracted_claim_rule_without_a_persons_min_confidence_is_never_judged():
    """Params as accepted from an extraction alone (question and criteria) are refused by the harness and the
    evaluator: no judgement without the min_confidence a person sets (T-217, founder decision on #417)."""
    from nutrivo_worker.evals.claims import RuleSpec, RuleSpecInvalid
    ans, _, _ = claims_answer(EN_767)
    with pytest.raises(RuleSpecInvalid, match="min_confidence"):
        RuleSpec.from_params(CLAIMS.key, 1, "accepted", ans["params"])


# ─── A rejected candidate (founder decision of 28 Dec 2026) ─────────────────────────────────────────────────────────

NOTE = "It quotes point (e); the target is point (d)."


def _rejected(store, reason, again, note=None):
    """What app.reject_candidate writes on the newest row."""
    store.rows[("src-en", BATCH.key)].update(decision="rejected", reject_reason=reason, reject_note=note,
                                             extract_again=again)


def test_K02_main_a_wrong_extraction_is_extracted_again_with_the_reviewers_note_until_the_retries_are_spent(tmp_path):
    m, provider = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    store = Store()
    extract.run([BATCH], Reader(), store, m)
    first = store.rows[("src-en", BATCH.key)]
    assert "retries" not in first["first_value"] and NOTE not in provider.calls[-1]["user"]
    for n in (1, 2):
        _rejected(store, "wrong_extraction", True, NOTE)
        provider.calls.clear()
        (res,) = extract.run([BATCH], Reader(), store, m)
        new = store.rows[("src-en", BATCH.key)]
        # A new row, both keys told what the person wrote, and always to a person though the keys agree.
        assert (res.status, res.agree, res.decision) == ("stored", True, "needs_review")
        assert [NOTE in c["user"] and extract.REVIEWER_NOTE in c["user"] for c in provider.calls] == [True, True]
        assert new["first_value"]["retries"] == n
        # The note is never on the new row: an accepted version carries its extractions, which customers can read.
        assert NOTE not in json.dumps([new["first_value"], new["second_value"]])
        assert new["first_value"]["supersedes"] == store.all_rows[-2]["id"] and res.candidate_id == new["id"]
    assert first["decision"] == "rejected" and len(store.all_rows) == 3
    # The database answers false to the third rejection: no model is called, and the run says so every time.
    _rejected(store, "wrong_extraction", False, NOTE)
    provider.calls.clear()
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert (res.status, res.reason, res.decision) == ("withheld", "retries_spent", "rejected")
    assert provider.calls == [] and len(store.all_rows) == 3


def test_K02_main_what_is_not_a_rule_is_never_extracted_again_not_even_as_stale(tmp_path):
    m, provider = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    store = Store()
    extract.run([BATCH], Reader(), store, m)
    _rejected(store, "not_a_rule", False)
    del store.rows[("src-en", BATCH.key)]["first_value"]["extraction"]["params"]["conditions"]     # stale
    provider.calls.clear()
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert (res.status, res.reason) == ("unchanged", "not_a_rule") and provider.calls == []


def test_K02_main_a_retry_whose_second_key_failed_resumes_with_the_same_note(tmp_path):
    m, provider = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()}, fail=0)
    store = Store()
    extract.run([BATCH], Reader(), store, m)
    _rejected(store, "wrong_extraction", True, NOTE)
    m.providers[0].models = {"extraction": "eu.extract"}
    assert extract.run([BATCH], Reader(), store, m)[0].reason == "model_unavailable"
    m.providers[0].models = {"extraction": "eu.extract", "judgement": "eu.judge"}
    provider.calls.clear()
    (res,) = extract.run([BATCH], Reader(), store, m)
    assert (res.status, res.decision) == ("updated", "needs_review")
    assert [(c["model_id"], NOTE in c["user"]) for c in provider.calls] == [("eu.judge", True)]


def test_K02_main_a_stale_row_made_again_never_gives_an_old_note_to_the_second_key_alone(tmp_path):
    m, provider = models(tmp_path, {("eu.extract", BATCH.key): answer(), ("eu.judge", BATCH.key): answer()})
    store = Store()
    extract.run([BATCH], Reader(), store, m)
    _rejected(store, "wrong_extraction", False, NOTE)
    del store.rows[("src-en", BATCH.key)]["first_value"]["extraction"]["params"]["conditions"]     # stale
    m.providers[0].models = {"extraction": "eu.extract"}
    provider.calls.clear()
    assert extract.run([BATCH], Reader(), store, m)[0].reason == "model_unavailable"
    m.providers[0].models = {"extraction": "eu.extract", "judgement": "eu.judge"}
    (res,) = extract.run([BATCH], Reader(), store, m)
    # Both keys read the same inputs: neither is told the note, so their agreement counts as on a first extraction.
    assert (res.status, res.decision) == ("updated", "pending")
    assert [(c["model_id"], NOTE in c["user"]) for c in provider.calls] == [("eu.extract", False), ("eu.judge", False)]
