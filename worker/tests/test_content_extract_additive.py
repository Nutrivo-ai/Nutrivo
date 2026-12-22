"""T-212 · K01/K02 extraction of additive_condition (EU.1831.ADDITIVE_AUTHORISED) with the stored register beside the
act, and the accepted params judged by the T-502 evaluator.

The act body is a short synthetic XHTML text (TEST ACT, not Reg. 1831/2003), and the rule keys are TEST.T212.*. The
register species strings are copied from the recorded register pull (worker/tests/recordings/register), so the
strings are as the register serves them; nothing here is regulatory content, and no real model is called."""
import dataclasses
import datetime as dt
import hashlib

from test_content_extract import Reader, Store, models, row

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker.config import WORKER_ROOT
from nutrivo_worker.content import articles, extract, schemas, targets
from nutrivo_worker.content.extract import RegisterSnapshot
from nutrivo_worker.engine.core import COVERAGE_DOMAINS, Coverage, Node, Panel, Rule, evaluate_check
from nutrivo_worker.models import PURPOSES, load_prompt

BODY = (b"<html><body><p>TEST ACT</p>"
        b"<p class=\"title-article-norm\">Article 3</p>"
        b"<p>1. No person shall place on the market a test additive unless it is covered by a test authorisation.</p>"
        b"<p class=\"title-article-norm\">Article 4</p><p>Unrelated test text.</p>"
        b"</body></html>")
SHA = hashlib.sha256(BODY).hexdigest()
ACT = "39999R1831"
TARGET = targets.Target("TEST.T212.ADDITIVE", "additive_condition", "composition", "TEST Reg. 9999/1831, Art. 3",
                        "Authorisation for the target species", ACT, ("Art. 3",))
EXCERPT = "No person shall place on the market a test additive unless it is covered by a test authorisation."
# From the recorded register pull: what ref.feed_additives holds, unsplit.
SPECIES = ("All animal species", "All animal species except cats and dogs", "Cats and dogs", "Chickens for fattening",
           "Dogs")
SNAPSHOT = RegisterSnapshot("reg-pull-1", "f" * 64, SPECIES)


class Register:
    def __init__(self, snapshot=SNAPSHOT):
        self.value, self.reads = snapshot, 0

    def snapshot(self):
        self.reads += 1
        return self.value


def src(**kw):
    return row(**{"id": "src-1831-en", "celex": "09999R1831-20210327", "sha256": SHA,
                  "storage_path": f"eurlex/09999R1831-20210327/en/{SHA}.xhtml", **kw})


def answer(dog=("All animal species", "Cats and dogs", "Dogs"), cat=("All animal species", "Cats and dogs"),
           check="authorised_for_species", excerpt=EXCERPT, found=True):
    if not found:
        return {"found": False, "article_ref": "", "excerpt": "", "abstain_reason": "not in the units",
                "params": None}
    return {"found": True, "article_ref": "Art. 3(1)", "excerpt": excerpt, "abstain_reason": None,
            "params": {"check": check, "species_wordings": {"dog": list(dog), "cat": list(cat)}}}


def run(tmp_path, first, second, register=None, target=TARGET):
    m, provider = models(tmp_path, {("eu.extract", target.key): first, ("eu.judge", target.key): second})
    provider.users = []
    complete = provider.complete

    def recording(model_id, system, user, schema, max_tokens):
        provider.users.append(user)
        return complete(model_id, system, user, schema, max_tokens)

    provider.complete = recording
    store = Store()
    results = extract.run([target], Reader([src()], BODY), store, m,
                          register=register if register is not None else Register())
    return results, store, provider


def test_K01_main_T212_additive_condition_is_extracted_with_its_own_prompts_and_the_register_beside_the_act(
        tmp_path):
    (res,) , store, provider = run(tmp_path, answer(), answer(dog=("Dogs", "Cats and dogs", "All animal species")))
    assert res.status == "stored" and res.agree is True
    # Always to a person: the species strings are a reading of the register (T-212), never pending on agreement.
    assert res.decision == "needs_review"
    cand = store.rows[("src-1831-en", TARGET.key)]
    assert cand["article"] == "Art. 3" and cand["source_ref"] == "09999R1831-20210327 en Art. 3(1)"
    first, second = cand["first_value"], cand["second_value"]
    assert first["verified"] and second["verified"] and first["unverified_fields"] == []
    assert first["extraction"]["params"]["species_wordings"]["cat"] == ["All animal species", "Cats and dogs"]
    assert first["register"] == {"source_id": "reg-pull-1", "sha256": "f" * 64, "species": list(SPECIES)}
    assert first["prompt_version"] == "additive_extraction_primary.v3"
    assert second["prompt_version"] == "additive_extraction_secondary.v3"
    assert [c["prompt_version"] for c in store.model_calls] == ["additive_extraction_primary.v3",
                                                                "additive_extraction_secondary.v3"]
    # Each key sees the named units and the register's strings, never the rest of the act.
    assert len(provider.users) == 2
    for user in provider.users:
        assert "Unrelated test text" not in user and "Cats and dogs" in user and "reg-pull-1" in user


