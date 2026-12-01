"""T-215 · moisture tiers (EU.767.MOISTURE*): every tier of Annex I point 6, each with its case and the point's
proviso as verbatim `conditions`, extracted twice and left for a person.

The tier lines, their cases and their numbers are read here from the recorded T-201 English consolidated text, never
written into this file: nothing here is regulatory content. The engine tests use synthetic rules (TEST.T215.*)."""
import gzip
import re

import pytest
from test_content_extract import ACT, EN_767, TESTS, Reader, Store, answer, models
from test_engine_t502 import FACTS, check, line, panel

import nutrivo_worker.engine  # noqa: F401  registers the evaluators
from nutrivo_worker.config import WORKER_ROOT
from nutrivo_worker.content import articles, extract, targets
from nutrivo_worker.content.schemas import OUTPUT_SCHEMAS, VERBATIM
from nutrivo_worker.engine.core import Rule
from nutrivo_worker.sources.fetch import load_sources

ANNEX_I = articles.split_units(EN_767)["Annex I"].text
START = ANNEX_I.index("6. Provided")
POINT_6 = ANNEX_I[START:ANNEX_I.index("other feed.", START) + len("other feed.")]
LEAD_IN, *ITEMS = [part.strip() for part in POINT_6.split("—")]
PROVISO = LEAD_IN[3:LEAD_IN.index(" the moisture content")]           # "Provided that … Article 24"
THEN = LEAD_IN[LEAD_IN.index("the moisture content"):LEAD_IN.index(" if it exceeds")]
KEYS = {"other feed": "EU.767.MOISTURE",
        "mineral feed containing no organic substances": "EU.767.MOISTURE_MINERAL_NO_ORGANIC",
        "milk replacer feeds": "EU.767.MOISTURE_MILK",
        "mineral feed containing organic substances": "EU.767.MOISTURE_MINERAL_ORGANIC"}


def tier(item):
    """One list item of the stored point, split into its printed value and its printed case."""
    value_text, case = item.rstrip(",.").split(" in the case of ", 1)
    return value_text, f"in the case of {case}"


def tier_answer(item, conditions=None):
    value_text, case = tier(item)
    (value,) = {float(m) for m in re.findall(r"\d+", value_text)}
    return answer(ref="Annex I point 6", excerpt=POINT_6, params={
        "quantity": "moisture content", "operator": "gt", "value": value, "value_text": value_text, "unit": "%",
        "then": THEN, "conditions": [PROVISO, case] if conditions is None else conditions})


def key_of(item):
    case = tier(item)[1].removeprefix("in the case of ")
    return next(k for c, k in KEYS.items() if case.startswith(c))


def target_by_key():
    acts, _, _ = load_sources(WORKER_ROOT.parent / "content" / "sources.yaml")
    listed = {a.celex for a in acts}
    return {t.key: t for t in targets.load_targets(WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml",
                                                   listed)}


def test_K01_main_T215_every_tier_of_point_6_is_a_threshold_target_of_its_own():
    """[K01.main] One target per tier of the stored point, each naming Annex I, none carrying a value."""
    assert len(ITEMS) == len(KEYS) and PROVISO.startswith("Provided that") and THEN.endswith("must be stated")
    by_key = target_by_key()
    for item in ITEMS:
        t = by_key[key_of(item)]
        assert (t.shape, t.domain, t.act, t.units, t.skip_reason) == ("threshold", "composition", ACT,
                                                                      ("Art. 15", "Annex I"), None)
        # The direction names the case as the stored text words it, and never a number: values come only from
        # the extraction (CLAUDE.md 7).
        assert "in the case of" in t.extract and not re.search(r"\d", t.extract)


