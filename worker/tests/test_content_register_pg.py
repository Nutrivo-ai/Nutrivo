"""T-212 on real Postgres: PgRegisterReader reads the species strings of the newest imported register pull from
ref.feed_additives, unsplit and as stored, and leaves out rows an older pull wrote.

Runs against the local Supabase database or NUTRIVO_TEST_DATABASE_URL, and skips where there is none. Identification
numbers and species strings are test data (TEST-T212-*); it deletes only the rows it created."""
import os

import psycopg
import pytest

from nutrivo_worker.content.store import PgRegisterReader
from nutrivo_worker.db import connect

DSN = os.environ.get("NUTRIVO_TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres")


def _source(c, sha, created):
    return c.execute(
        """insert into ref.sources (kind, title, url, licence, retrieved_at, sha256, storage_path, created_at)
           values ('register', 'test:t212', 'https://ec.europa.eu/food/food-feed-portal/backend/api/test',
                   'eu_reuse', now(), %s, 'register/feed-additives/policy-items/' || %s || '.json', %s)
           returning id""", (sha, sha, created)).fetchone()["id"]


@pytest.fixture
def conn():
    try:
        c = connect(DSN)
    except psycopg.OperationalError:
        pytest.skip("no local database; run make db-start")
    older = _source(c, "a" * 64, "2999-01-01")
    newer = _source(c, "b" * 64, "2999-06-01")
    _source(c, "c" * 64, "2999-12-01")        # a newer pull that wrote no row is not the snapshot
    rows = [("TEST-T212-1", ["Test cats and dogs", "Test dogs"], newer),
            ("TEST-T212-2", ["Test cats and dogs", None, "  "], newer),
            ("TEST-T212-3", ["Test stale species"], older)]
    for rid, species, src in rows:
        c.execute("insert into ref.feed_additives (jurisdiction, id, name, species, source_id) values ('EU', %s, 'test', %s, %s)",
                  (rid, species, src))
    yield c, str(newer)
    c.execute("delete from ref.feed_additives where id like 'TEST-T212-%%'")
    c.execute("delete from ref.sources where title = 'test:t212'")
    c.close()


def test_T212_the_register_snapshot_is_the_newest_pull_that_wrote_rows_with_its_distinct_species(conn):
    c, newer = conn
    snap = PgRegisterReader(c, "EU").snapshot()
    assert snap is not None and snap.source_id == newer and snap.sha256 == "b" * 64
    assert snap.species == ("Test cats and dogs", "Test dogs")


def test_T231_K02_main_the_snapshot_serves_register_strings_without_raw_html_once_each(conn):
    c, newer = conn
    c.execute("insert into ref.feed_additives (jurisdiction, id, name, species, source_id) values ('EU', %s, 'test', %s, %s)",
              ("TEST-T212-4", ["Test <b>dogs</b>", "Test cats and dogs<br>&nbsp;"], newer))
    snap = PgRegisterReader(c, "EU").snapshot()
    # the strings as served but for their markup, each once: what the keys read and the candidate pins
    assert snap is not None and snap.species == ("Test cats and dogs", "Test dogs")
