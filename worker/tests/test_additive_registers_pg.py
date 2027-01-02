"""T-1136 on real Postgres: GB rows change no EU import, snapshot, review, check or envelope, and the reverse; each
market reads its own register. Synthetic rows only, rolled back with the test."""
import os

import psycopg
import pytest
from test_gb_register_t1136 import NOW, REC
from test_source_imports import REC_REGISTER, client
from test_sources_pg import FakeStorage

from nutrivo_worker.content.store import PgRegisterReader
from nutrivo_worker.db import connect
from nutrivo_worker.engine.core import Node, Panel, Rule, RuleContext, additives_at, facts_for
from nutrivo_worker.engine.envelope import build_node
from nutrivo_worker.engine.envelope_store import PgEnvelopeStore
from nutrivo_worker.engine.quantitative import _additive_outcome, additive_condition
from nutrivo_worker.engine.store import PgCheckStore
from nutrivo_worker.sources import gb_register, register, register_review
from nutrivo_worker.sources.register import PgAdditiveTable
from nutrivo_worker.sources.store import PgSourceStore

DSN = os.environ.get("NUTRIVO_TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres")
DE, GB, NI = Node("EU-DE", ("de",), "EU"), Node("UK-GB", ("en",), "UK"), Node("UK-NI", ("en",), "UK")
PARAMS = {"check": "authorised_for_species", "species_wordings": {"dog": ["Test dogs"]}}


@pytest.fixture
def conn():
    try:
        c = connect(DSN)
    except psycopg.OperationalError:
        pytest.skip("no local database; run make db-start")
    try:
        with c.transaction(force_rollback=True):
            yield c
    finally:
        c.close()


@pytest.fixture
def two(conn):
    """The same connection once the contract step has run: two registers may stand side by side. Rolled back."""
    conn.execute("alter table app.formula_lines drop constraint formula_lines_additive_ref_fkey")
    conn.execute("alter table ref.feed_additives drop constraint feed_additives_eu_until_contract,"
                 " drop constraint feed_additives_pkey")
    return conn


def one(conn, sql, *args):
    return conn.execute(sql, args).fetchone()


def rows_of(conn, jurisdiction):
    return conn.execute("select * from ref.feed_additives where jurisdiction = %s order by id", (jurisdiction,)).fetchall()


def eu_import(conn):
    return register.run(client(REC_REGISTER), PgSourceStore(conn, FakeStorage()), PgAdditiveTable(conn, "EU"),
                        transaction=conn.transaction, now=lambda: NOW)


def gb_import(conn):
    return gb_register.run(client(REC), PgSourceStore(conn, FakeStorage()), PgAdditiveTable(conn, "UK-GB"),
                           transaction=conn.transaction, now=lambda: NOW)


def test_the_gb_import_writes_nothing_until_the_contract_step(conn):
    """The previous worker looks a number up in every register, so no GB row may exist while it can still run."""
    assert PgAdditiveTable(conn, "EU").closed() is None
    (outcome,) = gb_import(conn)
    assert (outcome.status, outcome.reason) == ("failed", "contract_step_pending") and "T-1155" in outcome.note
    assert rows_of(conn, "UK-GB") == []
    assert one(conn, "select count(*) as n from ref.sources where licence = 'ogl' and kind = 'register'")["n"] == 0
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("insert into ref.feed_additives (jurisdiction, id, name) values ('UK-GB', 'TEST-T1136', 'Test')")


