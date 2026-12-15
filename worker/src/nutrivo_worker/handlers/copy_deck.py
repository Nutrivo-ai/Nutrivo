"""The `copy_deck` job (T-308): a registered copy deck read into its texts, each mapped by the model to a language and
a section or left unplaced, for a person to confirm (app.confirm_copy_deck). Nothing is compared or judged here.

- **Input.** The payload holds `artwork_version_id` and `copy_deck_id` only (app.register_copy_deck). The row gives
  the storage path and hash; only `<ws>/<product>/<artwork_version>/<sha256>.<format>` of this deck is read from the
  private `copy_decks` bucket with the service role, and the bytes must hash to it. Any other path, a missing object
  or a hash mismatch fails the job (PermanentJobError, ids only); other storage answers retry.
- **Superseded first.** A deck replaced by a newer upload before its read starts is not read (no model call).
- **All or nothing (Q4 on #584).** A file that cannot be read is one `failed` app.copy_deck_reads row with its reason
  (unsupported_format, too_large, encrypted, no_text, corrupt, too_many_texts) and no text. A model failure is the
  same with model_unavailable, the one model code agreed on #584: an unavailable model after the job's last attempt
  (earlier attempts retry), or a refusal or unusable output at once (the log keeps the exact reason). Otherwise one `read` row and every text, in one transaction; the database checks the counts
  at commit.
- **Idempotent** per deck: the read row is unique per deck and inserted first with `on conflict do nothing`, so a
  retry, a duplicate message or a reaped job writes nothing new.
- **Observability.** Sentry and Langfuse traces come from the runtime and nutrivo_worker.models; progress holds stage
  and counts, logs hold ids and codes, never deck text."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Protocol

import psycopg
import sentry_sdk
from psycopg.types.json import Jsonb

from ..copydeck import PROMPT_VERSION, READER_VERSION, DeckText, Placement, ReadFailure, map_texts, read_deck
from ..errors import ModelError, ModelOutputInvalid, ModelRefused, ModelUnavailable, PermanentJobError
from ..jobs import Job, JobContext, handler
from ..logs import get_logger, kv
from ..sources.store import StorageClient, StorageNotFound

log = get_logger(__name__)

BUCKET = "copy_decks"
MODEL_FAILURES: tuple[type[ModelError], ...] = (ModelUnavailable, ModelRefused, ModelOutputInvalid)


@dataclass(frozen=True)
class Deck:
    id: str
    workspace_id: str
    product_id: str
    artwork_version_id: str
    file_sha256: str
    storage_path: str
    file_format: str
    superseded: bool

    @property
    def expected_path(self) -> str:
        return f"{self.workspace_id}/{self.product_id}/{self.artwork_version_id}/{self.file_sha256}.{self.file_format}"


@dataclass
class Outcome:
    """What the read wrote: 'read' with its texts and placements, or 'failed' with its reason."""

    status: str
    reason_code: str | None = None
    texts: list[DeckText] | None = None
    placements: dict[int, Placement] | None = None


class CopyDeckStore(Protocol):
    def deck(self, copy_deck_id: str) -> Deck | None: ...
    def read_for(self, copy_deck_id: str) -> dict[str, Any] | None: ...
    def languages(self) -> list[str]: ...
    def persist(self, deck: Deck, outcome: Outcome, model_call_ids: list[str]) -> dict[str, Any]: ...


def summary(read: dict[str, Any]) -> dict[str, Any]:
    return {"stage": "done", "copy_deck_read_id": str(read["id"]), "status": read["status"],
            "reason_code": read["reason_code"], "texts": read["text_count"], "unplaced": read["unplaced_count"],
            "languages": len(read["languages"])}


def run_copy_deck(job: Job, ctx: JobContext, store: CopyDeckStore, fetch: Any, call_store: Any = None,
                  max_attempts: int | None = None) -> dict[str, Any] | None:
    deck_id = job.payload.get("copy_deck_id")
    if not deck_id:
        raise PermanentJobError(f"copy_deck job {job.id} has no copy_deck_id")
    deck = store.deck(str(deck_id))
    if deck is None:
        raise PermanentJobError(f"copy deck {deck_id} not found")
    sentry_sdk.set_tag("copy_deck_id", deck.id)
    done = store.read_for(deck.id)
    if done is not None:
        log.info("copy deck already read", extra=kv(copy_deck_id=deck.id, copy_deck_read_id=done["id"]))
        ctx.heartbeat(**summary(done))
        return done
    if deck.superseded:
        log.info("copy deck superseded before its read", extra=kv(copy_deck_id=deck.id))
        ctx.heartbeat(stage="done", outcome="superseded")
        return None
    if deck.storage_path != deck.expected_path:
        # register_copy_deck checks the path, and the service role reads past Storage RLS: only the deck's own
        # content-addressed object may ever be read.
        raise PermanentJobError(f"copy deck {deck.id}: the storage path is not this deck's own")

    ctx.heartbeat(stage="reading", copy_deck_id=deck.id)
    try:
        data = fetch(BUCKET, deck.storage_path)
    except StorageNotFound as exc:
        raise PermanentJobError(f"copy deck {deck.id}: the file is missing from storage") from exc
    if hashlib.sha256(data).hexdigest() != deck.file_sha256:
        raise PermanentJobError(f"copy deck {deck.id}: the stored file does not match its registered hash")

    calls: list[str] = []
    try:
        _, texts = read_deck(data)
    except ReadFailure as exc:
        outcome = Outcome("failed", exc.code)
    else:
        ctx.heartbeat(stage="mapping", texts=len(texts))
        capture = _CaptureCallIds(call_store, calls) if call_store is not None else None
        try:
            placements = map_texts(texts, store.languages(), workspace_id=deck.workspace_id, store=capture,
                                   on_batch=lambda n, of: ctx.heartbeat(stage="mapping", texts=len(texts), batch=n,
                                                                        batches=of))
        except MODEL_FAILURES as exc:
            last = max_attempts if max_attempts is not None else ctx.settings.max_attempts
            if isinstance(exc, ModelUnavailable) and job.attempts < last:
                raise                         # transient: the runtime retries with backoff
            log.warning("copy deck mapping withheld", extra=kv(copy_deck_id=deck.id, reason=exc.reason))
            outcome = Outcome("failed", "model_unavailable")
        else:
            outcome = Outcome("read", None, texts, placements)

    ctx.heartbeat(stage="saving")
    read = store.persist(deck, outcome, calls)
    log.info("copy deck read", extra=kv(copy_deck_id=deck.id, copy_deck_read_id=read["id"], status=read["status"],
                                        reason_code=read["reason_code"], texts=read["text_count"],
                                        unplaced=read["unplaced_count"], languages=len(read["languages"])))
    ctx.heartbeat(**summary(read))
    return read


class _CaptureCallIds:
    """Writes each app.model_calls row and keeps its id for app.copy_deck_reads.model_call_ids."""

    def __init__(self, conn: Any, ids: list[str]):
        self.conn, self.ids = conn, ids

    def insert_model_call(self, row: dict[str, Any]) -> str:
        r = self.conn.execute(
            """insert into app.model_calls (workspace_id, purpose, provider, model_id, prompt_version, input_hash,
                                            output, input_tokens, output_tokens, cost_eur, latency_ms)
               values (%(workspace_id)s, %(purpose)s, %(provider)s, %(model_id)s, %(prompt_version)s,
                       %(input_hash)s, %(output)s, %(input_tokens)s, %(output_tokens)s, %(cost_eur)s,
                       %(latency_ms)s) returning id""",
            {**row, "output": Jsonb(row.get("output"))}).fetchone()
        self.ids.append(str(r["id"]))
        return str(r["id"])


class PgCopyDeckStore:
    def __init__(self, conn: Any):           # a psycopg connection with dict rows (nutrivo_worker.db.connect)
        self.conn = conn

    def deck(self, copy_deck_id: str) -> Deck | None:
        try:
            row = self.conn.execute(
                """select c.id, c.workspace_id, c.product_id, c.artwork_version_id, c.file_sha256, c.storage_path,
                          c.file_format,
                          exists (select 1 from app.copy_decks n where n.supersedes = c.id) as superseded
                     from app.copy_decks c where c.id = %s""", (copy_deck_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:     # not a uuid
            return None
        if row is None:
            return None
        return Deck(str(row["id"]), str(row["workspace_id"]), str(row["product_id"]), str(row["artwork_version_id"]),
                    row["file_sha256"], row["storage_path"], row["file_format"], row["superseded"])

    def read_for(self, copy_deck_id: str) -> dict[str, Any] | None:
        return self.conn.execute(
            """select id, status, reason_code, text_count, unplaced_count, languages from app.copy_deck_reads
                where copy_deck_id = %s""", (copy_deck_id,)).fetchone()

    def languages(self) -> list[str]:
        rows = self.conn.execute(
            "select distinct unnest(languages) as l from ref.jurisdictions order by 1").fetchall()
        return [r["l"] for r in rows]

    def persist(self, deck: Deck, outcome: Outcome, model_call_ids: list[str]) -> dict[str, Any]:
        texts = outcome.texts or []
        placements = outcome.placements or {}
        languages = sorted({p.language for p in placements.values() if p.language})
        unplaced = sum(1 for t in texts if not placements[t.ordinal].placed)
        with self.conn.transaction():
            row = self.conn.execute(
                """insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, reason_code,
                                                    text_count, unplaced_count, languages, model_call_ids,
                                                    prompt_version, reader_version)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (copy_deck_id) do nothing returning id""",
                (deck.workspace_id, deck.product_id, deck.id, outcome.status, outcome.reason_code, len(texts),
                 unplaced, languages, model_call_ids,
                 f"copy_deck_mapping.{PROMPT_VERSION}" if model_call_ids else None, READER_VERSION)).fetchone()
            if row is not None and texts:      # this attempt owns the read: write its texts
                with self.conn.cursor() as cur:
                    cur.executemany(
                        """insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal,
                                                            text, location, language, section, confidence,
                                                            unplaced_reason)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(deck.workspace_id, deck.product_id, deck.id, row["id"], t.ordinal, t.text,
                          Jsonb(t.location), placements[t.ordinal].language, placements[t.ordinal].section,
                          placements[t.ordinal].confidence, placements[t.ordinal].unplaced_reason) for t in texts])
        read = self.read_for(deck.id)
        assert read is not None
        return read


@handler("copy_deck")
def copy_deck(job: Job, ctx: JobContext) -> None:
    conn = getattr(ctx.store, "conn", None)
    if conn is None:
        raise PermanentJobError("the copy_deck handler needs the Postgres store")
    storage = StorageClient(*ctx.settings.require_storage())
    run_copy_deck(job, ctx, PgCopyDeckStore(conn), storage.get, call_store=conn)
