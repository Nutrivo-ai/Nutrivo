"""D04 on real Postgres and pgmq: app.request_check enqueues, the check job runs through the job loop, and the
checks, findings and product markets are written in one transaction.

Everything runs in one transaction that is rolled back: checks and findings are insert-only and the gate tests
assume an empty tenant dataset. Rules, terms and the ruleset are synthetic (TEST.T403.*, T403-*), never law."""
import uuid

import psycopg
import pytest
from pgtest import DSN, skip_no_database
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from nutrivo_worker.config import Settings
from nutrivo_worker.db import PgStore
from nutrivo_worker.engine.core import CheckResult, Node, additives_at
from nutrivo_worker.engine.store import NoReleasedRuleset, PgCheckStore
from nutrivo_worker.handlers import check as check_handler
from nutrivo_worker.jobs import Job, JobContext, Registry, process_message

S = Settings(max_attempts=5, stale_after_s=900)
DOMAINS = ("mandatory_particulars", "composition", "claims_wording", "type_geometry", "language", "registration")


def pg_conn():
    """A connection whose work is rolled back at the end (shared with test_classification_pg)."""
    try:
        c = psycopg.connect(DSN, row_factory=dict_row, connect_timeout=10)   # not autocommit: rolled back below
    except psycopg.OperationalError:
        skip_no_database()
    if c.execute("select to_regnamespace('pgmq') is not null as ok").fetchone()["ok"] is False:
        c.close()
        skip_no_database("pgmq is not installed in this database")
    yield c
    c.rollback()
    c.close()


@pytest.fixture
def conn():
    yield from pg_conn()


def one(conn, q, *a):
    return conn.execute(q, a).fetchone()


def seed_ruleset(conn, rv, person, *, complete=True, domains=DOMAINS):
    """A synthetic released ruleset: a batch particular held on EU, a designation wording held on EU-SE, Swedish
    and English synthetic terms, and EU-SE coverage complete (or the claims domain partial with its gap)."""
    conn.execute("insert into ref.ruleset_versions (id, notes) values (%s, 'T-403 synthetic test ruleset')", (rv,))
    for key, shape, node, domain, params in (
            ("TEST.T403.BATCH", "mandatory_particular", "EU", "mandatory_particulars",
             {"particular": "Test batch", "detect": {"term_keys": ["test_batch"]}}),
            ("TEST.T403.DESIG", "prescribed_wording", "EU-SE", "claims_wording", {"term_key": "test_designation"})):
        conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values (%s, %s, %s, %s,"
                     " 'Synthetic test rule') on conflict do nothing", (key, shape, domain, node))
        conn.execute("insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref,"
                     " source_excerpt, accepted_by, accepted_at) values (%s, 1, 'accepted', %s,"
                     " '{\"eq\": [\"species\", \"cat\"]}', 'TEST Art. 1', 'synthetic', %s, now())"
                     " on conflict do nothing", (key, Jsonb(params), person))
        conn.execute("insert into ref.ruleset_members (ruleset_version, rule_key, version) values (%s, %s, 1)",
                     (rv, key))
    for key, lang, term in (("test_batch", "sv", "Testparti"), ("test_batch", "en", "Test lot"),
                            ("test_designation", "sv", "Testfoder för katter"),
                            ("test_designation", "en", "Test food for cats")):
        conn.execute("insert into ref.term_entries (term_key, language, term, kind, article_ref, status,"
                     " ruleset_version, jurisdiction) values (%s, %s, %s, 'heading', 'TEST', 'accepted', %s, 'EU')", (key, lang, term, rv))
    for d in domains:
        partial = not complete and d == "claims_wording"
        conn.execute("insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded, gap_id)"
                     " values (%s, 'EU-SE', %s, %s, 1, %s)",
                     (rv, d, "partial" if partial else "complete", f"GAP-EU-SE-{d.upper()}" if partial else None))


