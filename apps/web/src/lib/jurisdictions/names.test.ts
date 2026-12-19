import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { jurisdictionName, NON_EU_NODE_NAMES } from "./names";

const SEED = path.resolve(__dirname, "../../../../../supabase/migrations/20261008000006_platform_and_reference_seed.sql");

describe("jurisdictionName (T-314)", () => {
  it("[T-314] UK and US nodes read by name, never by code, exactly as ref.jurisdictions seeds them", () => {
    const sql = readFileSync(SEED, "utf8");
    const seeded: Record<string, string> = {};
    for (const [, id, name] of sql.matchAll(/\('(UK-[A-Z]+|US-FED)','(?:UK|US)','(?:country|federal)','([^']+)'/g)) seeded[id] = name;
    for (const [, code, name] of sql.matchAll(/\('([A-Z]{2})','([A-Z][a-z][^']*)'\)/g)) seeded[`US-${code}`] = name;
    expect(Object.keys(seeded)).toHaveLength(53); // GB, NI, federal and fifty states
    expect(NON_EU_NODE_NAMES).toEqual(seeded);
    expect(jurisdictionName("UK-GB")).toBe("Great Britain");
    expect(jurisdictionName("US-TX")).toBe("Texas");
  });

  it("[T-314] EU member states keep their ISO names, and an unknown id is shown as it is", () => {
    expect(jurisdictionName("EU-AT")).toBe("Austria");
    expect(jurisdictionName("XX-ZZ")).toBe("XX-ZZ");
  });
});
