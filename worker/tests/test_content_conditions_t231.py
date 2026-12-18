"""T-231 · K02 compares conditions, not only wordings (staging QA 17 Dec 2026, items 1 and 2).

(a) Both keys extract, beside each prescribed wording and alternative, the species and feed-type limits and the
designations it stands for; a difference in any of them is a disagreement. (b) A key's answer whose wording excludes
the species or feed type it is filed under is withheld from acceptance with a reason the reviewer sees. (c) Raw HTML
is stripped from stored wordings, the source text otherwise verbatim.

The 767/2009 Art. 15(a) texts are the recorded consolidated en and da bodies (worker/tests/recordings/eurlex); the
register species strings are copied from the recorded register pull (worker/tests/recordings/register). The fake model
answers quote them; nothing here is regulatory content, no real model is called and nothing is accepted."""
import gzip
import hashlib
import json
import re
from pathlib import Path

import test_content_extract_additive as additive
from test_content_extract import Reader, Store, models, row

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker.config import WORKER_ROOT
from nutrivo_worker.content import articles, contradictions, extract, schemas, targets
from nutrivo_worker.content.extract import Candidate, RegisterSnapshot
from nutrivo_worker.engine.quantitative import _additive_outcome
from nutrivo_worker.markup import strip_markup
from nutrivo_worker.models import load_prompt
from nutrivo_worker.sources import register_review

TESTS = Path(__file__).parent
ACT = "32009R0767"
TYPE_OF_FEED = targets.Target(
    "EU.767.TYPE_OF_FEED", "prescribed_wording", "mandatory_particulars",
    "Reg. 767/2009, Art. 15(a) (type of feed)",
    "The prescribed designations (complete / complementary feed and any pet-food alternatives) per language",
    ACT, ("Art. 15",))


def _body(name):
    return gzip.decompress((TESTS / "recordings" / "eurlex" / f"{name}.body.gz").read_bytes())


EN, DA = _body("c1df7a69bdf2de16"), _body("7585be7f2e9f3ae1")


def _src(body, language):
    sha = hashlib.sha256(body).hexdigest()
    return row(id=f"src-{language}", language=language, sha256=sha,
               storage_path=f"eurlex/02009R0767-20181226/{language}/{sha}.xhtml")


def _passage(body, start, end):
    text = articles.split_units(body)["Art. 15"].text
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)]


# Art. 15(a) as the recorded bodies print it, from the type of feed through the last alternative.
EN_15A = _passage(EN, "the type of feed:", "replaced by ‘compound feed’;")
DA_15A = _passage(DA, "fodertype:", "erstattes af »foderblanding«")


def entry(wording, species=(), feed_types=(), replaces=()):
    return {"wording": wording, "species": list(species), "feed_types": list(feed_types), "replaces": list(replaces)}


def answer(excerpt, wordings, alternatives, applicability):
    return {"found": True, "article_ref": "Art. 15(a)", "excerpt": excerpt, "abstain_reason": None,
            "params": {"wordings": wordings, "alternatives": alternatives, "applicability": applicability}}


def en_answer(**change):
    """Art. 15(a) en with each alternative's conditions as printed beside it; `change` replaces one entry."""
    table = {
        "feed material": entry("feed material"),
        "complete feed": entry("complete feed"),
        "complementary feed": entry("complementary feed"),
        "complete milk replacer feed": entry("complete milk replacer feed", feed_types=["for ‘complete feed’"],
                                             replaces=["complete feed"]),
        "mineral feed": entry("mineral feed", feed_types=["for ‘complementary feed’"],
                              replaces=["complementary feed"]),
        "complementary milk replacer feed": entry("complementary milk replacer feed",
                                                  feed_types=["for ‘complementary feed’"],
                                                  replaces=["complementary feed"]),
        "compound feed": entry("compound feed", species=["for pets other than cats and dogs"],
                               replaces=["complete feed", "complementary feed"]),
    }
    table.update(change)
    return answer(EN_15A, ["feed material", "complete feed", "complementary feed"],
                  ["complete milk replacer feed", "mineral feed", "complementary milk replacer feed",
                   "compound feed"], list(table.values()))


