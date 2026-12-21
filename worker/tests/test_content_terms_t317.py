"""T-317: each candidate term keeps the passage of its own stored text that located it (ref.term_evidence).

`nutrivo content terms` writes it with each new candidate. `nutrivo content terms-evidence` writes it for candidates
from before T-317 with no model, by the extraction's own matching rules (T-232), and reports each one it cannot locate.
That backfill writes evidence only: never a term, a status or a decision. The texts are the recorded EUR-Lex bodies of
the T-232 tests, and a scripted fake model answers; the strings are test data, not regulatory content."""
import contextlib

import psycopg
import pytest
from psycopg.rows import dict_row
from test_content_terms import DSN, LINE, TYPE_OF_FEED, Store, ans
from test_content_terms import Reader as EnReader
from test_content_terms import models as en_models
from test_content_terms_t232 import ALTERNATIVES, BODIES, GROUPS, POINT_5, SHAS, Reader, alt_answers, models, point, row

from nutrivo_worker.content import articles, terms, terms_evidence
from nutrivo_worker.content.store import PgSourceReader, PgTermStore


# ── evidence with each new candidate ────────────────────────────────────────────────────────────────────────────
def test_K03_main_T317_a_new_candidate_keeps_the_located_passage_as_printed_and_its_unit(tmp_path):
    """[K03.main] [T-317] The stored entry's evidence is the passage its excerpt located, as printed (here the act's
    curly quotes, though the model copied straight ones), in the unit it was read from."""
    straight = LINE.replace("‘", "'").replace("’", "'")
    m, _ = en_models(tmp_path, [ans("complete_feed", "complete feed", excerpt=straight)],
                     [ans("complete_feed", "complete feed")])
    group = terms.TermGroup(TYPE_OF_FEED.group, TYPE_OF_FEED.kind, TYPE_OF_FEED.candidate_source,
                            TYPE_OF_FEED.act, ("Art. 15",), (TYPE_OF_FEED.terms[0],))
    store = Store()
    (res,) = terms.run([group], EnReader(), store, m, node="EU")
    ev = store.rows[("src-en", "en", "complete_feed")]["evidence"]
    assert (res.status, res.unit) == ("stored", "Art. 15")
    assert (ev.unit_label, ev.passage, ev.located_by) == ("Art. 15", LINE, "extraction")
    assert (ev.replaces, ev.condition_required, ev.language_required, ev.condition) == (None, False, False, None)


def test_K03_must_1_T317_a_linked_term_keeps_the_printed_replaced_term_and_condition_of_its_own_language(tmp_path):
    """[K03.must.1] [T-317] Each language's evidence is its own text's point 5, with the replaced term and the
    condition as that text prints them: never the English row, never a translation."""
    m, _ = models(tmp_path, lambda model, group, lang: alt_answers(lang))
    store = Store()
    results = terms.run([ALTERNATIVES], Reader(), store, m, node="EU")
    assert {r.status for r in results} == {"stored"}
    for r in results:
        ev = store.rows[(r.source_id, r.language, r.term_key)]["evidence"]
        term, replaced = POINT_5[r.language][0][r.term_key]
        assert ev.passage == point(r.language, "5.") and ev.unit_label == "Annex II"
        assert (ev.replaces, ev.replaced_term, ev.condition, ev.condition_required) == (
            {t.key: t.replaces for t in ALTERNATIVES.terms}[r.term_key], replaced, POINT_5[r.language][1], True)
        assert term in ev.passage


def test_T317_a_withheld_term_writes_no_evidence(tmp_path):
    m, _ = en_models(tmp_path, [ans("complete_feed", "complete feed")], [ans("complete_feed", "feed material")])
    group = terms.TermGroup(TYPE_OF_FEED.group, TYPE_OF_FEED.kind, TYPE_OF_FEED.candidate_source, TYPE_OF_FEED.act,
                            ("Art. 15",), (TYPE_OF_FEED.terms[0],))
    store = Store()
    (res,) = terms.run([group], EnReader(), store, m, node="EU")
    assert res.status == "withheld" and store.rows == {}


# ── the no-model backfill ──────────────────────────────────────────────────────────────────────────────────────
class BackfillReader:
    def __init__(self, langs=tuple(BODIES), bodies=BODIES):
        self.rows = {f"src-{lang}": row(lang) for lang in langs}
        self.bodies = bodies

    def source(self, source_id):
        return self.rows.get(source_id)

    def body(self, r):
        return self.bodies[r.language]