def test_K01_must_1_T212_a_species_string_not_in_the_stored_register_is_withheld_and_writes_no_candidate(tmp_path):
    invented = answer(dog=("Dogs", "Canines"))       # "Canines" is no string of the snapshot
    split = answer(cat=("Cats",))                     # a piece of "Cats and dogs", never the register's own string
    for first in (invented, split):
        (res,), store, _ = run(tmp_path, first, answer())
        assert (res.status, res.reason) == ("withheld", "species_not_in_register")
        assert store.rows == {}


def test_T212_an_excerpt_not_in_the_act_is_withheld_as_before(tmp_path):
    (res,), store, _ = run(tmp_path, answer(excerpt="A test additive needs no authorisation."), answer())
    assert (res.status, res.reason) == ("withheld", "excerpt_not_in_source") and store.rows == {}


def test_T212_without_an_imported_register_nothing_is_extracted_and_no_model_is_called(tmp_path):
    other = dataclasses.replace(TARGET, key="TEST.T212.ADDITIVE_2")
    for snapshot in (None, RegisterSnapshot("reg-empty", None, ())):
        register = Register(snapshot)
        m, _ = models(tmp_path, {})
        store = Store()
        results = extract.run([TARGET, other], Reader([src()], BODY), store, m, register=register)
        assert [(r.status, r.reason) for r in results] == [("withheld", "register_not_imported")] * 2
        assert register.reads == 1 and store.model_calls == [] and store.rows == {}
    m, _ = models(tmp_path, {})
    (res,) = extract.run([TARGET], Reader([src()], BODY), Store(), m)      # no reader given at all
    assert (res.status, res.reason) == ("withheld", "register_not_imported")


def test_K02_main_T212_the_second_key_is_compared_species_by_species(tmp_path):
    (res,), store, _ = run(tmp_path, answer(), answer(cat=("Cats and dogs",)))
    assert res.status == "stored" and res.agree is False and res.decision == "needs_review"
    assert res.disagreements == ["params.species_wordings.cat"]
    fields = store.rows[("src-1831-en", TARGET.key)]["second_value"]["fields"]
    assert fields["params.species_wordings.dog"] is True and fields["params.check"] is True
    (res,), _, _ = run(tmp_path, answer(), answer(check="declaration_required"))
    assert res.disagreements == ["params.check"]


def test_T212_an_abstaining_first_key_is_withheld_not_found(tmp_path):
    (res,), store, _ = run(tmp_path, answer(found=False), answer())
    assert (res.status, res.reason) == ("withheld", "not_found") and store.rows == {}


