"""Incident #691: German (de) K01/K02 on the stored Reg. 767/2009 text failed wherever it prints „…“ (U+201E opens,
U+201C closes).

Cause, reproduced on dev with live calls on the stored German body (60bea58479836339, the sha256 staging stores for
02009R0767-20181226 de): the model typed a straight double quote (") for the printed closing mark “. In its JSON
answer that " ends the string, so the excerpt stops at the opening mark („Einzelfuttermittel, „Rohprotein) and the
rest of the answer is lost or improvised (`"params": null`, or invalid JSON). The cut excerpt is a prefix of the print,
so it passed `contains`: a rule candidate was stored with it (#2, #36, #60, #62), and a term whose excerpt stopped
before the term was withheld as `excerpt_not_in_source`. The stored text, its rendering and the matchers were right.

The fix keeps the verbatim check as it is: (1) prompts extraction_*.v7 and term_extraction_*.v3 have the model write
every printed quotation mark as a straight single quote, which `articles.locate` already maps back to the print, so what
is stored is the printed text; (2) an excerpt cut before the closing mark of a quotation it opened is withheld as
`excerpt_cut_at_quote`; (3) the withheld line names the failed checks (ids, never text).

The model answers below are the shapes dev's live calls returned (official text, no customer data). The German passages
are copied from the stored body; they are test data, not content. Nothing here is accepted. The issue names the pet-food
passage "Annex IV Part A point 5" (the amending act's numbering); in the consolidated text it is Annex II point 5."""
import gzip
import hashlib
import json

import pytest
from fakes import FakeProvider
from test_content_terms import Store

from nutrivo_worker.config import WORKER_ROOT, Settings
from nutrivo_worker.content import articles, extract, terms
from nutrivo_worker.content.extract import SourceRow
from nutrivo_worker.content.targets import load_targets
from nutrivo_worker.models import Models, load_prompt

ACT = "32009R0767"
BODY = gzip.decompress((WORKER_ROOT / "tests" / "recordings" / "eurlex" / "60bea58479836339.body.gz").read_bytes())
SHA = hashlib.sha256(BODY).hexdigest()
CANDIDATES = WORKER_ROOT.parent / "content" / "candidates"
TARGETS = {t.key: t for t in load_targets(CANDIDATES / "eu-core.yaml", {ACT})}
ALTERNATIVES = {g.group: g for g in terms.load_groups(CANDIDATES / "eu-core-terms.yaml", {ACT})}[
    "EU.767.TERMS.PET_FOOD_ANALYTICAL_ALTERNATIVES"]
ROW = SourceRow(id="src-de", kind="eurlex", celex="02009R0767-20181226", language="de",
                title="Regulation (EC) No 767/2009 · consolidated text", url="https://publications.europa.eu/x",
                sha256=SHA, storage_path=f"eurlex/02009R0767-20181226/de/{SHA}.xhtml")

UNITS = articles.split_units(BODY)                    # rule extraction reads the units as stored
RENDERED = articles.split_units(BODY, rendered=True)  # term extraction reads them as rendered
ART_15A = "die Futtermittelart: „Einzelfuttermittel“, „Alleinfuttermittel“ oder „Ergänzungsfuttermittel“;"
ART_17_COMPOSITION = "unter der Überschrift „Zusammensetzung“, wobei"
ART_17_STORAGE = "„Mindestens haltbar bis…“ gefolgt von der Angabe eines bestimmten Monats bei anderen Futtermitteln."
POINT_5 = ("5. Unbeschadet der Analyseverfahren kann bei Futtermitteln für Heimtiere der Ausdruck „Rohprotein“ ersetzt "
           "werden durch „Protein“, „Rohfett“ durch „Fettgehalt“ und „Rohasche“ durch „Ascherückstand“ oder "
           "„anorganischer Stoff“.")


class Reader:
    def sources(self, act, languages):
        return [ROW]

    def body(self, row):
        return BODY

    def snapshot(self):
        return None


class ByKey(FakeProvider):
    """The raw text each key returns: eu.extract is the first key, eu.judge the second."""

    def __init__(self, first, second):
        super().__init__()
        self.texts = {"eu.extract": first, "eu.judge": second}

    def complete(self, model_id, system, user, schema, max_tokens):
        self.text = self.texts[model_id]
        return super().complete(model_id, system, user, schema, max_tokens)


