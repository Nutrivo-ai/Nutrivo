"""T-225 · the milk moisture tier's case (D-47 item 1, #605): `milk_product_content_exceeding` ("compound feed with a
milk-product content exceeding …", Reg. 767/2009 Annex I point 6) is a confirmed yes/no classification fact and an
applicability field. With `milk_replacer` it states the milk tier; with both `false` the other-feed tier can exclude it.
Unknown, unconfirmed or Not determined selects no tier and the rule is withheld `data_missing`, never another tier and
never Clear. The numeric `milk_product_content` stays outside the predicate fields (no numeric comparison).

Every rule here is synthetic (TEST.T225.*): no regulatory content and no level from the act is written in this file."""
import uuid

import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_check_pg import DOMAINS, checks_of, findings_of, one, pg_conn, request_check, run_job, seed_product
from test_classification_facts_t220 import classify, tier
from test_engine_t502 import FACTS, check, line, panel

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker.engine import applicability
from nutrivo_worker.engine.core import Node
from nutrivo_worker.engine.store import PgCheckStore
from nutrivo_worker.fixtures_draft import applicable_facts

WET = {"test moisture": {"value": 20, "unit": "%"}}
FIELD = "milk_product_content_exceeding"

MILK = tier("TEST.T225.MILK", {"any": [{"eq": ["milk_replacer", True]}, {"eq": [FIELD, True]}]})
OTHER = tier("TEST.T225.OTHER", {"all": [{"not": {"eq": ["product_class", "mineral"]}},
                                         {"eq": ["milk_replacer", False]}, {"eq": [FIELD, False]}]})
TIERS = [MILK, OTHER]


def facts(**kw):
    return {**FACTS, "product_class": "complementary", "milk_replacer": None, FIELD: None, "quantities": WET, **kw}


# ─── The engine, on synthetic tiers ───────────────────────────────────────────────────────────────────────────────

def test_D04_must_1_T225_an_unknown_fact_selects_no_tier_and_both_tiers_are_withheld_data_missing():
    """[D04.must.1] Not a milk replacer, and the milk-product fact unknown: neither the milk tier nor the other-feed
    tier is applied; both are withheld `data_missing`, and nothing is Clear."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=False))
    assert res.applied == [] and res.passed == []
    assert sorted(res.withheld) == ["TEST.T225.MILK", "TEST.T225.OTHER"]
    assert {f["reason_code"] for f in res.findings} == {"data_missing"}
    assert res.label_state == "not_assessed"


def test_D04_main_T225_a_confirmed_fact_picks_the_milk_tier_or_the_other_feed_tier_and_never_both():
    """[D04.main] `true` picks the milk tier only; `false` (and not a milk replacer) picks the other-feed tier only."""
    milk = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=False, **{FIELD: True}))
    assert milk.applied == milk.passed == ["TEST.T225.MILK"] and milk.withheld == []
    other = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=False, **{FIELD: False}))
    assert other.applied == other.passed == ["TEST.T225.OTHER"] and other.withheld == []
    # The consequence not printed fails the tier that applies, and only that one.
    missing = check(panel("sv", line("Sammansättning")), TIERS, facts=facts(milk_replacer=False, **{FIELD: True}))
    assert [f["rule_key"] for f in missing.findings] == ["TEST.T225.MILK"] and missing.label_state == "action"


def test_D04_must_3_T225_a_milk_replacer_picks_the_milk_tier_with_the_milk_product_fact_unknown():
    """[D04.must.3] A milk replacer confirmed: the milk tier is applied and passed although the milk-product fact is
    unknown (`any` is true once one part is), and the other-feed tier is recorded as not applicable, not withheld."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=True))
    assert (res.applied, res.passed, res.withheld) == (["TEST.T225.MILK"], ["TEST.T225.MILK"], [])


