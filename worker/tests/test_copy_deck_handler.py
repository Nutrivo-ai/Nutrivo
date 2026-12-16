"""T-308: the `copy_deck` job with an in-memory store and a scripted model (no database, no network): only the deck's
own file is read, a read is all or nothing, a model failure is a visible failed read (after the last attempt for an
unavailable model), and a retried job writes nothing new."""
import hashlib

import pytest
from copydeck_synth import docx_bytes
from fakes import FakeStore

from nutrivo_worker.config import Settings
from nutrivo_worker.copydeck import mapping as mapping_mod
from nutrivo_worker.copydeck.mapping import CopyDeckMapping
from nutrivo_worker.errors import ModelOutputInvalid, ModelRefused, ModelUnavailable, PermanentJobError
from nutrivo_worker.handlers import copy_deck as h
from nutrivo_worker.jobs import Job, JobContext, registry
from nutrivo_worker.sources.store import StorageNotFound

DATA = docx_bytes()
SHA = hashlib.sha256(DATA).hexdigest()


class MemDecks:
    def __init__(self, deck):
        self.decks = {deck.id: deck}
        self.reads: dict[str, dict] = {}
        self.persisted: list[h.Outcome] = []

    def deck(self, copy_deck_id):
        return self.decks.get(copy_deck_id)

    def read_for(self, copy_deck_id):
        return self.reads.get(copy_deck_id)

    def languages(self):
        return ["de", "en", "fr"]

    def persist(self, deck, outcome, model_call_ids):
        self.persisted.append(outcome)
        texts = outcome.texts or []
        placements = outcome.placements or {}
        self.reads.setdefault(deck.id, {
            "id": "read-1", "status": outcome.status, "reason_code": outcome.reason_code, "text_count": len(texts),
            "unplaced_count": sum(not placements[t.ordinal].placed for t in texts),
            "languages": sorted({p.language for p in placements.values() if p.language})})
        return self.reads[deck.id]


def deck(path=None, superseded=False):
    return h.Deck("cd-1", "ws", "prod", "av-1", SHA, path or f"ws/prod/av-1/{SHA}.docx", "docx", superseded)


def ctx_for(attempts=1):
    payload = {"artwork_version_id": "av-1", "copy_deck_id": "cd-1"}
    store = FakeStore()
    store.add("job-1", "copy_deck", payload=payload)
    job = Job("job-1", "copy_deck", "ws", payload, attempts)
    return job, JobContext(job, store, Settings(max_attempts=5)), store


@pytest.fixture
def placing(monkeypatch):
    """A scripted model that places every text in French as 'other', except 'v3 FINAL…' which it abstains on."""
    def fake_call(purpose, version, inputs, schema, **kw):
        return CopyDeckMapping.model_validate({"placements": [
            {"text_id": t["text_id"], "abstain": t["text"].startswith("v3"),
             "language": None if t["text"].startswith("v3") else "fr",
             "section": None if t["text"].startswith("v3") else "other",
             "confidence": 0 if t["text"].startswith("v3") else 0.9} for t in inputs["texts"]]})
    monkeypatch.setattr(mapping_mod.models, "call", fake_call)


def failing(monkeypatch, exc):
    def fake_call(*a, **kw):
        raise exc
    monkeypatch.setattr(mapping_mod.models, "call", fake_call)


def test_T308_the_copy_deck_handler_is_registered_for_its_kind():
    assert registry.get("copy_deck") is not None and registry.get("copy_deck").fn is h.copy_deck


def test_T308_a_deck_is_read_and_mapped_unplaced_texts_kept_as_unplaced(placing):
    """[T-308] The deck's texts are read and each is placed or left unplaced; progress holds counts only."""
    store = MemDecks(deck())
    job, ctx, fake = ctx_for()
    seen = []
    read = h.run_copy_deck(job, ctx, store, lambda b, p: seen.append((b, p)) or DATA)
    assert seen == [("copy_decks", f"ws/prod/av-1/{SHA}.docx")]
    assert read["status"] == "read" and read["unplaced_count"] == 1 and read["languages"] == ["fr"]
    progress = fake.jobs["job-1"].progress
    assert progress["stage"] == "done" and progress["texts"] == read["text_count"] and progress["languages"] == 1
    assert "Testfood" not in str(progress)


