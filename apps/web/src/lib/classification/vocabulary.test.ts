import { describe, expect, it } from "vitest";
import { cleanFacts, cleanValues, parsePercent, VOCABULARY } from "./vocabulary";

describe("classification vocabulary (provisional, Q3 on #44)", () => {
  it("[D03.fail.1] only recorded values reach the RPC; anything else stays empty, never guessed", () => {
    expect(cleanValues({ species: "cat", life_stage: "kitten", product_class: "complete", intended_use: "daily", parnut_status: 3 })).toEqual({
      species: "cat",
      life_stage: null,
      product_class: "complete",
      intended_use: null,
      parnut_status: null,
    });
  });

  it("mirrors app.confirm_classification's lists", () => {
    expect(VOCABULARY.species).toEqual(["dog", "cat"]);
    expect(VOCABULARY.intended_use).toEqual([]);
    expect(VOCABULARY.parnut_status).toEqual(["parnut"]);
  });

  it("[D03.fail.1] T-220: a fact reaches the RPC only as a boolean or a percentage; anything else stays unknown", () => {
    expect(cleanFacts({ contains_organic_substances: false, milk_replacer: true, milk_product_content: 40 })).toEqual({
      contains_organic_substances: false,
      milk_replacer: true,
      milk_product_content: 40,
      milk_product_content_exceeding: null,
    });
    expect(cleanFacts({ contains_organic_substances: "no", milk_replacer: 0, milk_product_content: 101 })).toEqual({
      contains_organic_substances: null,
      milk_replacer: null,
      milk_product_content: null,
      milk_product_content_exceeding: null,
    });
    expect(cleanFacts({ milk_product_content: "40" }).milk_product_content).toBeNull();
    expect(cleanFacts({ milk_product_content: Number.NaN }).milk_product_content).toBeNull();
    expect(cleanFacts({}).contains_organic_substances).toBeNull();
  });

  it("[D03.fail.1] T-225: the milk tier's case reaches the RPC only as a boolean; anything else stays unknown", () => {
    expect(cleanFacts({ milk_product_content_exceeding: true }).milk_product_content_exceeding).toBe(true);
    expect(cleanFacts({ milk_product_content_exceeding: false }).milk_product_content_exceeding).toBe(false);
    for (const v of ["yes", "true", 1, 0, null, undefined]) {
      expect(cleanFacts({ milk_product_content_exceeding: v }).milk_product_content_exceeding).toBeNull();
    }
  });

  it("[D03.main] T-220: the milk-product content is read only as a plain decimal percentage", () => {
    expect(parsePercent("")).toBeNull();
    expect(parsePercent(" 40 ")).toBe(40);
    expect(parsePercent("12,5")).toBe(12.5);
    expect(parsePercent("0")).toBe(0);
    expect(parsePercent("100")).toBe(100);
    for (const bad of ["0x10", "1e1", "-1", "100.5", "12 %", "+5", ".5", "Infinity", "4,0,0"]) expect(parsePercent(bad)).toBe("invalid");
  });
});