def da_answer(wordings=("fodermiddel", "fuldfoder", "tilskudsfoder"), foderblanding=None):
    alternatives = ["mælkeerstatning som fuldfoder", "mineralsk foder", "mælkeerstatning som tilskudsfoder"]
    if "foderblanding" not in wordings:
        alternatives.append("foderblanding")
    return answer(DA_15A, list(wordings), alternatives, [
        entry("fodermiddel"), entry("fuldfoder"), entry("tilskudsfoder"),
        entry("mælkeerstatning som fuldfoder", feed_types=["for »fuldfoder«"], replaces=["fuldfoder"]),
        entry("mineralsk foder", feed_types=["for tilskudsfoder"], replaces=["tilskudsfoder"]),
        entry("mælkeerstatning som tilskudsfoder", feed_types=["for tilskudsfoder"], replaces=["tilskudsfoder"]),
        foderblanding or entry("foderblanding", species=["til selskabsdyr bortset fra katte og hunde"],
                               replaces=["fuldfoder", "tilskudsfoder"])])


def run(tmp_path, first, second, body, language, store=None):
    m, _ = models(tmp_path, {("eu.extract", TYPE_OF_FEED.key): first, ("eu.judge", TYPE_OF_FEED.key): second})
    store = store if store is not None else Store()
    (res,) = extract.run([TYPE_OF_FEED], Reader([_src(body, language)], body), store, m)
    return res, store


# ── (a) applicability beside each wording, compared per wording ─────────────────────────────────────
def test_T231_K02_main_each_alternative_carries_its_printed_conditions_and_both_keys_agree_on_them(tmp_path):
    for body, language, a in ((EN, "en", en_answer()), (DA, "da", da_answer())):
        res, store = run(tmp_path, a, a, body, language)
        assert (res.status, res.agree, res.decision) == ("stored", True, "needs_review"), language
        assert res.disagreements is None and res.contradictions is None
        cand = store.rows[(f"src-{language}", TYPE_OF_FEED.key)]
        first = cand["first_value"]
        assert first["verified"] and first["unverified_fields"] == [] and first["contradictions"] == []
        assert first["prompt_version"] == "extraction_primary.v6"
        assert cand["second_value"]["prompt_version"] == "extraction_secondary.v6"
        # every wording and alternative has its conditions compared on its own
        fields = cand["second_value"]["fields"]
        assert fields["params.applicability.[compound feed].species" if language == "en"
                      else "params.applicability.[foderblanding].species"] is True


def test_T231_K02_main_a_difference_in_species_feed_type_or_replaced_designation_is_a_disagreement(tmp_path):
    # The second key reads foderblanding as a plain alternative, without "only for pets other than cats and dogs".
    plain = da_answer(foderblanding=entry("foderblanding", replaces=["fuldfoder", "tilskudsfoder"]))
    res, _ = run(tmp_path, da_answer(), plain, DA, "da")
    assert (res.status, res.agree, res.decision) == ("stored", False, "needs_review")
    assert res.disagreements == ["params.applicability.[foderblanding].species"]
    # Mineral feed only with complementary feed: a key reading it for complete feed disagrees on what it replaces.
    wrong = en_answer(**{"mineral feed": entry("mineral feed", feed_types=["for ‘complementary feed’"],
                                               replaces=["complete feed"])})
    res, _ = run(tmp_path, en_answer(), wrong, EN, "en")
    assert res.agree is False and res.disagreements == ["params.applicability.[mineral feed].replaces"]
    # Milk-replacer names only with complete or complementary feed: dropping the feed type is a disagreement too.
    loose = en_answer(**{"complete milk replacer feed": entry("complete milk replacer feed",
                                                             replaces=["complete feed"])})
    res, _ = run(tmp_path, en_answer(), loose, EN, "en")
    assert res.disagreements == ["params.applicability.[complete milk replacer feed].feed_types"]


def test_T231_K02_must_1_a_wording_without_its_conditions_or_conditions_not_printed_are_never_verified(tmp_path):
    a = da_answer()
    a["params"]["applicability"] = a["params"]["applicability"][:-1]         # foderblanding has no entry
    res, store = run(tmp_path, a, da_answer(), DA, "da")
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}
    invented = da_answer(foderblanding=entry("foderblanding", species=["kun til hunde"],
                                             replaces=["fuldfoder", "tilskudsfoder"]))
    res, store = run(tmp_path, invented, da_answer(), DA, "da")
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}


