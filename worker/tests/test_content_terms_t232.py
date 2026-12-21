"""T-232: the Reg. 767/2009 Annex II pet-food alternatives as candidate terms (staging QA 17 Dec 2026, item 3).

Why K02 produced none: content/candidates/eu-core-terms.yaml named no Annex II group, and the consolidated text prints
the replaced term of point 5 inside EUR-Lex amendment markers (‘ / ►M4 / crude fat ◄ ’), so it ran over three lines
and no read of it could be verified. These tests run on the five recorded EUR-Lex bodies (the sha256 staging stores
for 02009R0767-20181226 in en, sv, da, fi and de) with a scripted fake model; no real model is called.

The strings below are test data copied from those stored texts, not regulatory content. Nothing here is accepted."""
import gzip
import hashlib
import json
import re

import pytest
from fakes import FakeProvider
from test_content_terms import Store

from nutrivo_worker.config import WORKER_ROOT, Settings
from nutrivo_worker.content import articles, terms
from nutrivo_worker.content.extract import SourceRow
from nutrivo_worker.models import Models
from nutrivo_worker.sources.fetch import load_sources

ACT = "32009R0767"
RECORDINGS = WORKER_ROOT / "tests" / "recordings" / "eurlex"
BODIES = {lang: gzip.decompress((RECORDINGS / f"{name}.body.gz").read_bytes()) for lang, name in {
    "en": "c1df7a69bdf2de16", "sv": "b16e707a4302a3bc", "da": "7585be7f2e9f3ae1", "fi": "c15754457991a9ba",
    "de": "60bea58479836339"}.items()}
SHAS = {lang: hashlib.sha256(b).hexdigest() for lang, b in BODIES.items()}

TARGETS = WORKER_ROOT.parent / "content" / "candidates" / "eu-core-terms.yaml"
GROUPS = {g.group: g for g in terms.load_groups(TARGETS, {ACT})}
ALTERNATIVES = GROUPS["EU.767.TERMS.PET_FOOD_ANALYTICAL_ALTERNATIVES"]
DESIGNATION = GROUPS["EU.767.TERMS.PET_FOOD_DESIGNATION"]

# Per language, as printed in Annex II point 5 of each stored text: (term, the term it replaces), and the condition.
POINT_5 = {
    "en": ({"protein_pet_food": ("protein", "crude protein"), "fat_content_pet_food": ("fat content", "crude fat"),
            "incinerated_residue_pet_food": ("incinerated residue", "crude ash"),
            "inorganic_matter_pet_food": ("inorganic matter", "crude ash")}, "for pet food"),
    "sv": ({"protein_pet_food": ("protein", "råprotein"), "fat_content_pet_food": ("fettinnehåll", "råfett"),
            "incinerated_residue_pet_food": ("förbrända rester", "råaska"),
            "inorganic_matter_pet_food": ("oorganiska ämnen", "råaska")}, "för sällskapsdjursfoder"),
    "da": ({"protein_pet_food": ("protein", "råprotein"), "fat_content_pet_food": ("fedtindhold", "råfedt"),
            "incinerated_residue_pet_food": ("forbrændt rest", "råaske"),
            "inorganic_matter_pet_food": ("uorganisk stof", "råaske")}, "i forbindelse med foder til selskabsdyr"),
    "fi": ({"protein_pet_food": ("valkuainen", "raakavalkuainen"), "fat_content_pet_food": ("rasvapitoisuus",
                                                                                           "raakarasva"),
            "incinerated_residue_pet_food": ("hehkutusjäännös", "tuhka"),
            "inorganic_matter_pet_food": ("epäorgaaninen aines", "tuhka")}, "lemmikkieläinten ruuan osalta"),
    "de": ({"protein_pet_food": ("Protein", "Rohprotein"), "fat_content_pet_food": ("Fettgehalt", "Rohfett"),
            "incinerated_residue_pet_food": ("Ascherückstand", "Rohasche"),
            "inorganic_matter_pet_food": ("anorganischer Stoff", "Rohasche")}, "bei Futtermitteln für Heimtiere"),
}


def rendered(lang, label="Annex II"):
    return articles.split_units(BODIES[lang], rendered=True)[label].text


