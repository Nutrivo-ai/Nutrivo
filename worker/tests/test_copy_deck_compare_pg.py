"""T-309 on real Postgres: a confirmed copy deck (app.confirm_copy_deck under an editor's claims) is compared with the
printed text of its artwork version's extraction run by the `copy_deck_compare` job, as quality notes that never
touch a check. Each test runs in one transaction that is rolled back."""
import uuid

import pytest
from pgtest import connect_or_skip, skip_no_database
from psycopg.types.json import Jsonb
from test_copy_deck_pg import as_owner, as_user, seed

from nutrivo_worker.config import Settings
from nutrivo_worker.copydeck import COMPARATOR_VERSION
from nutrivo_worker.db import PgStore, connect
from nutrivo_worker.handlers import copy_deck_compare as h
from nutrivo_worker.jobs import Job, JobContext

S = Settings(max_attempts=5, stale_after_s=900, poll_interval_s=0.05, heartbeat_every_s=3600, reap_every_s=3600)

# The printed German and Polish panels, and an outlined panel ('und'), as the extraction stores them.
PRINTED = {"de": ["Alleinfuttermittel für ausgewachsene Hunde", "Zusammensetzung: Lachs 26 %, Reis, Mais",
                  "Kühl und trocken lagern!", "Neu!"],
           "pl": ["Karma pełnoporcjowa dla psów dorosłych"]}
# The confirmed deck: German matched, changed and missing; Polish matched; Czech only in the deck; one text left out.
DECK = [("de", "species_and_use", "Alleinfuttermittel für ausgewachsene Hunde"),
        ("de", "storage", "Kühl und trocken lagern."),
        ("de", "claims", "Reich an Omega-3"),
        ("pl", "species_and_use", "Karma pełnoporcjowa dla psów dorosłych"),
        ("cs", "species_and_use", "Kompletní krmivo pro dospělé psy"),
        (None, None, "Copy deck v3, 12 Nov")]


@pytest.fixture
def conn():
    c = connect_or_skip(connect)
    if c.execute("select to_regnamespace('pgmq') is not null as ok").fetchone()["ok"] is False:
        skip_no_database("pgmq is not installed in this database")
    try:
        with c.transaction(force_rollback=True):
            yield c
    finally:
        for q in ("copy_deck", "copy_deck_compare"):
            c.execute("select pgmq.purge_queue(%s)", (q,))
        c.close()


def extraction(c, s, key="t309"):
    """A finished, partial run of the artwork version: German and Polish read, one panel outlined."""
    run = str(c.execute(
        """insert into app.extraction_runs (workspace_id, product_id, artwork_version_id, engine, engine_version, status,
                                            failure_codes, idempotency_key, finished_at)
           values (%s, %s, %s, 'pdfium', 't309', 'partial', '{outlined_text}', %s, now()) returning id""",
        (s["ws"], s["product"], s["av"], f"{key}:{uuid.uuid4()}")).fetchone()["id"])
    for i, (lang, lines) in enumerate([*PRINTED.items(), ("und", [])]):
        status, code = ("extracted", None) if lines else ("not_assessable", "outlined_text")
        pid = c.execute(
            """insert into app.artwork_panels (workspace_id, product_id, artwork_version_id, extraction_run_id, page,
                                               panel_index, bbox_mm, language, status, failure_code)
               values (%s, %s, %s, %s, 1, %s, '{0,0,100,100}', %s, %s, %s) returning id""",
            (s["ws"], s["product"], s["av"], run, i, lang, status, code)).fetchone()["id"]
        for order, text in enumerate(lines):
            c.execute("""insert into app.text_objects (workspace_id, product_id, panel_id, text, bbox_mm, x_height_mm,
                                                       cap_height_mm, reading_order)
                         values (%s, %s, %s, %s, '{0,0,10,10}', 1.2, 1.7, %s)""",
                      (s["ws"], s["product"], pid, text, order))
    return run


