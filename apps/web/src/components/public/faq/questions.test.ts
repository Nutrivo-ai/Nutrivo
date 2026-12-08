// S-FAQ-001: the FAQ's prices come from config/pricing.ts, and its fixed wording about the annual term still holds
// for every paid plan there.
import { describe, expect, it } from "vitest";
import { monthsFree, plans } from "@/lib/public/pricing";
import { GROUPS } from "./questions";

const all = GROUPS.flatMap((g) => g.qs);
const answer = (slug: string) => all.find((q) => q.slug === slug)!.a;

describe("S-FAQ-001 questions", () => {
  it("prints the design's price sentence from config/pricing.ts", () => {
    expect(answer("how-is-it-priced")).toContain("Starter is €99 a month, Basic €249, Standard €499, Advanced from €999, all excluding VAT.");
  });

  it("[T-1117] the free plan is one recipe and a second recipe names Starter (D-34)", () => {
    expect(answer("what-is-in-the-free-recipe")).toContain("for one recipe");
    expect(answer("what-happens-at-a-second-recipe")).toContain("Starter is the first");
    expect(all.some((q) => /three (free )?labels?/i.test(`${q.q} ${q.a} ${q.more ?? ""}`))).toBe(false);
  });

  it("'an annual term is ten months for twelve' holds for every paid plan", () => {
    expect(answer("do-you-offer-a-discount")).toContain("ten months for twelve");
    for (const p of plans.filter((x) => x.billable)) expect(monthsFree(p.key as "basic"), p.key).toBe(2);
  });

  it("every group keeps at least one question, and slugs are unique", () => {
    for (const g of GROUPS) expect(g.qs.length, g.id).toBeGreaterThan(0);
    expect(new Set(all.map((q) => q.slug)).size).toBe(all.length);
  });
});