def point(lang, start):
    return next(line for line in rendered(lang).split("\n") if line.startswith(start))


def row(lang):
    return SourceRow(id=f"src-{lang}", kind="eurlex", celex="02009R0767-20181226", language=lang,
                     title="Regulation (EC) No 767/2009 · consolidated text", url="https://publications.europa.eu/x",
                     sha256=SHAS[lang], storage_path=f"eurlex/02009R0767-20181226/{lang}/{SHAS[lang]}.xhtml")


class Reader:
    def __init__(self, langs=tuple(BODIES)):
        self.rows = [row(lang) for lang in langs]

    def sources(self, act, languages):
        return [r for r in self.rows if languages is None or r.language in languages]

    def body(self, r):
        return BODIES[r.language]


def language_of(user):
    return re.search(r'<data name="language">\n([a-z]*)\n</data>', user).group(1)


class Scripted(FakeProvider):
    """Answers by model id (eu.extract = first key, eu.judge = second key), group and the language of the text."""

    def __init__(self, answers, **kw):
        super().__init__(**kw)
        self.answers = answers

    def complete(self, model_id, system, user, schema, max_tokens):
        group = re.search(r'"key":"([^"]+)"', user).group(1)
        lang = language_of(user)
        self.text = json.dumps({"answers": self.answers(model_id, group, lang)})
        return super().complete(model_id, system, user, schema, max_tokens)


def models(tmp_path, answers):
    provider = Scripted(answers)
    return Models(Settings(models_mode="live", cassette_dir=tmp_path / "cassettes"), [provider]), provider


def alt_answers(lang, **override):
    found, condition = POINT_5[lang]
    excerpt = point(lang, "5.")
    out = []
    for key, (term, replaced) in found.items():
        a = {"key": key, "found": True, "term": term, "article_ref": "Annex II point 5", "excerpt": excerpt,
             "replaced_term": replaced, "condition": condition, "language_named": ""}
        out.append({**a, **override.get(key, {})})
    return out


def none_found(keys):
    return [{"key": k, "found": False, "term": "", "article_ref": "", "excerpt": "", "replaced_term": "",
             "condition": "", "language_named": ""} for k in keys]


# ── why nothing came out before ─────────────────────────────────────────────────────────────────────────────────
def test_K02_main_T232_the_consolidation_markers_split_the_replaced_term_and_the_rendered_units_drop_them():
    """[K02.main] The root cause in the stored text: read line by line, ‘crude fat’ is not printed on one line of
    Annex II, so no read of point 5 could pass; read as rendered, every language's point 5 is one line with no
    marker, and the rest of the act keeps its words (only markers and source line breaks differ)."""
    plain = articles.split_units(BODIES["en"])["Annex II"].text
    assert "►M4" in plain and not any(articles.printed_as_words(line, "‘crude fat’") for line in plain.split("\n"))
    for lang, (found, condition) in POINT_5.items():
        line = point(lang, "5.")
        assert not re.search("[▼►◄]", rendered(lang))
        for term, replaced in found.values():
            assert articles.printed_as_words(line, term) and articles.printed_as_words(line, replaced)
        assert articles.printed_as_words(line, condition)
    # Only the markers go: the rendered text is the plain text without them, up to whitespace.
    for label in ("Annex II", "Annex VII", "Art. 15", "Art. 17"):
        unmarked = re.sub(r"[▼►][A-Z]{1,2}\d{0,3}|◄", "", articles.split_units(BODIES["de"])[label].text)
        assert re.sub(r"\s", "", unmarked) == re.sub(r"\s", "", articles.split_units(BODIES["de"],
                                                                                    rendered=True)[label].text)
    # The default (rule and detector extraction) is unchanged.
    assert articles.split_units(BODIES["en"])["Annex II"].text == plain