def read_deck(c, s):
    """A copy deck of the artwork version, read (as the copy_deck job writes it) and not yet confirmed."""
    sha = uuid.uuid4().hex * 2
    deck = str(c.execute(
        """insert into app.copy_decks (workspace_id, product_id, artwork_version_id, file_sha256, storage_path,
                                       file_format) values (%s, %s, %s, %s, %s, 'docx') returning id""",
        (s["ws"], s["product"], s["av"], sha, f"{s['ws']}/{s['product']}/{s['av']}/{sha}.docx")).fetchone()["id"])
    placed = [d for d in DECK if d[0]]
    read = c.execute(
        """insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, unplaced_count,
                                            languages, reader_version)
           values (%s, %s, %s, 'read', %s, %s, %s, 't309') returning id""",
        (s["ws"], s["product"], deck, len(DECK), len(DECK) - len(placed),
         sorted({d[0] for d in placed}))).fetchone()["id"]
    for i, (lang, section, text) in enumerate(DECK):
        c.execute("""insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text,
                                                      location, language, section, confidence, unplaced_reason)
                     values (%s, %s, %s, %s, %s, %s, '{"kind":"paragraph"}', %s, %s, %s, %s)""",
                  (s["ws"], s["product"], deck, read, i, text, lang, section, 0.95 if lang else None,
                   None if lang else "abstained"))
    return deck


def confirm(c, s, deck):
    rows = c.execute("select id, language, section from app.copy_deck_texts where copy_deck_id = %s", (deck,)).fetchall()
    mapping = [{"text_id": str(r["id"]), "language": r["language"], "section": r["section"]} for r in rows]
    as_user(c, s["user"])
    conf = str(c.execute("select app.confirm_copy_deck(%s, %s) as id", (deck, Jsonb(mapping))).fetchone()["id"])
    as_owner(c)
    return conf


def jobs(c, deck):
    return c.execute("select id, kind, workspace_id, payload, attempts, idempotency_key from app.jobs"
                     " where kind = 'copy_deck_compare' and payload ->> 'copy_deck_id' = %s order by created_at",
                     (deck,)).fetchall()


def run(c, row):
    job = Job(str(row["id"]), row["kind"], str(row["workspace_id"]), row["payload"], row["attempts"])
    out = h.run_copy_deck_compare(job, JobContext(job, PgStore(c), S), h.PgCompareStore(c))
    c.execute("set constraints all immediate")      # the comparison's counts, checked now instead of at commit
    c.execute("set constraints all deferred")
    return out


def label_state(c, s):
    return c.execute("select coalesce(json_agg(x order by x::text), '[]') as v from ("
                     " select ck.id, ck.label_state, f.id as finding, f.state from app.checks ck"
                     " left join app.check_findings f on f.check_id = ck.id where ck.product_id = %s) x",
                     (s["product"],)).fetchone()["v"]


def test_T309_a_confirmation_queues_the_comparison_with_ids_only(conn):
    """[T-309] app.confirm_copy_deck queues copy_deck_compare for the latest finished run, once, ids only."""
    s = seed(conn)
    run_id = extraction(conn, s)
    deck = read_deck(conn, s)
    conf = confirm(conn, s, deck)
    (job,) = jobs(conn, deck)
    assert job["idempotency_key"] == f"copy_deck_compare:{conf}:{run_id}"
    assert {k: v for k, v in job["payload"].items() if k != "request_id"} == {
        "artwork_version_id": s["av"], "copy_deck_id": deck, "confirmation_id": conf, "extraction_run_id": run_id}


def test_T309_the_comparison_is_quality_notes_per_language(conn):
    """[T-309] Q1/Q2 on #585: per compared language, 'in the copy deck, missing on the artwork', 'on the artwork, not in
    the copy deck' and 'changed' with both strings; Czech, only in the deck, is not compared; the text the person left
    out is not part of it; the comparator version and threshold are recorded."""
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    (job,) = jobs(conn, deck)
    row = run(conn, job)
    cmp = conn.execute("select * from app.copy_deck_comparisons where id = %s", (row["id"],)).fetchone()
    assert (cmp["comparator_version"], float(cmp["threshold"])) == (COMPARATOR_VERSION, 0.8)
    assert (cmp["languages"], cmp["deck_only_languages"]) == (["de", "pl"], ["cs"])
    assert (cmp["matched"], cmp["missing_on_artwork"], cmp["not_in_copy_deck"], cmp["changed"]) == (2, 1, 2, 1)
    notes = conn.execute("select * from app.copy_deck_comparison_notes where comparison_id = %s order by ordinal",
                         (row["id"],)).fetchall()
    got = [(n["kind"], n["language"], n["section"], n["deck_text"], n["printed_text"]) for n in notes]
    assert got == [
        ("changed", "de", "storage", "Kühl und trocken lagern.", "Kühl und trocken lagern!"),
        ("missing_on_artwork", "de", "claims", "Reich an Omega-3", None),
        ("not_in_copy_deck", "de", None, None, "Zusammensetzung: Lachs 26 %, Reis, Mais"),
        ("not_in_copy_deck", "de", None, None, "Neu!"),
    ]
    assert 0.8 <= float(notes[0]["similarity"]) < 1