def test_the_two_registers_are_imported_side_by_side_and_neither_touches_the_other(two):
    eu_import(two)
    eu, eu_snapshot = rows_of(two, "EU"), PgRegisterReader(two, "EU").snapshot()
    eu_review = register_review.read_rows(two, "EU")
    assert len(eu) >= 1028

    outcomes = gb_import(two)
    gb = rows_of(two, "UK-GB")
    assert {r["id"] for r in gb} == {o.id for o in outcomes if o.status == "imported"}
    assert not any(o.status == "stale" for o in outcomes)                # no EU row is stale to the GB import
    assert len({r["id"] for r in gb} & {r["id"] for r in eu}) > 500      # the same number, two rows
    src = one(two, "select kind, licence, publisher, notice from ref.sources where id = %s", gb[0]["source_id"])
    assert (src["kind"], src["licence"], src["publisher"]) == ("register", "ogl", "Food Standards Agency")
    assert "Open Government Licence v3.0" in src["notice"]

    assert rows_of(two, "EU") == eu
    assert PgRegisterReader(two, "EU").snapshot() == eu_snapshot
    assert register_review.read_rows(two, "EU") == eu_review
    again = eu_import(two)
    assert {o.status for o in again if o.kind == "additive" and o.status != "skipped"} <= {"unchanged", "stale"}
    assert not {o.id for o in again if o.status == "stale"} & ({r["id"] for r in gb} - {r["id"] for r in eu})
    assert rows_of(two, "UK-GB") == gb

    snapshot = PgRegisterReader(two, "UK-GB").snapshot()
    assert snapshot.name == "GB Register of Feed Additives" and snapshot.source_id == str(gb[0]["source_id"])
    assert snapshot.source_id != eu_snapshot.source_id


def test_a_gb_additive_the_register_no_longer_supports_is_withheld_not_left_authorised(two):
    for j in ("EU", "UK-GB"):
        two.execute("insert into ref.feed_additives (jurisdiction, id, name, species)"
                     " values (%s, 'TEST-T1136', 'Test', '{\"Test dogs\"}')", (j,))
    lines = PgCheckStore(two)._additives(pid := product(two))
    assert _additive_outcome(PARAMS["check"], additives_at(lines, GB)[0], PARAMS, {"species": "dog"}, NOW.date()) == "passed"
    assert "TEST-T1136" in {o.id for o in gb_import(two) if o.status == "stale"}
    lines = PgCheckStore(two)._additives(pid)
    assert [_additive_outcome(PARAMS["check"], additives_at(lines, n)[0], PARAMS, {"species": "dog"}, NOW.date())
            for n in (DE, GB)] == ["passed", "unknown"]                   # the GB row is withheld, the EU row untouched


def test_a_gb_pull_reviews_only_rules_that_read_the_gb_register(conn):
    from psycopg.types.json import Jsonb
    person = one(conn, "insert into app.people (display_name, email) values ('T-1136', 't1136@example.test') returning id")
    for key, node in (("TEST.T1136.EU", "EU"), ("TEST.T1136.DE", "EU-DE"), ("TEST.T1136.GB", "UK-GB")):
        conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values (%s, 'additive_condition',"
                     " 'composition', %s, 'Synthetic')", (key, node))
        conn.execute("insert into ref.rule_versions (rule_key, version, status, params, article_ref, source_excerpt,"
                     " accepted_by, accepted_at) values (%s, 1, 'accepted', %s, 'TEST Art. 1', 'synthetic', %s, now())",
                     (key, Jsonb(PARAMS), person["id"]))

    def keys(jurisdiction):
        return {r.rule_key for r in register_review.read_accepted_rules(conn, jurisdiction)
                if r.rule_key.startswith("TEST.T1136.")}
    assert keys("EU") == {"TEST.T1136.EU", "TEST.T1136.DE"}
    assert keys("UK-GB") == {"TEST.T1136.GB"}


def product(conn, additive_jurisdiction="EU"):
    ws = one(conn, "insert into app.workspaces (name) values ('T-1136') returning id")["id"]
    family = one(conn, "insert into app.families (workspace_id, name) values (%s, 'F') returning id", ws)["id"]
    pid = one(conn, "insert into app.products (workspace_id, family_id, name, stage) values (%s, %s, 'P', 'brief')"
                    " returning id", ws, family)["id"]
    conn.execute("insert into app.formula_lines (workspace_id, product_id, position, ingredient, additive_jurisdiction,"
                 " additive_ref, amount, unit) values (%s, %s, 1, 'Test', %s, 'TEST-T1136', 10, 'mg/kg')",
                 (ws, pid, additive_jurisdiction))
    return str(pid)


