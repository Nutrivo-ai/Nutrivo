"""Where fetched texts go: the private 'sources' bucket, content-addressed, and one ref.sources row per distinct body.

Idempotent for EUR-Lex texts by (kind, celex, language) and the newest row's sha256 (bytes an older row holds, behind
a newer one, are stored again: #720), by (kind, url, sha256) for register pulls and by (kind, url, language, sha256)
for national texts (K06): the same bytes again give `unchanged` and no new row. The object is uploaded before the row is inserted, so a row never
points at a missing object; an object already present under its own hash is the same bytes and counts as uploaded. ref.sources is staff tooling (service role only) and carries no
status: nothing here accepts anything."""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol
from urllib.parse import quote

from psycopg.rows import dict_row

from ..errors import SafeError
from .eurlex import Document
from .http import Transport, TransportError, UrllibTransport

if TYPE_CHECKING:
    from .register import Pull

BUCKET = "sources"


class StorageError(SafeError):
    reason = "storage_error"

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class StorageNotFound(StorageError):
    """The object is not there (Supabase answers 404, or 400 with a 404 in its JSON body): retrying will not bring it."""

    reason = "storage_not_found"


@dataclass(frozen=True)
class Meta:
    title: str
    licence: str = "eu_reuse"
    publisher: str | None = None    # national_gazette (K06.must.4) and the GB additive register (T-1136, OGL v3)
    notice: str | None = None


class NationalText(Protocol):
    """A national official text as fetched (K06): its channel, the publisher's id for it, and the bytes as served."""

    @property
    def channel(self) -> str: ...
    @property
    def id(self) -> str: ...
    @property
    def language(self) -> str: ...
    @property
    def url(self) -> str: ...
    @property
    def content_type(self) -> str: ...
    @property
    def extension(self) -> str: ...
    @property
    def body(self) -> bytes: ...
    @property
    def sha256(self) -> str: ...


Stored = tuple[Literal["stored", "unchanged"], str]


class SourceStore(Protocol):
    def save(self, doc: Document, meta: Meta, retrieved_at: datetime) -> Stored: ...


class NationalStore(Protocol):
    def save_national(self, doc: NationalText, meta: Meta, retrieved_at: datetime) -> Stored: ...


class PullStore(Protocol):
    def save_pull(self, pull: Pull, meta: Meta, retrieved_at: datetime) -> Stored: ...


def storage_path(doc: Document) -> str:
    """The object's path inside the 'sources' bucket, as ref.sources.storage_path holds it."""
    return f"eurlex/{doc.celex}/{doc.language}/{doc.sha256}.xhtml"


def national_path(doc: NationalText) -> str:
    """A national text's path inside the 'sources' bucket: `national/{channel}/{id}/{language}/{sha256}.{ext}`, e.g.
    `national/legislation_gov_uk/eur/2009/767/en/<sha256>.xml`."""
    return f"national/{doc.channel}/{doc.id}/{doc.language}/{doc.sha256}.{doc.extension}"


def pull_path(pull: Pull) -> str:
    """A register pull's path inside the 'sources' bucket: `register/{register}/{endpoint}/{sha256}.json`."""
    return f"register/{pull.register}/{pull.name}/{pull.sha256}.json"


class StorageClient:
    """Supabase Storage over its REST API with the service role key (worker only)."""

    def __init__(self, url: str, service_key: str, transport: Transport | None = None):
        self.url, self._key = url.rstrip("/"), service_key
        self.transport = transport or UrllibTransport(timeout_s=120)

    def put(self, bucket: str, path: str, body: bytes, content_type: str) -> None:
        headers: Mapping[str, str] = {"Authorization": f"Bearer {self._key}", "apikey": self._key,
                                      "Content-Type": content_type, "x-upsert": "false"}
        resp = self.transport.send("POST", f"{self.url}/storage/v1/object/{bucket}/{quote(path)}", headers, body)
        if resp.status in (200, 201):
            return
        if resp.status in (400, 409) and _already_exists(resp.body):
            return
        raise StorageError(f"storage upload to {bucket} answered HTTP {resp.status}", resp.status)

    def get_if_exists(self, bucket: str, path: str, **kw: Any) -> bytes | None:
        """Like get, but None when the object does not exist (Storage answers 400 or 404 for a missing object)."""
        try:
            return self.get(bucket, path, **kw)
        except StorageError as exc:
            if exc.status in (400, 404):
                return None
            raise

    def get(self, bucket: str, path: str, *, attempts: int = 3,
            sleep: Callable[[float], None] = time.sleep) -> bytes:
        """A stored object's bytes. Network errors and 5xx retry with backoff, `attempts` times in all."""
        headers: Mapping[str, str] = {"Authorization": f"Bearer {self._key}", "apikey": self._key}
        url = f"{self.url}/storage/v1/object/authenticated/{bucket}/{quote(path)}"
        last, status = "no attempt", None
        for attempt in range(attempts):
            if attempt:
                sleep(2.0 ** (attempt - 1))
            try:
                resp = self.transport.send("GET", url, headers)
            except TransportError as exc:
                last = str(exc)
                continue
            if resp.status == 200:
                return resp.body
            last, status = f"HTTP {resp.status}", resp.status
            if resp.status == 404 or (resp.status == 400 and _not_found(resp.body)):
                raise StorageNotFound(f"storage read from {bucket} failed (HTTP {resp.status}, not found)", status)
            if resp.status < 500:
                break
        raise StorageError(f"storage read from {bucket} failed ({last})", status)


