"""T-1154: terms and detectors by jurisdiction (K06.must.3). A term entry and a D-46 detector are held for the node a
person accepted them FOR; a panel reads its node and its region only and never falls back to another tree: an EU entry
never serves a CH-CH or UK-NI panel, in evaluation, in envelopes, in fixture drafting or in the release-gate fixture
run. Every key, node and wording here is synthetic test data (TEST.T1154.*, test_t1154_*), never regulatory content."""
import json

import psycopg
import pytest
from pgtest import connect_or_skip

from nutrivo_worker import (
    db,
    engine,  # noqa: F401  registers the evaluators
)
from nutrivo_worker import fixtures_runner as fr
from nutrivo_worker.engine import core
from nutrivo_worker.engine.core import Coverage, Node, Panel, Rule, TextLine, evaluate_check
from nutrivo_worker.engine.detectors import Detector
from nutrivo_worker.engine.envelope import build_node
from nutrivo_worker.fixtures_draft import NO_LINKED_TERM, Version, proposals
from nutrivo_worker.jurisdiction import detectors_for, terms_for, tree

DE = Node("EU-DE", ("de",), "EU")
CH = Node("CH-CH", ("de",), "CH")
NI = Node("UK-NI", ("en",), "UK")
COMPLETE = [Coverage(d, "complete", None, None) for d in core.COVERAGE_DOMAINS]
FACTS = {"species": "cat", "life_stage": "adult", "product_class": "complete", "intended_use": None,
         "parnut_status": None, "format": "dry"}
EU_ONLY = {("test_t1154_batch", "de", "EU"): ("Testcharge",), ("test_t1154_batch", "en", "EU"): ("Test lot",)}
WITH_CH = {**EU_ONLY, ("test_t1154_batch", "de", "CH-CH"): ("Prüfcharge",)}


def rule(node: str, params=None) -> Rule:
    return Rule("TEST.T1154.BATCH", 1, "mandatory_particular", "mandatory_particulars", node, "Synthetic batch",
                params or {"particular": "Test batch", "detect": {"term_keys": ["test_t1154_batch"]}}, {"all": []},
                "TEST Art. 1")


def panel(lang: str, *texts: str) -> Panel:
    return Panel(0, lang, "extracted", None, tuple(TextLine(t, f"t{i}", [0, 0, 1, 1]) for i, t in enumerate(texts)),
                 f"p-{lang}")


# ─── The tree ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_t1154_a_panel_reads_its_node_and_its_region_only():
    assert tree("EU-DE", "EU") == ("EU-DE", "EU")
    assert tree("CH-CH", "CH") == ("CH-CH", "CH")
    assert tree("EU", "EU") == ("EU",)
    assert tree(None, None) == ()
    assert terms_for(EU_ONLY, "CH-CH", "CH") == {}
    assert terms_for(WITH_CH, "CH-CH", "CH") == {("test_t1154_batch", "de"): ("Prüfcharge",)}
    assert terms_for(WITH_CH, "EU-DE", "EU")[("test_t1154_batch", "de")] == ("Testcharge",)
    assert terms_for(EU_ONLY, None, None) == {}


def test_t1154_a_register_not_keyed_by_node_is_refused_so_no_reader_skips_the_scope():
    with pytest.raises(TypeError, match="T-1154"):
        terms_for({("test_t1154_batch", "de"): ("Testcharge",)}, "EU-DE", "EU")


def test_t1154_detectors_are_read_from_the_panels_own_tree_only():
    eu = Detector("test_t1154_lot", "presence_of_code", {"prefixes": ["SYN"]}, None, "EU")
    ch = Detector("test_t1154_lot", "presence_of_code", {"prefixes": ["SYN"]}, None, "CH-CH")
    assert detectors_for({"test_t1154_lot": (eu,)}, "CH-CH", "CH") == {}
    assert detectors_for({"test_t1154_lot": (eu, ch)}, "CH-CH", "CH") == {"test_t1154_lot": (ch,)}
    assert detectors_for({"test_t1154_lot": (eu, ch)}, "EU-DE", "EU") == {"test_t1154_lot": (eu,)}


# ─── Evaluation never falls back to another tree ──────────────────────────────────────────────────────────────────

