import { describe, expect, it, vi } from "vitest";

vi.mock("@sentry/nextjs", () => ({ captureException: vi.fn(), captureMessage: vi.fn() }));

import { targetNodes } from "@/lib/briefs/rules";
import { nodeLabel } from "@/lib/onboarding/rules";
import { marketLine } from "@/lib/products/rules";
import { nodeSubtitle } from "@/lib/public/coverage";
import { marketOf, sharedFacts, type SharedReport } from "@/lib/public/share";
import { buildReport, type ReportRows } from "@/lib/report/model";
import { whatText, type AuditRow } from "@/lib/settings/audit";
import { marketCode } from "@/lib/settings/overview";
import { scopeOptionLabel, scopeOptions, scopeText, type Market } from "@/lib/settings/people";
import { isOneMarket, isOneMarketRegion, marketLabel } from "./label";

// T-1152 (D-49, docs/26 section 4): a region with one market prints the market's name only, never "NO · NO".
const ONE = [
  ["NO-NO", "Norway"],
  ["CH-CH", "Switzerland"],
] as const;
const NEVER = /European Union|\bEU\b|NO · NO|CH · CH|NO-NO|CH-CH/;

describe("T-1152 market labels (D-49)", () => {
  it("T-1152: a region's only market prints its name; every other market keeps the design's REGION · CODE", () => {
    for (const [id, name] of ONE) {
      expect(isOneMarket(id)).toBe(true);
      expect(isOneMarketRegion(id.slice(0, 2))).toBe(true);
      expect(marketLabel(id)).toBe(name);
      expect(marketLabel(id, name)).toBe(name);
      expect(marketLabel(id.slice(0, 2))).toBe(name);
    }
    expect(marketLabel("EU-DE")).toBe("EU · DE");
    expect(marketLabel("US-TX")).toBe("US · TX");
    expect(marketLabel("UK-NI")).toBe("UK · NI");
    expect(marketLabel("EU")).toBe("EU");
    expect(isOneMarket("EU-DE")).toBe(false);
    expect(isOneMarketRegion("EU")).toBe(false);
  });

  it("T-1152: marketLine names Norway and Switzerland alone, beside the EU's grouped list", () => {
    expect(marketLine(["NO-NO"])).toBe("Norway");
    expect(marketLine(["CH-CH", "EU-FR", "EU-DE", "NO-NO", "UK-GB"])).toBe("Switzerland · EU · DE, FR · Norway · UK · GB");
    expect(marketLine(["EU-FR", "EU-DE", "UK-GB"])).toBe("EU · DE, FR · UK · GB");
  });

  it("T-1152: onboarding's nodeLabel and the brief's target list never print NO · NO", () => {
    expect(nodeLabel("NO-NO")).toBe("Norway");
    expect(nodeLabel("CH-CH")).toBe("Switzerland");
    expect(nodeLabel("US-FED")).toBe("US · Federal");
    expect(nodeLabel("EU-DE")).toBe("EU · DE");
    expect(targetNodes(["EU-DE", "EU-AT", "NO-NO", "CH-CH"])).toBe("EU · DE, AT  ·  Norway  ·  Switzerland");
  });

  it("T-1152: the settings audit names a NO-NO or CH-CH market, never NO · NO", () => {
    const row = (kind: string, after: AuditRow["after"]) =>
      ({ kind, before: null, after, rulesetVersion: "r1" }) as Pick<AuditRow, "kind" | "before" | "after" | "rulesetVersion">;
    expect(whatText(row("certificate.issued", { node: "NO-NO" }))).toBe("Certificate of Check issued for Norway against ruleset r1");
    expect(whatText(row("product.markets_added", { nodes: ["CH-CH", "EU-DE"] }))).toBe("2 markets added to a recipe: Switzerland, EU · DE");
    expect(whatText(row("check.completed", { label_states: { "NO-NO": "not_assessed" }, check_ids: ["c1"] }))).toBe(
      "Label checked against ruleset r1 for Norway · 1 panel check",
    );
  });

  it("T-1152: the people view and its scope picker name Norway and Switzerland, never NO · NO", () => {
    const markets: Market[] = [
      { id: "EU", name: "European Union", parentId: null },
      { id: "EU-DE", name: "Germany", parentId: "EU" },
      { id: "NO", name: "Norway", parentId: null },
      { id: "NO-NO", name: "Norway", parentId: "NO" },
      { id: "CH", name: "Switzerland", parentId: null },
      { id: "CH-CH", name: "Switzerland", parentId: "CH" },
    ];
    const scope = (nodeIds: string[]) => ({ familyIds: null, nodeIds, endsAt: null });
    expect(scopeText("editor", false, scope(["NO-NO"]), [], markets)).toBe("Norway");
    expect(scopeText("editor", false, scope(["CH-CH", "EU-DE"]), [], markets)).toBe("Switzerland, EU · DE");
    expect(scopeText("editor", false, scope(["NO"]), [], markets)).toBe("Norway");
    expect(scopeText("editor", false, scope(["EU"]), [], markets)).toBe("EU markets only");
    expect(scopeOptionLabel(markets[3])).toBe("Norway");
    expect(scopeOptionLabel(markets[5])).toBe("Switzerland");
    expect(scopeOptionLabel(markets[1])).toBe("EU · DE · Germany");
    expect(scopeOptionLabel(markets[0])).toBe("EU · all of European Union");
    // The region and its only market are offered once, as "Norway"; never "NO · all of Norway" beside it.
    expect(scopeOptions(markets).map((o) => o.label)).toEqual(["EU · all of European Union", "EU · DE · Germany", "Norway", "Switzerland"]);
    expect(scopeOptions(markets).map((o) => o.id)).toEqual(["EU", "EU-DE", "NO-NO", "CH-CH"]);
    // The overview's short code is the same as the board's and Today's ("NO", as nodeCode gives): never "NO · NO".
    expect(marketCode("NO-NO")).toBe("NO");
    expect(marketCode("EU-DE")).toBe("DE");
  });

  it("T-1152: /coverage prints no NO · NO line under Norway or Switzerland, and EU · DE under Germany", () => {
    expect(nodeSubtitle("NO-NO")).toBeNull();
    expect(nodeSubtitle("CH-CH")).toBeNull();
    expect(nodeSubtitle("EU-DE")).toBe("EU · DE");
    expect(nodeSubtitle("US-TX")).toBe("US · TX");
  });

  it("T-1152: a NO-NO or CH-CH share never names the European Union, even without the market's name", () => {
    for (const [id, name] of ONE) {
      const share: SharedReport = {
        status: "open", ref: "N7QK42P9MXR31ABCDEFGHJKLMQ", issued_at: "2026-12-22T09:00:00+00:00", ruleset_version: "2026.12",
        artwork_sha: "a".repeat(64), has_not_assessed: true, workspace_name: "Fjord Petfood AS", product_name: "Laks Voksen 12 kg",
        node_id: id, node_name: name, expires_at: null, has_pdf: true,
      };
      expect(marketOf(share)).toBe(name);
      expect(marketOf({ ...share, node_name: null })).toBe(name);
      const facts = sharedFacts(share);
      expect(facts.find((f) => f.k === "Market")?.v).toBe(name);
      expect(JSON.stringify(facts.map((f) => f.v).filter((v) => v !== share.ref))).not.toMatch(NEVER);
    }
  });

  it("T-1152: a NO-NO or CH-CH label report never names the European Union", () => {
    for (const [id, name] of ONE) {
      const language = id === "NO-NO" ? "nb" : "de";
      const rows: ReportRows = {
        workspaceId: "11111111-1111-4111-8111-111111111111",
        markets: [{ node_id: id, name, last_check_job_id: "22222222-2222-4222-8222-222222222222" }],
        checks: [{
          id: "c1", job_id: "22222222-2222-4222-8222-222222222222", node_id: id, panel_id: "p1", language,
          label_state: "not_assessed", ruleset_version: "2026.12", artwork_version_id: "av", artwork_sha: "4f19aa00c02a",
          at: "2026-12-22T09:00:00Z",
        }],
        findings: [{
          id: "f1", check_id: "c1", node_id: id, rule_key: null, gap_id: `GAP-${id}-COMPOSITION`, state: "not_assessed",
          provenance: "not_assessed", citation: null, message: "Not assessed (composition).", recommended_action: null,
          text_object_id: null, bbox_mm: null, measured_mm: null, required_mm: null, reason_code: "not_encoded",
          created_at: "2026-12-22T09:00:00Z",
        }],
        panels: [{ id: "p1", page: 0, panel_index: 0, bbox_mm: [0, 0, 105, 297], language, status: "extracted", failure_code: null }],
        textObjects: [],
        gaps: [{ gap_id: `GAP-${id}-COMPOSITION`, node_id: id, domain: "composition", reason_code: "not_encoded", description: `No rules are encoded for composition in ${name} yet.` }],
        currentRuleset: "2026.12",
      };
      const report = buildReport(rows);
      const text = JSON.stringify(report);
      expect(text).toContain(name);
      expect(text).not.toMatch(/European Union|NO · NO|CH · CH/);
    }
  });
});
