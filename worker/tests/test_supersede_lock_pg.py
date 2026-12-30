"""#736 on real Postgres: a candidate is not accepted while an extraction of the same text and key runs, whichever stored
copy of the text it reads. The extraction's lock is held on a second connection, as a running worker holds it.

Everything runs in one transaction that is rolled back. The act and rule are synthetic (TEST-T736, TEST.T736.*)."""
import json

import psycopg
import pytest
from pgtest import DSN
from test_check_pg import one, pg_conn

from nutrivo_worker.content.store import PgCandidateStore
from nutrivo_worker.db import connect

KEY = "TEST.T736.LOCK"


@pytest.fixture
def conn():
    yield from pg_conn()


def _source(conn, celex, sha):
    return str(one(conn, "insert into ref.sources (kind, celex, title, url, language, licence, sha256, storage_path)"
                         " values ('eurlex', %s, 'Synthetic act', 'https://example.test/t736', 'sv', 'eu_reuse', %s, %s)"
                         " returning id", celex, sha, f"eurlex/{celex}/sv/{sha}.xhtml")["id"])


def test_K02_must_1_issue_736_no_accept_while_any_stored_copy_of_the_text_is_being_extracted(conn):
    """[K02.must.1] The lock on the text's other stored copy refuses the accept (P0052); one on another version of the
    act does not."""
    user = one(conn, "insert into auth.users (id, email) values (gen_random_uuid(), 't736@staff.test') returning id")["id"]
    conn.execute("insert into app.people (user_id, display_name, email) values (%s, 'sam', 't736@staff.test')", (user,))
    mine, again, later = (_source(conn, *a) for a in (("TEST-T736", "aa"), ("TEST-T736", "bb"), ("TEST-T736-LATER", "cc")))
    value = json.dumps({"extraction": {"found": True, "params": {"particular": "synthetic", "conditions": []},
                                       "article_ref": "Synthetic Act Art. 1", "excerpt": "Synthetic excerpt."},
                        "verified": True, "prompt_version": "test.v1"})
    cand = one(conn, "insert into ref.rule_candidates (source_id, article, proposed_rule_key, first_value, second_value,"
                     " agree) values (%s, 'Art. 1', %s, %s, %s, true) returning id", mine, KEY, value, value)["id"]
    conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(
        {"sub": str(user), "role": "authenticated", "app_metadata": {"nutrivo_staff": True}}),))
    conn.execute("set local role authenticated")

    def accept():
        with conn.transaction():
            return one(conn, "select app.accept_candidate(%s, 'first', 'Synthetic', 'mandatory_particular',"
                             " 'mandatory_particulars', 'EU', '{\"all\": []}', 'new_obligation') as r", cand)["r"]

    worker = connect(DSN)
    try:
        with PgCandidateStore(worker).locked(again, KEY), pytest.raises(psycopg.Error, match="is running") as refused:
            accept()
        assert refused.value.sqlstate == "P0052"
        with PgCandidateStore(worker).locked(later, KEY):
            assert accept()["version"] == 1
    finally:
        worker.close()
