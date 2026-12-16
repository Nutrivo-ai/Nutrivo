"""T-227 (#209 Q4 and Q5, decided 7 Nov 2026; D-47): claim_judgement fixtures judged on recorded cassettes in the
fixtures runner, and a cap of model calls per check job.

A scripted fake model records cassettes into a temporary directory; the runner then replays them through
`nutrivo_worker.models` in replay mode. Nothing reaches the network or a real model. Rules, claims and criteria are
synthetic test data (TEST.T503.*), never regulatory content."""
import uuid

import pytest
from fakes import FakeStore
from test_check_claims_pg import KEY as PG_KEY
from test_check_claims_pg import RecordingContext, S, seed_claim_ruleset
from test_check_pg import checks_of, findings_of, one, pg_conn, request_check, seed_product
from test_engine_t503 import COMPLETE, FACTS, KEY, PARAMS, PASSED_SV, SE, ScriptedModel, answer, models_for, panel, rule

from nutrivo_worker import fixtures_runner as fr
from nutrivo_worker.config import WORKER_ROOT, Settings
from nutrivo_worker.db import PgStore
from nutrivo_worker.engine import claims, evaluators
from nutrivo_worker.engine.claims import (
    MAX_MODEL_CALLS_PER_CHECK_JOB,
    MODEL_BUDGET_EXCEEDED,
    ModelBudget,
    StaticThresholdRecords,
)
from nutrivo_worker.engine.core import Node, evaluate_check
from nutrivo_worker.engine.store import PgCheckStore
from nutrivo_worker.handlers import check as check_handler
from nutrivo_worker.jobs import Job
from nutrivo_worker.models import Models

RULESET = "T227-draft"
DK = Node("EU-DK", ("sv",), "EU")     # a second market printing the same language: the same strings, judged once


# ─── Q4: the fixtures runner replays recorded claim_judgement cassettes ────────────────────────────────────────────

def claim_fixture(name, texts, outcome, expected=None, params=None):
    return fr.RuleFixture(
        id=name, rule_key=KEY, version=1, shape="claim_judgement", name=name,
        input={"panel": {"language": "sv", "text_objects": [{"text": t, "id": f"t{i}"} for i, t in enumerate(texts)]},
               "node": {"id": "EU-SE", "languages": ["sv"], "region": "EU"}, "classification": FACTS},
        expected_outcome=outcome, expected=expected, params=PARAMS if params is None else params)


class Store:
    def __init__(self, fixtures):
        self._fixtures = list(fixtures)

    def members(self, ruleset_version):
        return [fr.Member(KEY, 1, "claim_judgement")]

    def fixtures(self, ruleset_version):
        return self._fixtures


def settings(cassettes, mode):
    return Settings(models_mode=mode, prompts_dir=WORKER_ROOT / "prompts", cassette_dir=cassettes)


def record(cassettes, fixture, script):
    """What a person does on dev with MODELS_MODE=record: the fixture judged once, each answer kept as a cassette."""
    model = ScriptedModel(script)
    recorder = Models(settings(cassettes, "record"), [model])
    evaluators.claim_fixture_evaluator(recorder)(fixture)
    return model


class NoNetwork:
    name = "bedrock"

    def model_for(self, model_class):
        return "eu.judge"

    def complete(self, *args, **kwargs):
        raise AssertionError("a fixture run never calls a live model")


def replaying(cassettes):
    return evaluators.claim_fixture_evaluator(Models(settings(cassettes, "replay"), [NoNetwork()]))


def run(fixtures, cassettes, tmp_path):
    return fr.run(Store(fixtures), RULESET, golden_dir=tmp_path / "no-golden",
                  evaluators={"claim_judgement": replaying(cassettes)})


def test_K05_main_T227_a_claim_rule_passes_the_fixture_run_on_recorded_judgements(tmp_path):
    cassettes = tmp_path / "cassettes"
    failing = claim_fixture("prohibited claim", ["Grön testkula"], "failed",
                            {"findings": [{"rule_key": KEY}]})
    passing = claim_fixture("permitted claim", ["Testkula"], "passed")
    record(cassettes, failing, {"Grön testkula": answer("prohibited", 0.9)})
    record(cassettes, passing, {"Testkula": answer("permitted", 0.9)})
    assert sorted(p.parent.name for p in cassettes.rglob("*.json")) == ["claim_judgement"] * 2

    report = run([failing, passing], cassettes, tmp_path)
    assert [(r.item, r.result) for r in report.results] == [("prohibited claim", "matched"),
                                                            ("permitted claim", "matched")]
    assert report.results[0].actual["findings"] == [{"rule_key": KEY, "state": "action",
                                                     "provenance": "model_judgement"}]
    assert report.rule_fixtures_ran == 2 and report.passed


