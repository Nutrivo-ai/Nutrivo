"""K01/K02 for structured detectors (D-46, T-218): a candidate ref.particular_detectors row is written only when two
independent keys return the same params, every printed value is printed in the stored units, and an excerpt locates
it. A scripted fake model answers; no real model is ever called.

The body is the recorded T-201 English consolidated text of Reg. 767/2009, so the verbatim checks run against real
stored text. The targets, their values ("mass", "volume", "batch", "lot") and the identifier segments are test data
chosen because that text prints them: they are not detectors, not regulatory content and never accepted."""
import contextlib
import json
import re
from pathlib import Path

import pytest
from fakes import FakeProvider
from psycopg.types.json import Jsonb
from test_check_pg import one, pg_conn
from test_content_extract import Reader

from nutrivo_worker.config import Settings
from nutrivo_worker.content import detectors
from nutrivo_worker.content.store import PgDetectorStore
from nutrivo_worker.content.targets import TargetError
from nutrivo_worker.models import Models

ACT = "32009R0767"
QTY = detectors.DetectorTarget("test_quantity", "quantity_with_unit", "Reg. 767/2009, Art. 15(e)",
                               "the units the net quantity is expressed in", ACT, ("Art. 15",), False, ("en",))
LOT = detectors.DetectorTarget("test_lot", "presence_of_code", "Reg. 767/2009, Art. 15(d)",
                               "the words introducing the batch reference", ACT, ("Art. 15",), True)
IDENT = detectors.DetectorTarget("test_ident", "identifier_pattern", "Reg. 767/2009, Art. 15(c)",
                                 "the format of the approval number", ACT, ("Art. 15",), False, ("en",))
E_LINE = ("the net quantity expressed in units of mass in the case of solid products, and in units of mass or volume "
          "in the case of liquid products;")


def ans(values=(), segments=(), ref="Art. 15(e)", excerpt=E_LINE, found=True):
    return {"found": found, "values": list(values) if found else [], "segments": list(segments) if found else [],
            "article_ref": ref if found else "", "excerpt": excerpt if found else ""}


class Scripted(FakeProvider):
    """Answers by model id (eu.extract = first key, eu.judge = second key) and the detector key in the input."""

    def __init__(self, answers, **kw):
        super().__init__(**kw)
        self.answers = answers

    def complete(self, model_id, system, user, schema, max_tokens):
        key = re.search(r'"key":"([^"]+)"', user).group(1)
        self.text = json.dumps(self.answers[(model_id, key)])
        return super().complete(model_id, system, user, schema, max_tokens)


def models(tmp_path, first, second, key=QTY.key):
    provider = Scripted({("eu.extract", key): first, ("eu.judge", key): second})
    return Models(Settings(models_mode="live", cassette_dir=tmp_path / "cassettes"), [provider]), provider


class Store:
    """ref.particular_detectors in memory, with PgDetectorStore's limits: insert a candidate, never update."""

    def __init__(self, existing=None):
        self.rows = dict(existing or {})          # (source_id, key) → row
        self.model_calls, self.locks = [], []

    @contextlib.contextmanager
    def locked(self, source_id, key):
        self.locks.append((source_id, key))
        yield

    def existing(self, source_id, key, node):
        r = self.rows.get((source_id, key))
        return r["id"] if r and r.get("node", "EU") == node else None

    def excerpt(self, detector_id):
        return next((r.get("excerpt", "") for r in self.rows.values() if r["id"] == detector_id), "")

    def insert(self, key, kind, params, language, source_id, article_ref, excerpt, extraction_a, extraction_b, node):
        rid = f"det-{len(self.rows) + 1}"
        self.rows[(source_id, key)] = {"id": rid, "kind": kind, "params": params, "language": language,
                                       "article_ref": article_ref, "excerpt": excerpt, "a": extraction_a,
                                       "b": extraction_b, "node": node}
        return rid

    def insert_model_call(self, r):
        self.model_calls.append(r)


def test_K01_main_t218_two_agreeing_keys_write_a_candidate_detector(tmp_path):
    """[K01.main] Extract: a detector candidate from the stored text, with its article and verbatim excerpt."""
    m, provider = models(tmp_path, ans(["mass", "volume"]), ans(["volume", "mass"]))
    store = Store()
    [r] = detectors.run([QTY], Reader(), store, m, node="EU")
    assert (r.status, r.language) == ("stored", "en")
    row = store.rows[("src-en", "test_quantity")]
    assert (row["kind"], row["params"], row["language"], row["article_ref"], row["excerpt"]) == (
        "quantity_with_unit", {"units": ["mass", "volume"]}, None, "Art. 15(e)", E_LINE)
    # Both extractions carry the same kind and params: what the database guard compares.
    assert row["a"]["params"] == row["b"]["params"] == row["params"]
    assert row["a"]["kind"] == row["b"]["kind"] == "quantity_with_unit"
    assert [c["prompt_version"] for c in store.model_calls] == ["detector_extraction_primary.v2",
                                                                "detector_extraction_secondary.v2"]
    assert [c["model_id"] for c in provider.calls] == ["eu.extract", "eu.judge"]
    assert provider.calls[0]["system"] != provider.calls[1]["system"]
    assert provider.calls[0]["user"] == provider.calls[1]["user"] and "Article 16" not in provider.calls[0]["user"]


