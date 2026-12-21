"""T-1129 on real Postgres: a fetched Lovdata text becomes one national_gazette row with its publisher, notice and
licence, which the database takes as a stored official text in nb only; storage is faked.

Runs against the local Supabase database or NUTRIVO_TEST_DATABASE_URL (tests/pgtest.py). It deletes only the rows it
created (a test-only url)."""
import dataclasses
from datetime import UTC, datetime

import pytest
from pgtest import connect_or_skip
from test_sources_lovdata import SOURCES, channel, client

from nutrivo_worker.db import connect
from nutrivo_worker.sources import lovdata
from nutrivo_worker.sources.store import Meta, PgSourceStore, StorageError

NOW = datetime(2026, 12, 21, 14, 30, tzinfo=UTC)
TEST_URL = "https://api.lovdata.no/v1/publicData/get/test-t1129.tar.bz2"


class FakeStorage:
    def __init__(self, fail=False):
        self.puts, self.fail = [], fail

    def put(self, bucket, path, body, content_type):
        if self.fail:
            raise StorageError("storage upload to sources answered HTTP 500")
        self.puts.append((bucket, path, content_type))


class UrlStore(PgSourceStore):
    """PgSourceStore with each document moved under a test-only url, so a real run's rows never collide."""

    def save_national(self, doc, meta, retrieved_at):
        return super().save_national(dataclasses.replace(doc, url=f"{TEST_URL}#{doc.member}"), meta, retrieved_at)


@pytest.fixture
def conn():
    c = connect_or_skip(connect)
    yield c
    c.execute("delete from ref.sources where url like %s", (TEST_URL + "#%",))
    c.close()


def rows(conn):
    return conn.execute("select * from ref.sources where url like %s order by url", (TEST_URL + "#%",)).fetchall()


def test_K06_main_K06_must_1_fetched_texts_are_stored_official_sources_in_nb(conn):
    storage = FakeStorage()
    results = lovdata.run([channel()], client(), UrlStore(conn, storage), now=lambda: NOW)
    assert {r.status for r in results} == {"stored"}
    stored = rows(conn)
    assert len(stored) == 5 and len(storage.puts) == 5
    for row in stored:
        assert (row["kind"], row["language"], row["licence"], row["celex"]) == ("national_gazette", "nb", "nlod_2_0",
                                                                                None)
        assert row["retrieved_at"] == NOW and len(row["sha256"]) == 64
        assert ("sources", row["storage_path"], "text/html") in storage.puts
        official = conn.execute("select private.stored_official_source(%s, 'nb') as nb, "
                                "private.stored_official_source(%s, 'en') as en", (row["id"], row["id"])).fetchone()
        assert official == {"nb": True, "en": False}


def test_K06_must_4_the_row_keeps_publisher_and_notice_verbatim(conn):
    lovdata.run([channel()], client(), UrlStore(conn, FakeStorage()), now=lambda: NOW)
    (c,) = lovdata.load_channels(SOURCES)
    for row in rows(conn):
        assert row["publisher"] == "Stiftelsen Lovdata" and row["notice"] == c.notice


def test_K06_main_same_snapshot_again_is_unchanged_and_uploads_nothing(conn):
    storage = FakeStorage()
    store = UrlStore(conn, storage)
    lovdata.run([channel()], client(), store, now=lambda: NOW)
    again = lovdata.run([channel()], client(), store, now=lambda: NOW)
    assert {r.status for r in again} == {"unchanged"} and len(rows(conn)) == 5 and len(storage.puts) == 5


def test_K06_fail_3_a_failed_upload_stores_no_row(conn, monkeypatch):
    from nutrivo_worker.sources import fetch
    monkeypatch.setattr(fetch.sentry_sdk, "capture_exception", lambda e: None)
    results = lovdata.run([channel()], client(), UrlStore(conn, FakeStorage(fail=True)), now=lambda: NOW)
    assert {(r.status, r.reason) for r in results} == {("failed", "storage_error")} and rows(conn) == []


def test_a_national_text_without_publisher_or_notice_is_never_written(conn):
    archive = lovdata.download(client(), channel(), [lovdata.member_name(channel().texts[0].id)])
    doc = lovdata.document(channel().texts[0], archive)
    with pytest.raises(StorageError):
        UrlStore(conn, FakeStorage()).save_national(doc, Meta(title="t", licence="nlod_2_0"), NOW)
    assert rows(conn) == []
