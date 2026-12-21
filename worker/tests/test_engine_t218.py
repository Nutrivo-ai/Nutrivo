"""T-218 · Structured detectors (D-46, amending D-31; #418). A detector is accepted reference data evaluated by a fixed
matcher of its kind. A match passes the particular with provenance deterministic_rule and the matched text object;
a miss is withheld `not_detected`, never failed; a conditional particular never fails on absence; nothing linked for
the panel's language is withheld `data_missing`, as T-214 (#422) left it.

Every detector, unit, prefix, panel and rule here is synthetic test data ("zq", "SYN", TEST.T218.*): no regulatory
content, never a real unit or label convention."""
import pytest
from psycopg.types.json import Jsonb
from test_check_pg import one, pg_conn

from nutrivo_worker import fixtures_runner as fr
from nutrivo_worker.engine import core, detectors, evaluators
from nutrivo_worker.engine.core import Coverage, Node, Panel, Rule, TextLine, evaluate_check
from nutrivo_worker.engine.detectors import Detector
from nutrivo_worker.handlers.recheck import split_rules

SE = Node("EU-SE", ("sv",), "EU")
COMPLETE = [Coverage(d, "complete", None, None) for d in core.COVERAGE_DOMAINS]
FACTS = {"species": "cat", "life_stage": "adult", "product_class": "complete", "intended_use": None,
         "parnut_status": None, "format": "dry"}
QTY = Detector("test_qty", "quantity_with_unit", {"units": ["zq", "mzq"]}, None, "EU")
LOT = Detector("test_lot", "presence_of_code", {"prefixes": ["SYN"]}, "sv", "EU")
ID = Detector("test_id", "identifier_pattern",
              {"segments": [{"literal": "ω"}, {"letters": [2, 2]}, {"digits": [3, 6]}]}, None, "EU")
DETECTORS = {"test_qty": (QTY,), "test_lot": (LOT,), "test_id": (ID,)}


def _panel(*texts: str, language: str = "sv", pid: str = "p-sv") -> Panel:
    return Panel(0, language, "extracted", None,
                 tuple(TextLine(t, f"{pid}-t{i}", [0, 0, 1, i + 1]) for i, t in enumerate(texts)), pid)


def _rule(detect: dict, key: str = "TEST.T218.MP", **extra) -> Rule:
    return Rule(key, 1, "mandatory_particular", "mandatory_particulars", "EU", "Synthetic particular",
                {"particular": "Synthetic particular", "conditions": [], "detect": detect, **extra}, {"all": []},
                "TEST Art. 9")


def _check(rule: Rule, panel: Panel, *, panels: tuple[Panel, ...] | None = None, dets=DETECTORS, terms=None):
    return evaluate_check(SE, panel, panels or (panel,), [rule], COMPLETE, terms or {}, FACTS, detectors=dets)


# ── A match passes, with its provenance and the matched text object ────────────────────────────────────────────────
@pytest.mark.parametrize("key,text", [("test_qty", "Netto 2,5 zq"), ("test_qty", "750mzq"),
                                      ("test_lot", "SYN: 2345-0911"), ("test_lot", "syn 23/45"),
                                      ("test_id", "ωSE12345")])
def test_D04_must_4_t218_a_detector_match_passes_with_deterministic_rule_and_its_text_object(key, text):
    """[D04.must.4] Provenance on every finding: a detector's match is an info finding, deterministic_rule, pinned."""
    res = _check(_rule({"detector_keys": [key]}), _panel("Synthetic header", text))
    assert res.passed == ["TEST.T218.MP"] and res.withheld == [] and res.label_state == "clear"
    [f] = res.findings
    assert (f["state"], f["provenance"], f["rule_key"], f["text_object_id"]) == \
        ("info", "deterministic_rule", "TEST.T218.MP", "p-sv-t1")
    assert f["bbox_mm"] == [0, 0, 1, 2]