def seed_product(conn, *, sv_texts=("Testfoder för katter", "Testparti: L1"), confirmed=True, classified=True):
    tag = uuid.uuid4().hex[:8]
    user = one(conn, "insert into auth.users (id, email) values (gen_random_uuid(), %s) returning id",
               f"t403-{tag}@example.test")["id"]
    person = one(conn, "insert into app.people (user_id, display_name, email) values (%s, 'T-403 editor', %s)"
                       " returning id", user, f"t403-{tag}@example.test")["id"]
    ws = one(conn, "insert into app.workspaces (name, created_by) values ('T-403', %s) returning id", person)["id"]
    conn.execute("insert into app.memberships (workspace_id, person_id, role) values (%s, %s, 'editor')", (ws, person))
    family = one(conn, "insert into app.families (workspace_id, name) values (%s, 'Adult') returning id", ws)["id"]
    product = one(conn, "insert into app.products (workspace_id, family_id, name, stage, species, format)"
                        " values (%s, %s, 'Test cat food', 'active', 'cat', 'dry') returning id", ws, family)["id"]
    conn.execute("insert into app.product_nodes (product_id, node_id, workspace_id) values (%s, 'EU-SE', %s)",
                 (product, ws))
    av = one(conn, "insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path,"
                   " is_new_artwork) values (%s, %s, 1, %s, 'x.pdf', true) returning id",
             ws, product, "a" * 64)["id"]
    run = one(conn, "insert into app.extraction_runs (workspace_id, product_id, artwork_version_id, engine,"
                    " engine_version, status, idempotency_key, finished_at) values (%s, %s, %s, 'test', '1',"
                    " 'succeeded', %s, now()) returning id", ws, product, av, f"t403:{tag}")["id"]
    panels = {}
    for i, (lang, texts) in enumerate((("sv", sv_texts), ("en", ("Test food for cats", "Test lot: L1")))):
        pid = one(conn, "insert into app.artwork_panels (workspace_id, product_id, artwork_version_id,"
                        " extraction_run_id, page, panel_index, bbox_mm, language, status) values (%s, %s, %s, %s,"
                        " 0, %s, '{0,0,70,100}', %s, 'extracted') returning id", ws, product, av, run, i, lang)["id"]
        panels[lang] = str(pid)
        for n, t in enumerate(texts):
            conn.execute("insert into app.text_objects (workspace_id, product_id, panel_id, text, bbox_mm,"
                         " reading_order) values (%s, %s, %s, %s, '{1,1,2,2}', %s)", (ws, product, pid, t, n))
    if classified:
        conn.execute("insert into app.classifications (workspace_id, product_id, species, life_stage, product_class,"
                     " citation, provenance, confirmed_by, confirmed_at) values (%s, %s, 'cat', 'adult', 'complete',"
                     " 'test', 'person', %s, case when %s then now() end)", (ws, product, person, confirmed))
    return {"user": str(user), "person": str(person), "ws": str(ws), "product": str(product), "av": str(av),
            "panels": panels, "run": str(run)}


def request_check(conn, s):
    """app.request_check as the editor, through RLS and the RPC's own permission check."""
    with conn.transaction():          # a savepoint: on an error it also undoes the role and the claims
        conn.execute("select set_config('request.jwt.claims', %s, true)",
                     (f'{{"sub":"{s["user"]}","role":"authenticated"}}',))
        conn.execute("set local role authenticated")
        job_id = str(one(conn, "select app.request_check(%s) as id", s["product"])["id"])
        conn.execute("reset role")
    return job_id


def run_job(conn, job_id):
    store = PgStore(conn)
    reg = Registry()
    reg.register("check")(check_handler.check)
    msgs = [m for m in store.read("check", 30, 50) if m.job_id == job_id]
    assert len(msgs) == 1 and msgs[0].body == {"job_id": job_id}
    return process_message(store, reg, msgs[0], S)


def checks_of(conn, job_id):
    return conn.execute("select * from app.checks where job_id = %s order by language", (job_id,)).fetchall()


def findings_of(conn, job_id):
    return conn.execute("select f.* from app.check_findings f join app.checks c on c.id = f.check_id"
                        " where c.job_id = %s order by f.language, f.rule_key", (job_id,)).fetchall()


