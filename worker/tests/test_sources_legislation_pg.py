"""T-1135 on real Postgres: a fetched legislation.gov.uk text becomes one national_gazette row per distinct body, with
the attribution T-1128's check requires, and the database takes it as a stored official text in its own language
only. Storage is faked. Runs against the local Supabase database or NUTRIVO_TEST_DATABASE_URL (tests/pgtest.py) and
deletes only the rows it created."""
import dataclasses
from datetime import UTC, datetime

import pytest
from pgtest import connect_or_skip
from test_sources_legislation import CH, T767, TODAY, client

from nutrivo_worker.db import connect
from nutrivo_worker.sources import legislation as lg
from nutrivo_worker.sources.store import Meta, PgSourceStore, StorageError

NOW = datetime(2026, 12, 21, 4, 0, tzinfo=UTC)
TEST_URL = "https://www.legislation.gov.uk/eur/2009/767/2025-11-13/data.xml#test:t1135"


class FakeStorage:
    def __init__(self, fail=False):
        self.puts, self.fail = [], fail

    def put(self, bucket, path, body, content_type):
        if self.fail:
            raise StorageError("storage upload to sources answered HTTP 500")
        self.puts.append((bucket, path, content_type))


@pytest.fixture
def conn():
    c = connect_or_skip(connect)
    yield c
    c.execute("delete from ref.sources where url = %s", (TEST_URL,))
    c.close()


@pytest.fixture(scope="module")
def doc():
    robots = lg.read_robots(c := client())
    return dataclasses.replace(lg.fetch_text(c, robots, T767, TODAY), url=TEST_URL)


def meta(doc):
    return Meta(title=lg.title_of(T767, doc) + " [test:t1135]", licence=CH.licence, publisher=CH.publisher,
                notice=CH.notice)


def rows(conn):
    return conn.execute("select * from ref.sources where url = %s", (TEST_URL,)).fetchall()


def test_K06_main_national_gazette_row_with_hash_language_url_and_storage_path(conn, doc):
    """[K06.main] One ref.sources row of kind national_gazette: sha256, en, the point-in-time URL, the object path."""
    storage = FakeStorage()
    status, source_id = PgSourceStore(conn, storage).save_national(doc, meta(doc), NOW)
    (row,) = rows(conn)
    assert status == "stored" and str(row["id"]) == source_id
    assert (row["kind"], row["celex"], row["language"], row["sha256"], row["retrieved_at"]) == (
        "national_gazette", None, "en", doc.sha256, NOW)
    assert row["storage_path"] == f"national/legislation_gov_uk/eur/2009/767/en/{doc.sha256}.xml"
    assert storage.puts == [("sources", row["storage_path"], "application/xml")]
    assert PgSourceStore(conn, storage).save_national(doc, meta(doc), NOW) == ("unchanged", source_id)
    assert len(rows(conn)) == 1 and len(storage.puts) == 1


def test_K06_must_4_the_row_keeps_publisher_ogl_and_notice_and_is_a_stored_official_text_in_en_only(conn, doc):
    """[K06.must.4] The row passes T-1128's attribution check, and private.stored_official_source takes it for en
    and refuses it for any other language (K06.must.2's database guard)."""
    _, source_id = PgSourceStore(conn, FakeStorage()).save_national(doc, meta(doc), NOW)
    (row,) = rows(conn)
    assert (row["publisher"], row["licence"], row["notice"]) == (CH.publisher, "ogl", CH.notice)
    official = conn.execute("select private.stored_official_source(%s, 'en') as en, "
                            "private.stored_official_source(%s, 'cy') as cy", (source_id, source_id)).fetchone()
    assert (official["en"], official["cy"]) == (True, False)


def test_K06_fail_3_a_failed_upload_leaves_no_row(conn, doc):
    """[K06.fail.3] Nothing stored: the object is uploaded before the row is written, so a failed upload writes none."""
    with pytest.raises(StorageError):
        PgSourceStore(conn, FakeStorage(fail=True)).save_national(doc, meta(doc), NOW)
    assert rows(conn) == []


def test_a_national_text_without_its_attribution_is_refused_before_any_write(conn, doc):
    storage = FakeStorage()
    with pytest.raises(StorageError, match="K06.must.4"):
        PgSourceStore(conn, storage).save_national(doc, Meta(title="x", licence="ogl"), NOW)
    assert rows(conn) == [] and storage.puts == []
