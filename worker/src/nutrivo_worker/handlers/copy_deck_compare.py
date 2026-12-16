"""The `copy_deck_compare` job (T-309): a confirmed copy deck compared with the printed text of an extraction run of its
artwork version (nutrivo_worker.copydeck.compare), stored as quality notes in app.copy_deck_comparisons and
app.copy_deck_comparison_notes. Never a verdict: nothing here reads or writes a check or a finding.

- **Input.** The payload holds `artwork_version_id`, `copy_deck_id`, `confirmation_id` and `extraction_run_id` only
  (the artwork version scopes the job to its product's readers). They are queued by
  app.confirm_copy_deck (the latest finished run) and by a finished extraction of an artwork version whose current deck
  is confirmed. A confirmation that is not the deck's, or a run of another artwork version, fails the job (ids only).
- **Superseded first.** A deck a newer upload replaced before the comparison runs is not compared.
- **Idempotent** per (confirmation, run): the comparison is unique on the pair and inserted first with
  `on conflict do nothing`, then its notes, in one transaction; the database checks the counts at commit.
- **Observability.** The job's Sentry transaction comes from the runtime; progress and logs hold ids and counts, never
  deck or label text."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import sentry_sdk

from ..copydeck import COMPARATOR_VERSION, THRESHOLD, Comparison, DeckEntry, PrintedLine, PrintedPanel, compare
from ..errors import PermanentJobError
from ..jobs import Job, JobContext, handler
from ..logs import get_logger, kv

log = get_logger(__name__)


@dataclass(frozen=True)
class Target:
    """The deck, its confirmation and the run, as the database holds them."""

    workspace_id: str
    product_id: str
    artwork_version_id: str
    copy_deck_id: str
    confirmation_id: str
    extraction_run_id: str
    superseded: bool


class CompareStore(Protocol):
    def target(self, copy_deck_id: str, confirmation_id: str, extraction_run_id: str) -> Target | None: ...
    def comparison_for(self, confirmation_id: str, extraction_run_id: str) -> dict[str, Any] | None: ...
    def entries(self, confirmation_id: str) -> list[DeckEntry]: ...
    def panels(self, extraction_run_id: str) -> list[PrintedPanel]: ...
    def persist(self, target: Target, result: Comparison) -> dict[str, Any]: ...


def summary(row: dict[str, Any]) -> dict[str, Any]:
    return {"stage": "done", "copy_deck_comparison_id": str(row["id"]), "languages": len(row["languages"]),
            "matched": row["matched"], "missing_on_artwork": row["missing_on_artwork"],
            "not_in_copy_deck": row["not_in_copy_deck"], "changed": row["changed"]}


def run_copy_deck_compare(job: Job, ctx: JobContext, store: CompareStore) -> dict[str, Any] | None:
    ids = [job.payload.get(k) for k in ("copy_deck_id", "confirmation_id", "extraction_run_id")]
    if not all(ids):
        raise PermanentJobError(f"copy_deck_compare job {job.id} needs copy_deck_id, confirmation_id and extraction_run_id")
    try:
        deck_id, conf_id, run_id = (str(uuid.UUID(str(i))) for i in ids)
    except ValueError as exc:
        raise PermanentJobError(f"copy_deck_compare job {job.id}: an id in its payload is not a uuid") from exc
    target = store.target(deck_id, conf_id, run_id)
    av = job.payload.get("artwork_version_id")
    if target is not None and av is not None and str(av) != target.artwork_version_id:
        target = None                         # the payload's artwork version is not the deck's
    if target is None:
        raise PermanentJobError(f"copy_deck_compare job {job.id}: the confirmation is not this deck's, or the run is "
                                "not of its artwork version")
    sentry_sdk.set_tag("copy_deck_id", deck_id)
    done = store.comparison_for(conf_id, run_id)
    if done is not None:
        log.info("copy deck already compared", extra=kv(copy_deck_id=deck_id, copy_deck_comparison_id=done["id"]))
        ctx.heartbeat(**summary(done))
        return done
    if target.superseded:
        log.info("copy deck superseded before its comparison", extra=kv(copy_deck_id=deck_id))
        ctx.heartbeat(stage="done", outcome="superseded")
        return None

    ctx.heartbeat(stage="comparing", copy_deck_id=deck_id, extraction_run_id=run_id)
    result = compare(store.entries(conf_id), store.panels(run_id))
    ctx.heartbeat(stage="saving")
    row = store.persist(target, result)
    log.info("copy deck compared", extra=kv(copy_deck_id=deck_id, copy_deck_comparison_id=row["id"],
                                            extraction_run_id=run_id, languages=len(row["languages"]),
                                            matched=row["matched"], missing_on_artwork=row["missing_on_artwork"],
                                            not_in_copy_deck=row["not_in_copy_deck"], changed=row["changed"]))
    ctx.heartbeat(**summary(row))
    return row


class PgCompareStore:
    def __init__(self, conn: Any):           # a psycopg connection with dict rows (nutrivo_worker.db.connect)
        self.conn = conn

    def target(self, copy_deck_id: str, confirmation_id: str, extraction_run_id: str) -> Target | None:
        row = self.conn.execute(
                """select c.workspace_id, c.product_id, c.artwork_version_id,
                          exists (select 1 from app.copy_decks n where n.supersedes = c.id) as superseded
                     from app.copy_decks c
                     join app.copy_deck_confirmations k on k.copy_deck_id = c.id and k.id = %s
                     join app.extraction_runs r on r.id = %s and r.artwork_version_id = c.artwork_version_id
                                               and r.workspace_id = c.workspace_id
                    where c.id = %s""", (confirmation_id, extraction_run_id, copy_deck_id)).fetchone()
        if row is None:
            return None
        return Target(str(row["workspace_id"]), str(row["product_id"]), str(row["artwork_version_id"]), copy_deck_id,
                      confirmation_id, extraction_run_id, row["superseded"])

    _ROW = """select id, languages, matched, missing_on_artwork, not_in_copy_deck, changed
                from app.copy_deck_comparisons where confirmation_id = %s and extraction_run_id = %s"""

    def comparison_for(self, confirmation_id: str, extraction_run_id: str) -> dict[str, Any] | None:
        return self.conn.execute(self._ROW, (confirmation_id, extraction_run_id)).fetchone()

    def entries(self, confirmation_id: str) -> list[DeckEntry]:
        rows = self.conn.execute(
            """select t.id, t.ordinal, m.language, m.section, t.text
                 from app.copy_deck_mappings m join app.copy_deck_texts t on t.id = m.text_id
                where m.confirmation_id = %s and m.language is not null
                order by t.ordinal""", (confirmation_id,)).fetchall()
        return [DeckEntry(str(r["id"]), r["ordinal"], r["language"], r["section"], r["text"]) for r in rows]

    def panels(self, extraction_run_id: str) -> list[PrintedPanel]:
        panels = self.conn.execute(
            """select id, panel_index, language, status from app.artwork_panels
                where extraction_run_id = %s order by panel_index, id""", (extraction_run_id,)).fetchall()
        lines = self.conn.execute(
            """select o.panel_id, o.id, o.text from app.text_objects o
                 join app.artwork_panels p on p.id = o.panel_id
                where p.extraction_run_id = %s and p.status = 'extracted'
                order by o.panel_id, o.reading_order nulls last, o.id""", (extraction_run_id,)).fetchall()
        by_panel: dict[str, list[PrintedLine]] = {}
        for r in lines:
            by_panel.setdefault(str(r["panel_id"]), []).append(PrintedLine(str(r["id"]), r["text"]))
        return [PrintedPanel(str(p["id"]), p["panel_index"], p["language"], p["status"],
                             tuple(by_panel.get(str(p["id"]), ()))) for p in panels]

    def persist(self, target: Target, result: Comparison) -> dict[str, Any]:
        with self.conn.transaction():
            row = self.conn.execute(
                """insert into app.copy_deck_comparisons (workspace_id, product_id, artwork_version_id, copy_deck_id,
                                                          confirmation_id, extraction_run_id, comparator_version,
                                                          threshold, languages, deck_only_languages, matched,
                                                          missing_on_artwork, not_in_copy_deck, changed)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (confirmation_id, extraction_run_id) do nothing returning id""",
                (target.workspace_id, target.product_id, target.artwork_version_id, target.copy_deck_id,
                 target.confirmation_id, target.extraction_run_id, COMPARATOR_VERSION, THRESHOLD, result.languages,
                 result.deck_only_languages, result.matched, result.count("missing_on_artwork"),
                 result.count("not_in_copy_deck"), result.count("changed"))).fetchone()
            if row is not None and result.notes:     # this attempt owns the comparison: write its notes
                with self.conn.cursor() as cur:
                    cur.executemany(
                        """insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id,
                                                                       comparison_id, ordinal, kind, language, section,
                                                                       deck_text_id, deck_text, printed_text, panel_ids,
                                                                       text_object_ids, similarity)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(target.workspace_id, target.product_id, target.copy_deck_id, row["id"], i, n.kind, n.language,
                          n.section, n.deck_text_id, n.deck_text, n.printed_text, list(n.panel_ids),
                          list(n.text_object_ids), n.similarity) for i, n in enumerate(result.notes)])
        done = self.comparison_for(target.confirmation_id, target.extraction_run_id)
        assert done is not None
        return done


@handler("copy_deck_compare")
def copy_deck_compare(job: Job, ctx: JobContext) -> None:
    conn = getattr(ctx.store, "conn", None)
    if conn is None:
        raise PermanentJobError("the copy_deck_compare handler needs the Postgres store")
    run_copy_deck_compare(job, ctx, PgCompareStore(conn))