# ── A miss is withheld, never failed ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key,text", [("test_qty", "2,5 kilo"), ("test_qty", "zq 25"), ("test_qty", "25zqs"),
                                      ("test_lot", "SYN number"), ("test_lot", "SYNTH 2345"),
                                      ("test_id", "ωSE12"), ("test_id", "ωS123456")])
def test_D04_must_1_t218_a_detector_miss_is_withheld_not_detected_never_failed(key, text):
    """[D04.must.1] No rule, no verdict: a detector that finds nothing proves nothing."""
    res = _check(_rule({"detector_keys": [key]}), _panel(text))
    assert res.withheld == ["TEST.T218.MP"] and res.applied == [] and res.open_actions == 0
    [f] = res.findings
    assert (f["state"], f["provenance"], f["reason_code"]) == ("not_assessed", "not_assessed", "not_detected")
    assert res.label_state == "not_assessed"


def test_t218_a_miss_with_terms_and_detectors_linked_is_withheld_not_failed():
    res = _check(_rule({"term_keys": ["test_head"], "detector_keys": ["test_lot"]}), _panel("nothing here"),
                 terms={("test_head", "sv", "EU"): ("syntetisk rubrik",)})
    assert res.withheld == ["TEST.T218.MP"] and res.findings[0]["reason_code"] == "not_detected"


def test_t218_a_linked_term_still_passes_alongside_a_detector():
    res = _check(_rule({"term_keys": ["test_head"], "detector_keys": ["test_lot"]}), _panel("syntetisk rubrik"),
                 terms={("test_head", "sv", "EU"): ("syntetisk rubrik",)})
    assert res.passed == ["TEST.T218.MP"] and res.findings == []      # a term match is not a detector's evidence


# ── A quantity passes only when exactly one is printed (founder answer on #418, 15 Dec 2026, relayed) ──────────────
def test_D04_must_1_t218_exactly_one_quantity_passes_with_its_text_object():
    """[D04.must.1] One quantity on the panel: passed, pinned to the text object that prints it."""
    res = _check(_rule({"detector_keys": ["test_qty"]}), _panel("Synthetic header", "Netto 2,5 zq", "Synthetic"))
    assert res.passed == ["TEST.T218.MP"]
    [f] = res.findings
    assert (f["state"], f["provenance"], f["text_object_id"]) == ("info", "deterministic_rule", "p-sv-t1")


@pytest.mark.parametrize("texts", [("Netto 2 zq", "50 zq per dag"),          # a net quantity and a feeding guide
                                   ("2 zq 500 mzq",),                         # two in one text object
                                   ("2 zq", "2 zq")])                          # the same quantity printed twice
def test_D04_must_1_t218_several_quantities_are_withheld_ambiguous_never_passed(texts):
    """[D04.must.1] No rule, no verdict: two or more quantities cannot tell which is the net quantity."""
    res = _check(_rule({"detector_keys": ["test_qty"]}), _panel(*texts))
    assert res.passed == [] and res.withheld == ["TEST.T218.MP"] and res.open_actions == 0
    [f] = res.findings
    assert (f["state"], f["provenance"], f["reason_code"]) == ("not_assessed", "not_assessed", "detector_ambiguous")
    assert res.label_state == "not_assessed"


def test_D04_must_1_t218_no_quantity_is_withheld_not_detected():
    """[D04.must.1] No quantity printed: withheld not_detected, as before."""
    res = _check(_rule({"detector_keys": ["test_qty"]}), _panel("Synthetic header", "no amount"))
    assert res.findings[0]["reason_code"] == "not_detected" and res.passed == []


def test_t218_a_quantity_split_across_lines_counts_once_and_has_no_pin():
    res = _check(_rule({"detector_keys": ["test_qty"]}), _panel("Netto 2", "zq"))
    assert res.passed == ["TEST.T218.MP"] and res.findings[0]["text_object_id"] is None


