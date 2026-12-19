"""What an extraction returns, per rule shape (docs/05): the article reference, a verbatim excerpt and the shape's
params, or `found: false` with a reason. Closed schemas for structured outputs; pydantic validates the answer.

`VERBATIM` names the fields that must be printed in the excerpt exactly (up to whitespace), and the excerpt in the
stored text: a value the text does not carry was not extracted from it, so it is withheld (non-negotiable 7: never
from memory, never translated). `NUMBERS` ties each number to the printed field it must be read from. `REGISTER` names the fields that must be
strings of the stored EU Register of Feed Additives snapshot instead (additive_condition, T-212)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MandatoryParticular(_Closed):
    particular: str = Field(description="The particular that must be indicated, copied exactly from the text")
    conditions: list[str] = Field(description="Qualifiers copied exactly from the text (e.g. when it applies)")


class Applicability(_Closed):
    """What one wording or alternative may be used for, as the text prints it beside it (T-231): never a summary."""
    wording: str = Field(description="One value of `wordings` or `alternatives`, exactly as given there")
    species: list[str] = Field(description="The words that limit the animals this wording may be used for, copied "
                                           "exactly from the text (e.g. a phrase naming the pets it is for or the "
                                           "animals it is not for); empty when the text prints no such limit")
    feed_types: list[str] = Field(description="The words that limit the type of feed this wording may be used for, "
                                              "copied exactly from the text; empty when the text prints no such "
                                              "limit")
    replaces: list[str] = Field(description="Each designation this wording may be used for or instead of, exactly as "
                                            "printed and without quotes, each one of `wordings`; empty for a "
                                            "prescribed designation itself")


class PrescribedWording(_Closed):
    wordings: list[str] = Field(description="Each prescribed designation exactly as printed, without quotes")
    alternatives: list[str] = Field(description="Designations the text permits instead, exactly as printed")
    applicability: list[Applicability] = Field(description="One entry per value of `wordings` and `alternatives`, "
                                                           "with the conditions the text prints on it")


class Threshold(_Closed):
    quantity: str = Field(description="What is measured, copied exactly from the text")
    operator: Literal["gt", "ge", "lt", "le", "eq"]
    value: float
    value_text: str = Field(description="The value with its unit exactly as printed, e.g. '14 %'")
    unit: str = Field(description="The unit exactly as printed, e.g. '%'")
    then: str = Field(description="What becomes required when the condition holds, copied exactly from the text")
    conditions: list[str] = Field(description="Each qualifier on this threshold, copied exactly from the text: the "
                                              "case it applies to and any proviso letting another level apply; "
                                              "empty when none is printed")


class HeightBand(_Closed):
    text: str = Field(description="The band's line exactly as printed")
    quantity_from: float | None
    quantity_to: float | None
    quantity_unit: str = Field(description="The one unit of quantity_from and quantity_to, exactly as printed; a "
                                           "line bounded in several units is one band per unit")
    from_inclusive: bool = Field(description="True when the text includes quantity_from in the band; false when it "
                                             "excludes it or quantity_from is null")
    to_inclusive: bool = Field(description="True when the text includes quantity_to in the band; false when it "
                                           "excludes it or quantity_to is null")
    min_height_mm: float


class CharacterHeight(_Closed):
    target: str = Field(description="What the height applies to, copied exactly from the text")
    bands: list[HeightBand]


class ClaimJudgement(_Closed):
    question: str = Field(description="The provision's own sentence that the claim is judged against, copied exactly "
                                      "from the text (e.g. the words that introduce a list of prohibitions)")
    criteria: list[str] = Field(description="Each condition, prohibition or exception the provision prints, copied "
                                            "exactly from the text, one per value")


class SpeciesWordings(_Closed):
    dog: list[str] = Field(description="Register species strings that authorise dogs, each exactly as listed in "
                                       "`register.species`")
    cat: list[str] = Field(description="Register species strings that authorise cats, each exactly as listed in "
                                       "`register.species`")


class AdditiveCondition(_Closed):
    check: Literal["authorised_for_species", "within_max_content", "declaration_required"]
    species_wordings: SpeciesWordings


class _Envelope(_Closed):
    found: bool = Field(description="False when the units given do not contain what is asked; then explain why")
    article_ref: str = Field(description="Exact to the paragraph and point: 'Art. 15(e)' or 'Annex I point 6'")
    excerpt: str = Field(description="The shortest passage that carries every value, copied exactly")
    abstain_reason: str | None = Field(description="Why nothing was extracted; null when found")


class MandatoryParticularExtraction(_Envelope):
    params: MandatoryParticular | None


class PrescribedWordingExtraction(_Envelope):
    params: PrescribedWording | None


class ThresholdExtraction(_Envelope):
    params: Threshold | None


class CharacterHeightExtraction(_Envelope):
    params: CharacterHeight | None


class ClaimJudgementExtraction(_Envelope):
    params: ClaimJudgement | None


class AdditiveConditionExtraction(_Envelope):
    params: AdditiveCondition | None


OUTPUT_SCHEMAS: dict[str, type[_Envelope]] = {
    "mandatory_particular": MandatoryParticularExtraction,
    "prescribed_wording": PrescribedWordingExtraction,
    "threshold": ThresholdExtraction,
    "character_height": CharacterHeightExtraction,
    "claim_judgement": ClaimJudgementExtraction,
    "additive_condition": AdditiveConditionExtraction,
}

VERBATIM: dict[str, tuple[str, ...]] = {
    "mandatory_particular": ("particular", "conditions"),
    "prescribed_wording": ("wordings", "alternatives", "applicability.wording", "applicability.species",
                           "applicability.feed_types", "applicability.replaces"),
    "threshold": ("quantity", "value_text", "unit", "then", "conditions"),
    "character_height": ("target", "bands.text", "bands.quantity_unit"),
    "claim_judgement": ("question", "criteria"),
    "additive_condition": (),   # `check` is a choice the second key compares; species strings are REGISTER fields
}

# Fields read from the stored register snapshot, not from the act (T-212): each string must equal one of the
# register's species strings exactly, as ref.feed_additives holds it, or the extraction is withheld.
REGISTER: dict[str, tuple[str, ...]] = {
    "additive_condition": ("species_wordings.dog", "species_wordings.cat"),
}

# Verbatim fields checked against the named units rather than the excerpt: a claim rule may be named in more than one
# article (Reg. 767/2009 Art. 11(1) and 13(3)(a)), which no one continuous excerpt can span. They are still read only
# from the stored text. Labelled `examples` and `min_confidence` are never extracted: the act prints neither (T-213).
IN_UNITS: dict[str, tuple[str, ...]] = {"claim_judgement": ("criteria",)}

# (list in params, or "" for params itself; number field; the printed field the number must be read from).
NUMBERS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "threshold": (("", "value", "value_text"),),
    "character_height": (("bands", "min_height_mm", "text"), ("bands", "quantity_from", "text"),
                         ("bands", "quantity_to", "text")),
}
