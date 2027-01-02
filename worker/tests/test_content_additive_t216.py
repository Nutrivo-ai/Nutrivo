"""T-216 · the founder's answer on #426 (7 Dec 2026) wired into the T-212 additive extraction.

Q1: EU.1831.ADDITIVE_AUTHORISED names Art. 3(1)(a) and (b) of Reg. 1831/2003, so it is extracted from Art. 3 of the
stored act. Q2: dog and cat only. Q3: `en` only. Q4: after each register pull, a report of the accepted additive
rules whose register rows changed. Q5: maximum content later, withheld data_missing.

The target is the real one from content/candidates/eu-core.yaml; the act body is the synthetic TEST ACT of the T-212
tests (not Reg. 1831/2003), the register strings are copied from the recorded register pull, rule keys in the
evaluator and report tests are TEST.T216.*, and no real model is called. Nothing here is regulatory content."""
import dataclasses
from pathlib import Path

import pytest
from test_content_extract import Reader, Store, models
from test_content_extract_additive import BODY, Register, answer, judged, src

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker import cli
from nutrivo_worker.config import WORKER_ROOT
from nutrivo_worker.content import extract, targets
from nutrivo_worker.sources.fetch import load_sources
from nutrivo_worker.sources.register_review import REPORT, AcceptedRule, RegisterRow, changes, report, species_of

KEY = "EU.1831.ADDITIVE_AUTHORISED"


