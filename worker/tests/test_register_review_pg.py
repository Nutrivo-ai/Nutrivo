"""T-216 (#426 Q4) on real Postgres: after a register pull, the accepted additive rules whose ref.feed_additives rows
changed, read from ref.rules and ref.rule_versions. Read only.

Everything runs in one transaction that is rolled back. Rules and register rows are synthetic (TEST.T216.*,
TEST-T216-*), never law."""
import pytest
from psycopg.types.json import Jsonb
from test_check_pg import one, pg_conn

from nutrivo_worker import cli
from nutrivo_worker.sources.imports import Outcome
from nutrivo_worker.sources.register_review import REPORT, read_accepted_rules, read_rows


@pytest.fixture
def conn():
    yield from pg_conn()


def _person(conn):
    user = one(conn, "insert into auth.users (id, email) values (gen_random_uuid(), 't216@example.test') returning id")
    return one(conn, "insert into app.people (user_id, display_name, email) values (%s, 'T-216 editor',"
                     " 't216@example.test') returning id", user["id"])["id"]


def _rule(conn, key, versions, person, shape="additive_condition"):
    conn.execute("insert into ref.rules (rule_key, shape, domain, node_id, title) values (%s, %s, 'composition', 'EU',"
                 " %s)", (key, shape, f"Synthetic {key}"))
    for version, status, params in versions:
        accepted = status == "accepted"
        conn.execute("insert into ref.rule_versions (rule_key, version, status, params, article_ref, source_excerpt,"
                     " accepted_by, accepted_at) values (%s, %s, %s, %s, 'TEST Art. 3(1)(a)', 'synthetic', %s,"
                     " case when %s then now() end)",
                     (key, version, status, Jsonb(params), person if accepted else None, accepted))


def _auth(*dog):
    return {"check": "authorised_for_species", "species_wordings": {"dog": list(dog), "cat": []}}


def test_T216_the_report_reads_the_latest_accepted_additive_version_and_the_rows_a_pull_changed(conn):
    person = _person(conn)
    _rule(conn, "TEST.T216.AUTH", [(1, "accepted", _auth("Test old dogs")), (2, "accepted", _auth("Test dogs")),
                                   (3, "candidate", _auth("Test candidate dogs"))], person)
    _rule(conn, "TEST.T216.NEVER", [(1, "candidate", _auth("Test dogs"))], person)
    _rule(conn, "TEST.T216.BATCH", [(1, "accepted", {"particular": "Test dogs"})], person,
          shape="mandatory_particular")
    rules = {r.rule_key: r for r in read_accepted_rules(conn, "EU") if r.rule_key.startswith("TEST.T216.")}
    assert set(rules) == {"TEST.T216.AUTH"}
    assert (rules["TEST.T216.AUTH"].version, rules["TEST.T216.AUTH"].species) == (2, frozenset({"Test dogs"}))

    conn.execute("insert into ref.feed_additives (jurisdiction, id, name, species, expiry) values"
                 " ('EU', 'TEST-T216-1', 'Test a', '{\"Test dogs\"}', '2030-01-01'),"
                 " ('EU', 'TEST-T216-2', 'Test b', '{\"Test dogs\"}', '2030-01-01')")
    before = read_rows(conn, "EU")
    assert before["TEST-T216-1"].species == ("Test dogs",) and before["TEST-T216-1"].expiry == "2030-01-01"
    conn.execute("update ref.feed_additives set expiry = '2031-01-01' where id = 'TEST-T216-1'")   # what a pull does
    lines = cli._register_review(conn, "EU", before, [Outcome("additive", "p", "imported", id="TEST-T216-1")])
    mine = [x for x in lines if x.get("rule_key", "").startswith("TEST.T216.")]
    assert mine == [{"report": REPORT, "rule_key": "TEST.T216.AUTH", "version": 2,
                     "rows": [{"id": "TEST-T216-1", "change": "changed"}]}]
    assert lines[-1]["report"] == REPORT and lines[-1]["status"] == "done" and lines[-1]["accepted_rules"] >= 1
    assert one(conn, "select count(*) as n from ref.rule_versions where rule_key like 'TEST.T216.%%'")["n"] == 5
