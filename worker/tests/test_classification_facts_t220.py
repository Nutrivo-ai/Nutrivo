"""T-220 · the classification facts the moisture tiers need (#419 Q2): `contains_organic_substances` and
`milk_replacer` are confirmed classification facts and applicability fields. A tier is picked only by a confirmed
fact: unknown or unconfirmed selects no tier and the rule is withheld `data_missing`, never another tier and never
Clear.

Every rule here is synthetic (TEST.T220.*): no regulatory content and no level from the act is written in this file."""
import uuid

import pytest
from psycopg.types.json import Jsonb
from test_check_pg import DOMAINS, checks_of, findings_of, one, pg_conn, request_check, run_job, seed_product
from test_engine_t502 import FACTS, check, line, panel

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker.engine import applicability
from nutrivo_worker.engine.core import Node, Rule
from nutrivo_worker.engine.store import PgCheckStore
from nutrivo_worker.fixtures_draft import applicable_facts

WET = {"test moisture": {"value": 20, "unit": "%"}}


def tier(key, case):
    """A synthetic threshold tier whose case is its applicability, as the accepting person writes it."""
    p = {"quantity": "test moisture", "operator": "gt", "value": 10.0, "unit": "%", "then": "Test moisture stated",
         "conditions": ["Test proviso", "in the case of a test case"], "detect": {"term_keys": ["test_moisture"]}}
    return Rule(key, 1, "threshold", "composition", "EU", "Synthetic tier", p, case, "TEST Annex 6")


NO_ORGANIC = tier("TEST.T220.MINERAL_NO_ORGANIC", {"all": [{"eq": ["product_class", "mineral"]},
                                                          {"eq": ["contains_organic_substances", False]}]})
ORGANIC = tier("TEST.T220.MINERAL_ORGANIC", {"all": [{"eq": ["product_class", "mineral"]},
                                                    {"eq": ["contains_organic_substances", True]}]})
MILK = tier("TEST.T220.MILK", {"eq": ["milk_replacer", True]})
TIERS = [NO_ORGANIC, ORGANIC, MILK]


def facts(**kw):
    return {**FACTS, "product_class": "mineral", "contains_organic_substances": None, "milk_replacer": None,
            "quantities": WET, **kw}


# ─── The engine, on synthetic tiers ───────────────────────────────────────────────────────────────────────────────

def test_D04_must_1_T220_an_unknown_fact_selects_no_tier_and_every_tier_it_decides_is_withheld_data_missing():
    """[D04.must.1] With the facts unknown, the moisture known and the consequence printed, no tier is applied and
    none passes: each tier whose case turns on an unknown fact is withheld `data_missing`, and nothing is Clear."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts())
    assert res.applied == [] and res.passed == []
    assert sorted(res.withheld) == sorted(r.rule_key for r in TIERS)
    assert {f["reason_code"] for f in res.findings} == {"data_missing"}
    assert res.label_state == "not_assessed"


def test_D04_main_T220_a_confirmed_fact_picks_its_own_tier_and_never_another():
    """[D04.main] "No organic substances" confirmed: only that tier is judged, as a plain threshold; the organic tier
    is not applicable, and the milk tier, whose fact is still unknown, stays withheld `data_missing`."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(contains_organic_substances=False))
    assert res.applied == ["TEST.T220.MINERAL_NO_ORGANIC"] and res.passed == ["TEST.T220.MINERAL_NO_ORGANIC"]
    assert res.withheld == ["TEST.T220.MILK"] and res.findings[0]["reason_code"] == "data_missing"
    assert res.label_state == "not_assessed"      # a withheld tier keeps it from Clear
    organic = check(panel("sv", line("Testfukt 20 %")), TIERS,
                    facts=facts(contains_organic_substances=True, milk_replacer=False))
    assert organic.applied == organic.passed == ["TEST.T220.MINERAL_ORGANIC"] and organic.withheld == []
    # The consequence not printed fails the tier that applies, and only that one.
    missing = check(panel("sv", line("Sammansättning")), TIERS,
                    facts=facts(contains_organic_substances=True, milk_replacer=False))
    assert [f["rule_key"] for f in missing.findings] == ["TEST.T220.MINERAL_ORGANIC"]
    assert missing.label_state == "action"