def test_t1154_an_eu_entry_never_serves_a_ch_ch_panel_it_is_withheld_never_passed():
    printed = panel("de", "Testcharge: 42")
    eu = evaluate_check(DE, printed, (printed,), [rule("EU")], COMPLETE, EU_ONLY, FACTS)
    assert eu.passed == ["TEST.T1154.BATCH"]
    ch = evaluate_check(CH, printed, (printed,), [rule("CH-CH")], COMPLETE, EU_ONLY, FACTS)
    assert ch.passed == [] and ch.withheld == ["TEST.T1154.BATCH"] and ch.label_state != "clear"


def test_t1154_a_ch_ch_panel_reads_the_entry_a_person_accepted_for_ch_ch():
    printed = panel("de", "Prüfcharge: 42")
    ch = evaluate_check(CH, printed, (printed,), [rule("CH-CH")], COMPLETE, WITH_CH, FACTS)
    assert ch.passed == ["TEST.T1154.BATCH"]
    # The CH-CH wording never serves an EU-DE panel either.
    de = evaluate_check(DE, printed, (printed,), [rule("EU")], COMPLETE, WITH_CH, FACTS)
    assert de.passed == []


def test_t1154_an_eu_entry_never_serves_a_uk_ni_panel_read_from_eur_lex():
    printed = panel("en", "Test lot: 42")
    ni = evaluate_check(NI, printed, (printed,), [rule("UK-NI")], COMPLETE, EU_ONLY, FACTS)
    assert ni.passed == [] and ni.withheld == ["TEST.T1154.BATCH"]


def test_t1154_an_eu_detector_never_detects_on_a_ch_ch_panel():
    eu = Detector("test_t1154_lot", "presence_of_code", {"prefixes": ["SYN"]}, None, "EU")
    params = {"particular": "Test lot", "detect": {"detector_keys": ["test_t1154_lot"]}}
    printed = panel("de", "SYN 1234")
    de = evaluate_check(DE, printed, (printed,), [rule("EU", params)], COMPLETE, {}, FACTS,
                        detectors={"test_t1154_lot": (eu,)})
    assert de.passed == ["TEST.T1154.BATCH"]
    ch = evaluate_check(CH, printed, (printed,), [rule("CH-CH", params)], COMPLETE, {}, FACTS,
                        detectors={"test_t1154_lot": (eu,)})
    assert ch.passed == [] and ch.withheld == ["TEST.T1154.BATCH"]


def test_t1154_an_envelope_never_shows_another_trees_wording():
    env = build_node(CH, [rule("CH-CH")], COMPLETE, EU_ONLY, FACTS)
    assert "Testcharge" not in json.dumps([i for i in env.items], ensure_ascii=False)
    env = build_node(CH, [rule("CH-CH")], COMPLETE, WITH_CH, FACTS)
    assert "Prüfcharge" in json.dumps([i for i in env.items], ensure_ascii=False)


# ─── The release-gate fixture run and fixture drafting ────────────────────────────────────────────────────────────

class OneStore:
    def __init__(self, *fixtures: fr.RuleFixture):
        self._fixtures = list(fixtures)

    def members(self, _):
        return [fr.Member(f.rule_key, f.version, f.shape) for f in self._fixtures[:1]]

    def fixtures(self, _):
        return self._fixtures


def fixture(node: dict | None, terms) -> fr.RuleFixture:
    data = {"panel": {"language": "de", "text_objects": [{"text": "Testcharge: 42"}]}}
    if node:
        data["node"] = node
    return fr.RuleFixture("f", "TEST.T1154.BATCH", 1, "mandatory_particular", "printed", data, "passed", None,
                          {"particular": "Test batch", "detect": {"term_keys": ["test_t1154_batch"]}}, {"all": []},
                          {k: list(v) for k, v in terms.items()})


