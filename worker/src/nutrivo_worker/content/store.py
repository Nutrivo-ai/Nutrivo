"""ref.sources and ref.rule_candidates over DATABASE_URL (service role; staff tooling only, docs/03).

One candidate per (source_id, proposed_rule_key), under an advisory lock held for the whole pair, so two runs never
write the same candidate twice. Writes are limited to `first_value` on insert and `second_value`,
`agree` and `decision` (pending or needs_review) while the candidate is undecided. Nothing here can write
ref.rules or ref.rule_versions or set a decision a person makes."""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..db import PgStore
from ..markup import strip_markup
from ..sources.store import BUCKET, StorageClient
from .extract import OPEN_DECISIONS, Candidate, RegisterSnapshot, SourceRow
from .terms import Evidence


class PgSourceReader:
    def __init__(self, conn, storage: StorageClient):  # type: ignore[no-untyped-def]
        self.conn, self.storage = conn, storage

    def sources(self, act: str, languages: list[str] | None) -> list[SourceRow]:
        """The latest stored text of `act` per language: its newest consolidated version, else the act as published.
        Rows of any kind are returned so the extraction refuses them visibly rather than skipping them silently."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(
                """select distinct on (language) id, kind, celex, language, title, url, sha256, storage_path
                     from ref.sources
                    where (celex = %(act)s or celex like %(consolidated)s)
                      and (%(langs)s::text[] is null or language = any(%(langs)s::text[]))
                    order by language, (celex like '0%%') desc, celex desc, created_at desc""",
                {"act": act, "consolidated": "0" + act[1:] + "-%", "langs": languages}).fetchall()
        return [SourceRow(str(r["id"]), r["kind"], r["celex"], r["language"], r["title"], r["url"], r["sha256"],
                          r["storage_path"]) for r in rows]

    def body(self, row: SourceRow) -> bytes:
        return self.storage.get(BUCKET, row.storage_path or "")

    def source(self, source_id: str) -> SourceRow | None:
        """One stored source by id: the text a term entry was read from (the T-317 backfill)."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""select id, kind, celex, language, title, url, sha256, storage_path
                                 from ref.sources where id = %s""", (source_id,)).fetchone()
        return SourceRow(str(r["id"]), r["kind"], r["celex"], r["language"], r["title"], r["url"], r["sha256"],
                         r["storage_path"]) if r else None


# The name a prompt reads for each register. A jurisdiction without one has no register to extract against.
REGISTER_NAMES = {"EU": "EU Register of Feed Additives", "UK-GB": "GB Register of Feed Additives"}


class PgRegisterReader:
    """One jurisdiction's register of feed additives as imported (the EU one: T-202; UK-GB: T-1136): the newest stored entries pull that ref.feed_additives
    rows were written from, and the distinct species strings of those rows, unsplit and as served but for raw HTML,
    which is stripped (T-231: `markup.strip_markup`; the engine and the register review compare the same way). Rows an
    earlier pull wrote and the newest does not support (`stale`, docs/12) are left out. None when nothing was
    imported."""

    def __init__(self, conn, jurisdiction: str):  # type: ignore[no-untyped-def]
        self.conn, self.jurisdiction = conn, jurisdiction

    def snapshot(self) -> RegisterSnapshot | None:
        with self.conn.cursor(row_factory=dict_row) as cur:
            src = cur.execute(
                """select s.id, s.sha256 from ref.sources s
                    where s.kind = 'register' and exists (select 1 from ref.feed_additives a
                                                          where a.source_id = s.id and a.jurisdiction = %s)
                    order by s.created_at desc, s.id desc limit 1""", (self.jurisdiction,)).fetchone()
            if src is None:
                return None
            species = cur.execute(
                """select distinct sp from ref.feed_additives a, unnest(a.species) as sp
                    where a.source_id = %s and a.jurisdiction = %s and sp is not null and btrim(sp) <> '' order by sp""",
                (src["id"], self.jurisdiction)).fetchall()
        strings = dict.fromkeys(strip_markup(r["sp"]) for r in species)
        return RegisterSnapshot(str(src["id"]), src["sha256"], tuple(sorted(s for s in strings if s.strip())),
                                REGISTER_NAMES[self.jurisdiction])


class PgCandidateStore:
    def __init__(self, conn):  # type: ignore[no-untyped-def]
        self.conn = conn

    @contextlib.contextmanager
    def locked(self, source_id: str, rule_key: str) -> Iterator[None]:
        """A session-level lock, not a transaction: each write commits on its own (the connection autocommits), so
        the first value survives a failed second call and the next run resumes there."""
        key = f"ref.rule_candidates:{source_id}:{rule_key}"
        self.conn.execute("select pg_advisory_lock(hashtextextended(%s, 0))", (key,))
        try:
            yield
        finally:
            self.conn.execute("select pg_advisory_unlock(hashtextextended(%s, 0))", (key,))

    def find(self, source_id: str, rule_key: str) -> Candidate | None:
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""select c.id, c.first_value, c.second_value, c.decision, c.reject_reason, c.reject_note,
                                      c.extract_again, p.reject_note as retry_note
                                 from ref.rule_candidates c
                                 left join ref.rule_candidates p on p.id::text = c.first_value ->> 'supersedes'
                                where c.source_id = %s and c.proposed_rule_key = %s
                                order by c.created_at desc limit 1""",
                            (source_id, rule_key)).fetchone()
        return Candidate(str(r["id"]), r["first_value"], r["second_value"], r["decision"], r["reject_reason"],
                         r["reject_note"], r["extract_again"], r["retry_note"]) if r else None

    def insert_first(self, source_id: str, rule_key: str, article: str, source_ref: str,
                     first_value: dict[str, Any]) -> str:
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""insert into ref.rule_candidates (source_id, article, source_ref, proposed_rule_key,
                                                                first_value)
                               values (%s, %s, %s, %s, %s) returning id""",
                            (source_id, article, source_ref, rule_key, Jsonb(first_value))).fetchone()
        return str(r["id"])

    def set_second(self, candidate_id: str, second_value: dict[str, Any], agree: bool, decision: str) -> bool:
        if decision not in OPEN_DECISIONS:
            raise ValueError(f"extraction never sets decision {decision!r}")
        cur = self.conn.execute("""update ref.rule_candidates set second_value = %s, agree = %s, decision = %s
                                    where id = %s and second_value is null and decision = any(%s)""",
                                (Jsonb(second_value), agree, decision, candidate_id, list(OPEN_DECISIONS)))
        return cur.rowcount == 1

    def insert_model_call(self, row: dict[str, Any]) -> None:
        PgStore(self.conn).insert_model_call(row)


class PgTermStore:
    """ref.term_entries over DATABASE_URL (service role). Inserts candidate entries only: status is the column default
    ('candidate'), ruleset_version stays null, and nothing here updates an entry or writes ref.term_decisions; a
    person accepts or rejects through app.decide_term (K03). Each entry's evidence (ref.term_evidence, T-317) is
    written with it, or later by the no-model backfill; evidence is insert-only too."""

    def __init__(self, conn):  # type: ignore[no-untyped-def]
        self.conn = conn

    @contextlib.contextmanager
    def locked(self, source_id: str, group: str) -> Iterator[None]:
        key = f"ref.term_entries:{source_id}:{group}"
        self.conn.execute("select pg_advisory_lock(hashtextextended(%s, 0))", (key,))
        try:
            yield
        finally:
            self.conn.execute("select pg_advisory_unlock(hashtextextended(%s, 0))", (key,))

    def existing(self, source_id: str, language: str, term_keys: list[str], node: str) -> dict[str, tuple[str, str]]:
        """Entries already read from this source for this node, in any status: term key → (id, status). The same
        source read for another node (a EUR-Lex text for EU and for UK-NI) is a separate candidate (T-1154)."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute("""select distinct on (term_key) term_key, id, status from ref.term_entries
                                   where source_id = %s and language = %s and term_key = any(%s)
                                     and jurisdiction = %s and ruleset_version is null
                                   order by term_key, created_at""",
                               (source_id, language, term_keys, node)).fetchall()
        return {r["term_key"]: (str(r["id"]), r["status"]) for r in rows}

    def insert(self, term_key: str, language: str, term: str, kind: str, article_ref: str, source_id: str,
               evidence: Evidence, node: str) -> str:
        """The entry and its evidence (T-317) in one transaction: no candidate is written without the passage that
        located it. The entry is held for `node`, the node K01 extracts for (T-1154); one without a node is refused."""
        if not node:
            raise ValueError("T-1154: a term candidate is written for one node")
        with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id,
                                                           jurisdiction)
                               values (%s, %s, %s, %s, %s, %s, %s) returning id""",
                            (term_key, language, term, kind, article_ref, source_id, node)).fetchone()
            self._evidence(cur, str(r["id"]), source_id, evidence)
        return str(r["id"])

    @staticmethod
    def _evidence(cur, entry_id: str, source_id: str, e: Evidence) -> bool:  # type: ignore[no-untyped-def]
        r = cur.execute("""insert into ref.term_evidence (term_entry_id, source_id, unit_label, passage, replaces,
                                                          condition_required, language_required, replaced_term,
                                                          condition, language_named, located_by)
                           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                           on conflict (term_entry_id) do nothing returning id""",
                        (entry_id, source_id, e.unit_label, e.passage, e.replaces, e.condition_required,
                         e.language_required, e.replaced_term, e.condition, e.language_named,
                         e.located_by)).fetchone()
        return r is not None

    # ── the T-317 backfill (terms_evidence): reads, and evidence rows only ──────────────────────────
    def unevidenced(self) -> list[dict[str, Any]]:
        """Candidate entries with no evidence, oldest first."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute("""select t.id, t.term_key, t.language, t.term, t.source_id from ref.term_entries t
                                   where t.status = 'candidate'
                                     and not exists (select 1 from ref.term_evidence e where e.term_entry_id = t.id)
                                   order by t.created_at, t.id""").fetchall()
        return [{**r, "id": str(r["id"]), "source_id": str(r["source_id"]) if r["source_id"] else None} for r in rows]

    def sibling_term(self, source_id: str, language: str, term_key: str) -> str | None:
        """The printed term of `term_key` read from the same source, unless rejected: the replaced term of a link."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""select term from ref.term_entries where source_id = %s and language = %s
                                 and term_key = %s and status <> 'rejected' order by created_at limit 1""",
                            (source_id, language, term_key)).fetchone()
        return r["term"] if r else None

    def add_evidence(self, entry_id: str, source_id: str, evidence: Evidence) -> bool:
        """True when written; False when the entry already has evidence. Writes nothing else."""
        with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
            return self._evidence(cur, entry_id, source_id, evidence)

    def insert_model_call(self, row: dict[str, Any]) -> None:
        PgStore(self.conn).insert_model_call(row)


class PgDetectorStore:
    """ref.particular_detectors over DATABASE_URL (service role): inserts candidates only. The table has no status
    column and the service role cannot write ref.particular_detector_decisions, so a person accepts or rejects each
    one through app.decide_detector (D-46). The database refuses a row whose two extractions differ."""

    def __init__(self, conn):  # type: ignore[no-untyped-def]
        self.conn = conn

    @contextlib.contextmanager
    def locked(self, source_id: str, key: str) -> Iterator[None]:
        lock = f"ref.particular_detectors:{source_id}:{key}"
        self.conn.execute("select pg_advisory_lock(hashtextextended(%s, 0))", (lock,))
        try:
            yield
        finally:
            self.conn.execute("select pg_advisory_unlock(hashtextextended(%s, 0))", (lock,))

    def existing(self, source_id: str, key: str, node: str) -> str | None:
        """A detector already read from this source for the key and node, in any status."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""select id from ref.particular_detectors where source_id = %s and detector_key = %s
                                  and jurisdiction = %s
                                order by created_at limit 1""", (source_id, key, node)).fetchone()
        return str(r["id"]) if r else None

    def excerpt(self, detector_id: str) -> str:
        """The stored (printed) excerpt of a detector row, read to tell whether it was cut at a quote (#701)."""
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("select excerpt from ref.particular_detectors where id = %s", (detector_id,)).fetchone()
        return str(r["excerpt"]) if r else ""

    def insert(self, key: str, kind: str, params: dict[str, Any], language: str | None, source_id: str,
               article_ref: str, excerpt: str, extraction_a: dict[str, Any], extraction_b: dict[str, Any],
               node: str) -> str:
        """One candidate, held for `node`, the node K01 extracts for (T-1154): authoritative, and repeated by its
        decision. One without a node is refused (the column has no default)."""
        if not node:
            raise ValueError("T-1154: a detector candidate is written for one node")
        with self.conn.cursor(row_factory=dict_row) as cur:
            r = cur.execute("""insert into ref.particular_detectors (detector_key, kind, params, language, source_id,
                                 article_ref, excerpt, extraction_a, extraction_b, jurisdiction)
                               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id""",
                            (key, kind, Jsonb(params), language, source_id, article_ref, excerpt,
                             Jsonb(extraction_a), Jsonb(extraction_b), node)).fetchone()
        return str(r["id"])

    def insert_model_call(self, row: dict[str, Any]) -> None:
        PgStore(self.conn).insert_model_call(row)