def models(tmp_path, first, second):
    provider = ByKey(first, second)
    return Models(Settings(models_mode="live", cassette_dir=tmp_path / "cassettes"), [provider]), provider


# ── the stored German text is read right ───────────────────────────────────────────────────────────────────────
def test_incident_691_the_stored_german_text_prints_the_quotes_whole_marker_inside_the_quotes_included():
    assert ART_15A in UNITS["Art. 15"].text.split("\n")
    assert ART_17_COMPOSITION in UNITS["Art. 17"].text
    assert ART_17_STORAGE in UNITS["Art. 17"].text.split("\n")
    # Point 5 carries `„ ►M4 Rohfett ◄ “` in the stored body; rendered, the marker is gone and the quotes close.
    assert "►M4" in BODY.decode() and POINT_5 in RENDERED["Annex II"].text.split("\n")


# ── what the model returned: cut before the closing mark, withheld ──────────────────────────────────────────────
@pytest.mark.parametrize("unit, rendered, cut", [
    ("Art. 15", False, "die Futtermittelart: „Einzelfuttermittel"),                # #2 TYPE_OF_FEED
    ("Art. 15", False, "bei „Alleinfuttermittel“ kann gegebenenfalls die Bezeichnung „Milchaustausch-Alleinfuttermittel"),
    ("Art. 17", False, "unter der Überschrift „Zusammensetzung"),                   # #36 COMPOSITION
    ("Art. 17", False, "„Mindestens haltbar bis…"),                                # #60 MINIMUM_STORAGE_LIFE
    ("Annex II", True, "kann bei Futtermitteln für Heimtiere der Ausdruck „Rohprotein"),
    ("Annex II", True, "„Rohfett"),                                                # the one inside ►M4 … ◄
])
def test_incident_691_an_excerpt_cut_before_the_closing_quote_is_recognised(unit, rendered, cut):
    text = (RENDERED if rendered else UNITS)[unit].text
    assert articles.contains(text, cut)          # a prefix of the print: `contains` alone let it through
    assert articles.cut_at_quote(text, cut)


@pytest.mark.parametrize("unit, rendered, whole", [
    ("Art. 15", False, ART_15A),
    ("Art. 15", False, "die Futtermittelart: 'Einzelfuttermittel', 'Alleinfuttermittel' oder 'Ergänzungsfuttermittel';"),
    ("Art. 17", False, ART_17_COMPOSITION),
    ("Art. 17", False, ART_17_STORAGE),
    ("Annex II", True, POINT_5),
    ("Annex II", True, "'Rohfett' durch 'Fettgehalt'"),
    ("Annex II", True, "Rohprotein"),            # no quotation opened: a term itself is never a cut copy
    ("Annex II", True, "„Rohprotein“ ersetzt werden durch „Protein“, „"),   # two closed, one opened, not before “
])
def test_incident_691_a_whole_excerpt_or_one_with_single_quotes_is_not_cut(unit, rendered, whole):
    text = (RENDERED if rendered else UNITS)[unit].text
    assert articles.locate(text, whole) is not None and not articles.cut_at_quote(text, whole)


def test_incident_691_an_odd_quote_at_the_end_of_a_line_is_not_a_cut_into_the_next_line():
    text = "erste Zeile mit „Wort\n„zweite“ Zeile"
    assert not articles.cut_at_quote(text, "mit „Wort") and articles.cut_at_quote("mit „Wort“ hier", "mit „Wort")
    assert not articles.cut_at_quote("the operator’s ‘name’", "the operator")   # an apostrophe is not a mark


def test_incident_691_rule_type_of_feed_the_cut_answer_is_withheld_with_the_failed_check_named(tmp_path):
    # Dev, live: both keys returned this for Art. 15(a) de (prompt v6).
    cut = ('{"found":true,"article_ref":"Art. 15(a)","excerpt":"die Futtermittelart: „Einzelfuttermittel", '
           '"abstain_reason": null, "params": null}')
    m, _ = models(tmp_path, cut, cut)
    res = extract.extract_pair(TARGETS["EU.767.TYPE_OF_FEED"], ROW, Reader(), None, m)
    assert (res.status, res.reason) == ("withheld", "excerpt_cut_at_quote")
    assert res.checks == [extract.CUT_AT_QUOTE]
    assert "Futtermittel" not in json.dumps(res.as_dict(), ensure_ascii=False)   # ids in the job log, never text