# ── (b) contradictions are withheld from acceptance, with the reason stored ─────────────────────────
def test_T231_K02_must_1_a_conditional_alternative_filed_as_a_prescribed_wording_is_withheld_with_its_reason(
        tmp_path):
    # Both keys file foderblanding (only for pets other than cats and dogs) as a prescribed designation.
    filed = da_answer(wordings=("fodermiddel", "fuldfoder", "tilskudsfoder", "foderblanding"))
    res, store = run(tmp_path, filed, filed, DA, "da")
    assert (res.status, res.decision) == ("stored", "needs_review") and res.agree is False
    assert res.contradictions == ["first:conditional_wording_filed_as_prescribed:params.wordings",
                                  "second:conditional_wording_filed_as_prescribed:params.wordings"]
    cand = store.rows[("src-da", TYPE_OF_FEED.key)]
    for value in (cand["first_value"], cand["second_value"]):
        # not verified, so app.accept_candidate refuses it; the reason is on the row for the reviewer
        assert value["verified"] is False and value["unverified_fields"] == ["params.wordings"]
        assert value["contradictions"] == [{"field": "params.wordings", "wording": "foderblanding",
                                            "filed_under": "wordings",
                                            "reason": "conditional_wording_filed_as_prescribed"}]


def test_T231_K02_must_1_an_alternative_standing_for_no_prescribed_designation_is_withheld(tmp_path):
    nothing = en_answer(**{"compound feed": entry("compound feed", species=["for pets other than cats and dogs"])})
    res, store = run(tmp_path, nothing, en_answer(), EN, "en")
    assert res.contradictions == ["first:alternative_replaces_nothing:params.alternatives"]
    first = store.rows[("src-en", TYPE_OF_FEED.key)]["first_value"]
    assert first["verified"] is False and store.rows[("src-en", TYPE_OF_FEED.key)]["second_value"]["verified"]
    unknown = en_answer(**{"mineral feed": entry("mineral feed", feed_types=["for ‘complementary feed’"],
                                                 replaces=["feed"])})
    assert [c["reason"] for c in contradictions.find("prescribed_wording", unknown["params"], "en")] == [
        "replaces_unknown_designation"]


# QA evidence, copied from the recorded register pull: dog and cat entries that exclude them or never name them.
EXCEPT_DOGS = "All species or categories of animals except dogs"
EXCEPT_PETS = ("All animal species except horses, rabbits, dogs, cats, ornamental fish and ornamental birds.")
NEVER_NAMED = "All avian species other than turkeys; All porcine species other than piglets; Turkeys; Piglets"
NAMED = "Calves for rearing; Piglets (suckling and weaned); Chickens for fattening; Turkeys for fattening; Cats; Dogs"
SPECIES = ("All animal species", EXCEPT_DOGS, EXCEPT_PETS, NEVER_NAMED, NAMED, "All animal species except cats; Cats")


def test_T231_K02_must_1_species_strings_excluding_or_never_naming_the_animal_are_withheld_under_it():
    reasons = {(s, sp): contradictions.species_reason(s, sp, "en") for s in SPECIES for sp in ("dog", "cat")}
    assert reasons == {
        ("All animal species", "dog"): None, ("All animal species", "cat"): None,
        (EXCEPT_DOGS, "dog"): "excludes_species", (EXCEPT_DOGS, "cat"): None,
        (EXCEPT_PETS, "dog"): "excludes_species", (EXCEPT_PETS, "cat"): "excludes_species",
        (NEVER_NAMED, "dog"): "species_not_named", (NEVER_NAMED, "cat"): "species_not_named",
        (NAMED, "dog"): None, (NAMED, "cat"): None,
        ("All animal species except cats; Cats", "dog"): None, ("All animal species except cats; Cats", "cat"): None}
    # pets are excluded with dogs and cats; strings in another language are never read as covering them
    pets = strip_markup("All animal species <b>with the exception of</b> chickens for fattening, fish and pets.")
    assert contradictions.species_reason(pets, "dog", "en") == "excludes_species"
    assert contradictions.species_reason("Dogs", "dog", "de") == "species_not_checkable"