def test_D04_main_run_a_check_end_to_end(conn):
    """[D04.main] request_check enqueues; the job writes one check per market × panel with its findings, pins the
    ruleset and artwork hash, updates the market, and a second delivery writes nothing."""
    s = seed_product(conn, sv_texts=("Testfoder för katter",))          # the Swedish panel lacks the batch
    seed_ruleset(conn, "T403-MAIN", s["person"])
    job_id = request_check(conn, s)
    job = one(conn, "select payload, requested_by from app.jobs where id = %s", job_id)
    assert job["payload"]["ruleset_version"] == "T403-MAIN" and job["payload"]["node_ids"] == ["EU-SE"]

    assert run_job(conn, job_id) == "succeeded"

    en, sv = checks_of(conn, job_id)
    assert (en["language"], sv["language"]) == ("en", "sv")
    for c in (en, sv):
        assert (c["ruleset_version"], c["artwork_sha"], c["artwork_version_id"]) == ("T403-MAIN", "a" * 64,
                                                                                  uuid.UUID(s["av"]))
        assert str(c["actor_id"]) == s["person"] and c["actor_is_external"] is False
        assert c["classification_id"] is not None
    assert str(sv["panel_id"]) == s["panels"]["sv"]
    assert sv["label_state"] == "action"
    assert sv["applied_rule_keys"] == ["TEST.T403.BATCH", "TEST.T403.DESIG"]
    assert sv["passed_rule_keys"] == ["TEST.T403.DESIG"] and sv["withheld_rule_keys"] == []
    # The English panel is in no language of the Swedish market: its rules do not apply, and it is never clear.
    assert en["applied_rule_keys"] == [] and en["label_state"] == "not_assessed"
    [f] = findings_of(conn, job_id)
    assert (f["rule_key"], f["rule_version"], f["state"], f["provenance"], f["language"], f["citation"]) == (
        "TEST.T403.BATCH", 1, "action", "deterministic_rule", "sv", "TEST Art. 1")
    pn = one(conn, "select label_state, ruleset_version, open_actions, last_check_job_id from app.product_nodes"
                   " where product_id = %s", s["product"])
    assert (pn["label_state"], pn["ruleset_version"], pn["open_actions"], str(pn["last_check_job_id"])) == (
        "action", "T403-MAIN", 1, job_id)
    progress = one(conn, "select progress from app.jobs where id = %s", job_id)["progress"]
    assert progress == {"outcome": "checked", "checks": 2, "action": 1, "not_assessed": 1, "clear": 0}
    assert one(conn, "select count(*) as n from app.audit_events where kind = 'check.completed' and object_id = %s",
               job_id)["n"] == 1

    # Idempotent: the same job run again (a retry after a lost acknowledgement) writes nothing more.
    jrow = one(conn, "select id, kind, workspace_id, payload from app.jobs where id = %s", job_id)
    job = Job(job_id, "check", str(jrow["workspace_id"]), jrow["payload"], 2)
    results = check_handler.run_check(job, JobContext(job, PgStore(conn), S), PgCheckStore(conn))
    assert len(results) == 2 and len(checks_of(conn, job_id)) == 2 and len(findings_of(conn, job_id)) == 1
    assert one(conn, "select progress from app.jobs where id = %s", job_id)["progress"]["outcome"] == "checked"


def test_D04_main_a_fully_encoded_market_with_every_rule_passed_is_clear(conn):
    """[D04.main] Clear only where coverage is complete and every applied rule passed."""
    s = seed_product(conn)
    seed_ruleset(conn, "T403-CLEAR", s["person"])
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    assert sv["label_state"] == "clear" and sv["passed_rule_keys"] == sv["applied_rule_keys"]
    assert one(conn, "select display_state from app.product_nodes where product_id = %s", s["product"])[
        "display_state"] == "not_assessed"          # the English panel, and an unknown registration, are not clear