def test_t218_the_count_is_per_panel_and_other_kinds_are_unchanged():
    a, b = _panel("1 zq", pid="pa"), _panel("2 zq", pid="pb")
    rule = _rule({"detector_keys": ["test_qty"]}, scope="any_panel")
    assert _check(rule, a, panels=(a, b)).passed == ["TEST.T218.MP"]   # one on each panel: each panel passes
    both = _panel("1 zq", "2 zq", pid="pc")
    amb = _check(rule, both, panels=(both, _panel("none", pid="pd")))
    assert amb.findings[0]["reason_code"] == "detector_ambiguous"
    lots = _check(_rule({"detector_keys": ["test_lot"]}), _panel("SYN 1234", "SYN 5678"))
    assert lots.passed == ["TEST.T218.MP"]                              # the guard is for quantities only


# ── Language: a language-bound detector serves only its own panels ─────────────────────────────────────────────────
def test_K03_must_1_t218_a_language_bound_detector_never_serves_another_language():
    """[K03.must.1] Never translated: the Swedish lot detector does not read a Finnish panel."""
    fi = Node("EU-FI", ("fi", "sv"), "EU")
    p = _panel("SYN 2345", language="fi", pid="p-fi")
    res = evaluate_check(fi, p, (p,), [_rule({"detector_keys": ["test_lot"]})], COMPLETE, {}, FACTS,
                         detectors=DETECTORS)
    [f] = res.findings
    assert (f["state"], f["reason_code"]) == ("not_assessed", "data_missing")


def test_D04_must_1_t218_no_accepted_detector_is_withheld_data_missing():
    """[D04.must.1] A linked key with no accepted detector withholds data_missing, as before T-218 (#422)."""
    res = _check(_rule({"detector_keys": ["test_qty"]}), _panel("2 zq"), dets={})
    assert res.findings[0]["reason_code"] == "data_missing" and res.passed == []


# ── A conditional particular never fails on absence ────────────────────────────────────────────────────────────────
def test_t218_a_conditional_term_particular_is_withheld_never_failed():
    rule = _rule({"term_keys": ["test_head"]}, conditions=["synthetic condition"])
    res = _check(rule, _panel("nothing"), terms={("test_head", "sv", "EU"): ("syntetisk rubrik",)})
    assert res.withheld == ["TEST.T218.MP"] and res.open_actions == 0
    assert res.findings[0]["reason_code"] == "data_missing"


def test_t218_an_unconditional_term_particular_still_fails_on_absence():
    res = _check(_rule({"term_keys": ["test_head"]}), _panel("nothing"),
                 terms={("test_head", "sv", "EU"): ("syntetisk rubrik",)})
    assert res.open_actions == 1 and res.label_state == "action"


# ── any_panel ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_t218_any_panel_passes_on_another_panel_and_withholds_a_miss_everywhere():
    a, b = _panel("nothing", pid="pa"), _panel("4 zq", pid="pb")
    rule = _rule({"detector_keys": ["test_qty"]}, scope="any_panel")
    assert _check(rule, a, panels=(a, b)).passed == ["TEST.T218.MP"]
    miss = _check(rule, a, panels=(a, _panel("none", pid="pc")))
    assert miss.findings[0]["reason_code"] == "not_detected" and miss.open_actions == 0


# ── Faults are withheld, never passed ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("bad", [
    Detector("test_bad", "quantity_with_unit", {"units": ["zq"], "regex": "\\d+"}, None, "EU"),
    Detector("test_bad", "identifier_pattern", {"segments": [{"digits": [0, 3]}]}, None, "EU"),
    Detector("test_bad", "identifier_pattern", {"segments": [{"pattern": ".*"}]}, None, "EU"),
    Detector("test_bad", "unknown_kind", {}, None, "EU")])
def test_t218_params_outside_the_kinds_form_are_an_evaluator_error(bad):
    res = _check(_rule({"detector_keys": ["test_bad"]}), _panel("1 zq"), dets={"test_bad": (bad,)})
    assert res.findings[0]["reason_code"] == "evaluator_error" and res.passed == []