@pytest.mark.parametrize("first,second,reason", [
    (ans(["mass"]), ans(["mass", "volume"]), "keys_disagree"),
    (ans(["mass"]), ans(found=False), "keys_disagree"),
    (ans(found=False), ans(found=False), "not_found"),
    (ans(["kilogram"]), ans(["kilogram"]), "first_not_verbatim"),          # not printed in the stored units
    (ans(["mass"], excerpt="the batch or lot reference number;"),           # located, but it does not print the value
     ans(["mass"], excerpt="the batch or lot reference number;"), "excerpt_not_in_source"),
    (ans(["mass"]), ans(["mas"]), "second_not_verbatim"),                   # not printed as whole words
    (ans(["mass"], excerpt="a passage the act never prints"), ans(["mass"], excerpt="nor this one"),
     "excerpt_not_in_source"),
    (ans(["mass"], segments=[{"type": "digits", "text": "", "min": 1, "max": 2}]), ans(["mass"]), "keys_disagree"),
])
def test_K02_must_1_t218_nothing_reaches_the_detectors_on_one_key_or_unprinted_values(tmp_path, first, second,
                                                                                    reason):
    """[K02.must.1] Nothing reaches the rules on extraction alone: one key, a disagreement or a value the stored text
    does not print writes nothing."""
    m, _ = models(tmp_path, first, second)
    store = Store()
    [r] = detectors.run([QTY], Reader(), store, m, node="EU")
    assert (r.status, r.reason) == ("withheld", reason) and store.rows == {}
    pa, pb = (detectors.params_of("quantity_with_unit", detectors.DetectorAnswer.model_validate(a)) if a["found"]
              else None for a in (first, second))
    if reason == "keys_disagree" and pa is not None and pb is not None:
        # Both keys' reads are shown, normalised, so a person can see what to correct (as for terms).
        assert (r.first, r.second) == (pa, pb) and pa != pb
    else:
        assert r.first is None and r.second is None


def test_K03_must_1_t218_a_language_bound_detector_takes_its_sources_language(tmp_path):
    """[K03.must.1] Never translated: a prefix is read from the text in its own language and stored in it."""
    line = "the batch or lot reference number;"
    m, _ = models(tmp_path, ans(["lot", "batch"], ref="Art. 15(d)", excerpt=line),
                  ans(["batch", "lot"], ref="Art. 15(d)", excerpt=line), key=LOT.key)
    store = Store()
    [r] = detectors.run([LOT], Reader(), store, m, node="EU")
    assert r.status == "stored"
    assert store.rows[("src-en", "test_lot")]["language"] == "en"
    assert store.rows[("src-en", "test_lot")]["params"] == {"prefixes": ["batch", "lot"]}


def test_t218_identifier_segments_agree_and_their_literals_are_printed(tmp_path):
    line = "the establishment approval number of the person responsible for the labelling"
    segs = [{"type": "literal", "text": "approval", "min": 0, "max": 0},
            {"type": "digits", "text": "", "min": 1, "max": 10}]
    m, _ = models(tmp_path, ans(segments=segs, ref="Art. 15(c)", excerpt=line),
                  ans(segments=segs, ref="Art. 15(c)", excerpt=line), key=IDENT.key)
    store = Store()
    [r] = detectors.run([IDENT], Reader(), store, m, node="EU")
    assert r.status == "stored"
    assert store.rows[("src-en", "test_ident")]["params"] == {"segments": [{"literal": "approval"},
                                                                           {"digits": [1, 10]}]}
    bad = [{"type": "literal", "text": "not printed here", "min": 0, "max": 0}]
    m2, _ = models(tmp_path, ans(segments=bad, ref="Art. 15(c)", excerpt=line),
                   ans(segments=bad, ref="Art. 15(c)", excerpt=line), key=IDENT.key)
    [r2] = detectors.run([IDENT], Reader(), Store(), m2, node="EU")
    assert (r2.status, r2.reason) == ("withheld", "first_not_verbatim")


def test_t218_the_stored_excerpt_is_the_printed_passage_never_the_models_copy(tmp_path):
    copied = "the type of feed: 'feed material', 'complete feed'"            # straight quotes, as models write
    m, _ = models(tmp_path, ans(["feed material"], ref="Art. 15(a)", excerpt=copied),
                  ans(["feed material"], ref="Art. 15(a)", excerpt=copied), key=LOT.key)
    store = Store()
    [r] = detectors.run([LOT], Reader(), store, m, node="EU")
    assert r.status == "stored"
    assert store.rows[("src-en", "test_lot")]["excerpt"] == "the type of feed: ‘feed material’, ‘complete feed’"