def test_D04_must_1_no_rule_no_verdict_is_enforced_by_the_database(conn):
    """[D04.must.1] With the claims domain partial, the market is not clear and the gap is named. A check forced
    to clear is refused by private.verdict_guard (P0021) and nothing of the job is written."""
    s = seed_product(conn)
    seed_ruleset(conn, "T403-PARTIAL", s["person"], complete=False)
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    assert sv["label_state"] == "not_assessed" and sv["passed_rule_keys"] == sv["applied_rule_keys"]
    gaps = [f for f in findings_of(conn, job_id) if f["gap_id"]]
    assert {(f["gap_id"], f["reason_code"], f["language"]) for f in gaps} == {
        ("GAP-EU-SE-CLAIMS_WORDING", "not_encoded", "en"), ("GAP-EU-SE-CLAIMS_WORDING", "not_encoded", "sv")}

    s2 = seed_product(conn)
    job2 = str(one(conn, "select private.enqueue('check', %s, %s, %s) as id", s2["ws"], f"t403:{uuid.uuid4()}",
                   Jsonb({"product_id": s2["product"], "artwork_version_id": s2["av"],
                          "ruleset_version": "T403-PARTIAL", "classification_id": None,
                          "node_ids": ["EU-SE"]}))["id"])
    store = PgCheckStore(conn)
    inputs = store.load(job2, s2["ws"], s2["product"], s2["av"], "T403-PARTIAL", None, ["EU-SE"])
    forged = [CheckResult("EU-SE", inputs.panels[0], "clear", ["TEST.T403.BATCH"], ["TEST.T403.BATCH"])]
    with pytest.raises(psycopg.Error) as exc:
        store.write(job2, inputs, forged)
    assert exc.value.sqlstate == "P0021"
    assert checks_of(conn, job2) == []
    assert one(conn, "select label_state from app.product_nodes where product_id = %s", s2["product"])[
        "label_state"] == "not_assessed"


def test_D04_must_2_claims_are_judged_on_the_printed_language_panel(conn):
    """[D04.must.2] The Swedish panel prints the English designation: the English term elsewhere on the artwork
    never satisfies the Swedish rule, and the finding sits on the Swedish panel."""
    s = seed_product(conn, sv_texts=("Test food for cats", "Testparti: L1"))
    seed_ruleset(conn, "T403-LANG", s["person"])
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    [f] = findings_of(conn, job_id)
    assert (f["rule_key"], f["language"], str(f["panel_id"]), f["state"]) == (
        "TEST.T403.DESIG", "sv", s["panels"]["sv"], "action")


def test_D04_must_3_applied_passed_and_withheld_are_recorded(conn):
    """[D04.must.3] BE-23: an unconfirmed classification leaves the species unknown, so both rules are withheld
    data_missing and recorded as withheld, not applied."""
    s = seed_product(conn, confirmed=False)
    seed_ruleset(conn, "T403-WITHHELD", s["person"])
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    for c in checks_of(conn, job_id):
        assert c["applied_rule_keys"] == [] and c["passed_rule_keys"] == []
        assert sorted(c["withheld_rule_keys"]) == ["TEST.T403.BATCH", "TEST.T403.DESIG"]
        assert c["label_state"] == "not_assessed"
    assert {f["reason_code"] for f in findings_of(conn, job_id)} == {"data_missing"}


def test_D04_must_4_every_finding_carries_provenance_and_a_rule_key_or_gap_id(conn):
    """[D04.must.4] Every finding written has a provenance and a rule_key or gap_id; withheld ones a reason."""
    s = seed_product(conn, sv_texts=("nothing printed",), confirmed=True)
    seed_ruleset(conn, "T403-PROV", s["person"], complete=False)
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    findings = findings_of(conn, job_id)
    assert {f["state"] for f in findings} == {"action", "not_assessed"}
    for f in findings:
        assert f["provenance"] in ("deterministic_rule", "not_assessed")
        assert f["rule_key"] or f["gap_id"]
        assert f["state"] != "not_assessed" or f["reason_code"]