def test_K01_must_1_T215_each_tier_verifies_only_with_its_case_and_the_proviso_copied_from_the_stored_text():
    """[K01.must.1] `conditions` is a verbatim field: a case or proviso the text does not print is withheld."""
    assert "conditions" in VERBATIM["threshold"] and "conditions" in OUTPUT_SCHEMAS["threshold"].model_json_schema(
        )["$defs"]["Threshold"]["required"]
    for item in ITEMS:
        assert extract.unverified_fields("threshold", tier_answer(item), ANNEX_I) == [], item
    reworded = tier_answer(ITEMS[0], [PROVISO, "for mineral feed without organic substances"])
    assert extract.unverified_fields("threshold", reworded, ANNEX_I) == ["params.conditions"]
    # `value` must be a number printed in the answer's own `value_text`.
    other = {**tier_answer(ITEMS[0]), "params": {**tier_answer(ITEMS[0])["params"], "value": 14}}
    assert extract.unverified_fields("threshold", other, ANNEX_I) == ["params.value"]
    # A tier's printed value and its case must come from one list item: one tier's value with another tier's case
    # is withheld, even though both are printed in the excerpt (review of #423).
    mixed = tier_answer(ITEMS[0], [PROVISO, tier(ITEMS[-1])[1]])
    assert extract.unverified_fields("threshold", mixed, ANNEX_I) == ["params.conditions"]
    # Only the proviso: it is in the lead-in and no tier value is, so the tier is not told and is withheld.
    assert extract.unverified_fields("threshold", tier_answer(ITEMS[0], [PROVISO]), ANNEX_I) == ["params.conditions"]
    # Its own case plus another tier's case: every condition but the lead-in's proviso must be in the value's item.
    both = tier_answer(ITEMS[0], [PROVISO, tier(ITEMS[0])[1], tier(ITEMS[-1])[1]])
    assert extract.unverified_fields("threshold", both, ANNEX_I) == ["params.conditions"]
    # An excerpt that starts at a list marker has no lead-in: its first item is a tier, never read as a proviso.
    tiers_only = POINT_6[POINT_6.index("—"):]
    borrowed = {**tier_answer(ITEMS[-1], [tier(ITEMS[-1])[1], tier(ITEMS[0])[1]]), "excerpt": tiers_only}
    # (quantity and then are in the lead-in, so they are unverified here too; only conditions matter for this check)
    assert "params.conditions" in extract.unverified_fields("threshold", borrowed, ANNEX_I)
    own = {**tier_answer(ITEMS[-1], [tier(ITEMS[-1])[1]]), "excerpt": tiers_only}
    assert "params.conditions" not in extract.unverified_fields("threshold", own, ANNEX_I)


def test_K01_must_1_T215_the_tier_check_holds_in_another_language_version():
    """[K01.must.1] The Danish version, read from its recording: each tier verifies with its own case in Danish and
    the Danish proviso, and a value with another tier's case is withheld."""
    da = articles.split_units(gzip.decompress((TESTS / "recordings" / "eurlex" / "7585be7f2e9f3ae1.body.gz")
                                              .read_bytes()))["Annex I"].text
    start = da.index("6. ")
    point = da[start:da.index("\n7.", start)] if "\n7." in da[start:] else da[start:]
    point = point[:point.rindex(".") + 1]
    lead, *items = [p.strip() for p in point.split("—")]
    proviso = lead[3:lead.index(",")]
    def da_answer(item, case_of):
        value_text = re.match(r"\d+ %", item).group(0)
        case = items[case_of][len(re.match(r"\d+ %", items[case_of]).group(0)):].strip().rstrip(".")
        return answer(ref="Annex I point 6", excerpt=point, params={
            "quantity": "vandindholdet", "operator": "gt", "value": float(value_text.split()[0]),
            "value_text": value_text, "unit": "%", "then": "vandindholdet i foder angives",
            "conditions": [proviso, case]})
    assert len(items) == len(KEYS)
    for i, item in enumerate(items):
        assert extract.unverified_fields("threshold", da_answer(item, i), da) == [], item
    assert extract.unverified_fields("threshold", da_answer(items[0], len(items) - 1), da) == ["params.conditions"]


def test_K02_must_1_T215_tiers_go_to_a_person_and_a_missing_proviso_is_a_disagreement(tmp_path):
    """[K02.must.1] Two extractions per tier; even full agreement leaves each tier needs_review, never accepted."""
    by_key, scripted, wanted = target_by_key(), {}, []
    for item in ITEMS:
        key = key_of(item)
        wanted.append(by_key[key])
        second = tier_answer(item, [tier(item)[1]]) if key == "EU.767.MOISTURE" else tier_answer(item)
        scripted |= {("eu.extract", key): tier_answer(item), ("eu.judge", key): second}
    m, _ = models(tmp_path, scripted)
    store = Store()
    results = {r.target: r for r in extract.run(wanted, Reader(), store, m)}
    assert {r.decision for r in results.values()} == {"needs_review"} and len(store.rows) == len(KEYS)
    assert results["EU.767.MOISTURE"].disagreements == ["params.conditions"]
    # No conditions at all is not paired with a tier (nothing to pair), so one key's empty list verifies; the other
    # key's conditions make it a disagreement, and the tier goes to a person either way.
    assert extract.unverified_fields("threshold", tier_answer(ITEMS[0], []), ANNEX_I) == []
    assert all(r.agree for k, r in results.items() if k != "EU.767.MOISTURE")
    first = store.rows[("src-en", "EU.767.MOISTURE_MILK")]["first_value"]
    assert first["verified"] and first["prompt_version"] == "extraction_primary.v4"
    assert first["extraction"]["params"]["conditions"][0] == PROVISO