def test_T212_the_eu_core_target_is_extractable_once_a_founder_names_its_unit():
    from nutrivo_worker.sources.fetch import load_sources
    acts, _, _ = load_sources(WORKER_ROOT.parent / "content" / "sources.yaml")
    by_key = {t.key: t for t in targets.load_targets(
        WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml", {a.celex for a in acts})}
    t = by_key["EU.1831.ADDITIVE_AUTHORISED"]
    assert t.shape in targets.EXTRACTED_SHAPES and "additive_condition" not in targets.NOT_EXTRACTED
    assert t.skip_reason is None and t.units == ("Art. 3",)       # named on #426 (T-216)


def test_T212_prompts_exist_for_both_keys_on_their_model_classes():
    assert PURPOSES["additive_extraction_primary"] == "extraction"
    assert PURPOSES["additive_extraction_secondary"] == "judgement"
    for purpose in ("additive_extraction_primary", "additive_extraction_secondary"):
        prompt = load_prompt(purpose, extract.ADDITIVE_PROMPT_VERSION, WORKER_ROOT / "prompts")
        assert "register" in prompt.system and "never split" in " ".join(prompt.system.split())
    # The register serves no max_content and the act names no additive: only `check` and the species strings are
    # extracted; `additives` stays absent (every additive of the formula, docs/05).
    assert set(schemas.AdditiveCondition.model_fields) == {"check", "species_wordings"}


# ── the accepted params, judged by the T-502 evaluator ───────────────────────────────────────────────────────────
SE = Node("EU-SE", ("sv",), "EU")
COMPLETE = [Coverage(d, "complete", None, None) for d in COVERAGE_DOMAINS]
PANEL = Panel(0, "sv", "extracted", None, (), "p-sv")


def judged(params, register_species, *, species="dog", expiry=None):
    rule = Rule("TEST.T212.ADDITIVE", 1, "additive_condition", "composition", "EU-SE", "Synthetic additive rule",
                params, {"all": []}, "TEST Art. 3(1)")
    facts = {"species": species, "life_stage": "adult", "product_class": "complete", "intended_use": None,
             "parnut_status": None, "format": "dry", "quantity": None, "quantities": {},
             "today": dt.date(2026, 11, 30),
             "additives": [{"additive_ref": "9z999", "amount": None, "unit": None,
                            "register": {"species": register_species, "max_content": None, "expiry": expiry}}]}
    return evaluate_check(SE, PANEL, (PANEL,), [rule], COMPLETE, {}, facts)


def test_D04_main_D04_must_1_T212_accepted_params_judge_an_additive_authorised_or_withheld_never_clear_on_a_miss(
        tmp_path):
    (_,), store, _ = run(tmp_path, answer(), answer())
    params = store.rows[("src-1831-en", TARGET.key)]["first_value"]["extraction"]["params"]
    # Authorised: the register row's own string is one the person accepted for the species.
    assert judged(params, ["Cats and dogs"]).label_state == "clear"
    # Unknown: a string left out (it names an exception) proves nothing, so the rule is withheld, never Clear.
    for strings, species in ((["All animal species except cats and dogs"], "dog"),
                             (["Chickens for fattening"], "dog"), (["Cats and dogs"], "other")):
        unknown = judged(params, strings, species=species)
        assert unknown.label_state != "clear" and unknown.withheld == ["TEST.T212.ADDITIVE"]
        assert unknown.findings[0]["reason_code"] == "data_missing"
    # Conditioned by time: an expired authorisation is an action.
    expired = judged(params, ["Cats and dogs"], expiry="2026-01-01")
    assert expired.label_state == "action" and "9z999" in expired.findings[0]["message"]


def test_K02_must_1_T212_a_resumed_second_key_reads_the_pinned_register_and_the_candidate_stays_in_review(
        tmp_path):
    m, _ = models(tmp_path, {("eu.extract", TARGET.key): answer()})
    store = Store()
    units = {"Art. 3": articles.split_units(BODY)["Art. 3"]}
    first = extract._extract(m, "primary", TARGET, src(), units, store, SNAPSHOT)
    store.insert_first("src-1831-en", TARGET.key, "Art. 3", "x", first.value)   # a second key that failed
    # A newer import without "Dogs": the resumed second key still reads the first key's strings, so its "Dogs"
    # is verified against what the first key saw, and the newer pull never leaks in.
    newer = RegisterSnapshot("reg-pull-2", "e" * 64, ("Cats and dogs", "Brand-new test species"))
    m2, provider = models(tmp_path, {("eu.judge", TARGET.key): answer()})
    users = []
    complete = provider.complete
    provider.complete = lambda *a: users.append(a[2]) or complete(*a)
    (res,) = extract.run([TARGET], Reader([src()], BODY), store, m2, register=Register(newer))
    assert res.status == "updated" and res.agree is True and res.decision == "needs_review"
    second = store.rows[("src-1831-en", TARGET.key)]["second_value"]
    assert second["verified"] and second["register"]["source_id"] == "reg-pull-1"
    assert "reg-pull-1" in users[0] and "Brand-new test species" not in users[0]


def test_T212_a_first_value_without_its_pinned_register_is_withheld_never_resumed_on_another_pull(tmp_path):
    store = Store()
    store.insert_first("src-1831-en", TARGET.key, "Art. 3", "x",
                       {"extraction": answer(), "verified": True, "register": {"source_id": "reg-pull-1"},
                        "contradictions": []})      # written after T-231, so not stale: only its pin is broken
    m, _ = models(tmp_path, {})
    (res,) = extract.run([TARGET], Reader([src()], BODY), store, m, register=Register())
    assert (res.status, res.reason) == ("withheld", "register_not_pinned") and store.model_calls == []