def test_incident_691_rule_composition_single_quotes_store_the_printed_german_quotes(tmp_path):
    # Dev, live, prompt v7: the model writes ' for „ and “; the candidate keeps the print.
    copy = ("das Verzeichnis der Einzelfuttermittel, aus denen das Futtermittel besteht, unter der Überschrift "
            "'Zusammensetzung', wobei die Bezeichnungen")
    answer = json.dumps({"found": True, "article_ref": "Art. 17(1)(e)", "excerpt": copy, "abstain_reason": None,
                         "params": {"particular": copy, "conditions": []}}, ensure_ascii=False)
    out, recovered = extract.as_printed("mandatory_particular", json.loads(answer), UNITS["Art. 17"].text)
    assert "„Zusammensetzung“" in out["excerpt"] and "„Zusammensetzung“" in out["params"]["particular"]
    assert recovered == ["excerpt", "params.particular"]
    assert extract.unverified_fields("mandatory_particular", out, UNITS["Art. 17"].text) == []
    m, _ = models(tmp_path, answer, answer)
    res = extract.extract_pair(TARGETS["EU.767.COMPOSITION"], ROW, Reader(), None, m)
    assert (res.status, res.agree) == ("extracted", True)


def test_incident_691_rule_a_cut_second_key_is_unverified_beside_a_whole_first_key(tmp_path):
    # Dev, live, prompt v7: the second key still cut Art. 15(a) once. It never passes as a verified read.
    whole = json.dumps({"found": True, "article_ref": "Art. 15(a)",
                        "excerpt": "die Futtermittelart: 'Einzelfuttermittel', 'Alleinfuttermittel' oder "
                                   "'Ergänzungsfuttermittel';",
                        "abstain_reason": None,
                        "params": {"wordings": ["Einzelfuttermittel", "Alleinfuttermittel", "Ergänzungsfuttermittel"],
                                   "alternatives": [],
                                   "applicability": [{"wording": w, "species": [], "feed_types": [], "replaces": []}
                                                     for w in ("Einzelfuttermittel", "Alleinfuttermittel",
                                                               "Ergänzungsfuttermittel")]}}, ensure_ascii=False)
    cut = ('{"found":true,"article_ref":"Art. 15(a)","excerpt":"die Futtermittelart: „Einzelfuttermittel", '
           '"abstain_reason": null, "params": null}')
    m, _ = models(tmp_path, whole, cut)
    res = extract.extract_pair(TARGETS["EU.767.TYPE_OF_FEED"], ROW, Reader(), None, m)
    assert res.status == "extracted" and res.agree is False and "second.unverified" in res.disagreements


# ── terms: Annex II point 5 ────────────────────────────────────────────────────────────────────────────────────
TERMS = {"protein_pet_food": ("Protein", "Rohprotein"), "fat_content_pet_food": ("Fettgehalt", "Rohfett"),
         "incinerated_residue_pet_food": ("Ascherückstand", "Rohasche"),
         "inorganic_matter_pet_food": ("anorganischer Stoff", "Rohasche")}
CONDITION = "bei Futtermitteln für Heimtiere"
V3_EXCERPTS = {   # dev, live, prompt v3: every printed mark written as '
    "protein_pet_food": "kann bei Futtermitteln für Heimtiere der Ausdruck 'Rohprotein' ersetzt werden durch 'Protein'",
    "fat_content_pet_food": "'Rohfett' durch 'Fettgehalt'",
    "incinerated_residue_pet_food": "'Rohasche' durch 'Ascherückstand' oder 'anorganischer Stoff'",
    "inorganic_matter_pet_food": "'Rohasche' durch 'Ascherückstand' oder 'anorganischer Stoff'"}
V2_EXCERPTS = {   # dev, live, prompt v2: the " typed for “ ended each excerpt at the opening mark
    "protein_pet_food": "kann bei Futtermitteln für Heimtiere der Ausdruck „Rohprotein",
    "fat_content_pet_food": "„Rohfett", "incinerated_residue_pet_food": "„Rohasche",
    "inorganic_matter_pet_food": "„Rohasche"}


