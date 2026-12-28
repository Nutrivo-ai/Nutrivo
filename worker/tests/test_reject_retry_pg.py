"""Reject reasons on real Postgres: the row app.reject_candidate leaves is what the next extraction run reads, and the
params the database requires are the ones the extraction schemas require (founder decision of 28 Dec 2026).

Everything runs in one transaction that is rolled back. The act and rule are synthetic (TEST-RETRY, TEST.RETRY.*)."""
import json
from typing import get_args

import pytest
from test_check_pg import one, pg_conn

from nutrivo_worker.content.extract import retries
from nutrivo_worker.content.schemas import OUTPUT_SCHEMAS
from nutrivo_worker.content.store import PgCandidateStore

KEY = "TEST.RETRY.KEY"


@pytest.fixture
def conn():
    yield from pg_conn()


def test_K02_main_the_run_reads_the_reason_note_and_answer_the_database_wrote(conn):
    user = one(conn, "insert into auth.users (id, email) values (gen_random_uuid(), 'retry@staff.test') returning id")["id"]
    conn.execute("insert into app.people (user_id, display_name, email) values (%s, 'sam', 'retry@staff.test')", (user,))
    source = str(one(conn, "insert into ref.sources (kind, celex, title, url, language, licence, sha256, storage_path)"
                           " values ('eurlex', 'TEST-RETRY', 'Synthetic act', 'https://example.test/r', 'en', 'eu_reuse',"
                           " 'aa', 'eurlex/TEST-RETRY/en/aa.xhtml') returning id")["id"])
    store = PgCandidateStore(conn)
    conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(
        {"sub": str(user), "role": "authenticated", "app_metadata": {"nutrivo_staff": True}}),))
    cand = None
    for n, again in ((0, True), (1, True), (2, False)):
        before = cand
        cand = store.insert_first(source, KEY, "Art. 1", "synthetic", {"retries": n, "supersedes": before} if n else {})
        conn.execute("update ref.rule_candidates set created_at = now() + %s * interval '1 minute' where id = %s", (n, cand))
        assert store.find(source, KEY).retry_note == ("synthetic note" if n else None)   # what a resumed key reads
        conn.execute("set local role authenticated")
        one(conn, "select app.reject_candidate(%s, 'synthetic note', 'wrong_extraction') as r", cand)
        conn.execute("reset role")
        found = store.find(source, KEY)
        assert (found.id, found.decision, retries(found)) == (cand, "rejected", n)
        assert (found.reject_reason, found.reject_note, found.extract_again) == ("wrong_extraction", "synthetic note", again)


def test_J02_main_the_database_requires_the_params_the_extraction_schemas_require(conn):
    for shape, schema in OUTPUT_SCHEMAS.items():
        model = next(a for a in get_args(schema.model_fields["params"].annotation) if a is not type(None))
        required = sorted(name for name, field in model.model_fields.items() if field.is_required())
        assert one(conn, "select private.missing_params(%s, '{}') as m", shape)["m"] == required, shape
