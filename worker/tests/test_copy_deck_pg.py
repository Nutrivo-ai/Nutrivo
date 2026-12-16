"""T-308 on real Postgres: a copy deck registered the way the web will register it (app.register_copy_deck under an
editor's JWT claims), read by the `copy_deck` job, mapped through nutrivo_worker.models, then confirmed by a person
(app.confirm_copy_deck). Each test runs in one transaction that is rolled back.

The model is a scripted fake provider (as test_classification_pg): it answers for the synthetic deck of
fixtures/synth/copy_deck.json what a correct mapping is, and abstains on headers and notes. A cassette recorded on dev
Bedrock from the same deck is a follow-up (the recording needs dev model access this session was not given)."""
import hashlib
import json
import uuid

import pytest
from copydeck_synth import DECK, docx_bytes
from fakes import FakeProvider
from pgtest import connect_or_skip, skip_no_database
from psycopg.types.json import Jsonb

from nutrivo_worker import models
from nutrivo_worker.config import Settings
from nutrivo_worker.copydeck import SECTIONS, read_deck
from nutrivo_worker.db import PgStore, connect
from nutrivo_worker.handlers import copy_deck as h
from nutrivo_worker.jobs import Job, JobContext

S = Settings(max_attempts=5, stale_after_s=900, poll_interval_s=0.05, heartbeat_every_s=3600, reap_every_s=3600)
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def conn():
    c = connect_or_skip(connect)
    if c.execute("select to_regnamespace('pgmq') is not null as ok").fetchone()["ok"] is False:
        skip_no_database("pgmq is not installed in this database")
    try:
        with c.transaction(force_rollback=True):
            yield c
    finally:
        c.execute("select pgmq.purge_queue('copy_deck')")
        c.close()


FIELD_SECTIONS = {"Product name": "product_name", "Designation": "species_and_use", "Composition": "composition",
                  "Analytical constituents": "analytical_constituents", "Claim": "claims",
                  "Feeding": "feeding_instructions", "Storage": "storage"}


def scripted_answer(data: bytes) -> str:
    """The synthetic deck's correct mapping: each field's text in its column's language and the field's section;
    the title, headers, field labels and the file note abstained."""
    where = {row[lang]: (lang, FIELD_SECTIONS[row["field"]]) for row in DECK["rows"] for lang in DECK["languages"]}
    _, deck_texts = read_deck(data)
    return json.dumps({"placements": [
        {"text_id": t.ordinal, "abstain": t.text not in where, "language": where.get(t.text, (None, None))[0],
         "section": where.get(t.text, (None, None))[1], "confidence": 0.95 if t.text in where else 0}
        for t in deck_texts]})


@pytest.fixture
def recorded(monkeypatch, tmp_path):
    provider = FakeProvider(text=scripted_answer(docx_bytes()))
    monkeypatch.setattr(models, "_default",
                        models.Models(Settings(models_mode="live", cassette_dir=tmp_path), [provider]))
    return provider


def as_user(c, uid):
    c.execute("select set_config('request.jwt.claims', %s, true), set_config('role', 'authenticated', true)",
              (json.dumps({"sub": uid, "role": "authenticated", "aal": "aal1"}),))


def as_owner(c):
    c.execute("reset role; select set_config('request.jwt.claims', '', true)")


def seed(c):
    """An editor (the workspace admin), workspace, family, product and one artwork version."""
    uid = str(uuid.uuid4())
    c.execute("insert into auth.users (id, email) values (%s, %s)", (uid, f"t308-{uid[:8]}@t308.test"))
    as_user(c, uid)
    ws = str(c.execute("select app.create_workspace('T-308 test') as id").fetchone()["id"])
    as_owner(c)
    fam = c.execute("insert into app.families (workspace_id, name) values (%s, 'Family') returning id",
                    (ws,)).fetchone()["id"]
    prod = str(c.execute("insert into app.products (workspace_id, family_id, name, stage) values (%s, %s, 'Product',"
                         " 'in_development') returning id", (ws, fam)).fetchone()["id"])
    av = str(c.execute("insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path,"
                       " is_new_artwork) values (%s, %s, 1, %s, %s, true) returning id",
                       (ws, prod, "a" * 64, f"{ws}/{prod}/{'a' * 64}.pdf")).fetchone()["id"])
    return {"user": uid, "ws": ws, "product": prod, "av": av}


def register(c, s, data, ext="docx", mime=DOCX):
    sha = hashlib.sha256(data).hexdigest()
    as_user(c, s["user"])
    deck = str(c.execute("select app.register_copy_deck(%s, %s, %s, %s, %s) as id",
                         (s["av"], f"{s['ws']}/{s['product']}/{s['av']}/{sha}.{ext}", sha, f"deck.{ext}",
                          mime)).fetchone()["id"])
    as_owner(c)
    return deck


def run(c, deck, data):
    row = c.execute("select id, kind, workspace_id, payload, attempts from app.jobs where idempotency_key = %s",
                    (f"copy_deck:{deck}",)).fetchone()
    job = Job(str(row["id"]), row["kind"], str(row["workspace_id"]), row["payload"], row["attempts"])
    read = h.run_copy_deck(job, JobContext(job, PgStore(c), S), h.PgCopyDeckStore(c), lambda b, p: data,
                           call_store=PgStore(c))
    c.execute("set constraints all immediate")      # the read's counts, checked now instead of at commit
    c.execute("set constraints all deferred")
    return read