def term_answers(excerpts):
    return json.dumps({"answers": [
        {"key": k, "found": True, "term": t, "article_ref": "Annex II point 5", "excerpt": excerpts[k],
         "replaced_term": r, "condition": CONDITION, "language_named": ""} for k, (t, r) in TERMS.items()]},
        ensure_ascii=False)


def test_incident_691_terms_point_5_with_single_quotes_stores_all_four_german_terms_with_printed_evidence(tmp_path):
    m, _ = models(tmp_path, term_answers(V3_EXCERPTS), term_answers(V3_EXCERPTS))
    store = Store()
    results = terms.extract_group(ALTERNATIVES, ROW, Reader(), store, m, "EU")
    assert [(r.term_key, r.status) for r in results] == [(k, "stored") for k in TERMS]
    for key, (term, replaced) in TERMS.items():
        entry = store.rows[("src-de", "de", key)]
        assert entry["term"] == term and entry["evidence"].passage == POINT_5     # the printed line, „…“ kept
        assert entry["evidence"].replaced_term == replaced
    assert {c["prompt_version"] for c in store.model_calls} == {"term_extraction_primary.v3",
                                                                "term_extraction_secondary.v3"}


def test_incident_691_terms_point_5_cut_at_the_opening_quote_is_withheld_with_each_keys_failed_checks(tmp_path):
    m, _ = models(tmp_path, term_answers(V2_EXCERPTS), term_answers(V3_EXCERPTS))
    store = Store()
    results = {r.term_key: r for r in terms.extract_group(ALTERNATIVES, ROW, Reader(), store, m, "EU")}
    assert {r.status for r in results.values()} == {"withheld"} and store.rows == {}
    assert {r.reason for r in results.values()} == {"excerpt_cut_at_quote"}
    # „Rohprotein: cut, and the term „Protein“ is never inside the excerpt (what staging saw as excerpt_not_in_source).
    assert results["protein_pet_food"].checks == ["first:excerpt_cut_at_quote", "first:excerpt_not_located"]
    for r in results.values():
        assert all(c.split(":")[0] in ("first", "second") for c in r.checks)
        assert "Roh" not in json.dumps(r.as_dict(), ensure_ascii=False)          # ids, never text


def test_incident_691_failed_checks_name_each_check_and_no_text():
    printed = terms.KeyRead(True, "Protein", "Annex II point 5", True, False)
    assert terms.failed_checks(printed) == ["excerpt_not_located"]
    assert terms.failed_checks(None) == ["not_found"]
    assert terms.failed_checks(terms.KeyRead(True, "Protein", "", False, False)) == ["article_ref_missing"]
    assert terms.failed_checks(terms.KeyRead(True, "Protein", "x", True, True), (True, False, False)) == [
        "link_not_printed"]


# ── the prompts ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("purpose, version", [
    (extract.PRIMARY, extract.PROMPT_VERSION), (extract.SECONDARY, extract.PROMPT_VERSION),
    (terms.PRIMARY, terms.PROMPT_VERSION), (terms.SECONDARY, terms.PROMPT_VERSION)])
def test_incident_691_prompts_ask_for_a_single_quote_for_every_printed_mark_and_never_a_double_quote(purpose, version):
    system = " ".join(load_prompt(purpose, version, WORKER_ROOT / "prompts").system.split())
    assert "„ “ ” » « ‘ ’ ‚ ‹ ›" in system and "straight single quote (')" in system
    assert 'straight double quote (")' in system or 'never as ",' in system
    assert "may be written as straight quotes" not in system      # v2's ' " invitation is gone


# ── candidates already stored from cut answers are re-read (review of #699, item 1) ─────────────────────────────
CUT_V6 = {"found": True, "article_ref": "Art. 15(a)", "excerpt": "die Futtermittelart: „Einzelfuttermittel",
          "abstain_reason": None, "params": None}
WHOLE_V7 = {"found": True, "article_ref": "Art. 15(a)", "excerpt": ART_15A, "abstain_reason": None,
            "params": {"wordings": ["Einzelfuttermittel", "Alleinfuttermittel", "Ergänzungsfuttermittel"],
                       "alternatives": [],
                       "applicability": [{"wording": w, "species": [], "feed_types": [], "replaces": []}
                                         for w in ("Einzelfuttermittel", "Alleinfuttermittel",
                                                   "Ergänzungsfuttermittel")]}}