def test_T231_K02_must_1_an_additive_candidate_filing_an_excluding_string_under_dogs_is_withheld(tmp_path):
    snapshot = RegisterSnapshot("reg-pull-1", "f" * 64, SPECIES)
    # QA: the same excluding strings under both keys, and a string that never names dogs.
    qa = additive.answer(dog=("All animal species", EXCEPT_DOGS, NEVER_NAMED), cat=(EXCEPT_DOGS, EXCEPT_PETS))
    clean = additive.answer(dog=("All animal species", NAMED), cat=("All animal species", NAMED, EXCEPT_DOGS))
    (res,), store, _ = additive.run(tmp_path, qa, clean, register=additive.Register(snapshot))
    assert (res.status, res.decision, res.agree) == ("stored", "needs_review", False)
    assert res.contradictions == ["first:excludes_species:params.species_wordings.dog",
                                  "first:species_not_named:params.species_wordings.dog",
                                  "first:excludes_species:params.species_wordings.cat"]
    cand = store.rows[("src-1831-en", additive.TARGET.key)]
    first, second = cand["first_value"], cand["second_value"]
    assert first["verified"] is False and second["verified"] is True and second["contradictions"] == []
    assert first["unverified_fields"] == ["params.species_wordings.dog", "params.species_wordings.cat"]
    assert {(c["wording"], c["filed_under"], c["reason"]) for c in first["contradictions"]} == {
        (EXCEPT_DOGS, "dog", "excludes_species"), (NEVER_NAMED, "dog", "species_not_named"),
        (EXCEPT_PETS, "cat", "excludes_species")}


def test_T231_the_prompts_ask_for_conditions_beside_each_wording_and_no_excluding_species_string():
    for purpose in ("extraction_primary", "extraction_secondary"):
        system = " ".join(load_prompt(purpose, "v6", WORKER_ROOT / "prompts").system.split())
        assert "applicability" in system and "replaces" in system
        assert re.search(r"only under a condition.*never (?:one of|in) `wordings`", system)
    for purpose in ("additive_extraction_primary", "additive_extraction_secondary"):
        system = " ".join(load_prompt(purpose, "v2", WORKER_ROOT / "prompts").system.split())
        assert "names that animal" in system and "all animal species" in system.lower()
    assert set(schemas.Applicability.model_fields) == {"wording", "species", "feed_types", "replaces"}


def test_T231_a_type_of_feed_candidate_without_applicability_is_superseded_by_a_new_row(tmp_path):
    store = Store()
    old = da_answer()
    old["params"].pop("applicability")
    old_id = store.insert_first("src-da", TYPE_OF_FEED.key, "Art. 15", "02009R0767-20181226 da Art. 15(a)",
                                {"extraction": old, "verified": True})
    assert extract.stale("prescribed_wording", Candidate(old_id, {"extraction": old}, None, "pending"))
    res, store = run(tmp_path, da_answer(), da_answer(), DA, "da", store)
    assert (res.status, res.reason) == ("stored", f"supersedes:{old_id}")
    assert store.all_rows[0]["first_value"]["extraction"] == old       # never edited


# ── (c) raw HTML stripped, the text otherwise verbatim ──────────────────────────────────────────────
def _register_values():
    out = set()
    for f in (TESTS / "recordings" / "register").glob("*.body.gz"):
        for m in re.findall(r'"value":"((?:[^"\\]|\\.)*)"', gzip.decompress(f.read_bytes()).decode()):
            out.add(json.loads(f'"{m}"'))
    return out


def test_T231_raw_html_in_register_strings_is_stripped_and_the_text_is_otherwise_verbatim():
    served = _register_values()
    marked = sorted(v for v in served if "<b>" in v or "<br>" in v)
    assert marked, "the recorded register serves strings with raw HTML"
    for v in marked:
        out = strip_markup(v)
        assert "<" not in out and "&nbsp;" not in out
        # only the markup went: the words, their order and their punctuation are as served
        assert re.sub(r"\s+", "", out) == re.sub(r"\s+", "", re.sub(r"<[^>]+>|&nbsp;", "", v)).replace("&amp;", "&")
    assert strip_markup("All animal species <b>with the exception of</b> dairy ruminants") == (
        "All animal species with the exception of dairy ruminants")
    assert strip_markup("Turkeys reared for reproduction<br>&nbsp;") == "Turkeys reared for reproduction"
    assert strip_markup("Cats and dogs") == "Cats and dogs"          # no markup: unchanged