def test_D04_fail_1_no_released_ruleset_is_P0003(conn):
    """[D04.fail.1] With no ruleset released, app.request_check raises P0003; a check job naming a ruleset that was
    never released fails permanently and writes nothing."""
    s = seed_product(conn)
    conn.execute("savepoint no_ruleset")
    # The seed always releases '0000.00-empty' and the table is insert-only, so the test hides every release for
    # this rolled-back savepoint only (triggers, including the insert-only guard, are off in replica mode).
    conn.execute("set local session_replication_role = replica")
    conn.execute("delete from ref.ruleset_versions")
    conn.execute("set local session_replication_role = origin")
    with pytest.raises(psycopg.Error) as exc:
        request_check(conn, s)
    assert exc.value.sqlstate == "P0003"
    conn.execute("rollback to savepoint no_ruleset")

    job_id = str(one(conn, "select private.enqueue('check', %s, %s, %s) as id", s["ws"], f"t403:{uuid.uuid4()}",
                     Jsonb({"product_id": s["product"], "artwork_version_id": s["av"],
                            "ruleset_version": "T403-NEVER", "classification_id": None,
                            "node_ids": ["EU-SE"]}))["id"])
    assert run_job(conn, job_id) == "failed"
    row = one(conn, "select status, last_error from app.jobs where id = %s", job_id)
    assert row["status"] == "failed" and "P0003" in row["last_error"]
    assert NoReleasedRuleset.__name__ in row["last_error"] and checks_of(conn, job_id) == []


def test_a_product_with_no_formula_has_no_additives_fact_so_additive_rules_are_withheld(conn):
    """#172: no formula lines at all is missing data (None, withheld data_missing), never an empty formula ([]), which
    would make every additive_condition rule not_applicable and let a label read Clear without the check."""
    s = seed_product(conn)
    seed_ruleset(conn, "T172-NOFORMULA", s["person"])
    job = str(one(conn, "select private.enqueue('check', %s, %s, %s) as id", s["ws"], f"t172:{uuid.uuid4()}",
                  Jsonb({"product_id": s["product"], "artwork_version_id": s["av"],
                         "ruleset_version": "T172-NOFORMULA", "classification_id": None,
                         "node_ids": ["EU-SE"]}))["id"])
    store = PgCheckStore(conn)
    load = lambda: store.load(job, s["ws"], s["product"], s["av"], "T172-NOFORMULA", None, ["EU-SE"])
    assert load().facts["additives"] is None
    conn.execute("insert into ref.feed_materials (number, names) values ('TEST.9.9.9', '{\"en\": \"Test chicken\"}')"
                 " on conflict do nothing")
    conn.execute("insert into app.formula_lines (workspace_id, product_id, position, ingredient, percent,"
                 " feed_material_ref) values (%s, %s, 1, 'Test chicken', 40, 'TEST.9.9.9')", (s["ws"], s["product"]))
    facts = load().facts["additives"]
    assert facts == [{"feed_material_ref": "TEST.9.9.9", "catalogues": ["EU"]}]
    assert additives_at(facts, Node("EU-SE", ("sv",), "EU")) == []       # a feed material: no additive lines
    # #76 Q1: a line matched to neither register row may be an additive, so the formula is not additive-free.
    conn.execute("insert into app.formula_lines (workspace_id, product_id, position, ingredient, percent)"
                 " values (%s, %s, 2, 'Botanical blend 4B', 0.6)", (s["ws"], s["product"]))
    assert load().facts["additives"] is None


def set_formula_lines(conn, s, lines):
    """app.set_formula_lines as the editor, through RLS and the RPC's own permission check (T-1001)."""
    with conn.transaction():
        conn.execute("select set_config('request.jwt.claims', %s, true)",
                     (f'{{"sub":"{s["user"]}","role":"authenticated"}}',))
        conn.execute("set local role authenticated")
        n = one(conn, "select app.set_formula_lines(%s, %s) as n", s["product"], Jsonb(lines))["n"]
        conn.execute("reset role")
    return n


