"""T-309: the deterministic artwork vs copy deck comparator (nutrivo_worker.copydeck.compare; Q1 and Q2 on #585)."""
import pytest

from nutrivo_worker.copydeck import COMPARATOR_VERSION, THRESHOLD, DeckEntry, PrintedLine, PrintedPanel, compare
from nutrivo_worker.copydeck.compare import normalise


def deck(*rows):
    """(language, section, text) rows as confirmed entries, in file order."""
    return [DeckEntry(f"d{i}", i, lang, section, text) for i, (lang, section, text) in enumerate(rows)]


def panel(pid, index, language, *lines, status="extracted"):
    return PrintedPanel(pid, index, language, status, tuple(PrintedLine(f"{pid}.{i}", t) for i, t in enumerate(lines)))


def kinds(result):
    return [(n.kind, n.language, n.deck_text_id or n.text_object_ids) for n in result.notes]


def test_t309_version_and_threshold_are_fixed():
    assert COMPARATOR_VERSION == "copy_deck_compare.v1"
    assert THRESHOLD == 0.8


def test_t309_normalises_nfc_and_whitespace_only():
    assert normalise("  Zusammen­setzung:\n\tHuhn  ") == "Zusammen­setzung: Huhn"
    assert normalise("Café") == "Café"
    assert normalise("ADULT") == "ADULT"              # case is printed, so it stays


def test_t309_a_verbatim_text_is_matched_and_leaves_no_note():
    r = compare(deck(("de", "composition", "Huhn 30 %, Reis 20 %")),
                [panel("p", 0, "de", "Zusammensetzung:", "Huhn 30 %,", "Reis 20 %")])
    assert (r.languages, r.matched) == (["de"], 1)
    assert kinds(r) == [("not_in_copy_deck", "de", ("p.0",))]


def test_t309_a_match_never_starts_or_ends_inside_a_printed_word():
    r = compare(deck(("fr", "species_and_use", "Adult")), [panel("p", 0, "fr", "Aliment pour chiens Adultes")])
    assert r.matched == 0
    assert [n.kind for n in r.notes] == ["missing_on_artwork", "not_in_copy_deck"]


def test_t309_same_field_different_text_is_changed_with_both_strings():
    r = compare(deck(("de", "storage", "Kühl und trocken lagern.")),
                [panel("p", 0, "de", "Kühl und trocken lagern!", "Netto 12 kg")])
    (n,) = [n for n in r.notes if n.kind == "changed"]
    assert (n.language, n.section, n.deck_text_id) == ("de", "storage", "d0")
    assert (n.deck_text, n.printed_text) == ("Kühl und trocken lagern.", "Kühl und trocken lagern!")
    assert n.panel_ids == ("p",) and n.text_object_ids == ("p.0",)
    assert THRESHOLD <= n.similarity < 1
    assert kinds(r)[-1] == ("not_in_copy_deck", "de", ("p.1",))


def test_t309_changed_may_span_printed_lines_of_one_panel():
    r = compare(deck(("nl", "composition", "Kip 30 %, rijst 20 %, maïs 10 %")),
                [panel("p", 0, "nl", "Kip 30 %, rijst 20 %,", "mais 10 %")])
    (n,) = r.notes
    assert n.kind == "changed" and n.text_object_ids == ("p.0", "p.1")


def test_t309_below_the_threshold_is_missing_on_the_artwork():
    r = compare(deck(("pl", "claims", "Bez zbóż")), [panel("p", 0, "pl", "Karma pełnoporcjowa")])
    assert [(n.kind, n.deck_text, n.printed_text) for n in r.notes] == [
        ("missing_on_artwork", "Bez zbóż", None), ("not_in_copy_deck", None, "Karma pełnoporcjowa")]
    assert r.notes[0].section == "claims" and r.notes[0].panel_ids == ()


def test_t309_two_deck_texts_never_share_a_printed_run():
    r = compare(deck(("de", "claims", "Ohne Getreide!"), ("de", "claims", "Ohne Getreide?")),
                [panel("p", 0, "de", "Ohne Getreide.")])
    assert [n.kind for n in r.notes] == ["changed", "missing_on_artwork"]