def test_t218_idempotent_and_dry_run(tmp_path):
    m, provider = models(tmp_path, ans(["mass"]), ans(["mass"]))
    store = Store({("src-en", "test_quantity"): {"id": "det-0"}})
    [r] = detectors.run([QTY], Reader(), store, m, node="EU")
    assert (r.status, r.detector_id) == ("unchanged", "det-0") and provider.calls == []
    [dry] = detectors.run([QTY], Reader(), None, m, node="EU")
    assert dry.status == "extracted"


def test_K01_must_1_t218_a_refused_or_unlisted_source_is_never_read(tmp_path):
    """[K01.must.1] Never from memory, and never FEDIAF or AAFCO."""
    refused = detectors.DetectorTarget("test_x", "quantity_with_unit", "FEDIAF nutritional guidelines", "units",
                                       None, (), False)
    unlisted = detectors.DetectorTarget("test_y", "quantity_with_unit", "Reg. 999/2099, Art. 1", "units", None,
                                        ("Art. 1",), False)
    m, provider = models(tmp_path, ans(["mass"]), ans(["mass"]))
    results = detectors.run([refused, unlisted], Reader(), Store(), m, node="EU")
    assert [(r.status, r.reason) for r in results] == [("skipped", "source_refused"),
                                                       ("skipped", "act_not_resolved")]
    assert provider.calls == []


def test_t218_load_targets_validates_the_file(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text("detectors:\n  - {key: test_q, kind: quantity_with_unit, candidate_source: 'Reg. 767/2009, Art. 15(e)',"
                 " find: units, language_bound: false, languages: [en]}\n", encoding="utf-8")
    [t] = detectors.load_targets(p, {ACT})
    assert (t.act, t.units, t.languages) == (ACT, ("Art. 15",), ("en",))
    p.write_text("detectors:\n  - {key: test_q, kind: regex, candidate_source: x, find: y, language_bound: false}\n",
                 encoding="utf-8")
    with pytest.raises(TargetError):
        detectors.load_targets(p, {ACT})
    p.write_text("detectors:\n  - {key: test_q, kind: quantity_with_unit, candidate_source: 'Reg. 767/2009, Art. 15(e)',"
                 " find: units, language_bound: false}\n", encoding="utf-8")
    with pytest.raises(TargetError, match="language-neutral"):
        detectors.load_targets(p, {ACT})                               # read once: it must name its languages


def test_t218_the_targets_file_names_only_listed_acts():
    path = Path(__file__).parents[2] / "content" / "candidates" / "eu-core-detectors.yaml"
    for t in detectors.load_targets(path, {"31980L0181", "32005R0183"}):
        assert t.act in {"31980L0181", "32005R0183"} and t.units, t.key


# ── On Postgres: the store writes a candidate the database guard accepts, and only one ─────────────────────────────
@pytest.fixture
def conn():
    yield from pg_conn()


def test_t218_pg_store_writes_a_candidate_and_the_guard_refuses_a_disagreement(conn):
    source = one(conn, """insert into ref.sources (kind, celex, title, url, language, sha256, storage_path)
                          values ('eurlex', 'TEST-T218X', 'Synthetic', 'https://example.test', 'en', 'aa', 'x/aa')
                          returning id""")["id"]
    store = PgDetectorStore(conn)
    rec = {"kind": "quantity_with_unit", "params": {"units": ["zq"]}, "verified": True}
    with store.locked(str(source), "test_t218_pg"):
        rid = store.insert("test_t218_pg", "quantity_with_unit", {"units": ["zq"]}, None, str(source), "Art. 1",
                           "synthetic", rec, rec, "EU")
    assert store.existing(str(source), "test_t218_pg", "EU") == rid
    assert store.existing(str(source), "test_t218_pg", "UK-NI") is None   # T-1154: the same text read for UK-NI is new
    assert store.excerpt(rid) == "synthetic"     # #701: the stored excerpt, read to tell a cut one
    assert one(conn, "select jurisdiction from ref.particular_detectors where id = %s", rid)["jurisdiction"] == "EU"
    assert one(conn, "select private.detector_status(%s) as s", rid)["s"] == "candidate"
    other = {**rec, "params": {"units": ["zz"]}}
    with pytest.raises(Exception, match="both extractions"):
        conn.execute("""insert into ref.particular_detectors (detector_key, kind, params, language, source_id,
                          article_ref, excerpt, extraction_a, extraction_b, jurisdiction)
                        values ('test_t218_pg2', 'quantity_with_unit', %s, null, %s, 'Art. 1', 's', %s, %s, 'EU')""",
                     (Jsonb({"units": ["zq"]}), source, Jsonb(rec), Jsonb(other)))