def seed_additive_rule(conn, s, rv):
    """The synthetic ruleset plus one additive_condition rule, a matching synthetic register additive and a synthetic
    feed material (T-1001). Synthetic test rows only, rolled back with the test."""
    seed_ruleset(conn, rv, s["person"])
    key = "TEST.T1001.ADDITIVE"
    conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values (%s, 'additive_condition',"
                 " 'composition', 'EU-SE', 'Synthetic additive rule') on conflict do nothing", (key,))
    conn.execute("insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref,"
                 " source_excerpt, accepted_by, accepted_at) values (%s, 1, 'accepted', %s, '{\"all\": []}',"
                 " 'TEST Art. 1', 'synthetic', %s, now()) on conflict do nothing",
                 (key, Jsonb({"check": "authorised_for_species", "species_wordings": {"cat": ["test cats"]}}),
                  s["person"]))
    conn.execute("insert into ref.ruleset_members (ruleset_version, rule_key, version) values (%s, %s, 1)", (rv, key))
    conn.execute("insert into ref.feed_additives (jurisdiction, id, name, species) values ('EU', 'TEST-3b999', 'Synthetic additive',"
                 " '{\"test cats\"}') on conflict do nothing")
    conn.execute("insert into ref.feed_materials (number, names) values ('TEST.9.9.9', '{\"en\": \"Test chicken\"}')"
                 " on conflict do nothing")
    return key


MATCHED = [{"ingredient": "Test chicken", "percent": 60, "feed_material_ref": "TEST.9.9.9"},
           {"ingredient": "Synthetic additive", "additive_ref": "TEST-3b999", "amount": 10, "unit": "mg/kg"}]


def test_E01_a_check_is_judged_only_on_the_formula_it_was_requested_for(conn):
    """[E01.main] The formula is pinned like the artwork and classification: a job requested with no formula, run after
    a formula was entered, withholds its additive rules instead of passing them on a formula its key does not name;
    and when the formula is removed again, request_check returns that job, which therefore never shows a pass."""
    s = seed_product(conn)
    key = seed_additive_rule(conn, s, "T1001-PINNED")
    j0 = request_check(conn, s)                                   # requested with no formula: digest "-"
    set_formula_lines(conn, s, MATCHED)                           # entered before the worker runs j0
    assert run_job(conn, j0) == "succeeded"
    assert all(key in c["withheld_rule_keys"] and key not in c["passed_rule_keys"] for c in checks_of(conn, j0))
    j1 = request_check(conn, s)
    assert j1 != j0 and run_job(conn, j1) == "succeeded"
    assert all(key in c["passed_rule_keys"] for c in checks_of(conn, j1))
    set_formula_lines(conn, s, [])
    assert request_check(conn, s) == j0                           # back to "no formula": j0, which passed nothing
    assert all(key not in c["passed_rule_keys"] for c in checks_of(conn, j0))


def test_E01_main_a_formula_entered_through_the_brief_gets_additive_rules_evaluated(conn):
    """[E01.main] Without a formula the synthetic additive rule is withheld data_missing. Once the editor enters a
    formula through app.set_formula_lines, request_check is a new job (the formula is in its key) and that job
    evaluates the additive rule: passed, not withheld. A line not matched to the register withholds it again (#76 Q1)."""
    s = seed_product(conn)
    key = seed_additive_rule(conn, s, "T1001-ADDITIVE")

    before = request_check(conn, s)
    assert run_job(conn, before) == "succeeded"
    assert all(key in c["withheld_rule_keys"] and key not in c["passed_rule_keys"] for c in checks_of(conn, before))
    assert {f["reason_code"] for f in findings_of(conn, before) if f["rule_key"] == key} == {"data_missing"}
    assert request_check(conn, s) == before                     # nothing changed: the same job

    assert set_formula_lines(conn, s, MATCHED) == 2
    lines = conn.execute("select applied_by from app.formula_lines where product_id = %s", (s["product"],)).fetchall()
    assert [str(r["applied_by"]) for r in lines] == [s["person"]] * 2          # a person applied it (E03)
    after = request_check(conn, s)
    assert after != before
    assert one(conn, "select payload from app.jobs where id = %s", after)["payload"]["formula_digest"] != "-"
    assert run_job(conn, after) == "succeeded"
    checks = checks_of(conn, after)
    assert checks and all(key in c["passed_rule_keys"] and key not in c["withheld_rule_keys"] for c in checks)
    assert [f for f in findings_of(conn, after) if f["rule_key"] == key and f["reason_code"] == "data_missing"] == []

    set_formula_lines(conn, s, [{"ingredient": "Test chicken", "percent": 60, "feed_material_ref": "TEST.9.9.9"},
                                {"ingredient": "Botanical blend 4B", "percent": 0.6}])
    unmatched = request_check(conn, s)
    assert unmatched not in (before, after) and run_job(conn, unmatched) == "succeeded"
    assert all(key in c["withheld_rule_keys"] for c in checks_of(conn, unmatched))