def _not_found(body: bytes) -> bool:
    try:
        err = json.loads(body)
    except ValueError:
        return False
    return isinstance(err, dict) and (str(err.get("statusCode")) == "404" or err.get("code") == "NoSuchKey")


def _already_exists(body: bytes) -> bool:
    try:
        err = json.loads(body)
    except ValueError:
        return False
    return str(err.get("statusCode")) == "409" or err.get("error") == "Duplicate"


class PgSourceStore:
    def __init__(self, conn, storage: StorageClient):  # type: ignore[no-untyped-def]
        self.conn, self.storage = conn, storage

    def save(self, doc: Document, meta: Meta, retrieved_at: datetime) -> Stored:
        path = storage_path(doc)
        with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
            # `unchanged` only when the newest row of this text is these bytes: readers take the newest row per celex and
            # language (content.store.PgSourceReader), so bytes an older row holds are stored again as a new row, never
            # left behind a newer one. Incident #720: a re-fetch after the 23 Dec rows (stored with chunk framing) is
            # how the true text becomes the newest again, insert-only. The object at `path` may exist (put allows it).
            cur.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"ref.sources:eurlex:{doc.celex}:{doc.language}",))
            row = cur.execute("""select id, sha256 from ref.sources where kind = 'eurlex' and celex = %s and language = %s
                                  order by created_at desc, id desc limit 1""",
                              (doc.celex, doc.language)).fetchone()
            if row and row["sha256"] == doc.sha256:
                return "unchanged", str(row["id"])
            self.storage.put(BUCKET, path, doc.body, doc.content_type)
            row = cur.execute(
                """insert into ref.sources (kind, celex, title, url, language, licence, retrieved_at, sha256,
                                            storage_path)
                   values ('eurlex', %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                (doc.celex, meta.title, doc.url, doc.language, meta.licence, retrieved_at, doc.sha256, path)
            ).fetchone()
            return "stored", str(row["id"])

    def save_pull(self, pull: Pull, meta: Meta, retrieved_at: datetime) -> Stored:
        path = pull_path(pull)
        with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"ref.sources:register:{pull.url}:{pull.sha256}",))
            row = cur.execute("""select id from ref.sources where kind = 'register' and url = %s and sha256 = %s
                                  order by created_at limit 1""", (pull.url, pull.sha256)).fetchone()
            if row:
                return "unchanged", str(row["id"])
            self.storage.put(BUCKET, path, pull.body, pull.content_type)
            row = cur.execute(
                """insert into ref.sources (kind, title, url, language, licence, retrieved_at, sha256, storage_path,
                                            publisher, notice)
                   values ('register', %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                (meta.title, pull.url, pull.language, meta.licence, retrieved_at, pull.sha256, path, meta.publisher,
                 meta.notice)
            ).fetchone()
            return "stored", str(row["id"])

    def save_national(self, doc: NationalText, meta: Meta, retrieved_at: datetime) -> Stored:
        """K06: one national_gazette row per distinct body of a text (by url, language and sha256), with the
        publisher, notice and licence its attribution needs (K06.must.4). celex stays null: the publisher's id for the
        text is in its url and storage path."""
        if not (meta.publisher and meta.notice):
            raise StorageError("a national text is stored only with its publisher and notice (K06.must.4)")
        path = national_path(doc)
        with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        (f"ref.sources:national_gazette:{doc.url}:{doc.language}:{doc.sha256}",))
            row = cur.execute("""select id from ref.sources where kind = 'national_gazette' and url = %s
                                  and language = %s and sha256 = %s order by created_at limit 1""",
                              (doc.url, doc.language, doc.sha256)).fetchone()
            if row:
                return "unchanged", str(row["id"])
            self.storage.put(BUCKET, path, doc.body, doc.content_type)
            row = cur.execute(
                """insert into ref.sources (kind, title, url, language, licence, retrieved_at, sha256, storage_path,
                                            publisher, notice)
                   values ('national_gazette', %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                (meta.title, doc.url, doc.language, meta.licence, retrieved_at, doc.sha256, path, meta.publisher,
                 meta.notice)
            ).fetchone()
            return "stored", str(row["id"])