def test_T309_a_comparison_changes_no_label_state(conn):
    """[T-309] Quality notes, never legal verdicts: comparing writes no check and no finding, and changes none."""
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    before = label_state(conn, s)
    checks = conn.execute("select count(*) as n from app.checks").fetchone()["n"]
    (job,) = jobs(conn, deck)
    run(conn, job)
    assert label_state(conn, s) == before
    assert conn.execute("select count(*) as n from app.checks").fetchone()["n"] == checks


def test_T309_a_second_delivery_writes_nothing_new(conn):
    """[T-309] Idempotent per (confirmation, run)."""
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    (job,) = jobs(conn, deck)
    first, again = run(conn, job), run(conn, job)
    assert again["id"] == first["id"]
    assert conn.execute("select count(*) as n from app.copy_deck_comparison_notes where comparison_id = %s",
                        (first["id"],)).fetchone()["n"] == 4


def test_T309_a_new_extraction_of_a_confirmed_deck_is_compared_too(conn):
    """[T-309] A finished extraction of an artwork version whose current deck is confirmed queues its own comparison;
    a deck confirmed before any run waits for the run."""
    s = seed(conn)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    assert jobs(conn, deck) == []                    # nothing printed to compare yet
    first = extraction(conn, s)
    second = extraction(conn, s, "t309-again")
    assert [j["payload"]["extraction_run_id"] for j in jobs(conn, deck)] == [first, second]


def test_T309_a_deck_that_is_not_confirmed_is_never_compared(conn):
    """[T-309] Only a confirmed deck is compared: an extraction alone queues nothing."""
    s = seed(conn)
    deck = read_deck(conn, s)
    extraction(conn, s)
    assert jobs(conn, deck) == []


def test_T309_a_superseded_deck_is_not_compared(conn):
    """[T-309] A deck a newer upload replaced before its comparison runs writes nothing."""
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    (job,) = jobs(conn, deck)
    sha = "c" * 64
    conn.execute("""insert into app.copy_decks (workspace_id, product_id, artwork_version_id, file_sha256, storage_path,
                                                file_format, supersedes) values (%s, %s, %s, %s, %s, 'docx', %s)""",
                 (s["ws"], s["product"], s["av"], sha, f"{s['ws']}/{s['product']}/{s['av']}/{sha}.docx", deck))
    assert run(conn, job) is None
    assert conn.execute("select count(*) as n from app.copy_deck_comparisons where copy_deck_id = %s",
                        (deck,)).fetchone()["n"] == 0


def test_T309_a_payload_that_does_not_belong_together_fails(conn):
    """[T-309] A confirmation of another deck, or a run of another artwork version, fails the job with ids only."""
    from nutrivo_worker.errors import PermanentJobError
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    (row,) = jobs(conn, deck)
    bad = dict(row, payload={**row["payload"], "confirmation_id": str(uuid.uuid4())})
    with pytest.raises(PermanentJobError):
        run(conn, bad)
    bad = dict(row, payload={**row["payload"], "extraction_run_id": "not-a-uuid"})
    with pytest.raises(PermanentJobError):
        run(conn, bad)
    bad = dict(row, payload={**row["payload"], "artwork_version_id": str(uuid.uuid4())})
    with pytest.raises(PermanentJobError):
        run(conn, bad)


def test_T309_members_read_the_comparison_and_cannot_write_it(conn):
    """[T-309] RLS: a member reads the comparison of their product and its job (scoped by its artwork version);
    nobody but the worker writes one."""
    s = seed(conn)
    extraction(conn, s)
    deck = read_deck(conn, s)
    confirm(conn, s, deck)
    (job,) = jobs(conn, deck)
    row = run(conn, job)
    as_user(conn, s["user"])
    assert conn.execute("select count(*) as n from app.copy_deck_comparison_notes").fetchone()["n"] == 4
    assert conn.execute("select count(*) as n from app.jobs where kind = 'copy_deck_compare'").fetchone()["n"] == 1
    with pytest.raises(Exception) as exc, conn.transaction():
        conn.execute("insert into app.copy_deck_comparisons (workspace_id, product_id, artwork_version_id, copy_deck_id,"
                     " confirmation_id, extraction_run_id, comparator_version, threshold)"
                     " select workspace_id, product_id, artwork_version_id, copy_deck_id, confirmation_id,"
                     " extraction_run_id, 'x', 0.5 from app.copy_deck_comparisons where id = %s", (row["id"],))
    assert getattr(exc.value, "sqlstate", None) == "42501"
    as_owner(conn)