def test_179_DB_1_a_node_missing_domain_rows_is_checked_not_assessed_not_refused(conn):
    """[#179 DB-1] A node whose ruleset has coverage rows for only two of its six domains (both complete) and every
    rule passed: the job succeeds and writes not_assessed (before the engine change it computed clear and the
    database refused it with P0021, failing the job). No finding names a gap the ruleset does not hold, and a check
    forced to clear is still refused."""
    s = seed_product(conn)
    seed_ruleset(conn, "T179-TWO-DOMAINS", s["person"], domains=("mandatory_particulars", "claims_wording"))
    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"
    sv = next(c for c in checks_of(conn, job_id) if c["language"] == "sv")
    assert sv["label_state"] == "not_assessed" and sv["passed_rule_keys"] == sv["applied_rule_keys"] != []
    assert [f for f in findings_of(conn, job_id) if f["gap_id"]] == []

    s2 = seed_product(conn)
    job2 = str(one(conn, "select private.enqueue('check', %s, %s, %s) as id", s2["ws"], f"t179:{uuid.uuid4()}",
                   Jsonb({"product_id": s2["product"], "artwork_version_id": s2["av"],
                          "ruleset_version": "T179-TWO-DOMAINS", "classification_id": None,
                          "node_ids": ["EU-SE"]}))["id"])
    store = PgCheckStore(conn)
    inputs = store.load(job2, s2["ws"], s2["product"], s2["av"], "T179-TWO-DOMAINS", None, ["EU-SE"])
    forged = [CheckResult("EU-SE", inputs.panels[0], "clear", ["TEST.T403.BATCH"], ["TEST.T403.BATCH"])]
    with pytest.raises(psycopg.Error) as exc:
        store.write(job2, inputs, forged)
    assert exc.value.sqlstate == "P0021"


def test_D06_main_a_check_writes_registration_gaps_as_kind_registration_and_refreshes_registration_state(conn):
    """[D06.main] registration coverage that is not encoded is a not_assessed finding of kind registration, and the
    check refreshes the market's registration state in the database: registered from a recorded registration,
    separately from the label state (non-negotiable 8)."""
    s = seed_product(conn)
    seed_ruleset(conn, "T504-D06", s["person"])
    conn.execute("update ref.coverage_nodes set state = 'partial', gap_id = 'GAP-EU-SE-REGISTRATION'"
                 " where ruleset_version = 'T504-D06' and node_id = 'EU-SE' and domain = 'registration'")
    conn.execute("insert into app.registrations (workspace_id, product_id, node_id, number, registered_on, recorded_by)"
                 " values (%s, %s, 'EU-SE', 'SYNTHETIC-1', current_date, %s)", (s["ws"], s["product"], s["person"]))
    assert one(conn, "select registration_state from app.product_nodes where product_id = %s",
               s["product"])["registration_state"] == "unknown"     # written directly, not yet recomputed

    job_id = request_check(conn, s)
    assert run_job(conn, job_id) == "succeeded"

    gaps = [f for f in findings_of(conn, job_id) if f["gap_id"] == "GAP-EU-SE-REGISTRATION"]
    assert gaps and {(f["kind"], f["state"], f["provenance"]) for f in gaps} == {
        ("registration", "not_assessed", "not_assessed")}
    assert all(f["kind"] == "label" for f in findings_of(conn, job_id) if f["gap_id"] != "GAP-EU-SE-REGISTRATION")
    pn = one(conn, "select label_state, registration_state, display_state from app.product_nodes"
                   " where product_id = %s", s["product"])
    assert pn["registration_state"] == "registered"
    assert pn["label_state"] != "clear" and pn["display_state"] != "clear"   # registration coverage still withholds
