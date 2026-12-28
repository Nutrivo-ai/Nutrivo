"""T-214: the four Art. 15 particulars that print no term stay withheld until a person accepts a way to detect them.

The stored text of Reg. 767/2009 (02009R0767-20181226, Art. 15(b) to (e)) describes the operator's name and address,
the establishment approval number, the batch or lot reference number and the net quantity, and quotes no wording a
label must carry, so the K02 term extraction has nothing to extract for them (docs/12). Until a founder decides how
they are detected (the proposal on the T-214 issue), such a rule carries only its extraction params and must never
read Clear or Failed, whatever the panel prints. Panel text and particulars here are synthetic test data."""
import pytest

from nutrivo_worker.engine import core
from nutrivo_worker.engine.core import Coverage, Node, Panel, Rule, TextLine, evaluate_check

SE = Node("EU-SE", ("sv",), "EU")
COMPLETE = [Coverage(d, "complete", None, None) for d in core.COVERAGE_DOMAINS]
FACTS = {"species": "cat", "life_stage": "adult", "product_class": "complete", "intended_use": None,
         "parnut_status": None, "format": "dry"}
# What a label typically prints for these particulars (synthetic): a lot code, a quantity, an address, a number.
PRINTED = ("L 2345 0911", "2 kg", "Testföretaget AB, Testgatan 1, 111 11 Teststad", "αSE123456")
KEYS = ("EU.767.OPERATOR", "EU.767.ESTABLISHMENT_APPROVAL_NUMBER", "EU.767.BATCH", "EU.767.NET_QUANTITY",
        "EU.767.PRODUCER_IDENTIFICATION")     # Art. 17(1)(c), its own key since #737; it links no term either


def _panel(*texts: str) -> Panel:
    return Panel(0, "sv", "extracted", None, tuple(TextLine(t, f"t{i}", [0, 0, 1, 1]) for i, t in enumerate(texts)),
                 "p-sv")


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("texts", [PRINTED, ()], ids=["printed", "absent"])
def test_D04_must_1_t214_particular_without_a_term_is_withheld_never_clear_or_failed(key: str, texts: tuple[str, ...]) -> None:
    """[D04.must.1] No rule, no verdict: a particular with no accepted way to detect it is withheld (T-214)."""
    rule = Rule(key, 1, "mandatory_particular", "mandatory_particulars", "EU", "Synthetic particular",
                {"particular": "Synthetic particular", "conditions": []}, {"all": []}, "TEST Art. 15")
    p = _panel(*texts)
    res = evaluate_check(SE, p, (p,), [rule], COMPLETE, {}, FACTS)
    assert res.withheld == [key] and res.passed == [] and res.applied == []
    [f] = res.findings
    assert (f["reason_code"], f["provenance"]) == ("data_missing", "not_assessed")
    assert res.label_state not in ("clear", "action")
