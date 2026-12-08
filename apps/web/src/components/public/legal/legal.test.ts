// Legal 2.0 (founder, 1 Dec 2026): the published texts carry no drafting markers, promise no plan the product does not
// sell, and state the company details and prices from their single sources.
import { describe, expect, it } from "vitest";
import { COMPANY_INFO } from "@/lib/public/company";
import { PUBLIC_ROUTES } from "@/lib/public/links";
import { FREE_RECIPES, addonAmount, amount, euros, inWords, plan } from "@/lib/public/pricing";
import { LEGAL_DOCS, LEGAL_ORDER, LEGAL_VERSION, isLegalKey } from ".";
import type { LegalDoc } from "./types";

const text = (d: LegalDoc) =>
  [d.tab, d.kicker, d.title, d.intro, d.contactLine, d.version, ...d.facts.flatMap((f) => [f.k, f.v])]
    .concat(d.sections.flatMap((s) => [s.k, s.lead ?? "", ...s.clauses.map((c) => c.v), ...(s.table ? [...s.table.head, ...s.table.rows.flat()] : [])]))
    .join("\n");

describe("Legal 2.0 documents", () => {
  it("publishes six documents, each with a route, in nav order", () => {
    expect(LEGAL_ORDER).toEqual(["terms", "dpa", "privacy", "sub-processors", "cookies", "imprint"]);
    for (const key of LEGAL_ORDER) {
      expect(isLegalKey(key)).toBe(true);
      expect(PUBLIC_ROUTES[key]).toBe(`/legal/${key}`);
    }
    expect(isLegalKey("unknown")).toBe(false);
  });

  it.each(LEGAL_ORDER)("%s carries version 2.3 of 8 December 2026", (key) => {
    expect(LEGAL_VERSION).toBe("Version 2.3 · 8 December 2026");
    expect(LEGAL_DOCS[key].version).toBe(LEGAL_VERSION);
    expect(LEGAL_DOCS[key].kicker).toContain(LEGAL_VERSION);
  });

  it("names a transfer safeguard for every sub-processor in Annex III", () => {
    const table = LEGAL_DOCS["sub-processors"].sections.find((s) => s.table)?.table;
    expect(table?.head.at(-1)).toBe("Transfer safeguard");
    expect(table?.rows.length).toBeGreaterThan(0);
    for (const row of table?.rows ?? []) {
      expect(row.length, row[0]).toBe(table?.head.length);
      expect(row.at(-1)?.trim(), row[0]).toMatch(/Standard Contractual Clauses|Data Privacy Framework/);
    }
  });

  it.each(LEGAL_ORDER)("%s has no drafting marker, counsel question or note about draft 1.0", (key) => {
    const t = text(LEGAL_DOCS[key]);
    for (const marker of ["[OPEN", "OPEN:", "BUILD BEFORE LAUNCH", "Open points", "Questions for counsel", "Changed from draft", "draft 1.0", "Draft 1.0", "Draft for review", "counsel", "TODO"]) {
      expect(t, marker).not.toContain(marker);
    }
    expect(t).not.toMatch(/\b[TDPSIC]-Q\d/);
    expect(t).not.toMatch(/\[|\]/);
    expect(t).not.toMatch(/\d\.\d+[A-Z]/); // "11.1Our"
  });

  it.each(LEGAL_ORDER)("%s promises nothing that is not built: no three-artwork Free plan (D-34), no assistant, no dormancy, no 30-day export window", (key) => {
    const t = text(LEGAL_DOCS[key]);
    for (const phrase of ["three new label artworks", "one product", "Compliance Worker", "dormant", "dormancy", "for 30 days after termination", "logged", "the model reads the label text", "label photos"]) {
      expect(t, phrase).not.toContain(phrase);
    }
  });

  it.each(LEGAL_ORDER)("%s numbers its sections and clauses once each", (key) => {
    const d = LEGAL_DOCS[key];
    const sections = d.sections.map((s) => s.n);
    expect(new Set(sections).size).toBe(sections.length);
    expect(d.facts).toHaveLength(4);
    for (const s of d.sections) {
      const clauses = s.clauses.map((c) => c.n);
      expect(new Set(clauses).size).toBe(clauses.length);
      if (s.tableAfter) expect(clauses).toContain(s.tableAfter);
      if (s.table) {
        expect(new Set(s.table.head).size).toBe(s.table.head.length);
        expect(new Set(s.table.rows.map((r) => r[0])).size).toBe(s.table.rows.length);
        for (const row of s.table.rows) expect(row).toHaveLength(s.table.head.length);
      }
    }
  });

  it("[T-1117] states the plans and prices config/pricing.ts holds today (D-03 as revised by D-34)", () => {
    const section = LEGAL_DOCS.terms.sections.find((s) => s.n === "07")!;
    const rows = Object.fromEntries(section.table!.rows.map((r) => [r[0], r]));
    expect(Object.keys(rows)).toEqual(["Free", "Starter", "Basic", "Standard", "Advanced"]);
    expect(rows.Free[2]).toBe(`${inWords(FREE_RECIPES)} recipe per workspace`);
    for (const key of ["starter", "basic", "standard", "advanced"] as const) {
      const p = plan(key);
      const row = rows[p.name];
      expect(row[1]).toBe(`${p.from ? "from " : ""}${euros(amount(key, "month"))}/month`);
      expect(row[2]).toBe(p.recipes === null ? "no limit" : String(p.recipes));
      expect(row[3]).toBe(p.editors === null ? "no limit" : String(p.editors));
      expect(row[4]).toBe(`${p.from ? "from " : ""}${euros(amount(key, "year"))}`);
    }
    const addons = section.clauses.find((c) => c.v.startsWith("Add-ons"))!.v;
    expect(addons).toContain("Starter has none");
    const m = (k: "recipe" | "editor_seat" | "region", p: "basic" | "standard", i: "month" | "year") => euros(addonAmount(k, p, i)!);
    expect(addons).toContain(`Basic recipe ${m("recipe", "basic", "month")}/month (${m("recipe", "basic", "year")}/year)`);
    expect(addons).toContain(`Standard recipe ${m("recipe", "standard", "month")}/month (${m("recipe", "standard", "year")}/year)`);
    expect(addons).toContain(`editor seat ${m("editor_seat", "basic", "month")}/month (${m("editor_seat", "basic", "year")}/year)`);
    expect(addons).toContain(`Standard second region: ${m("region", "standard", "month")}/month (${m("region", "standard", "year")}/year), available once a second region exists`);
  });

  it("states the company details lib/public/company.ts holds, with no register and no phone number", () => {
    const rows = Object.fromEntries(LEGAL_DOCS.imprint.sections[0].table!.rows.map((r) => [r[0], r[1]]));
    expect(rows["Organisation number"]).toBe(COMPANY_INFO.orgNumber);
    expect(rows["VAT number"]).toBe(COMPANY_INFO.vat);
    expect(rows.Address).toBe(COMPANY_INFO.address);
    expect(rows["Legal representative"]).toBe(COMPANY_INFO.representative);
    expect(rows).not.toHaveProperty("Register");
    for (const key of LEGAL_ORDER) expect(text(LEGAL_DOCS[key])).not.toMatch(/\+46|76 347/);
    for (const key of ["terms", "dpa", "privacy"] as const) {
      const t = text(LEGAL_DOCS[key]);
      expect(t).toContain(COMPANY_INFO.orgNumber);
    }
  });

  it("sends security reports to security@ without an acknowledgement promise (founder, 1 Dec 2026)", () => {
    const security = LEGAL_DOCS.privacy.sections.find((s) => s.n === "07")!.clauses.find((c) => c.n === "7.3")!;
    expect(security.v).toBe("Report security issues to security@nutrivo.ai.");
    for (const key of LEGAL_ORDER) expect(text(LEGAL_DOCS[key])).not.toMatch(/acknowledg/i);
  });

  it("keeps backups at 7 days wherever they are stated", () => {
    expect(text(LEGAL_DOCS.dpa)).not.toMatch(/30 days[^.]*backup|backup[^.]*30 days/i);
    expect(text(LEGAL_DOCS.dpa)).toContain("kept for 7 days");
    expect(text(LEGAL_DOCS.privacy)).toContain("Backups are continuous and kept for 7 days.");
  });
});