def test_K03_main_T232_the_targets_file_names_annex_II_with_each_alternative_linked_to_the_key_it_replaces():
    """[K03.main] The two Annex II groups resolve to the stored act, link each point 5 expression to an existing
    analytical-constituent key, and limit them by the printed condition (pet food); point 3(b) is own-language."""
    acts, _, _ = load_sources(WORKER_ROOT.parent / "content" / "sources.yaml")
    assert ACT in {a.celex for a in acts}
    analytical = {t.key for t in GROUPS["EU.767.TERMS.ANALYTICAL_CONSTITUENTS"].terms}
    assert ALTERNATIVES.units == ("Annex II",) and ALTERNATIVES.skip_reason is None and ALTERNATIVES.condition
    assert {t.key: t.replaces for t in ALTERNATIVES.terms} == {
        "protein_pet_food": "crude_protein", "fat_content_pet_food": "crude_fat",
        "incinerated_residue_pet_food": "crude_ash", "inorganic_matter_pet_food": "crude_ash"}
    assert {t.replaces for t in ALTERNATIVES.terms} <= analytical
    assert DESIGNATION.units == ("Annex II",) and DESIGNATION.own_language and DESIGNATION.condition
    for body in BODIES.values():                         # every market language's stored text has the unit
        assert "Annex II" in articles.split_units(body, rendered=True)


def test_a_link_must_name_another_key_of_the_file(tmp_path):
    p = tmp_path / "g.yaml"
    head = "groups: [{group: G, kind: heading, candidate_source: 'Reg. 767/2009, Annex II', "
    for bad in ("terms: [{key: a, find: x, replaces: b}]}]", "terms: [{key: a, find: x, replaces: a}]}]",
                "condition: '', terms: [{key: a, find: x}]}]", "own_language: maybe, terms: [{key: a, find: x}]}]"):
        p.write_text(head + bad)
        with pytest.raises(terms.TargetError):
            terms.load_groups(p, {ACT})


# ── the main path, every market language ───────────────────────────────────────────────────────────────────────
def test_K02_main_T232_every_market_language_yields_the_point_5_alternatives_as_candidates_with_their_link(tmp_path):
    """[K02.main] Two keys read each point 5 expression from each language's own stored text: one candidate per term
    and language, with the key it replaces, the replaced term and the condition both keys read as printed."""
    m, provider = models(tmp_path, lambda model, group, lang: alt_answers(lang))
    store = Store()
    results = terms.run([ALTERNATIVES], Reader(), store, m, node="EU")
    assert {r.status for r in results} == {"stored"} and len(results) == 4 * len(BODIES)
    for r in results:
        term, replaced = POINT_5[r.language][0][r.term_key]
        assert store.rows[(r.source_id, r.language, r.term_key)]["term"] == term
        assert store.rows[(r.source_id, r.language, r.term_key)]["kind"] == "analytical_constituent"
        assert (r.replaces, r.replaced_term, r.condition) == (
            {t.key: t.replaces for t in ALTERNATIVES.terms}[r.term_key], replaced, POINT_5[r.language][1])
    # The QA label's German 'Fettgehalt' is now a candidate for crude fat in German pet food.
    assert store.rows[("src-de", "de", "fat_content_pet_food")]["term"] == "Fettgehalt"
    # The models saw the link pointers, the two prompts are v2 and the units are rendered.
    user = provider.calls[0]["user"]
    assert '"replaces":"crude_protein"' in user and '"condition"' in user and "►" not in user
    assert {c["prompt_version"] for c in store.model_calls} == {"term_extraction_primary.v2",
                                                                "term_extraction_secondary.v2"}


def test_K02_main_T232_point_3b_yields_pet_food_only_where_the_text_gives_its_own_language_an_expression(tmp_path):
    """[K02.main] Point 3(b) lists expressions for many languages in every version: a candidate is written only
    for the text's own language (en ‘pet food’, fi ”lemmikkieläinten ruoka”); sv, da and de give none of their own."""
    own = {"en": ("pet food", "in English", "in the designation of feed for pets"),
           "fi": ("lemmikkieläinten ruoka", "suomen kielellä", "lemmikkieläinten rehun nimityksiksi sallitaan")}

    def answers(model, group, lang):
        if lang not in own:
            return none_found(["pet_food"])
        term, named, condition = own[lang]
        excerpt = point(lang, "in the designation" if lang == "en" else "b)")
        return [{"key": "pet_food", "found": True, "term": term, "article_ref": "Annex II point 3(b)",
                 "excerpt": excerpt, "replaced_term": "", "condition": condition, "language_named": named}]

    m, _ = models(tmp_path, answers)
    store = Store()
    results = {r.language: r for r in terms.run([DESIGNATION], Reader(), store, m, node="EU")}
    assert {lang: r.status for lang, r in results.items()} == {
        "en": "stored", "fi": "stored", "sv": "withheld", "da": "withheld", "de": "withheld"}
    assert {r.reason for lang, r in results.items() if lang not in own} == {"not_found"}
    assert store.rows[("src-fi", "fi", "pet_food")]["term"] == "lemmikkieläinten ruoka"
    assert results["en"].language_named == "in English" and results["en"].replaces is None