def test_t1154_the_release_gate_fixture_run_never_falls_back_to_another_trees_term():
    de = {"id": "EU-DE", "languages": ["de"], "region": "EU"}
    ch = {"id": "CH-CH", "languages": ["de"], "region": "CH"}
    [ok] = fr.run_rule_fixtures(OneStore(fixture(de, EU_ONLY)), "draft")
    assert ok.result == "matched"
    [differed] = fr.run_rule_fixtures(OneStore(fixture(ch, EU_ONLY)), "draft")
    assert differed.result == "differed"        # the CH-CH fixture reads no EU term: withheld, so the gate stays shut
    [no_node] = fr.run_rule_fixtures(OneStore(fixture(None, EU_ONLY)), "draft")
    assert no_node.result == "differed"         # no node, no term: never a guess


def test_t1154_fixture_drafting_takes_wording_from_the_nodes_own_tree_only():
    v = Version("TEST.T1154.BATCH", 1, "mandatory_particular", "CH-CH",
                {"particular": "Test batch", "detect": {"term_keys": ["test_t1154_batch"]}}, {"all": []})
    assert proposals(v, [CH], {k: list(t) for k, t in EU_ONLY.items()}) == NO_LINKED_TERM
    built = proposals(v, [CH], {k: list(t) for k, t in WITH_CH.items()})
    assert not isinstance(built, str)
    assert "Prüfcharge" in json.dumps([p.input for p in built[0]], ensure_ascii=False)


# ─── On Postgres: the register is keyed by node, and a pin overrides only its own node ───────────────────────────

@pytest.fixture
def pg():
    conn = connect_or_skip(db.connect)
    yield conn
    conn.close()


def test_t1154_pg_accepted_terms_are_keyed_by_node_and_a_pin_overrides_only_its_own_node(pg):
    with pg.transaction():
        pg.execute("""insert into ref.jurisdictions (id, parent_id, node_type, name, languages) values
                      ('CH', null, 'region', 'Synthetic CH', '{}'), ('CH-CH', 'CH', 'country', 'Synthetic CH-CH', '{de}')""")
        pg.execute("""insert into ref.term_entries (term_key, language, term, kind, article_ref, status, jurisdiction)
                      values ('test_t1154_pg', 'de', 'Testcharge', 'heading', 'synthetic', 'accepted', 'EU'),
                             ('test_t1154_pg', 'de', 'Prüfcharge', 'heading', 'synthetic', 'accepted', 'CH-CH')""")
        pg.execute("insert into ref.ruleset_versions (id, notes) values ('TEST-T1154-REL', 'synthetic release')")
        pg.execute("""insert into ref.term_entries (term_key, language, term, kind, article_ref, status, jurisdiction,
                                                    ruleset_version)
                      values ('test_t1154_pg', 'de', 'Gepinnte Charge', 'heading', 'synthetic', 'accepted', 'EU',
                              'TEST-T1154-REL')""")
        register = fr.accepted_terms(pg, "TEST-T1154-REL")
        assert register[("test_t1154_pg", "de", "EU")] == ["Gepinnte Charge"]     # the EU pin wins for EU only
        assert register[("test_t1154_pg", "de", "CH-CH")] == ["Prüfcharge"]       # never hidden by the EU pin
        assert terms_for(register, "CH-CH", "CH") == {("test_t1154_pg", "de"): ("Prüfcharge",)}
        assert terms_for(register, "EU-DE", "EU") == {("test_t1154_pg", "de"): ("Gepinnte Charge",)}
        raise psycopg.Rollback()


def test_t1154_pg_a_candidate_without_a_node_is_refused(pg):
    from nutrivo_worker.content.store import PgDetectorStore, PgTermStore
    from nutrivo_worker.content.terms import Evidence

    with pytest.raises(ValueError, match="T-1154"):
        PgTermStore(pg).insert("test_t1154_pg", "de", "Testcharge", "heading", "Art. 1", "src",
                               Evidence("Art. 1", "Testcharge", "extraction"), "")
    with pytest.raises(ValueError, match="T-1154"):
        PgDetectorStore(pg).insert("test_t1154_pg", "presence_of_code", {"prefixes": ["SYN"]}, None, "src",
                                   "Art. 1", "excerpt", {}, {}, "")
    with pg.transaction():
        with pytest.raises(psycopg.errors.NotNullViolation):
            pg.execute("""insert into ref.term_entries (term_key, language, term, kind, article_ref)
                          values ('test_t1154_pg', 'de', 'Testcharge', 'heading', 'synthetic')""")
        raise psycopg.Rollback()
