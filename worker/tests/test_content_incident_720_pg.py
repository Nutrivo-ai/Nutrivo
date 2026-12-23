"""Incident #720 on real Postgres: the recovery is insert-only, and a text stored with its chunk framing is never read.

On 23 Dec 2026 two content-staging runs stored every EUR-Lex text with HTTP chunk framing inside it (the reader fault
of #720), each as a new, newest ref.sources row. Readers take the newest row per celex and language. So a re-fetch of
the true text, whose bytes an older row already holds, must store a new row rather than answer `unchanged`, and the
content readers must refuse a framed body if one is ever read. Nothing here updates or deletes a ref.sources row.

The body is the recorded real 767/2009 text (tests/recordings/eurlex, via test_sources.client) under a test-only celex;
the framed body is that text with the framing CPython 3.12's read(-1) left in it. Storage is faked."""
import dataclasses
import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from pgtest import connect_or_skip
from test_sources import client

from nutrivo_worker.content.extract import SourceRefused, check_body
from nutrivo_worker.content.store import PgSourceReader
from nutrivo_worker.db import connect
from nutrivo_worker.sources import eurlex
from nutrivo_worker.sources.store import Meta, PgSourceStore

CELEX = "09999R9720-20181226"     # test-only, so no real row collides
META = Meta(title="Regulation (EC) No 767/2009 · consolidated text 2018-12-26 [test:720]")
T0 = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)


class FakeStorage:
    def __init__(self):
        self.objects = {}

    def put(self, bucket, path, body, content_type):
        self.objects.setdefault((bucket, path), body)       # an object already there is kept, as Storage does

    def get(self, bucket, path, **kw):
        return self.objects[(bucket, path)]


def framed(body: bytes, chunk: int = 8192) -> bytes:
    """What CPython 3.12's HTTPResponse.read(-1) returned for a chunked answer: chunk one, then the raw stream."""
    return body[:chunk] + b"".join(b"\r\n%x\r\n%s" % (len(body[i:i + chunk]), body[i:i + chunk])
                                   for i in range(chunk, len(body), chunk)) + b"\r\n0\r\n\r\n"


@pytest.fixture
def conn():
    c = connect_or_skip(connect)
    yield c
    c.execute("delete from ref.sources where celex = %s", (CELEX,))      # the test's own rows only
    c.close()


@pytest.fixture(scope="module")
def true_doc():
    return dataclasses.replace(eurlex.fetch(client(), "02009R0767-20181226", "da"), celex=CELEX)


def test_720_refetch_after_a_framed_row_stores_the_true_text_as_the_newest_row(conn, true_doc):
    bad_body = framed(true_doc.body)
    bad_doc = dataclasses.replace(true_doc, body=bad_body, sha256=hashlib.sha256(bad_body).hexdigest())
    storage = FakeStorage()
    store = PgSourceStore(conn, storage)

    first = store.save(true_doc, META, T0)                                  # 20 Dec: the true text
    bad = store.save(bad_doc, META, T0 + timedelta(days=3))                # 23 Dec: the framed read
    again = store.save(true_doc, META, T0 + timedelta(days=3, hours=4))    # after the fix: the true text again
    assert [first[0], bad[0], again[0]] == ["stored", "stored", "stored"]
    assert again[1] not in (first[1], bad[1])                               # a new row: nothing updated or deleted
    assert store.save(true_doc, META, T0 + timedelta(days=4)) == ("unchanged", again[1])

    rows = conn.execute("select id, sha256 from ref.sources where celex = %s order by created_at", (CELEX,)).fetchall()
    assert [r["sha256"] for r in rows] == [true_doc.sha256, bad_doc.sha256, true_doc.sha256]

    (newest,) = PgSourceReader(conn, storage).sources(CELEX[:1] + "9999R9720", ["da"])
    assert newest.id == again[1] and newest.sha256 == true_doc.sha256
    check_body(newest, PgSourceReader(conn, storage).body(newest))          # the true text reads

    framed_row = dataclasses.replace(newest, id=bad[1], sha256=bad_doc.sha256,
                                     storage_path=f"eurlex/{CELEX}/da/{bad_doc.sha256}.xhtml")
    with pytest.raises(SourceRefused) as refused:
        check_body(framed_row, storage.get("sources", framed_row.storage_path))
    assert refused.value.reason == "source_chunk_framed"