def test_T308_a_retried_job_writes_nothing_new(placing):
    store = MemDecks(deck())
    job, ctx, _ = ctx_for()
    h.run_copy_deck(job, ctx, store, lambda b, p: DATA)
    h.run_copy_deck(job, ctx, store, lambda b, p: pytest.fail("fetched again"))
    assert len(store.persisted) == 1


def test_T308_a_superseded_deck_is_not_read(placing):
    """[T-308] A deck replaced before its read starts is never fetched or sent to the model."""
    store = MemDecks(deck(superseded=True))
    job, ctx, _ = ctx_for()
    assert h.run_copy_deck(job, ctx, store, lambda b, p: pytest.fail("fetched")) is None
    assert store.persisted == []


def test_T308_only_the_deck_s_own_file_is_read(placing):
    store = MemDecks(deck(path=f"other-ws/prod/av-1/{SHA}.docx"))
    job, ctx, _ = ctx_for()
    with pytest.raises(PermanentJobError):
        h.run_copy_deck(job, ctx, store, lambda b, p: pytest.fail("fetched"))


def test_T308_a_missing_or_altered_file_fails_the_job(placing):
    job, ctx, _ = ctx_for()
    with pytest.raises(PermanentJobError):
        h.run_copy_deck(job, ctx, MemDecks(deck()), lambda b, p: DATA + b"x")

    def missing(b, p):
        raise StorageNotFound("404")
    with pytest.raises(PermanentJobError):
        h.run_copy_deck(job, ctx, MemDecks(deck()), missing)


def test_T308_a_file_that_cannot_be_read_is_a_failed_read_with_its_reason(placing):
    """[T-308] 'could not read' with the reason, and no text."""
    data = b"not a copy deck"
    d = h.Deck("cd-1", "ws", "prod", "av-1", hashlib.sha256(data).hexdigest(),
               f"ws/prod/av-1/{hashlib.sha256(data).hexdigest()}.docx", "docx", False)
    store = MemDecks(d)
    job, ctx, _ = ctx_for()
    read = h.run_copy_deck(job, ctx, store, lambda b, p: data)
    assert (read["status"], read["reason_code"], read["text_count"]) == ("failed", "unsupported_format", 0)
    assert store.persisted[0].texts is None


def test_T308_an_unavailable_model_retries_then_is_a_failed_read(monkeypatch):
    """[T-308] An unavailable model retries until the last attempt, then the read fails as model_unavailable."""
    failing(monkeypatch, ModelUnavailable("down"))
    store = MemDecks(deck())
    job, ctx, _ = ctx_for(attempts=1)
    with pytest.raises(ModelUnavailable):
        h.run_copy_deck(job, ctx, store, lambda b, p: DATA)
    assert store.persisted == []
    job, ctx, _ = ctx_for(attempts=5)
    read = h.run_copy_deck(job, ctx, store, lambda b, p: DATA)
    assert (read["status"], read["reason_code"], read["text_count"]) == ("failed", "model_unavailable", 0)


@pytest.mark.parametrize("exc", [ModelRefused("no"), ModelOutputInvalid("bad")])
def test_T308_a_refusal_or_unusable_output_is_a_failed_read_at_once(monkeypatch, exc):
    """[T-308] Nothing is placed from an answer the model did not give: the read fails, no text is kept."""
    failing(monkeypatch, exc)
    store = MemDecks(deck())
    job, ctx, _ = ctx_for(attempts=1)
    read = h.run_copy_deck(job, ctx, store, lambda b, p: DATA)
    assert (read["status"], read["reason_code"]) == ("failed", "model_unavailable")