def texts(c, deck):
    return c.execute("select * from app.copy_deck_texts where copy_deck_id = %s order by ordinal", (deck,)).fetchall()


def test_T308_worker_and_database_sections_are_one_list(conn):
    """[T-308] Q1: the sections the model may answer with are exactly the ones the database accepts."""
    assert list(conn.execute("select private.copy_deck_sections() as s").fetchone()["s"]) == list(SECTIONS)


def test_T308_upload_read_map_and_confirm_end_to_end(conn, recorded):
    """[T-308] A customer's copy deck is read into its texts; the model only maps each to a language and a section
    (one model_calls row per batch, the recorded answer); a text it cannot place is unplaced; the read status says
    'read, N languages'; nothing is confirmed until a person confirms, correcting where needed, as new rows."""
    s = seed(conn)
    data = docx_bytes()
    deck = register(conn, s, data)
    read = run(conn, deck, data)
    rows = texts(conn, deck)
    assert read["status"] == "read" and read["text_count"] == len(rows) == 1 + 3 + len(DECK["rows"]) * 3 + 1
    assert sorted(read["languages"]) == ["de", "fr"]                         # "read, 2 languages"
    by_text = {r["text"]: r for r in rows}
    # The model placed the French and German texts in their languages and never changed a word.
    for row in DECK["rows"]:
        for lang in DECK["languages"]:
            assert by_text[row[lang]]["language"] == lang
    assert by_text["Riche en saumon"]["section"] == "claims"
    assert "Riche en saumon" in recorded.calls[0]["user"]        # the text went to the model as data, once
    assert len(recorded.calls) == 1
    assert by_text["Lachs (26 %), Reis, Mais, Geflügelfett"]["section"] == "composition"
    # Headers and notes that only name a language or a field, or are file notes, are unplaced, never guessed.
    for unplaced in ("FR", "DE", DECK["notes"][0]):
        assert by_text[unplaced]["language"] is None and by_text[unplaced]["unplaced_reason"]
    assert all(r["provenance"] == "model_judgement" for r in rows)
    calls = conn.execute("select purpose, prompt_version from app.model_calls where id = any(%s)",
                         (read and conn.execute("select model_call_ids from app.copy_deck_reads where id = %s",
                                                (read["id"],)).fetchone()["model_call_ids"],)).fetchall()
    assert [(c["purpose"], c["prompt_version"]) for c in calls] == [("copy_deck_mapping", "copy_deck_mapping.v1")]
    assert conn.execute("select count(*) as n from app.copy_deck_mappings where copy_deck_id = %s",
                        (deck,)).fetchone()["n"] == 0                      # nothing confirmed yet

    # The person confirms: the model's placements as they are, the note left out, and one correction.
    mapping = [{"text_id": str(r["id"]), "language": r["language"], "section": r["section"]} for r in rows]
    fix = next(m for m in mapping if m["text_id"] == str(by_text["Reich an Lachs"]["id"]))
    fix["section"] = "other" if by_text["Reich an Lachs"]["section"] != "other" else "claims"
    as_user(conn, s["user"])
    conf = conn.execute("select app.confirm_copy_deck(%s, %s) as id", (deck, Jsonb(mapping))).fetchone()["id"]
    as_owner(conn)
    conn.execute("set constraints all immediate")
    c = conn.execute("select * from app.copy_deck_confirmations where id = %s", (conf,)).fetchone()
    assert c["corrected"] == 1 and sorted(c["languages"]) == ["de", "fr"]
    assert by_text["Reich an Lachs"]["section"] == conn.execute(
        "select section from app.copy_deck_texts where id = %s", (by_text["Reich an Lachs"]["id"],)).fetchone()["section"]


def test_T308_a_deck_that_cannot_be_read_says_why_and_is_never_confirmed(conn):
    """[T-308] 'could not read' with its reason; no model call, no text, nothing to confirm."""
    s = seed(conn)
    data = b"%PDF-1.7\n" + b"\x00" * 64
    deck = register(conn, s, data, "pdf", "application/pdf")
    read = run(conn, deck, data)
    assert (read["status"], read["reason_code"], read["text_count"]) == ("failed", "corrupt", 0)
    assert texts(conn, deck) == []
    as_user(conn, s["user"])
    with pytest.raises(Exception) as exc, conn.transaction():
        conn.execute("select app.confirm_copy_deck(%s, '[]')", (deck,))
    assert getattr(exc.value, "sqlstate", None) == "P0056"


def test_T308_a_second_delivery_writes_nothing_new(conn, recorded):
    s = seed(conn)
    data = docx_bytes()
    deck = register(conn, s, data)
    first = run(conn, deck, data)
    again = run(conn, deck, data)
    assert again["id"] == first["id"] and len(texts(conn, deck)) == first["text_count"]
    assert len(recorded.calls) == 1                               # the retry made no model call