def test_D04_must_3_T220_applied_passed_and_withheld_tiers_are_recorded():
    """[D04.must.3] A milk replacer confirmed with organic substances unknown: the milk tier is applied and passed,
    both mineral tiers are withheld, each with its reason."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts(milk_replacer=True))
    assert (res.applied, res.passed) == (["TEST.T220.MILK"], ["TEST.T220.MILK"])
    assert sorted(res.withheld) == ["TEST.T220.MINERAL_NO_ORGANIC", "TEST.T220.MINERAL_ORGANIC"]


def test_D04_must_4_T220_a_tier_withheld_for_an_unknown_fact_carries_provenance_and_its_rule_key():
    """[D04.must.4] Every withheld tier is a not_assessed finding with provenance not_assessed and its rule key."""
    res = check(panel("sv", line("Testfukt 20 %")), TIERS, facts=facts())
    for f in res.findings:
        assert (f["state"], f["provenance"], f["reason_code"]) == ("not_assessed", "not_assessed", "data_missing")
        assert f["rule_key"] in {r.rule_key for r in TIERS}


def test_D04_must_2_T220_a_tier_picked_by_a_fact_is_judged_only_on_the_printed_language():
    """[D04.must.2] The fact picks the tier; the consequence is still read only on the panel as printed: a panel in
    no language of the node is not judged."""
    res = check(panel("en", line("Test moisture 20 %")), [NO_ORGANIC], facts=facts(contains_organic_substances=False))
    assert res.applied == [] and res.passed == [] and res.label_state == "not_assessed"


def test_D04_must_1_T220_false_is_a_fact_and_only_null_or_an_empty_value_is_unknown():
    """[D04.must.1] `false` is a confirmed answer ("containing no organic substances"); `None` is unknown."""
    p = {"eq": ["contains_organic_substances", False]}
    assert applicability.evaluate(p, {"contains_organic_substances": False}) is True
    assert applicability.evaluate(p, {"contains_organic_substances": True}) is False
    assert applicability.evaluate(p, {"contains_organic_substances": None}) == applicability.UNKNOWN
    assert applicability.evaluate(p, {}) == applicability.UNKNOWN
    assert applicability.evaluate({"has": "milk_replacer"}, {"milk_replacer": False}) is True
    # milk_product_content is not a predicate field until a numeric comparison is decided (#429 Q1).
    with pytest.raises(applicability.InvalidPredicate):
        applicability.evaluate({"eq": ["milk_product_content", 40]}, {"milk_product_content": 40})


@pytest.mark.parametrize("predicate", [
    {"eq": ["milk_replacer", "true"]}, {"eq": ["milk_replacer", 1]}, {"eq": ["contains_organic_substances", 0]},
    {"eq": ["milk_replacer", None]}, {"in": ["milk_replacer", ["true"]]}, {"in": ["milk_replacer", [True, 1]]},
    {"not": {"eq": ["milk_replacer", "true"]}}])
def test_D04_must_1_T220_a_yes_no_fact_compared_with_anything_but_a_boolean_is_withheld_never_false(predicate):
    """[D04.must.1] "true" or 1 is not the language (as private.valid_applicability): the rule is withheld
    `evaluator_error` whether or not the fact is known, never silently not applicable, and never applicable under
    `not` (review of #552)."""
    for known in (None, True, False):
        with pytest.raises(applicability.InvalidPredicate):
            applicability.evaluate(predicate, {"milk_replacer": known, "contains_organic_substances": known})
    rule = tier("TEST.T220.BAD", predicate)
    res = check(panel("sv", line("Testfukt 20 %")), [rule], facts=facts(milk_replacer=True))
    assert res.withheld == ["TEST.T220.BAD"] and res.findings[0]["reason_code"] == "evaluator_error"
    assert res.label_state == "not_assessed"
    assert applicability.evaluate({"in": ["milk_replacer", [True, False]]}, {"milk_replacer": False}) is True


def test_T220_fixture_drafting_fills_a_yes_no_fact_with_the_value_the_case_names():
    """A tier's fixtures are drafted with the fewest facts its case names, `false` included."""
    node = Node("EU-SE", ("sv",), "EU")
    assert applicable_facts(NO_ORGANIC.applicability, node, "sv") == {
        "contains_organic_substances": False, "product_class": "mineral"}
    assert applicable_facts(MILK.applicability, node, "sv") == {"milk_replacer": True}


# ─── The store and a real check, on the local stack ───────────────────────────────────────────────────────────────

@pytest.fixture
def conn():
    yield from pg_conn()


def classify(conn, s, *, confirmed, **fact_values):
    cols = ", ".join(fact_values)
    vals = ", ".join(["%s"] * len(fact_values))
    return str(one(conn, f"""insert into app.classifications (workspace_id, product_id, species, life_stage,
                               product_class, citation, provenance, confirmed_by, confirmed_at, created_at
                               {', ' + cols if cols else ''})
                             values (%s, %s, 'cat', 'adult', 'complete', 'test', 'person', %s,
                                     case when %s then now() end, clock_timestamp() {', ' + vals if vals else ''})
                             returning id""",
                   s["ws"], s["product"], s["person"], confirmed, *fact_values.values())["id"])


def seed_milk_ruleset(conn, rv, person):
    """A released synthetic ruleset: one Swedish particular that applies only to a confirmed milk replacer."""
    conn.execute("insert into ref.ruleset_versions (id, notes) values (%s, 'T-220 synthetic test ruleset')", (rv,))
    conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values ('TEST.T220.MILK_PART',"
                 " 'mandatory_particular', 'composition', 'EU', 'Synthetic test rule') on conflict do nothing")
    conn.execute("insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref,"
                 " source_excerpt, accepted_by, accepted_at) values ('TEST.T220.MILK_PART', 1, 'accepted', %s, %s,"
                 " 'TEST Annex 6', 'synthetic', %s, now()) on conflict do nothing",
                 (Jsonb({"particular": "Test moisture", "detect": {"term_keys": ["test_moisture_t220"]}}),
                  Jsonb({"eq": ["milk_replacer", True]}), person))
    conn.execute("insert into ref.ruleset_members (ruleset_version, rule_key, version)"
                 " values (%s, 'TEST.T220.MILK_PART', 1)", (rv,))
    conn.execute("insert into ref.term_entries (term_key, language, term, kind, article_ref, status, ruleset_version, jurisdiction)"
                 " values ('test_moisture_t220', 'sv', 'Testfukt', 'heading', 'TEST', 'accepted', %s, 'EU')", (rv,))
    for d in DOMAINS:
        conn.execute("insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded)"
                     " values (%s, 'EU-SE', %s, 'complete', 1)", (rv, d))


def test_D03_must_1_T220_the_store_reads_the_facts_only_from_a_confirmed_classification(conn):
    """[D03.must.1] The facts reach the rules only once a person confirmed them; an unconfirmed row is missing."""
    s = seed_product(conn, classified=False)
    store = PgCheckStore(conn)
    suggested = classify(conn, s, confirmed=False, contains_organic_substances=False, milk_replacer=True)
    f = store.facts(s["product"], suggested)
    assert f["contains_organic_substances"] is None and f["milk_replacer"] is None
    confirmed = classify(conn, s, confirmed=True, contains_organic_substances=False, milk_replacer=True)
    f = store.facts(s["product"], confirmed)
    assert f["contains_organic_substances"] is False and f["milk_replacer"] is True
    assert "milk_product_content" not in f          # not read until #429 Q1 is decided


@pytest.mark.parametrize(("confirmed", "milk_replacer", "expected"), [
    (True, None, "withheld"), (False, True, "withheld"), (True, True, "applied"), (True, False, "not_applicable")])
def test_D04_main_T220_a_real_check_picks_a_rule_by_a_confirmed_fact_only(conn, confirmed, milk_replacer, expected):
    """[D04.main] End to end: request_check, the check job and app.checks. A rule whose case is a milk replacer is
    applied only when a person confirmed it; unknown or unconfirmed withholds it `data_missing`, never Clear."""
    s = seed_product(conn, sv_texts=("Testfukt 6 %",), classified=False)
    classify(conn, s, confirmed=confirmed, milk_replacer=milk_replacer)
    rv = f"T220-{uuid.uuid4().hex[:6]}"
    seed_milk_ruleset(conn, rv, s["person"])
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    if expected == "applied":
        assert sv["passed_rule_keys"] == ["TEST.T220.MILK_PART"] and sv["label_state"] == "clear"
    elif expected == "withheld":
        assert sv["withheld_rule_keys"] == ["TEST.T220.MILK_PART"] and sv["label_state"] == "not_assessed"
        [f] = [f for f in findings_of(conn, job_id) if f["language"] == "sv"]
        assert (f["reason_code"], f["provenance"], f["rule_key"]) == ("data_missing", "not_assessed",
                                                                      "TEST.T220.MILK_PART")
    else:
        assert sv["applied_rule_keys"] == [] and sv["withheld_rule_keys"] == []
        assert sv["label_state"] == "not_assessed"            # nothing applied is never clear
