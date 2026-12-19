import { describe as suite, expect, it } from "vitest";
import { describe, type ClassificationRow } from "./describe";

const suggestion: ClassificationRow = {
  id: "c-1",
  species: "cat",
  life_stage: "adult",
  product_class: null,
  intended_use: null,
  parnut_status: null,
  contains_organic_substances: null,
  milk_replacer: null,
  milk_product_content: null,
  milk_product_content_exceeding: null,
  provenance: "model_judgement",
  confirmed_at: null,
  created_at: "2026-11-02T10:00:00Z",
  citation: JSON.stringify({
    basis: "label_text",
    fields: {
      species: { quote: "Complete feed for adult cats", panel_index: 0, language: "en", confidence: 0.99 },
      life_stage: { quote: "Alleinfuttermittel für ausgewachsene Katzen", panel_index: 2, language: "de", confidence: 0.9 },
    },
    empty: { product_class: "low_confidence", intended_use: "abstained", parnut_status: "abstained" },
  }),
};

suite("classification view (S-NV2-002, D03)", () => {
  it("[D03.main] shows each suggested value with the printed words it rests on, in their own language", () => {
    const v = describe(suggestion);
    expect(v.confirmed).toBe(false);
    expect(v.status).toBe("Suggested from the label · 2 of 5 label fields filled (species, life stage, product class, intended use and PARNUT status) · not confirmed");
    expect(v.fields[0]).toEqual({
      field: "species",
      label: "Species",
      value: "Cat",
      cite: "Label text “Complete feed for adult cats” · panel 1 · EN",
      source: "Judgement",
    });
    expect(v.fields[1].cite).toBe("Label text “Alleinfuttermittel für ausgewachsene Katzen” · panel 3 · DE");
  });

  it("[D03.fail.1] an unsure field reads Not determined with the reason, never a guess", () => {
    const v = describe(suggestion);
    const pc = v.fields.find((f) => f.field === "product_class")!;
    expect(pc.value).toBeNull();
    expect(pc.cite).toBe("Left for you: the suggestion was not sure enough");
    expect(pc.source).toBe("—");
    expect(v.fields.find((f) => f.field === "intended_use")!.cite).toBe("Left for you: the label text does not show it");
  });

  it("a citation that is not the worker's JSON is never parsed into evidence", () => {
    const v = describe({ ...suggestion, citation: "test" });
    expect(v.fields[0].cite).toBe("No citation recorded");
    expect(v.fields[2].cite).toBe("Left for you to fill");
  });

  it("a person's confirmed row reads as confirmed", () => {
    const v = describe({ ...suggestion, provenance: "person", confirmed_at: "2026-11-03T08:00:00Z", citation: "confirmed" });
    expect(v.confirmed).toBe(true);
    expect(v.status).toBe("Confirmed 2026-11-03");
    expect(v.fields[0]).toMatchObject({ value: "Cat", cite: "Confirmed by a person", source: "Person" });
  });

  it("[D03.fail.1] T-220: the facts are never read from the label; unknown reads Not determined, left for a person", () => {
    const v = describe(suggestion);
    expect(v.fields.slice(5).map((f) => [f.field, f.label, f.value, f.source])).toEqual([
      ["contains_organic_substances", "Contains organic substances", null, "—"],
      ["milk_replacer", "Milk replacer feed", null, "—"],
      ["milk_product_content", "Milk-product content", null, "—"],
      [
        "milk_product_content_exceeding",
        "Compound feed with a milk-product content exceeding the Annex I point 6 level",
        null,
        "—",
      ],
    ]);
    expect(v.fields[5].cite).toBe("Left for you: a person states it, it is never read from the label");
    expect(v.status).toBe("Suggested from the label · 2 of 5 label fields filled (species, life stage, product class, intended use and PARNUT status) · not confirmed");
  });

  it("[D03.main] T-220: confirmed facts read Yes, No and a percentage, set by a person; No is a fact, not unknown", () => {
    const v = describe({
      ...suggestion,
      provenance: "person",
      confirmed_at: "2026-12-08T08:00:00Z",
      citation: "confirmed",
      contains_organic_substances: false,
      milk_replacer: true,
      milk_product_content: 12.5,
    });
    expect(v.fields.slice(5).map((f) => [f.value, f.cite, f.source])).toEqual([
      ["No", "Confirmed by a person", "Person"],
      ["Yes", "Confirmed by a person", "Person"],
      ["12.5 %", "Confirmed by a person", "Person"],
      [null, "Not recorded", "—"],
    ]);
    const unknown = describe({ ...suggestion, confirmed_at: "2026-12-08T08:00:00Z", citation: "confirmed" });
    expect(unknown.fields[5]).toMatchObject({ value: null, cite: "Not recorded" });
    // An unconfirmed fact is never the model's judgement (it never sets one): no source until a person confirms.
    const unconfirmed = describe({ ...suggestion, milk_replacer: true });
    expect(unconfirmed.fields[6]).toMatchObject({ value: "Yes", cite: "No citation recorded", source: "—" });
  });

  it("[D03.main] T-225: the milk tier's case reads Yes or No beside the percentage, which stays as it was", () => {
    const confirmed = { ...suggestion, provenance: "person", confirmed_at: "2026-12-15T08:00:00Z", citation: "confirmed" };
    const yes = describe({ ...confirmed, milk_product_content: 55, milk_product_content_exceeding: true });
    const byField = Object.fromEntries(yes.fields.map((f) => [f.field, f]));
    expect(byField.milk_product_content).toMatchObject({ value: "55 %", source: "Person" });
    expect(byField.milk_product_content_exceeding).toMatchObject({ value: "Yes", cite: "Confirmed by a person", source: "Person" });
    const no = describe({ ...confirmed, milk_product_content_exceeding: false });
    expect(no.fields.at(-1)).toMatchObject({ field: "milk_product_content_exceeding", value: "No" });
  });

  it("[D03.fail.1] T-225: the milk tier's case is never read from the label; unknown reads Not determined", () => {
    const v = describe(suggestion);
    expect(v.fields.at(-1)).toMatchObject({
      field: "milk_product_content_exceeding",
      value: null,
      cite: "Left for you: a person states it, it is never read from the label",
      source: "—",
    });
    const unconfirmed = describe({ ...suggestion, milk_product_content_exceeding: true });
    expect(unconfirmed.fields.at(-1)).toMatchObject({ value: "Yes", source: "—" });
  });
});

suite("the classification counter names what it counts (T-314)", () => {
  it("[T-314] the counter counts the five label fields, names them, and leaves out the facts a person states", () => {
    const v = describe(suggestion);
    expect(v.fields.length).toBeGreaterThan(5); // the facts are listed too
    expect(v.status).toContain("2 of 5 label fields filled (species, life stage, product class, intended use and PARNUT status)");
    for (const fact of ["organic", "Milk"]) expect(v.status).not.toContain(fact);
  });
});