def stored_cut_candidate(store, decision="needs_review"):
    """A v6 TYPE_OF_FEED de candidate as staging holds it (#2): both keys cut, `agree` true, both values set."""
    first = {"extraction": CUT_V6, "verified": True, "unverified_fields": [], "contradictions": [],
             "prompt_version": "extraction_primary.v6"}
    second = {**first, "prompt_version": "extraction_secondary.v6"}
    old_id = store.insert_first("src-de", "EU.767.TYPE_OF_FEED", "Art. 15", "02009R0767-20181226 de Art. 15(a)",
                                first)
    store.set_second(old_id, second, True, decision)
    return old_id


def test_incident_691_a_stored_cut_candidate_is_superseded_by_a_new_row_never_reported_unchanged(tmp_path):
    from test_content_extract import Store as CandidateStore
    store = CandidateStore()
    old_id = stored_cut_candidate(store)
    old = store.find("src-de", "EU.767.TYPE_OF_FEED")
    assert extract.stale("prescribed_wording", old, UNITS["Art. 15"].text)
    whole = json.dumps(WHOLE_V7, ensure_ascii=False)
    m, _ = models(tmp_path, whole, whole)
    res = extract.extract_pair(TARGETS["EU.767.TYPE_OF_FEED"], ROW, Reader(), store, m)
    assert res.status != "unchanged" and (res.status, res.reason) == ("stored", f"supersedes:{old_id}")
    new = store.rows[("src-de", "EU.767.TYPE_OF_FEED")]
    assert new["id"] != old_id and new["first_value"]["supersedes"] == old_id
    assert new["first_value"]["extraction"]["excerpt"] == ART_15A              # the printed „…“
    assert store.all_rows[0]["first_value"]["extraction"] == CUT_V6           # never edited
    assert store.all_rows[0]["decision"] == "needs_review"


@pytest.mark.parametrize("first, second, prompt, cut", [
    (CUT_V6, None, "extraction_primary.v6", True),                            # cut excerpt (and params null)
    ({**CUT_V6, "excerpt": ART_15A}, None, "extraction_primary.v6", True),    # params null under v6
    ({**CUT_V6, "excerpt": ART_15A}, None, "extraction_primary.v7", False),   # v7 is not judged on params alone
    (WHOLE_V7, CUT_V6, "extraction_primary.v6", True),                        # the second key was cut
    (WHOLE_V7, WHOLE_V7, "extraction_primary.v6", False),                     # whole answers stay unchanged
])
def test_incident_691_stale_names_a_cut_first_or_second_answer(first, second, prompt, cut):
    from nutrivo_worker.content.extract import Candidate
    value = {"extraction": first, "contradictions": [], "prompt_version": prompt}
    second_value = ({"extraction": second, "contradictions": [], "prompt_version": "extraction_secondary.v7"}
                    if second else None)
    assert extract.stale("prescribed_wording", Candidate("c", value, second_value, "pending"),
                         UNITS["Art. 15"].text) is cut


def test_incident_691_a_whole_stored_candidate_stays_unchanged(tmp_path):
    from test_content_extract import Store as CandidateStore
    store = CandidateStore()
    value = {"extraction": WHOLE_V7, "verified": True, "unverified_fields": [], "contradictions": [],
             "prompt_version": "extraction_primary.v6"}
    old_id = store.insert_first("src-de", "EU.767.TYPE_OF_FEED", "Art. 15", "x", value)
    store.set_second(old_id, {**value, "prompt_version": "extraction_secondary.v6"}, True, "needs_review")
    m, provider = models(tmp_path, "{}", "{}")
    res = extract.extract_pair(TARGETS["EU.767.TYPE_OF_FEED"], ROW, Reader(), store, m)
    assert (res.status, res.candidate_id) == ("unchanged", old_id) and provider.calls == []


def test_incident_691_terms_check_the_cut_on_the_unit_that_located_the_excerpt():
    answer = terms.TermAnswer(key="k", found=True, term="Wort", article_ref="Art. 1", excerpt="mit „Wort")
    # Whole where it locates (the first unit ends the line there); cut-looking only in the second unit.
    read = terms.verify(answer, ["Satz mit „Wort", "andere mit „Wort“ hier"])
    assert read.located and read.unit == 0 and not read.cut