# ── nothing reaches the rules on extraction alone ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("second,reason", [
    # The second key reads a different replaced term: the link is not agreed.
    ({"fat_content_pet_food": {"replaced_term": "crude protein"}}, "keys_disagree_on_link"),
    # A replaced term that is not printed in the passage (here a guess of the Annex VII heading's capitalisation).
    ({"fat_content_pet_food": {"replaced_term": "Crude fat"}}, "link_not_printed"),
    # A condition that is not printed in the passage, or none at all.
    ({"fat_content_pet_food": {"condition": "for cats and dogs"}}, "link_not_printed"),
    ({"fat_content_pet_food": {"condition": ""}}, "link_not_printed"),
    # A condition printed in the unit (point 3(b)) but not on the line the excerpt locates (T-318: the line, not the
    # unit).
    ({"fat_content_pet_food": {"condition": "in the designation of feed for pets"}}, "link_not_printed"),
])
def test_K02_must_1_T232_a_link_both_keys_do_not_read_in_the_same_printed_passage_is_withheld(tmp_path, second,
                                                                                               reason):
    """[K02.must.1] Nothing reaches the rules on extraction alone: a term whose replaced term or condition the two
    keys do not both read, as printed, beside it is withheld and writes nothing; the others are candidates only."""
    m, _ = models(tmp_path, lambda model, group, lang: alt_answers(lang, **(second if model == "eu.judge" else {})))
    store = Store()
    results = {r.term_key: r for r in terms.run([ALTERNATIVES], Reader(["en"]), store, m, node="EU")}
    assert (results["fat_content_pet_food"].status, results["fat_content_pet_food"].reason) == ("withheld", reason)
    assert ("src-en", "en", "fat_content_pet_food") not in store.rows
    assert {r["status"] for r in store.rows.values()} == {"candidate"} and len(store.rows) == 3


def test_K02_must_1_T232_an_alternative_is_a_candidate_term_and_never_a_rule_or_an_accepted_entry(tmp_path):
    """[K02.must.1] The run writes ref.term_entries candidates only: no status but 'candidate', no rule candidate,
    no decision. Linking a term to a rule stays a person's act in /admin/rules (D-31)."""
    m, _ = models(tmp_path, lambda model, group, lang: alt_answers(lang))
    store = Store()
    terms.run([ALTERNATIVES], Reader(["de"]), store, m, node="EU")
    assert {r["status"] for r in store.rows.values()} == {"candidate"}
    assert not hasattr(store, "decisions") and set(vars(store)) == {"rows", "model_calls", "locks"}


# ── never derived from another language or translated ──────────────────────────────────────────────────────────
def test_K03_must_1_T232_each_language_is_read_from_its_own_text_and_a_translation_is_withheld(tmp_path):
    """[K03.must.1] Each language's term comes from that language's stored text: the model sees only that text's
    units, and an English row carried into Swedish, or a translation the Swedish text does not print, is withheld."""
    def answers(model, group, lang):
        if lang == "sv":   # both keys carry the English expressions across, or translate them
            return alt_answers("en") if model == "eu.extract" else [
                {**a, "term": "fettgehalt"} for a in alt_answers("sv")]
        return alt_answers(lang)

    m, provider = models(tmp_path, answers)
    store = Store()
    results = terms.run([ALTERNATIVES], Reader(["en", "sv"]), store, m, node="EU")
    sv = {r.term_key: r for r in results if r.language == "sv"}
    assert all(r.status == "withheld" for r in sv.values())
    assert not [k for k in store.rows if k[1] == "sv"]
    # Each call carried one language's units only.
    for call in provider.calls:
        lang = language_of(call["user"])
        assert ("Without affecting the analytical methods" in call["user"]) == (lang == "en")
