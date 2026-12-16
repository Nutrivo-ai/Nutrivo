import { readFileSync } from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ReviewerHints } from "@/app/admin/rules/ReviewerHints";
import { hintsByCandidate, hintsFor, type HintSheet } from "./hints";

const sheet: HintSheet = {
  nutrion_commit: "0".repeat(40),
  targets: {
    "EU.767.CLAIMS_GENERAL": {
      candidate_source: "Reg. 767/2009, Art. 11(1)",
      checked_against: { celex: "02009R0767-20181226", language: "en", sha256: "a".repeat(64) },
      hints: [
        {
          hint: "nutrion:SYNTH-UID-1",
          quote: { text: "a synthetic quote", language: "en", status: "drift", found_in: [], reason: "not a verbatim substring" },
          conflict_notes: [{ field: "source.cited_text", encoder_note: "narrow", verifier_note: "wide" }],
          report_notes: [{ file: "REPORT-x.md", text: "a synthetic note" }],
        },
      ],
    },
  },
};

const x = { verified: true };
const key = "EU.767.CLAIMS_GENERAL";

describe("T-224 Nutrion reviewer hints on /admin/rules (D-45)", () => {
  it("[T-224.hidden] the section is absent while either key is missing", () => {
    for (const [first, second] of [[null, null], [x, null], [null, x]]) {
      const c = { id: "c1", ruleKey: key, first, second };
      expect(hintsFor(c, sheet)).toBeNull();
      expect(hintsByCandidate([c], sheet)).toEqual({});
      expect(renderToStaticMarkup(<ReviewerHints hints={hintsFor(c, sheet)} />)).toBe("");
    }
    const both = { id: "c1", ruleKey: key, first: x, second: x };
    expect(hintsByCandidate([both], sheet)).toEqual({ c1: sheet.targets[key] });
  });

  it("[T-224.hidden] a target the sheet does not share, or a candidate with no key, gets no section", () => {
    expect(hintsFor({ ruleKey: "EU.767.OTHER", first: x, second: x }, sheet)).toBeNull();
    expect(hintsFor({ ruleKey: null, first: x, second: x }, sheet)).toBeNull();
  });

  it("[K02.must.1] shown collapsed, tagged nutrion:<uid>, marked non-authoritative, with drift visible", () => {
    const html = renderToStaticMarkup(<ReviewerHints hints={hintsFor({ ruleKey: key, first: x, second: x }, sheet)} />);
    expect(html).toMatch(/^<details data-hints="nutrion"/);
    expect(html).not.toContain(" open");
    expect(html).toContain("Reviewer hints (Nutrion, non-authoritative)");
    expect(html).toContain("hint: nutrion:SYNTH-UID-1");
    expect(html).toContain("not a source, not content and never a verdict input");
    expect(html).toContain("checked against the English text only");
    expect(html).toContain('data-quote-status="drift"');
    // [K03.must.1] the quote is labelled in the language it was checked in, never presented as another language's.
    expect(html).toContain('<blockquote lang="en"');
  });

  it("[K03.main] the sheet in the repository is read by the /admin/rules server component only, and every hint is tagged", () => {
    const root = path.resolve(__dirname, "../../..");
    const page = readFileSync(path.join(root, "src/app/admin/rules/page.tsx"), "utf8");
    const imports = /import\s[^;]*from\s+"[^"]*nutrion-hints\.json"/;
    expect(page).toMatch(imports);
    for (const f of ["src/app/admin/rules/RuleQueue.tsx", "src/app/admin/rules/ReviewerHints.tsx", "src/lib/admin/hints.ts", "src/lib/admin/reads.ts"]) {
      expect(readFileSync(path.join(root, f), "utf8")).not.toMatch(imports);
    }
    const real = JSON.parse(readFileSync(path.join(root, "../../content/candidates/research/nutrion-hints.json"), "utf8")) as HintSheet;
    for (const t of Object.values(real.targets)) for (const h of t.hints) expect(h.hint).toMatch(/^nutrion:[A-Z0-9-]+$/);
  });
});