def test_T231_K02_main_a_stored_species_wording_never_carries_html_and_still_matches_the_register(tmp_path):
    raw = "Chickens for fattening - Turkeys for fattening<br>&nbsp;; Dogs"
    clean = strip_markup(raw)
    snapshot = RegisterSnapshot("reg-pull-1", "f" * 64, ("All animal species", clean))
    with_markup = additive.answer(dog=("<b>All animal species</b>", raw), cat=("All animal species",))
    plain = additive.answer(dog=("All animal species", clean), cat=("All animal species",))
    (res,), store, _ = additive.run(tmp_path, with_markup, plain, register=additive.Register(snapshot))
    assert (res.status, res.agree) == ("stored", True)
    stored = store.rows[("src-1831-en", additive.TARGET.key)]["first_value"]["extraction"]["params"]
    assert stored["species_wordings"]["dog"] == ["All animal species", clean]
    # A pin from before T-231 is read without its markup.
    assert extract.pinned_register({"register": {"source_id": "p", "sha256": None, "species": [raw]}}).species == (
        clean,)
    # The engine and the register review compare the register's served string without its markup.
    line = {"register": {"species": [raw], "expiry": None}}
    assert _additive_outcome("authorised_for_species", line, {"species_wordings": {"dog": [clean]}},
                             {"species": "dog"}, None) == "passed"
    rule = register_review.AcceptedRule("TEST.T231", 1, register_review.species_of(
        {"species_wordings": {"dog": [clean]}}))
    before = {"r1": register_review.RegisterRow("TEST additive", None, (raw,), None, None, "p1")}
    after = {"r1": register_review.RegisterRow("TEST additive", None, (raw, "Cats"), None, None, "p2")}
    assert [r.rule_key for r in register_review.report([rule], before, after, [])] == ["TEST.T231"]


def test_T231_K02_must_1_a_pre_T231_additive_candidate_is_superseded_and_its_excluding_string_never_accepted(
        tmp_path):
    # As on staging: written by additive_extraction_*.v1, both keys done, "… except dogs" under dog, verified, and no
    # `contradictions` key. It must not stay `unchanged` and acceptable.
    old = additive.answer(dog=("All animal species", EXCEPT_DOGS), cat=("All animal species",))
    snapshot = RegisterSnapshot("reg-pull-1", "f" * 64, SPECIES)
    store = Store()
    old_value = {"extraction": old, "verified": True, "unverified_fields": [],
                 "prompt_version": "additive_extraction_primary.v1",
                 "register": {"source_id": "reg-pull-1", "sha256": "f" * 64, "species": list(SPECIES)}}
    old_id = store.insert_first("src-1831-en", additive.TARGET.key, "Art. 3", "09999R1831-20210327 en Art. 3(1)",
                                old_value)
    store.set_second(old_id, {**old_value, "prompt_version": "additive_extraction_secondary.v1", "fields": {}},
                     True, "needs_review")
    before = json.loads(json.dumps(store.all_rows[0]))
    assert extract.stale("additive_condition", Candidate(old_id, old_value, old_value, "needs_review"))
    m, _ = models(tmp_path, {("eu.extract", additive.TARGET.key): old, ("eu.judge", additive.TARGET.key): old})
    (res,) = extract.run([additive.TARGET], Reader([additive.src()], additive.BODY), store, m,
                         register=additive.Register(snapshot))
    assert (res.status, res.reason) == ("stored", f"supersedes:{old_id}")
    assert res.contradictions == ["first:excludes_species:params.species_wordings.dog",
                                  "second:excludes_species:params.species_wordings.dog"]
    assert store.all_rows[0] == before                                   # the old row is never edited
    new = store.all_rows[1]
    assert new["first_value"]["supersedes"] == old_id and new["first_value"]["verified"] is False
    assert new["second_value"]["verified"] is False                      # neither key is acceptable
    # A candidate this code stored is not stale again: a rerun leaves it unchanged.
    m, _ = models(tmp_path, {})
    (again,) = extract.run([additive.TARGET], Reader([additive.src()], additive.BODY), store, m,
                           register=additive.Register(snapshot))
    assert (again.status, again.candidate_id) == ("unchanged", new["id"])


def test_T231_pet_as_a_modifier_does_not_exclude_dogs_or_cats():
    assert contradictions.species_reason("All animal species except pet birds", "dog", "en") is None
    assert contradictions.species_reason("All animal species except fish and pets", "cat", "en") == "excludes_species"