class BackfillStore:
    """What the backfill may do and nothing else: read candidates and add evidence. It has no way to write a term,
    a status or a decision."""

    def __init__(self, entries, siblings=None):
        self.entries, self.siblings = entries, dict(siblings or {})
        self.evidence, self.locks = {}, []

    @contextlib.contextmanager
    def locked(self, source_id, group):
        self.locks.append((source_id, group))
        yield

    def unevidenced(self):
        return [e for e in self.entries if e["id"] not in self.evidence]

    def sibling_term(self, source_id, language, term_key):
        return self.siblings.get((source_id, language, term_key))

    def add_evidence(self, entry_id, source_id, evidence):
        if entry_id in self.evidence:
            return False
        self.evidence[entry_id] = (source_id, evidence)
        return True


def entry(i, key, lang, term, source=None):
    return {"id": f"e{i}", "term_key": key, "language": lang, "term": term, "source_id": source or f"src-{lang}"}


def test_K03_main_T317_the_backfill_relocates_each_candidate_in_its_own_text_without_a_model():
    """[K03.main] [T-317] Each candidate written before T-317 is located again in its own stored text: the printed
    line of its group's units, the replaced term kept where that line prints it, the condition not recorded."""
    entries = [entry(1, "protein_pet_food", "sv", POINT_5["sv"][0]["protein_pet_food"][0]),
               entry(2, "fat_content_pet_food", "de", "Fettgehalt"),
               entry(3, "incinerated_residue_pet_food", "fi", "hehkutusjäännös")]
    siblings = {("src-sv", "sv", "crude_protein"): "råprotein", ("src-de", "de", "crude_fat"): "Rohfett"}
    store = BackfillStore(entries, siblings)
    results = terms_evidence.backfill(list(GROUPS.values()), BackfillReader(), store)
    assert [(r.term_entry_id, r.status) for r in results] == [("e1", "located"), ("e2", "located"), ("e3", "located")]
    src, ev = store.evidence["e1"]
    # A linked term: the whole unit, line breaks kept, so the reviewer can see whether the condition is printed.
    assert (src, ev.unit_label, ev.located_by, ev.passage) == ("src-sv", "Annex II", "backfill", unit("sv"))
    assert (ev.replaces, ev.replaced_term, ev.condition_required, ev.condition) == (
        "crude_protein", "råprotein", True, None)
    assert store.evidence["e2"][1].replaced_term == "Rohfett"
    fi = store.evidence["e3"][1]             # no stored replaced term: the term is located, the link word not recorded
    assert fi.passage == unit("fi") and fi.replaces == "crude_ash" and fi.replaced_term is None
    assert {r.reason for r in results} == {None}


def unit(lang, label="Annex II"):
    return articles.split_units(BODIES[lang], rendered=True)[label].text


def test_K03_main_T317_a_backfilled_linked_term_keeps_its_whole_unit_and_an_unlinked_term_its_printed_line():
    """[K03.main] [T-317] Without a model the condition of a linked term is not read: its evidence is the whole unit
    holding the located line (every printed line, so the condition is there to see), whereas a term with no link
    keeps only the printed line that locates it."""
    plain = terms.TermGroup("G", "heading", "Reg. 767/2009, Annex II", "32009R0767", ("Annex II",),
                            (terms.TermSpec("test_plain", "x"),))
    store = BackfillStore([entry(1, "protein_pet_food", "de", "Protein"), entry(2, "test_plain", "de", "Protein")])
    terms_evidence.backfill([ALTERNATIVES, plain], BackfillReader(), store)
    linked, alone = store.evidence["e1"][1], store.evidence["e2"][1]
    assert linked.passage == unit("de") and "\n" in linked.passage
    assert POINT_5["de"][1] in linked.passage and point("de", "5.") in linked.passage.split("\n")
    assert (linked.condition, linked.condition_required) == (None, True)
    assert "\n" not in alone.passage and articles.printed_as_words(alone.passage, "Protein")
    assert alone.passage in unit("de").split("\n")


def test_K03_must_1_T317_the_backfill_never_locates_a_term_in_another_languages_text():
    """[K03.must.1] [T-317] A Swedish entry whose source is the German text, or whose words its own text does not
    print, is reported as not located and gets no evidence."""
    entries = [entry(1, "protein_pet_food", "sv", "protein", source="src-de"),
               entry(2, "crude_protein", "sv", "crude protein"),          # the English words, not the Swedish text's
               entry(3, "no_such_key", "sv", "råprotein"),
               entry(4, "crude_protein", "da", "råprotein", source="src-missing")]
    store = BackfillStore(entries)
    results = terms_evidence.backfill(list(GROUPS.values()), BackfillReader(), store)
    assert [(r.status, r.reason) for r in results] == [
        ("not_located", "source_language_differs"), ("not_located", "not_printed"),
        ("not_located", "no_term_group"), ("not_located", "source_not_stored")]
    assert store.evidence == {}