def test_t309_only_languages_in_the_deck_and_on_a_read_panel_are_compared():
    r = compare(deck(("de", "composition", "Huhn"), ("pl", "composition", "Kurczak"), ("cs", "composition", "Kuře")),
                [panel("a", 0, "de-DE", "Huhn"),
                 panel("b", 1, "fr", "Poulet"),                                  # not in the deck: no notes
                 panel("c", 2, "und", status="not_assessable"),                 # outlined: nothing printed to compare
                 panel("d", 3, "cs", "Kuře", status="not_assessable")])         # not read, whatever its language
    assert r.languages == ["de"]
    assert r.deck_only_languages == ["cs", "pl"]
    assert r.matched == 1 and r.notes == []


def test_t309_no_read_panel_compares_nothing():
    r = compare(deck(("pl", "composition", "Kurczak")), [panel("c", 0, "und", status="not_assessable")])
    assert (r.languages, r.deck_only_languages, r.notes) == ([], ["pl"], [])


@pytest.mark.parametrize("order", [0, 1])
def test_t309_is_deterministic(order):
    entries = deck(("de", "claims", "Ohne Getreide"), ("de", "storage", "Trocken lagern"))
    panels = [panel("p", 0, "de", "Trocken lagern.", "Ohne Getreide", "Neu")]
    a, b = compare(entries, panels), compare(list(reversed(entries)) if order else entries, panels)
    assert a == b


def test_t309_printed_words_beside_a_matched_deck_text_are_reported():
    """[T-309] review on #623: a match never hides the rest of its line; the extra printed claim is reported."""
    r = compare(deck(("pl", "species_and_use", "Karma pełnoporcjowa dla psów")),
                [panel("p", 0, "pl", "Karma pełnoporcjowa dla psów. Zawiera 4% łososia")])
    assert r.matched == 1
    assert [(n.kind, n.printed_text) for n in r.notes] == [
        ("not_in_copy_deck", "Karma pełnoporcjowa dla psów. Zawiera 4% łososia")]


def test_t309_a_line_wholly_covered_by_matches_has_no_note():
    r = compare(deck(("de", "claims", "Ohne Getreide"), ("de", "claims", "Mit Lachs")),
                [panel("p", 0, "de", "Ohne Getreide · Mit Lachs")])
    assert r.matched == 2 and r.notes == []


def test_t309_a_match_never_spans_two_panels():
    """[T-309] review on #623: the end of one panel and the start of the next are not one printed string."""
    r = compare(deck(("de", "claims", "Ohne Getreide Mit Lachs")),
                [panel("a", 0, "de", "Ohne Getreide"), panel("b", 1, "de", "Mit Lachs")])
    assert r.matched == 0
    assert [n.kind for n in r.notes] == ["missing_on_artwork", "not_in_copy_deck", "not_in_copy_deck"]


def test_t309_similarity_is_stored_below_one(monkeypatch):
    """[T-309] review on #623: a ratio just under 1 (one character in some 20,000) is never rounded up to 1."""
    import importlib
    module = importlib.import_module("nutrivo_worker.copydeck.compare")
    monkeypatch.setattr(module, "_ratio", lambda a, b, floor: 0.99996)
    r = compare(deck(("de", "other", "Trocken lagern.")), [panel("p", 0, "de", "Trocken lagern!")])
    (n,) = [n for n in r.notes if n.kind == "changed"]
    assert n.similarity < 1


def test_t309_a_deck_text_printed_on_two_panels_is_covered_on_both():
    """[T-309] review on #623: the product name on the front and the back panel is in the copy deck on both."""
    r = compare(deck(("de", "product_name", "Lachs & Reis Adult")),
                [panel("a", 0, "de", "Lachs & Reis Adult"), panel("b", 1, "de", "Lachs & Reis Adult", "Netto 12 kg")])
    assert r.matched == 1
    assert [(n.kind, n.printed_text) for n in r.notes] == [("not_in_copy_deck", "Netto 12 kg")]


def test_t309_a_deck_text_printed_twice_on_one_panel_is_covered_twice():
    r = compare(deck(("de", "claims", "Ohne Getreide")), [panel("a", 0, "de", "Ohne Getreide", "Neu", "Ohne Getreide")])
    assert [(n.kind, n.printed_text) for n in r.notes] == [("not_in_copy_deck", "Neu")]


def test_t309_a_text_listed_twice_in_the_deck_covers_every_printed_copy():
    """[T-309] review on #623: a duplicate deck entry is matched twice and leaves no printed copy reported."""
    r = compare(deck(("de", "product_name", "Lachs & Reis Adult"), ("de", "product_name", "Lachs & Reis Adult")),
                [panel("a", 0, "de", "Lachs & Reis Adult"), panel("b", 1, "de", "Lachs & Reis Adult")])
    assert (r.matched, r.notes) == (2, [])