def tier_rule(applicability):
    p = {"quantity": "test moisture", "operator": "gt", "value": 14.0, "unit": "%", "then": "Test moisture stated",
         "conditions": ["Test proviso", "in the case of test mineral feed"], "detect": {"term_keys": ["test_moisture"]}}
    return Rule("TEST.T215.TIER", 1, "threshold", "composition", "EU", "Synthetic tier", p, applicability,
                "TEST Annex 6")


@pytest.mark.parametrize("product_class", [None, ""])
def test_D04_must_1_T215_a_tier_whose_case_is_unknown_or_unconfirmed_is_withheld_never_clear(product_class):
    """[D04.must.1] The tier is picked by the version's applicability over confirmed facts only: an unknown case
    withholds `data_missing` even when the moisture is known and the consequence is printed."""
    wet = {**FACTS, "product_class": product_class, "quantities": {"test moisture": {"value": 20, "unit": "%"}}}
    res = check(panel("sv", line("Testfukt 20 %")), [tier_rule({"eq": ["product_class", "mineral"]})], facts=wet)
    assert res.withheld == ["TEST.T215.TIER"] and res.findings[0]["reason_code"] == "data_missing"
    assert res.label_state == "not_assessed"


def test_D04_main_T215_a_known_case_picks_its_own_tier_and_another_case_is_not_applicable():
    """[D04.main] With the case confirmed the tier is judged as a plain threshold; the extraction's `conditions` is
    source text and never read against the panel."""
    wet = {**FACTS, "product_class": "mineral", "quantities": {"test moisture": {"value": 20, "unit": "%"}}}
    rule = tier_rule({"eq": ["product_class", "mineral"]})
    assert check(panel("sv", line("Testfukt 20 %")), [rule], facts=wet).passed == ["TEST.T215.TIER"]
    assert check(panel("sv", line("Sammansättning")), [rule], facts=wet).label_state == "action"
    other = check(panel("sv", line("Testfukt 20 %")), [rule], facts={**wet, "product_class": "complete"})
    assert other.applied == [] and other.withheld == []
    # Without a source for the product's moisture every tier stays withheld (docs/05 §Not stored yet).
    none = check(panel("sv", line("Testfukt 20 %")), [rule], facts={**wet, "quantities": {}})
    assert none.findings[0]["reason_code"] == "data_missing"


def test_K02_main_T215_a_threshold_candidate_without_conditions_is_superseded_by_a_new_row(tmp_path):
    """[K02.main] A candidate from before `conditions` (prompt v3) is stale: the run writes a new candidate with both
    keys and names the row it supersedes; the old row is never edited and stays for a person to reject."""
    old_first = {"extraction": {**tier_answer(ITEMS[-1]), "params": {
        k: v for k, v in tier_answer(ITEMS[-1])["params"].items() if k != "conditions"}},
        "verified": True, "prompt_version": "extraction_primary.v3"}
    store = Store()
    old_id = store.insert_first("src-en", "EU.767.MOISTURE", "Annex I", "old", old_first)
    store.set_second(old_id, {"prompt_version": "extraction_secondary.v3"}, True, "needs_review")
    assert extract.stale("threshold", store.find("src-en", "EU.767.MOISTURE"))
    by_key = target_by_key()
    m, _ = models(tmp_path, {("eu.extract", "EU.767.MOISTURE"): tier_answer(ITEMS[-1]),
                             ("eu.judge", "EU.767.MOISTURE"): tier_answer(ITEMS[-1])})
    (res,) = extract.run([by_key["EU.767.MOISTURE"]], Reader(), store, m)
    assert (res.status, res.decision, res.reason) == ("stored", "needs_review", f"supersedes:{old_id}")
    assert res.candidate_id != old_id
    # The old row survives as it was, and the new row records which row it supersedes.
    old_row, new_row = store.all_rows
    assert old_row["id"] == old_id and old_row["first_value"] == old_first and old_row["decision"] == "needs_review"
    assert new_row["id"] == res.candidate_id and new_row["first_value"]["supersedes"] == old_id
    # A current candidate is not re-extracted.
    (again,) = extract.run([by_key["EU.767.MOISTURE"]], Reader(), store, m)
    assert again.status == "unchanged"