def test_K05_must_1_T227_a_claim_fixture_with_no_cassette_stays_evaluator_missing_and_blocks_release(tmp_path):
    cassettes = tmp_path / "cassettes"
    recorded = claim_fixture("recorded", ["Testkula"], "passed")
    record(cassettes, recorded, {"Testkula": answer("permitted", 0.9)})
    unrecorded = claim_fixture("unrecorded", ["Grön testkula"], "failed", {"findings": [{"rule_key": KEY}]})

    report = run([recorded, unrecorded], cassettes, tmp_path)
    by_item = {r.item: r for r in report.results}
    assert by_item["recorded"].result == "matched"
    assert (by_item["unrecorded"].result, by_item["unrecorded"].reason) == ("withheld", fr.EVALUATOR_MISSING)
    assert by_item["unrecorded"].actual is None   # a runner-level withhold: nothing judged it
    assert not report.passed                     # P0039: the release gate needs a passing run


def test_K05_must_1_T227_a_fixture_expecting_evaluator_missing_never_matches_without_a_cassette(tmp_path):
    f = claim_fixture("expects the gap", ["Testkula"], "withheld", {"reason": fr.EVALUATOR_MISSING})
    report = run([f], tmp_path / "cassettes", tmp_path)
    assert [(r.result, r.reason) for r in report.results] == [("withheld", fr.EVALUATOR_MISSING)]
    assert report.rule_fixtures_ran == 0 and not report.passed


def test_K05_must_1_T227_one_missing_cassette_withholds_the_whole_fixture(tmp_path):
    cassettes = tmp_path / "cassettes"
    two = claim_fixture("two strings", ["Testkula", "Rund testkula"], "passed")
    record(cassettes, claim_fixture("one string", ["Testkula"], "passed"), {"Testkula": answer("permitted")})
    [r] = run([two], cassettes, tmp_path).results
    assert (r.result, r.reason) == ("withheld", fr.EVALUATOR_MISSING)


def test_K05_must_1_T227_a_recorded_abstention_or_low_confidence_is_never_a_pass(tmp_path):
    cassettes = tmp_path / "cassettes"
    low = claim_fixture("low confidence", ["Testkula"], "passed")
    record(cassettes, low, {"Testkula": answer("permitted", 0.5)})       # below the person's min_confidence 0.7
    [r] = run([low], cassettes, tmp_path).results
    assert r.result == "differed" and r.actual["outcome"] == "withheld" and r.actual["reason"] == "model_abstained"

    withheld = claim_fixture("expects the abstention", ["Testkula"], "withheld", {"reason": "model_abstained"})
    [r] = run([withheld], cassettes, tmp_path).results
    assert r.result == "matched"


def test_K05_must_1_T227_without_a_persons_examples_no_cassette_is_read_and_it_stays_withheld(tmp_path):
    f = claim_fixture("no examples", ["Testkula"], "passed", params={**PARAMS, "examples": []})
    [r] = run([f], tmp_path / "cassettes", tmp_path).results
    assert r.result == "differed" and r.actual["reason"] == claims.CLAIM_NOT_EVALUATED


def test_D04_must_2_T227_a_replayed_fixture_is_judged_on_its_printed_language_string(tmp_path):
    cassettes = tmp_path / "cassettes"
    f = claim_fixture("swedish", ["Grön testkula"], "failed", {"findings": [{"rule_key": KEY}]})
    model = record(cassettes, f, {"Grön testkula": answer("prohibited")})
    assert model.calls == [{"claim": "Grön testkula", "lang": "sv"}]
    assert run([f], cassettes, tmp_path).results[0].result == "matched"


def test_T227_the_runner_replays_whatever_models_mode_says_except_record(tmp_path):
    for mode, want in (("live", "replay"), ("replay", "replay"), ("record", "record")):
        assert evaluators.replay_models(settings(tmp_path, mode)).settings.models_mode == want


def test_T227_claim_judgement_is_registered_in_the_fixtures_runner():
    assert fr.EVALUATORS["claim_judgement"] is evaluators.evaluate_claim_fixture


# ─── Q5: at most 200 model calls per check job, after de-duplication ───────────────────────────────────────────────

def judge(tmp_path, model, budget, *panels_by_node):
    out = []
    cache: dict = {}
    for node, p in panels_by_node:
        out.append(evaluate_check(node, p, (p,), [rule()], COMPLETE, {}, FACTS, models=models_for(tmp_path, model),
                                  workspace_id="ws", model_store=FakeStore(), claim_thresholds=PASSED_SV,
                                  judgement_cache=cache, model_budget=budget))
    return out


@pytest.fixture
def warnings(monkeypatch):
    sent = []
    monkeypatch.setattr(claims.sentry_sdk, "capture_message", lambda msg, level=None: sent.append((level, msg)))
    return sent


def test_D04_main_T227_the_cap_is_200_calls_per_job_counted_after_de_duplication(tmp_path, warnings):
    assert MAX_MODEL_CALLS_PER_CHECK_JOB == 200 and ModelBudget().limit == 200
    model = ScriptedModel({"Testkula": answer("permitted"), "Rund testkula": answer("permitted")})
    budget = ModelBudget(limit=2)
    p = panel("sv", "Testkula", "Rund testkula", "Testkula")
    res = judge(tmp_path, model, budget, (SE, p), (DK, p))
    assert [r.label_state for r in res] == ["clear", "clear"]   # the same strings in a second market cost nothing
    assert len(model.calls) == 2 and (budget.used, budget.refused) == (2, 0) and warnings == []


