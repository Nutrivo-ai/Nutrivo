"""T-318: pet-food linked terms withheld by a too-short excerpt (content-staging, 20 Dec 2026).

Reg. 767/2009 Annex II point 5 and point 3(b) are each one printed line in every language. The term prompts ask for
the shortest excerpt, so a key's excerpt often holds the term but not the condition or the replaced term at the other
end of that line, and `terms.verify` withheld the term as `link_not_printed`. A linked term's link words are now looked
for on the whole printed line(s) of the unit that the located excerpt runs over, and those lines are its evidence
passage. `decide` is unchanged.

The texts are the recorded EUR-Lex bodies of the T-232 tests (the sha256 staging stores for 02009R0767-20181226); a
scripted fake model answers. The strings are test data copied from those texts, not regulatory content."""
import re

import pytest
from test_content_terms import Store
from test_content_terms_t232 import ALTERNATIVES, DESIGNATION, POINT_5, Reader, alt_answers, models, point, rendered

from nutrivo_worker.content import articles, terms

# The 11 terms content-staging withheld as link_not_printed on 20 Dec 2026 (point 5 and point 3(b)).
WITHHELD = {"da": ("protein_pet_food", "fat_content_pet_food"),
            "en": ("fat_content_pet_food", "incinerated_residue_pet_food", "inorganic_matter_pet_food"),
            "fi": ("fat_content_pet_food", "incinerated_residue_pet_food", "inorganic_matter_pet_food")}


def quoted(line, term):
    """The shortest excerpt that prints `term`: the term with its own quotation marks, as the line prints it."""
    return re.search(rf"[{re.escape(articles._QUOTES)}]{re.escape(term)}[{re.escape(articles._QUOTES)}]",
                     line).group(0)


def short_answers(lang, **override):
    line = point(lang, "5.")
    return [{**a, "excerpt": quoted(line, a["term"]), **override.get(a["key"], {})} for a in alt_answers(lang)]


def test_K02_main_K03_main_T318_a_short_excerpt_links_the_term_on_its_printed_line_and_keeps_that_line(tmp_path):
    """[K02.main] [K03.main] [T-318] Both keys return only the quoted term as the excerpt, without the condition or
    the replaced term: each point 5 expression is still linked, because both are printed on the line the excerpt is
    on, and that whole line is stored as its evidence passage. Covers the 8 point 5 terms withheld on 20 Dec."""
    m, _ = models(tmp_path, lambda model, group, lang: short_answers(lang))
    store = Store()
    results = terms.run([ALTERNATIVES], Reader(list(POINT_5)), store, m, node="EU")
    assert {(r.status, r.reason) for r in results} == {("stored", None)}
    for lang, keys in WITHHELD.items():
        for key in keys:
            ev = store.rows[(f"src-{lang}", lang, key)]["evidence"]
            term, replaced = POINT_5[lang][0][key]
            assert ev.passage == point(lang, "5.") and ev.unit_label == "Annex II" and ev.located_by == "extraction"
            assert (ev.replaced_term, ev.condition) == (replaced, POINT_5[lang][1])
            # What ref.term_evidence checks: the passage prints the term and every link word.
            assert all(articles.contains(ev.passage, w) for w in (term, replaced, POINT_5[lang][1]))
    # en fat content, the issue's example: excerpt ‘fat content’, line point 5.
    r = next(r for r in results if (r.language, r.term_key) == ("en", "fat_content_pet_food"))
    assert (r.replaced_term, r.condition) == ("crude fat", "for pet food")
    assert {r["status"] for r in store.rows.values()} == {"candidate"}


def test_T318_an_excerpt_over_a_line_break_keeps_each_line_it_runs_over():
    lines = articles.lines_holding("first line ends here\n\nsecond line, ‘term’ and more\nthird", "here second line")
    assert lines == ["first line ends here", "second line, ‘term’ and more"]
    assert articles.lines_holding("a\nb", "c") == [] and articles.lines_holding("a\nb", " ") == []