def test_t218_malformed_detector_links_are_withheld():
    for detect in ({"detector_keys": []}, {"detector_keys": "test_qty"}, {"detector_keys": ["test_qty"], "x": 1}):
        res = _check(_rule(detect), _panel("2 zq"))
        assert res.findings[0]["reason_code"] == "data_missing", detect


# ── The fixtures runner and the recheck planner ────────────────────────────────────────────────────────────────────
def _fixture(text: str, outcome: str) -> fr.RuleFixture:
    return fr.RuleFixture("f", "TEST.T218.MP", 1, "mandatory_particular", "synthetic", {
        "panel": {"language": "sv", "text_objects": [{"text": text}]},
        "node": {"id": "EU-SE", "languages": ["sv"], "region": "EU"}}, outcome,
        params={"particular": "Synthetic", "detect": {"detector_keys": ["test_qty"]}}, detectors=DETECTORS)


def test_t218_a_fixture_reads_the_accepted_detectors():
    assert evaluators.evaluate_fixture(_fixture("3 zq", "passed")).outcome == "passed"
    miss = evaluators.evaluate_fixture(_fixture("3 kilo", "withheld"))
    assert (miss.outcome, miss.reason) == ("withheld", "not_detected")


def test_t218_recheck_always_evaluates_a_rule_that_links_detectors_again():
    rule = _rule({"detector_keys": ["test_qty"]})
    changed, unchanged = split_rules([rule], {"TEST.T218.MP": 1}, {}, {}, SE)
    assert [r.rule_key for r in changed] == ["TEST.T218.MP"] and unchanged == set()


# ── On Postgres: a released ruleset reads its snapshot, a draft the live accepted set ──────────────────────────────
@pytest.fixture
def conn():
    yield from pg_conn()


def _detector(conn, key, params, source, person, decision="accept"):
    x = Jsonb({"kind": "quantity_with_unit", "params": params})
    row = one(conn, """insert into ref.particular_detectors (detector_key, kind, params, language, source_id,
                         article_ref, excerpt, extraction_a, extraction_b, jurisdiction)
                       values (%s, 'quantity_with_unit', %s, null, %s, 'TEST Art. 9', 'synthetic', %s, %s, 'EU')
                       returning id""", key, Jsonb(params), source, x, x)
    if decision:
        conn.execute("insert into ref.particular_detector_decisions (detector_id, decision, decided_by, jurisdiction)"
                     " values (%s, %s, %s, 'EU')", (row["id"], decision, person))
    return row["id"]


def test_t218_accepted_detectors_released_snapshot_and_draft(conn):
    user = one(conn, "insert into auth.users (id, email) values (gen_random_uuid(), 't218@example.test') returning id")
    person = one(conn, "insert into app.people (user_id, display_name, email) values (%s, 't218', 't218@example.test')"
                       " returning id", user["id"])["id"]
    source = one(conn, """insert into ref.sources (kind, celex, title, url, language, sha256, storage_path)
                          values ('eurlex', 'TEST-T218', 'Synthetic', 'https://example.test', 'sv', 'aa', 'x/aa')
                          returning id""")["id"]
    _detector(conn, "test_t218_before", {"units": ["zq"]}, source, person)
    _detector(conn, "test_t218_pending", {"units": ["zq"]}, source, person, decision=None)
    conn.execute("insert into ref.ruleset_versions (id) values ('2026.95-t218')")
    _detector(conn, "test_t218_after", {"units": ["mzq"]}, source, person)
    released = detectors.accepted(conn, "2026.95-t218")
    assert {k for k in released if k.startswith("test_t218_")} == {"test_t218_before"}
    draft = detectors.accepted(conn, "2026.96-t218-draft")
    assert {k for k in draft if k.startswith("test_t218_")} == {"test_t218_before", "test_t218_after"}
    assert draft["test_t218_after"] == (Detector("test_t218_after", "quantity_with_unit", {"units": ["mzq"]}, None, "EU"),)