def test_D04_must_4_T225_a_tier_withheld_for_the_unknown_fact_carries_provenance_and_its_rule_key():
    """[D04.must.4] Every withheld tier is a not_assessed finding with provenance not_assessed and its rule key."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=False))
    for f in res.findings:
        assert (f["state"], f["provenance"], f["reason_code"]) == ("not_assessed", "not_assessed", "data_missing")
        assert f["rule_key"] in {r.rule_key for r in TIERS}


def test_D04_must_2_T225_a_tier_picked_by_the_fact_is_judged_only_on_the_printed_language():
    """[D04.must.2] The fact picks the tier; the consequence is read only on a panel in a language of the node."""
    res = check(panel("en", line("Test moisture 20 %")), [MILK], facts=facts(**{FIELD: True}))
    assert res.applied == [] and res.passed == [] and res.label_state == "not_assessed"


def test_D04_must_1_T225_false_is_a_fact_and_milk_product_content_is_not_a_field():
    """[D04.must.1] `false` is a confirmed answer, `None` unknown; the numeric content is never compared (D-47)."""
    p = {"eq": [FIELD, False]}
    assert applicability.evaluate(p, {FIELD: False}) is True
    assert applicability.evaluate(p, {FIELD: True}) is False
    assert applicability.evaluate(p, {FIELD: None}) == applicability.UNKNOWN
    assert applicability.evaluate(p, {}) == applicability.UNKNOWN
    assert applicability.evaluate({"has": FIELD}, {FIELD: False}) is True
    for bad in ({"eq": ["milk_product_content", 40]}, {"has": "milk_product_content"}):
        with pytest.raises(applicability.InvalidPredicate):
            applicability.evaluate(bad, {"milk_product_content": 40})


@pytest.mark.parametrize("predicate", [
    {"eq": [FIELD, "true"]}, {"eq": [FIELD, 1]}, {"eq": [FIELD, None]}, {"in": [FIELD, ["false"]]},
    {"in": [FIELD, [True, 0]]}, {"not": {"eq": [FIELD, "true"]}}])
def test_D04_must_1_T225_the_fact_compared_with_anything_but_a_boolean_is_withheld_never_false(predicate):
    """[D04.must.1] As private.valid_applicability: withheld `evaluator_error`, never silently (not) applicable."""
    for known in (None, True, False):
        with pytest.raises(applicability.InvalidPredicate):
            applicability.evaluate(predicate, {FIELD: known})
    res = check(panel("sv", line("Testfukt 20 %")), [tier("TEST.T225.BAD", predicate)], facts=facts(**{FIELD: True}))
    assert res.withheld == ["TEST.T225.BAD"] and res.findings[0]["reason_code"] == "evaluator_error"
    assert res.label_state == "not_assessed"


def test_T225_fixture_drafting_fills_the_fact_with_the_value_the_case_names():
    """A tier's fixtures are drafted with the fewest facts its case names, `false` included. The other-feed tier names
    no product class it applies to (only `not mineral`), so none is drafted: a field is never filled with a guess."""
    node = Node("EU-SE", ("sv",), "EU")
    assert applicable_facts(MILK.applicability, node, "sv") == {"milk_replacer": True}
    assert applicable_facts({"eq": [FIELD, True]}, node, "sv") == {FIELD: True}
    assert applicable_facts({"all": [{"eq": ["milk_replacer", False]}, {"eq": [FIELD, False]}]}, node, "sv") == {
        "milk_replacer": False, FIELD: False}
    assert applicable_facts(OTHER.applicability, node, "sv") is None


# ─── The store and a real check, on the local stack ───────────────────────────────────────────────────────────────

@pytest.fixture
def conn():
    yield from pg_conn()


def seed_milk_ruleset(conn, rv, person):
    """A released synthetic ruleset: one Swedish particular that applies only to confirmed milk-product content."""
    conn.execute("insert into ref.ruleset_versions (id, notes) values (%s, 'T-225 synthetic test ruleset')", (rv,))
    conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values ('TEST.T225.MILK_PART',"
                 " 'mandatory_particular', 'composition', 'EU', 'Synthetic test rule') on conflict do nothing")
    conn.execute("insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref,"
                 " source_excerpt, accepted_by, accepted_at) values ('TEST.T225.MILK_PART', 1, 'accepted', %s, %s,"
                 " 'TEST Annex 6', 'synthetic', %s, now()) on conflict do nothing",
                 (Jsonb({"particular": "Test moisture", "detect": {"term_keys": ["test_moisture_t225"]}}),
                  Jsonb({"eq": [FIELD, True]}), person))
    conn.execute("insert into ref.ruleset_members (ruleset_version, rule_key, version)"
                 " values (%s, 'TEST.T225.MILK_PART', 1)", (rv,))
    conn.execute("insert into ref.term_entries (term_key, language, term, kind, article_ref, status, ruleset_version, jurisdiction)"
                 " values ('test_moisture_t225', 'sv', 'Testfukt', 'heading', 'TEST', 'accepted', %s, 'EU')", (rv,))
    for d in DOMAINS:
        conn.execute("insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded)"
                     " values (%s, 'EU-SE', %s, 'complete', 1)", (rv, d))


def test_D03_must_1_T225_the_store_reads_the_fact_only_from_a_confirmed_classification(conn):
    """[D03.must.1] The fact reaches the rules only once a person confirmed it; an unconfirmed row is missing."""
    s = seed_product(conn, classified=False)
    store = PgCheckStore(conn)
    suggested = classify(conn, s, confirmed=False, **{FIELD: True})
    assert store.facts(s["product"], suggested)[FIELD] is None
    confirmed = classify(conn, s, confirmed=True, **{FIELD: False}, milk_product_content=55)
    f = store.facts(s["product"], confirmed)
    assert f[FIELD] is False
    assert "milk_product_content" not in f          # stored, never read as a predicate fact (D-47 item 1)


@pytest.mark.parametrize(("confirmed", "value", "expected"), [
    (True, None, "withheld"), (False, True, "withheld"), (True, True, "applied"), (True, False, "not_applicable")])
def test_D04_main_T225_a_real_check_picks_a_rule_by_the_confirmed_fact_only(conn, confirmed, value, expected):
    """[D04.main] End to end: request_check, the check job and app.checks. A rule whose case is the milk-product fact
    is applied only when a person confirmed it; unknown or unconfirmed withholds it `data_missing`, never Clear."""
    s = seed_product(conn, sv_texts=("Testfukt 6 %",), classified=False)
    classify(conn, s, confirmed=confirmed, **{FIELD: value})
    rv = f"T225-{uuid.uuid4().hex[:6]}"
    seed_milk_ruleset(conn, rv, s["person"])
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    if expected == "applied":
        assert sv["passed_rule_keys"] == ["TEST.T225.MILK_PART"] and sv["label_state"] == "clear"
    elif expected == "withheld":
        assert sv["withheld_rule_keys"] == ["TEST.T225.MILK_PART"] and sv["label_state"] == "not_assessed"
        [f] = [f for f in findings_of(conn, job_id) if f["language"] == "sv"]
        assert (f["reason_code"], f["provenance"], f["rule_key"]) == ("data_missing", "not_assessed",
                                                                      "TEST.T225.MILK_PART")
    else:
        assert sv["applied_rule_keys"] == [] and sv["withheld_rule_keys"] == []
        assert sv["label_state"] == "not_assessed"            # nothing applied is never clear


def test_D04_fail_1_T225_a_confirmed_fact_never_gets_round_a_missing_release(conn):
    """[D04.fail.1] With the fact confirmed but no ruleset released, app.request_check still raises P0003."""
    s = seed_product(conn, classified=False)
    classify(conn, s, confirmed=True, **{FIELD: True})
    conn.execute("savepoint no_ruleset")
    conn.execute("set local session_replication_role = replica")   # rolled back below; as test_check_pg
    conn.execute("delete from ref.ruleset_versions")
    conn.execute("set local session_replication_role = origin")
    with pytest.raises(psycopg.Error) as exc:
        request_check(conn, s)
    assert exc.value.sqlstate == "P0003"
    conn.execute("rollback to savepoint no_ruleset")
    assert one(conn, "select count(*)::int as n from ref.ruleset_versions")["n"] > 0