@pytest.mark.parametrize("link", [
    # The replaced term printed on another line of the same unit (Annex II point 4), not on point 5.
    {"replaced_term": "complete feed"},
    # The condition printed on another line of the same unit (point 3(b)).
    {"condition": "in the designation of feed for pets"},
    # The replaced term printed only in another unit the group names (the Annex VII heading's capitals).
    {"replaced_term": "Crude fat"},
])
def test_K02_must_1_T318_a_link_word_printed_only_on_another_line_or_unit_is_still_link_not_printed(tmp_path, link):
    """[K02.must.1] [T-318] Nothing reaches the rules on extraction alone: the line is the excerpt's own line, never
    the unit or the group. A link word both keys read but that is printed only elsewhere is withheld and writes
    nothing."""
    group = terms.TermGroup(ALTERNATIVES.group, ALTERNATIVES.kind, ALTERNATIVES.candidate_source, ALTERNATIVES.act,
                            ("Annex II", "Annex VII"), ALTERNATIVES.terms, ALTERNATIVES.condition)
    assert not articles.printed_as_words(point("en", "5."), next(iter(link.values())))
    assert any(articles.printed_as_words(line, next(iter(link.values())))
               for label in group.units for line in rendered("en", label).split("\n"))
    m, _ = models(tmp_path, lambda model, g, lang: short_answers(lang, fat_content_pet_food=link))
    store = Store()
    results = {r.term_key: r for r in terms.run([group], Reader(["en"]), store, m, node="EU")}
    assert (results["fat_content_pet_food"].status, results["fat_content_pet_food"].reason) == (
        "withheld", "link_not_printed")
    assert ("src-en", "en", "fat_content_pet_food") not in store.rows and len(store.rows) == 3


@pytest.mark.parametrize("missing,reason", [("eu.extract", "first_missing"), ("eu.judge", "second_missing")])
def test_K02_must_1_T318_a_key_with_no_answer_is_reported_as_missing(tmp_path, missing, reason):
    """[K02.must.1] [T-318] A key that returns no answer for a term (the DE keys_disagree of 20 Dec) is named, not a
    bare keys_disagree; the term is withheld and nothing is written for it."""
    def answers(model, group, lang):
        out = alt_answers(lang)
        return [a for a in out if a["key"] != "fat_content_pet_food"] if model == missing else out

    m, _ = models(tmp_path, answers)
    store = Store()
    results = {r.term_key: r for r in terms.run([ALTERNATIVES], Reader(["de"]), store, m, node="EU")}
    r = results["fat_content_pet_food"]
    assert (r.status, r.reason) == ("withheld", reason) and "first" not in r.as_dict()
    assert ("src-de", "de", "fat_content_pet_food") not in store.rows and len(store.rows) == 3


OWN = {"en": ("pet food", "in English", "in the designation of feed for pets", "in Finnish", "in the designation"),
       "fi": ("lemmikkieläinten ruoka", "suomen kielellä", "lemmikkieläinten rehun nimityksiksi sallitaan",
              "englannin kielellä", "b)")}


def pet_food(lang, language_named):
    term, _, condition, _, start = OWN[lang]
    line = point(lang, start)
    return [{"key": "pet_food", "found": True, "term": term, "article_ref": "Annex II point 3(b)",
             "excerpt": quoted(line, term), "replaced_term": "", "condition": condition,
             "language_named": language_named}]


def test_K03_must_1_T318_on_a_point_3b_line_naming_many_languages_the_term_links_only_with_its_own_languages_word(
        tmp_path):
    """[K03.must.1] [T-318] Point 3(b) prints every listed language's expression on one line. With the short excerpt
    the own-language term (en ‘pet food’, fi ”lemmikkieläinten ruoka”) is linked by the words naming its own
    language, printed right beside it, and stored with the whole line; read with another language's words, which the
    same line also prints, it is link_not_printed."""
    m, _ = models(tmp_path, lambda model, group, lang: pet_food(lang, OWN[lang][1]))
    store = Store()
    results = {r.language: r for r in terms.run([DESIGNATION], Reader(["en", "fi"]), store, m, node="EU")}
    assert {lang: r.status for lang, r in results.items()} == {"en": "stored", "fi": "stored"}
    for lang, (term, named, *_rest, start) in OWN.items():
        ev = store.rows[(f"src-{lang}", lang, "pet_food")]["evidence"]
        assert ev.passage == point(lang, start) and ev.language_named == named and ev.language_required
        assert results[lang].language_named == named

    for lang, (_term, _named, _cond, other, start) in OWN.items():
        assert articles.printed_as_words(point(lang, start), other)      # the other language's words are on the line
        m, _ = models(tmp_path / f"other-{lang}", lambda model, group, lg: pet_food(lg, OWN[lg][3]))
        store = Store()
        (r,) = terms.run([DESIGNATION], Reader([lang]), store, m, node="EU")
        assert (r.status, r.reason) == ("withheld", "link_not_printed") and store.rows == {}


def test_T318_printed_beside_takes_only_quotes_whitespace_and_a_colon_between():
    line = "in English ‘pet food’; in Italian ‘alimento’; label: ‘x y’ in Danish"
    assert articles.printed_beside(line, "pet food", "in English")
    assert articles.printed_beside(line, "x y", "in Danish") and articles.printed_beside(line, "x y", "label")
    assert not articles.printed_beside(line, "pet food", "in Italian")
    assert not articles.printed_beside(line, "alimento", "in English")
    assert not articles.printed_beside(line, "pet food", "n English")
    assert not articles.printed_beside(line, "", "in English") and not articles.printed_beside(line, "pet food", "")