def eu_target() -> targets.Target:
    acts, _, _ = load_sources(WORKER_ROOT.parent / "content" / "sources.yaml")
    by_key = {t.key: t for t in targets.load_targets(
        WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml", {a.celex for a in acts})}
    return by_key[KEY]


def stored(language="en", **kw):
    """The stored text of Reg. 1831/2003 as ref.sources would hold it, with the synthetic body."""
    return src(id=f"src-1831-{language}", celex="02003R1831-20210327", language=language, **kw)


def run(tmp_path, rows, *, first=None, second=None, languages=None):
    m, provider = models(tmp_path, {("eu.extract", KEY): first or answer(), ("eu.judge", KEY): second or answer()})
    users = []
    complete = provider.complete
    provider.complete = lambda *a: users.append(a[2]) or complete(*a)
    store = Store()
    results = extract.run([eu_target()], Reader(rows, BODY), store, m, languages=languages, register=Register())
    return results, store, users


# ── Q1 and Q3: the named unit, English only ───────────────────────────────────────────────────────────────────
def test_K01_main_T216_the_named_target_is_extracted_from_art_3_of_the_stored_act_in_english_only(tmp_path):
    t = eu_target()
    assert (t.act, t.units, t.languages, t.skip_reason) == ("32003R1831", ("Art. 3",), ("en",), None)
    results, store, users = run(tmp_path, [stored("en"), stored("sv"), stored("de")])
    assert [(r.language, r.status) for r in results] == [("en", "stored")]
    cand = store.rows[("src-1831-en", KEY)]
    assert cand["article"] == "Art. 3" and cand["first_value"]["units"] == ["Art. 3"]
    assert cand["first_value"]["register"]["source_id"] == "reg-pull-1"
    # Both keys are pointed at the founder's points (a) and (b), and see the register strings beside the act.
    assert len(users) == 2
    for user in users:
        assert "Points (a) and (b) of Art. 3(1) only" in " ".join(user.split()) and "Cats and dogs" in user


def test_T216_a_run_narrowed_to_another_language_skips_the_english_only_target_with_no_model_call(tmp_path):
    results, store, users = run(tmp_path, [stored("en"), stored("sv")], languages=["sv", "da"])
    assert [(r.status, r.reason) for r in results] == [("skipped", "language_not_in_run")]
    assert users == [] and store.rows == {} and store.model_calls == []
    results, _, _ = run(tmp_path, [stored("en"), stored("sv")], languages=["sv", "en"])
    assert [r.language for r in results] == ["en"]


@pytest.mark.parametrize("languages", ["en", [], ["english"], [1]])
def test_T216_a_target_s_languages_must_be_a_list_of_language_codes(tmp_path: Path, languages):
    path = tmp_path / "targets.yaml"
    import yaml
    path.write_text(yaml.safe_dump({"targets": [{"key": "TEST.T216", "shape": "additive_condition",
                                                 "candidate_source": "Reg. 1831/2003, Art. 3",
                                                 "languages": languages}]}))
    with pytest.raises(targets.TargetError):
        targets.load_targets(path, {"32003R1831"})


def test_T216_a_target_without_languages_runs_in_every_language_of_the_run():
    t = dataclasses.replace(eu_target(), languages=None)
    assert extract.target_languages(t, None) is None and extract.target_languages(t, ["sv"]) == ["sv"]
    assert extract.target_languages(eu_target(), None) == ["en"]


def test_K01_must_1_T216_the_named_target_reads_only_a_stored_eurlex_text_never_an_industry_text(tmp_path):
    for bad in (stored(title="FEDIAF nutritional guidelines"), stored(kind="register"), stored(sha256=None)):
        (res,), store, users = run(tmp_path, [bad])
        assert res.status == "failed" and res.reason in {"source_refused", "source_kind_refused",
                                                         "source_not_stored"}
        assert users == [] and store.rows == {}
    (res,), store, _ = run(tmp_path, [stored()], first=answer(dog=("Dogs", "Canines")))
    assert (res.status, res.reason) == ("withheld", "species_not_in_register") and store.rows == {}


# ── K02: two keys, and always a person ────────────────────────────────────────────────────────────────────────
def test_K02_main_K02_must_1_T216_agreeing_keys_still_go_to_a_person_and_nothing_is_accepted(tmp_path):
    (res,), store, _ = run(tmp_path, [stored()])
    assert res.agree is True and res.decision == "needs_review"
    (res,), store, _ = run(tmp_path, [stored()], second=answer(cat=("Cats and dogs",)))
    assert res.agree is False and res.decision == "needs_review" and res.disagreements == [
        "params.species_wordings.cat"]
    # Extraction can write no decision but pending and needs_review: acceptance is a person's in /admin (K03).
    cid = store.rows[("src-1831-en", KEY)]["id"]
    with pytest.raises(ValueError):
        store.set_second(cid, {}, True, "accepted")
    assert set(extract.OPEN_DECISIONS) == {"pending", "needs_review"}


# ── Q2 and Q5: what the accepted params judge ─────────────────────────────────────────────────────────────────
def test_D04_main_D04_must_1_D04_must_4_T216_dog_and_cat_only_other_species_not_assessed_with_provenance(tmp_path):
    (_,), store, _ = run(tmp_path, [stored()])
    params = store.rows[("src-1831-en", KEY)]["first_value"]["extraction"]["params"]
    assert set(params["species_wordings"]) == {"dog", "cat"}          # Q2: no other species key
    for species in ("dog", "cat"):
        ok = judged(params, ["Cats and dogs"], species=species)
        assert ok.label_state == "clear"
        assert ok.findings == [] or all(f["provenance"] == "deterministic_rule" for f in ok.findings)
    other = judged(params, ["All animal species"], species="other")
    assert other.label_state != "clear" and other.withheld == ["TEST.T212.ADDITIVE"]
    (finding,) = other.findings
    assert finding["reason_code"] == "data_missing" and finding["provenance"] == "not_assessed"
    assert finding["rule_key"] == "TEST.T212.ADDITIVE"


def test_D04_must_1_T216_max_content_is_not_extracted_and_within_max_content_stays_withheld_data_missing():
    from nutrivo_worker.content import schemas
    assert set(schemas.AdditiveCondition.model_fields) == {"check", "species_wordings"}     # Q5: no max_content
    result = judged({"check": "within_max_content", "species_wordings": {"dog": ["Dogs"], "cat": []}}, ["Dogs"])
    assert result.label_state != "clear" and result.findings[0]["reason_code"] == "data_missing"


# ── Q4: the report after a register pull ──────────────────────────────────────────────────────────────────────
def row(*species, expiry="2030-01-01", source="pull-1", name="Test additive"):
    return RegisterRow(name, "Test group", tuple(species), "TEST act", expiry, source)


RULE = AcceptedRule("TEST.T216.AUTH", 2, frozenset({"Cats and dogs", "Dogs"}))
OTHER = AcceptedRule("TEST.T216.UNTOUCHED", 1, frozenset({"Test cats only"}))


def test_T216_register_review_lists_each_accepted_rule_with_its_added_changed_and_stale_rows():
    before = {"A": row("Cats and dogs"), "B": row("Dogs"), "C": row("Chickens for fattening"),
              "D": row("Dogs"), "E": row("Cats and dogs"), "F": row("Test cats only")}
    after = {"A": row("Cats and dogs", source="pull-2"),          # repointed only: still the pull changed it
             "B": row("All animal species except cats and dogs", source="pull-2"),   # lost its dog string
             "C": row("Chickens for fattening", expiry="2031-01-01", source="pull-2"),   # not this rule's
             "D": row("Dogs"),                                     # untouched
             "E": row("Cats and dogs"),                            # stale: still there, unsupported
             "F": row("Test cats only"),
             "G": row("Dogs", source="pull-2")}                    # new
    assert changes(before, after, ["E"]) == {"A": "changed", "B": "changed", "C": "changed", "E": "stale",
                                             "G": "added"}
    (one,) = report([OTHER, RULE], before, after, ["E"])
    assert one.as_dict() == {"report": REPORT, "rule_key": "TEST.T216.AUTH", "version": 2,
                             "rows": [{"id": "A", "change": "changed"}, {"id": "B", "change": "changed"},
                                      {"id": "E", "change": "stale"}, {"id": "G", "change": "added"}]}


def test_T216_register_review_reports_nothing_when_no_row_changed_and_reads_only_dog_and_cat_strings():
    same = {"A": row("Cats and dogs")}
    assert report([RULE], same, same, []) == []
    assert species_of({"species_wordings": {"dog": ["Dogs"], "cat": ["Cats and dogs"], "other": ["Horses"]}}) \
        == frozenset({"Dogs", "Cats and dogs"})
    assert species_of({"check": "within_max_content"}) == frozenset() and species_of(None) == frozenset()


def test_T216_a_failed_register_review_is_a_visible_failed_line_never_a_silent_drop():
    class Broken:
        def cursor(self, **kw):
            raise RuntimeError("database went away")

    (line,) = cli._register_review(Broken(), "EU", {}, [])
    assert line == {"report": REPORT, "status": "failed", "reason": "error:RuntimeError"}