@pytest.mark.parametrize(("eu_species", "gb_species"), [("Test dogs", "Test cats"), ("Test cats", "Test dogs")])
@pytest.mark.parametrize("picked_from", ["EU", "UK-GB"])
def test_each_market_judges_the_same_formula_on_its_own_register(two, eu_species, gb_species, picked_from):
    for j, species in (("EU", eu_species), ("UK-GB", gb_species)):
        two.execute("insert into ref.feed_additives (jurisdiction, id, name, species, expiry)"
                     " values (%s, 'TEST-T1136', 'Test', %s, '2099-01-01')", (j, [species]))
    pid = product(two, picked_from)
    rule = Rule("TEST.T1136", 1, "additive_condition", "composition", "EU", "Synthetic", PARAMS, {"all": []}, "TEST")
    for lines in (PgCheckStore(two)._additives(pid), PgEnvelopeStore(two)._additives(pid, None)):
        outcome = {n.id: _additive_outcome(PARAMS["check"], additives_at(lines, n)[0], PARAMS, {"species": "dog"},
                                           NOW.date()) for n in (DE, GB, NI)}
        assert outcome == {"EU-DE": "passed" if eu_species == "Test dogs" else "unknown",
                           "UK-GB": "passed" if gb_species == "Test dogs" else "unknown",
                           "UK-NI": "unknown"}                           # no register of its own: withheld, never Clear
    kinds = {n.id: [i["kind"] for i in build_node(n, [rule], [], {}, {"species": "dog", "additives": lines}).items]
             for n in (DE, GB, NI)}
    assert kinds == {k: ["permitted" if v == "passed" else "not_assessed"] for k, v in outcome.items()}


def test_an_expired_eu_row_fails_the_eu_market_only(two):
    for j, expiry in (("EU", "2020-01-01"), ("UK-GB", None)):
        two.execute("insert into ref.feed_additives (jurisdiction, id, name, species, expiry)"
                     " values (%s, 'TEST-T1136', 'Test', '{\"Test dogs\"}', %s)", (j, expiry))
    lines = PgCheckStore(two)._additives(product(two))
    outcome = [_additive_outcome(PARAMS["check"], additives_at(lines, n)[0], PARAMS, {"species": "dog"}, NOW.date())
               for n in (DE, GB, NI)]
    assert outcome == ["failed", "passed", "unknown"]


@pytest.mark.parametrize(("named", "kind"), [("51772", "not_assessed"), ("5 1 772", "not_assessed"), ("51774", None)])
def test_a_gb_rule_naming_an_additive_the_line_spells_the_eu_way_is_withheld_never_skipped(named, kind):
    lines = [{"additive_ref": "5 1 772", "registers": {"EU": {"species": ["Test dogs"]}}}]
    params = {**PARAMS, "additives": [named]}
    rule = Rule("TEST.T1136", 1, "additive_condition", "composition", "UK-GB", "Synthetic", params, {"all": []}, "TEST")
    facts = {"species": "dog", "additives": lines}
    assert [i["kind"] for i in build_node(GB, [rule], [], {}, facts).items] == ([kind] if kind else [])
    panel = Panel(0, "en", "ready", None, (), "p")
    ctx = RuleContext(rule, panel, (panel,), GB, {}, facts_for(facts, GB, panel))
    assert additive_condition(ctx).outcome == ("withheld" if kind else "not_applicable")


def test_additives_at_leaves_missing_formulas_and_fixture_lines_as_they_are():
    assert additives_at(None, GB) is None and additives_at([], GB) == []
    fixture = [{"additive_ref": "x", "register": {"species": ["Test dogs"]}}]
    assert additives_at(fixture, GB) == fixture