def test_D04_must_3_T227_past_the_cap_a_claim_is_withheld_model_budget_exceeded_without_a_call(tmp_path, warnings):
    model = ScriptedModel({"Testkula": answer("permitted"), "Rund testkula": answer("permitted")})
    budget = ModelBudget(limit=1)
    [res] = judge(tmp_path, model, budget, (SE, panel("sv", "Testkula", "Rund testkula")))
    assert model.calls == [{"claim": "Testkula", "lang": "sv"}]
    assert res.withheld == [KEY] and res.applied == [] and res.passed == []
    [f] = res.findings
    assert f["reason_code"] == MODEL_BUDGET_EXCEEDED and f["model_call_id"] is None


def test_D04_must_1_T227_a_claim_past_the_cap_is_never_clear(tmp_path, warnings):
    model = ScriptedModel({"Testkula": answer("permitted")})
    [res] = judge(tmp_path, model, ModelBudget(limit=0), (SE, panel("sv", "Testkula")))
    assert res.label_state == "not_assessed" and model.calls == []


def test_D04_must_4_T227_a_budget_withhold_carries_its_rule_key_and_provenance(tmp_path, warnings):
    [res] = judge(tmp_path, ScriptedModel(), ModelBudget(limit=0), (SE, panel("sv", "Testkula")))
    [f] = res.findings
    assert (f["rule_key"], f["rule_version"], f["state"], f["provenance"]) == (KEY, 1, "not_assessed",
                                                                                "not_assessed")
    assert f["citation"] == "TEST Art. 3"


def test_D04_must_3_T227_a_failure_judged_within_the_cap_still_fails_the_rule(tmp_path, warnings):
    model = ScriptedModel({"Grön testkula": answer("prohibited", 0.9)})
    budget = ModelBudget(limit=1)
    p = panel("sv", "Testkula", "Grön testkula")
    [first] = judge(tmp_path, ScriptedModel({"Testkula": answer("permitted")}), budget, (SE, p))
    assert first.findings[0]["reason_code"] == MODEL_BUDGET_EXCEEDED
    [failing] = judge(tmp_path, model, ModelBudget(limit=1), (SE, panel("sv", "Grön testkula", "Testkula")))
    assert failing.label_state == "action" and failing.findings[0]["provenance"] == "model_judgement"


def test_D04_must_3_T227_the_job_sends_one_sentry_warning_with_no_printed_text(tmp_path, warnings):
    model = ScriptedModel()
    judge(tmp_path, model, ModelBudget(limit=0), (SE, panel("sv", "Testkula", "Rund testkula")),
          (DK, panel("sv", "Blå testkula")))
    assert len(warnings) == 1
    level, msg = warnings[0]
    assert level == "warning" and MODEL_BUDGET_EXCEEDED in msg and "testkula" not in msg.casefold()


def test_D04_fail_2_T227_a_model_error_within_the_cap_keeps_its_own_reason(tmp_path, warnings):
    [res] = judge(tmp_path, ScriptedModel(fail=True), ModelBudget(limit=5), (SE, panel("sv", "Testkula")))
    assert res.findings[0]["reason_code"] == "model_unavailable" and warnings == []


# ─── Q5 through the check job on real Postgres ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def conn():
    yield from pg_conn()


def test_D04_main_T227_the_check_job_writes_a_budget_withhold_as_a_not_assessed_finding(conn, tmp_path, warnings):
    s = seed_product(conn, sv_texts=("Testkula", "Rund testkula"))
    seed_claim_ruleset(conn, f"T227-{uuid.uuid4().hex[:6]}", s["person"])
    job_id = request_check(conn, s)
    jrow = one(conn, "select payload, workspace_id from app.jobs where id = %s", job_id)
    job = Job(job_id, "check", str(jrow["workspace_id"]), jrow["payload"], 1)
    model = ScriptedModel({"Testkula": answer("permitted"), "Rund testkula": answer("permitted")})
    check_handler.run_check(job, RecordingContext(job, PgStore(conn), S), PgCheckStore(conn),
                            models_for(tmp_path, model), StaticThresholdRecords(frozenset({(PG_KEY, 1, "sv")})),
                            model_budget=ModelBudget(limit=1))
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    assert sv["label_state"] == "not_assessed" and sv["withheld_rule_keys"] == [PG_KEY]
    [f] = [f for f in findings_of(conn, job_id) if f["language"] == "sv"]
    assert (f["rule_key"], f["reason_code"], f["provenance"]) == (PG_KEY, MODEL_BUDGET_EXCEEDED, "not_assessed")
    assert len(model.calls) == 1 and len(warnings) == 1
