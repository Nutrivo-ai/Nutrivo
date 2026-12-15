// The provisional closed vocabularies a person may confirm (docs/03; Q3 on #44, revisited at T-208). They mirror
// app.confirm_classification, which refuses anything else (22023). Intended use has no recorded values yet.
import type { Field, FactValues } from "./describe";

export const VOCABULARY: Record<Field, readonly string[]> = {
  species: ["dog", "cat"],
  life_stage: ["growth", "adult", "senior"],
  product_class: ["complete", "complementary", "treat", "mineral", "dietetic", "other"],
  intended_use: [],
  parnut_status: ["parnut"], // only ever positive: no value says "not PARNUT" (Q3 on #44)
};

export type ConfirmValues = Record<Field, string | null>;

/** Only values from the vocabulary reach the RPC; anything else is null (left for a person, never guessed). */
export function cleanValues(input: Partial<Record<Field, unknown>>): ConfirmValues {
  const out = {} as ConfirmValues;
  for (const f of Object.keys(VOCABULARY) as Field[]) {
    const v = input[f];
    out[f] = typeof v === "string" && VOCABULARY[f].includes(v) ? v : null;
  }
  return out;
}

/** The facts (T-220, T-225): a yes/no only as a boolean, the content only as a percentage from 0 to 100; anything else
 * is null (unknown), never coerced. app.confirm_classification refuses a content outside 0-100 (22023) as well. */
export function cleanFacts(input: Partial<Record<keyof FactValues, unknown>>): FactValues {
  const yesNo = (v: unknown) => (typeof v === "boolean" ? v : null);
  const c = input.milk_product_content;
  return {
    contains_organic_substances: yesNo(input.contains_organic_substances),
    milk_replacer: yesNo(input.milk_replacer),
    milk_product_content: typeof c === "number" && Number.isFinite(c) && c >= 0 && c <= 100 ? c : null,
    milk_product_content_exceeding: yesNo(input.milk_product_content_exceeding),
  };
}

const DECIMAL = /^\d+(?:[.,]\d+)?$/;

/** The milk-product content as typed: empty is unknown (null); otherwise only plain decimal digits, with a point or a
 * comma, from 0 to 100. Anything else ("0x10", "1e1", "-1", "12 %") is "invalid", never read as some other number. */
export function parsePercent(text: string): number | null | "invalid" {
  const t = text.trim();
  if (t === "") return null;
  if (!DECIMAL.test(t)) return "invalid";
  const n = Number(t.replace(",", "."));
  return n >= 0 && n <= 100 ? n : "invalid";
}