def test_T317_the_backfill_refuses_a_changed_body_and_units_the_text_lacks():
    tampered = {**BODIES, "sv": BODIES["sv"] + b" "}
    store = BackfillStore([entry(1, "crude_protein", "sv", "Råprotein")])
    (res,) = terms_evidence.backfill(list(GROUPS.values()), BackfillReader(bodies=tampered), store)
    assert (res.status, res.reason) == ("failed", "source_hash_mismatch") and store.evidence == {}
    missing = terms.TermGroup("G", "heading", "Reg. 767/2009, Annex XX", "32009R0767", ("Annex XX",),
                              (terms.TermSpec("test_key", "x"),))
    store = BackfillStore([entry(1, "test_key", "sv", "protein")])
    (res,) = terms_evidence.backfill([missing], BackfillReader(), store)
    assert (res.status, res.reason) == ("not_located", "units_not_in_source")


def test_T317_the_backfill_is_idempotent_and_a_dry_run_writes_nothing():
    store = BackfillStore([entry(1, "fat_content_pet_food", "da", "fedtindhold")])
    (dry,) = terms_evidence.backfill(list(GROUPS.values()), BackfillReader(), store, dry_run=True)
    assert dry.status == "located" and dry.lines and store.evidence == {}
    (first,) = terms_evidence.backfill(list(GROUPS.values()), BackfillReader(), store)
    assert first.status == "located" and store.locks
    assert terms_evidence.backfill(list(GROUPS.values()), BackfillReader(), store) == []


# ── on real Postgres: evidence rows only ───────────────────────────────────────────────────────────────────────
@pytest.fixture
def pg():
    try:
        c = psycopg.connect(DSN, row_factory=dict_row, connect_timeout=10)   # rolled back: evidence is insert-only
    except psycopg.OperationalError:
        pytest.skip("no local database; run make db-start")
    yield c
    c.rollback()
    c.close()


class Storage:
    def get(self, bucket, path):
        return BODIES["sv"]


def test_K03_main_T317_on_postgres_the_backfill_writes_evidence_rows_only_and_once(pg):
    """[K03.main] [T-317] Against the database: the backfill adds one evidence row per located candidate, changes no
    term entry, writes no decision or audit row, and a second run writes nothing."""
    celex = "09999R9767-20181226"
    sid = pg.execute("""insert into ref.sources (kind, celex, title, url, language, licence, retrieved_at, sha256,
                                                 storage_path)
                        values ('eurlex', %s, 'test:t317', 'https://publications.europa.eu/x', 'sv', 'eu_reuse',
                                now(), %s, 'eurlex/t317/sv.xhtml') returning id""",
                     (celex, SHAS["sv"])).fetchone()["id"]
    ids = [pg.execute("""insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id, jurisdiction)
                         values (%s, 'sv', %s, 'analytical_constituent', 'Annex II', %s, 'EU') returning id""",
                      (k, t, sid)).fetchone()["id"] for k, t in (("protein_pet_food", "protein"),
                                                                  ("fat_content_pet_food", "inte tryckt"))]
    before = pg.execute("select count(*) n from ref.term_decisions").fetchone()["n"], \
        pg.execute("select count(*) n from app.audit_events").fetchone()["n"]
    entries = pg.execute("select id, term, status from ref.term_entries where source_id = %s order by id",
                         (sid,)).fetchall()
    group = terms.TermGroup(ALTERNATIVES.group, ALTERNATIVES.kind, ALTERNATIVES.candidate_source, "39999R9767",
                            ALTERNATIVES.units, ALTERNATIVES.terms, ALTERNATIVES.condition)

    class Only(PgTermStore):          # this test's source only, not other candidates in the local database
        def unevidenced(self):
            return [e for e in super().unevidenced() if e["source_id"] == str(sid)]

    reader, store = PgSourceReader(pg, Storage()), Only(pg)
    results = {r.term_entry_id: r for r in terms_evidence.backfill([group], reader, store)}
    assert (results[str(ids[0])].status, results[str(ids[1])].status) == ("located", "not_located")
    assert results[str(ids[1])].reason == "not_printed"
    ev = pg.execute("select * from ref.term_evidence where source_id = %s", (sid,)).fetchall()
    assert len(ev) == 1 and ev[0]["term_entry_id"] == ids[0] and ev[0]["located_by"] == "backfill"
    assert ev[0]["passage"] == unit("sv") and ev[0]["condition"] is None and ev[0]["condition_required"]
    assert pg.execute("select id, term, status from ref.term_entries where source_id = %s order by id",
                      (sid,)).fetchall() == entries
    assert (pg.execute("select count(*) n from ref.term_decisions").fetchone()["n"],
            pg.execute("select count(*) n from app.audit_events").fetchone()["n"]) == before
    again = terms_evidence.backfill([group], reader, store)
    assert [r.status for r in again] == ["not_located"]       # the located one is not read again
