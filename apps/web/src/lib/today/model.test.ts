// T-1108 · Today: the must-holds of the model, without a database.
import { describe, expect, it } from "vitest";
import type { AlertCard } from "@/lib/alerts/model";
import { buildPlan } from "@/lib/plan/regions";
import {
  buildToday,
  dayLabel,
  languageName,
  registrationLine,
  type TodayCheckRow,
  type TodayFindingRow,
  type TodayNodeRow,
  type TodayRows,
} from "./model";

const WS = "00000000-0000-4000-8000-000000000001";
const P1 = "10000000-0000-4000-8000-000000000001";
const P2 = "10000000-0000-4000-8000-000000000002";
const OLD = "10000000-0000-4000-8000-000000000009";
const JOB1 = "20000000-0000-4000-8000-000000000001";
const JOB2 = "20000000-0000-4000-8000-000000000002";
const STALE_JOB = "20000000-0000-4000-8000-000000000003";

const jurisdictions = [
  { id: "EU", name: "European Union", parent_id: null, node_type: "region" },
  { id: "EU-DE", name: "Germany", parent_id: "EU", node_type: "country" },
  { id: "EU-FI", name: "Finland", parent_id: "EU", node_type: "country" },
  { id: "EU-SE", name: "Sweden", parent_id: "EU", node_type: "country" },
  { id: "US", name: "United States", parent_id: null, node_type: "region" },
  { id: "US-FED", name: "United States (federal)", parent_id: "US", node_type: "federal" },
];

function node(product_id: string, node_id: string, o: Partial<TodayNodeRow> = {}): TodayNodeRow {
  const label_state = o.label_state ?? "not_assessed";
  const registration_state = o.registration_state ?? "unknown";
  const display_state =
    registration_state === "expired" || registration_state === "not_registered"
      ? "blocked"
      : label_state === "clear" && registration_state === "unknown"
        ? "not_assessed"
        : label_state;
  return { product_id, node_id, label_state, registration_state, display_state, open_actions: 0, last_check_job_id: null, ...o };
}

function finding(o: Partial<TodayFindingRow> & { id: string }): TodayFindingRow {
  return {
    product_id: P1,
    node_id: "EU-DE",
    rule_key: "eu.767.17.1a.type_of_feed",
    state: "action",
    provenance: "deterministic_rule",
    citation: "Reg. (EC) 767/2009 Art. 17(1)(a)",
    message: "Type of feed missing",
    recommended_action: "Print the type of feed on the German panel.",
    language: "de",
    checks: { job_id: JOB1, language: "de" },
    ...o,
  };
}

function card(o: Partial<AlertCard> = {}): AlertCard {
  return {
    diffId: "d1",
    ruleKey: "eu.767.annex7",
    title: "Additive labelling",
    citation: "Reg. (EC) 767/2009 Annex VII",
    phase: "coming",
    severity: "action",
    effectType: "tightened_threshold",
    effectiveFrom: "2027-01-01",
    sellThroughUntil: null,
    at: "2026-11-29T09:00:00Z",
    unread: true,
    alertIds: ["a1"],
    unreadIds: ["a1"],
    markets: [{ nodeId: "EU-SE", name: "Sweden", regionId: "EU", inPlan: true }],
    recipes: [{ productId: P2, name: "Indoor Cat Chicken 2 kg", href: null }],
    outsidePlan: [],
    ...o,
  };
}

function rows(o: Partial<TodayRows> = {}): TodayRows {
  return {
    workspace: { id: WS, name: "Halden Pet Nutrition", plan: "basic" },
    today: "2026-11-30",
    products: [
      { id: P1, name: "Salmon & Rice Adult 12 kg", stage: "active", species: "dog", life_stage: "adult", format: "complete feed" },
      { id: P2, name: "Indoor Cat Chicken 2 kg", stage: "active", species: "cat", life_stage: "adult", format: "complete feed" },
    ],
    nodes: [],
    jurisdictions,
    checks: [],
    findings: [],
    documents: [],
    suppliers: [],
    alerts: [],
    plan: buildPlan(["EU"], jurisdictions),
    ...o,
  };
}

describe("Today (T-1108)", () => {
  it("[T-1108] a workspace with no product has no items and no markets (first time, S-TDY-004)", () => {
    const t = buildToday(rows({ products: [] }));
    expect(t.productCount).toBe(0);
    expect(t.items).toEqual([]);
    expect(t.markets).toEqual([]);
    expect(t.summary).toBe("0 products · 0 markets");
    expect(t.links.addProduct).toBe(`/w/${WS}/products/new`);
  });

  it("[T-1108] ranks blocked registration → label findings → expiring documents → rule changes, each with one action", () => {
    const t = buildToday(
      rows({
        nodes: [
          node(P1, "EU-DE", { label_state: "action", registration_state: "registered", open_actions: 1, last_check_job_id: JOB1 }),
          node(P2, "EU-FI", { label_state: "clear", registration_state: "expired", last_check_job_id: JOB2 }),
          node(P2, "EU-SE", { registration_state: "not_required" }),
        ],
        checks: [
          { job_id: JOB1, product_id: P1, node_id: "EU-DE", language: "de", label_state: "action" },
          { job_id: JOB2, product_id: P2, node_id: "EU-FI", language: "fi", label_state: "clear" },
        ],
        findings: [finding({ id: "f1" })],
        documents: [
          { id: "doc1", product_id: P1, doc_type: "specification", valid_to: "2026-12-20", scan_status: "clean", supplier_id: "s1", created_at: "2026-01-01" },
        ],
        suppliers: [{ id: "s1", name: "Nordic Marine Proteins" }],
        alerts: [card()],
      }),
    );
    expect(t.items.map((i) => i.kind)).toEqual(["blocked", "finding", "document", "rule"]);
    expect(t.counts).toEqual({ blocked: 1, finding: 1, document: 1, rule: 1 });
    const [blocked, f, doc, rule] = t.items;
    expect(blocked).toMatchObject({
      title: "Registration expired in Finland",
      reason: "Sale in Finland is blocked until the registration is renewed.",
      provenance: null,
      market: "FI",
      action: { label: "Open registration", href: `/w/${WS}/products/${P2}/nodes/EU-FI/registration` },
    });
    expect(f).toMatchObject({
      title: "Type of feed missing",
      cite: "Reg. (EC) 767/2009 Art. 17(1)(a)",
      provenance: "deterministic_rule",
      productKind: "Dog · complete feed",
      market: "DE · German panel",
      action: { label: "Open fix", href: `/w/${WS}/products/${P1}/report` },
    });
    expect(doc).toMatchObject({
      title: "Supplier document expiring",
      reason: "Specification from Nordic Marine Proteins expires on 20 December 2026.",
      provenance: null,
      market: "DE",
      action: { label: "Request document", href: `/w/${WS}/library/suppliers` },
    });
    expect(rule).toMatchObject({ title: "Additive labelling", provenance: null, market: "SE", action: { label: "Re-check", href: `/w/${WS}/products/${P2}/check` } });
  });

  it("[T-1108] a finding of an older check job, outside the plan, or of a discontinued product is not an item", () => {
    const t = buildToday(
      rows({
        products: [
          { id: P1, name: "Salmon & Rice Adult 12 kg", stage: "active", species: "dog", life_stage: null, format: null },
          { id: OLD, name: "Old Recipe", stage: "discontinued", species: "dog", life_stage: null, format: null },
        ],
        nodes: [
          node(P1, "EU-DE", { label_state: "action", last_check_job_id: JOB1 }),
          node(P1, "US-FED", { label_state: "action", last_check_job_id: JOB1 }),
          node(OLD, "EU-DE", { label_state: "action", last_check_job_id: JOB2 }),
        ],
        findings: [
          finding({ id: "stale", checks: { job_id: STALE_JOB, language: "de" } }),
          finding({ id: "us", node_id: "US-FED", language: "en", checks: { job_id: JOB1, language: "en" } }),
          finding({ id: "old", product_id: OLD, checks: { job_id: JOB2, language: "de" } }),
        ],
      }),
    );
    expect(t.items).toEqual([]);
    expect(t.productCount).toBe(1);
  });

  it("[T-1108] an action finding without a rule is withheld, never shown as a verdict, and the page still renders (CLAUDE.md 6)", () => {
    const nodes = [node(P1, "EU-DE", { label_state: "action", last_check_job_id: JOB1 })];
    const ok = finding({ id: "ok" });
    for (const bad of [
      finding({ id: "f1", rule_key: null }),
      finding({ id: "f2", provenance: "not_assessed" }),
      // The database allows this one: an authored definition with a gap_id and no rule_key.
      finding({ id: "f3", provenance: "authored_definition", rule_key: null }),
    ]) {
      const t = buildToday(rows({ nodes, findings: [bad, ok] }));
      expect(t.withheld).toEqual([bad.id]);
      expect(t.items.map((i) => i.key)).toEqual(["finding:ok"]);
    }
  });

  it("[T-1108] a document replaced by a later one of the same type, or not clean, is not an item", () => {
    const base = { product_id: P1, doc_type: "specification", supplier_id: null, created_at: "2026-01-01" };
    const t = buildToday(
      rows({
        nodes: [node(P1, "EU-DE")],
        documents: [
          { ...base, id: "a", valid_to: "2026-11-01", scan_status: "clean" },
          { ...base, id: "b", valid_to: "2027-11-01", scan_status: "clean" },
          { ...base, id: "c", doc_type: "certificate", valid_to: "2026-12-01", scan_status: "quarantine" },
          { ...base, id: "d", doc_type: "analysis", valid_to: "2026-10-01", scan_status: "clean" },
        ],
      }),
    );
    expect(t.items.map((i) => i.key)).toEqual(["document:d"]);
    expect(t.items[0]).toMatchObject({ title: "Supplier document expired", reason: "Analysis expired on 1 October 2026." });
  });

  it("[T-1108] a rule change the person has read is not an item", () => {
    expect(buildToday(rows({ nodes: [node(P2, "EU-SE")], alerts: [card({ unread: false })] })).items).toEqual([]);
  });

  it("[T-1108] market cards: Label clear only when the latest check backs it; registration counted per product (CLAUDE.md 8)", () => {
    const P3 = "10000000-0000-4000-8000-000000000003";
    const t = buildToday(
      rows({
        products: [
          { id: P1, name: "A", stage: "active", species: null, life_stage: null, format: null },
          { id: P2, name: "B", stage: "active", species: null, life_stage: null, format: null },
          { id: P3, name: "C", stage: "active", species: null, life_stage: null, format: null },
        ],
        nodes: [
          node(P1, "EU-DE", { label_state: "clear", registration_state: "registered", last_check_job_id: JOB1 }),
          // label_state says clear, but its latest job has no check: not backed, so Not assessed.
          node(P2, "EU-DE", { label_state: "clear", registration_state: "expired", last_check_job_id: JOB2 }),
          node(P3, "EU-DE", { label_state: "action", registration_state: "unknown", open_actions: 3, last_check_job_id: JOB1 }),
        ],
        checks: [
          { job_id: JOB1, product_id: P1, node_id: "EU-DE", language: "de", label_state: "clear" },
          { job_id: JOB1, product_id: P3, node_id: "EU-DE", language: "en", label_state: "action" },
        ] satisfies TodayCheckRow[],
      }),
    );
    expect(t.markets).toHaveLength(1);
    const [de] = t.markets;
    expect(de).toMatchObject({
      name: "Germany",
      panel: "German, English panels",
      label: { clear: 1, action: 1, open: 3, notAssessed: 1 },
      coverageHref: `/w/${WS}/library/coverage/EU-DE`,
      registration: "Blocked · 1 of 3 registered · 1 expired · Unknown for 1",
      registrationBlocked: true,
    });
    expect(t.summary).toBe("3 products · 1 market · 2 panel languages");
  });

  it("[T-1108] nothing open: the calm sentence counts markets with every product label clear and names the unassessed", () => {
    const t = buildToday(
      rows({
        nodes: [
          node(P1, "EU-DE", { label_state: "clear", registration_state: "registered", last_check_job_id: JOB1 }),
          node(P1, "EU-SE", { registration_state: "not_required" }),
        ],
        checks: [{ job_id: JOB1, product_id: P1, node_id: "EU-DE", language: "de", label_state: "clear" }],
      }),
    );
    expect(t.items).toEqual([]);
    expect(t.calm).toBe("1 market of 2 has every product label clear. Sweden is not assessed yet for at least one product.");
    expect(JSON.stringify(t)).not.toMatch(/"Clear"/);
  });

  it("[J04.must.1] [T-1108] a market outside the plan reads Not in your plan, with no label counts, as on the board", () => {
    const t = buildToday(
      rows({
        nodes: [
          node(P1, "EU-DE", { label_state: "action", last_check_job_id: JOB1, open_actions: 1 }),
          node(P1, "US-FED", { label_state: "action", last_check_job_id: JOB1, open_actions: 3 }),
        ],
        findings: [finding({ id: "de" }), finding({ id: "us", node_id: "US-FED", language: "en", checks: { job_id: JOB1, language: "en" } })],
      }),
    );
    const us = t.markets.find((m) => m.nodeId === "US-FED")!;
    expect(us.inPlan).toBe(false);
    expect(us.label).toEqual({ clear: 0, action: 0, open: 0, notAssessed: 0 });
    expect(t.markets.find((m) => m.nodeId === "EU-DE")!.label.action).toBe(1);
    expect(t.items.map((i) => i.key)).toEqual(["finding:de"]);
    expect(t.unlisted).toBe(0);
  });

  it("[T-1108] open findings a market counts but Today does not list keep the page open, never Nothing open", () => {
    const t = buildToday(
      rows({
        nodes: [node(P1, "EU-DE", { label_state: "action", last_check_job_id: JOB1, open_actions: 2 })],
        findings: [finding({ id: "norule", rule_key: null })],
      }),
    );
    expect(t.items).toEqual([]);
    expect(t.withheld).toEqual(["norule"]);
    expect(t.unlisted).toBe(2);
  });

  it("[T-1108] a newer document replaces an older one only from the same supplier, as H04's reminders decide it", () => {
    const base = { product_id: P1, doc_type: "specification", scan_status: "clean", created_at: "2026-01-01" };
    const docs = (supplier: string | null) => [
      { ...base, id: "old", supplier_id: "s1", valid_to: "2026-12-10" },
      { ...base, id: "new", supplier_id: supplier, valid_to: "2027-12-10" },
    ];
    const kinds = (supplier: string | null) =>
      buildToday(rows({ nodes: [node(P1, "EU-DE")], documents: docs(supplier) as TodayRows["documents"] })).items.map((i) => i.key);
    expect(kinds("s1")).toEqual([]);
    expect(kinds("s2")).toEqual(["document:old"]);
  });

  it("[T-1108] the free plan is tagged, with no allowance numbers (the free recipe is counted elsewhere, D-34)", () => {
    const t = buildToday(rows({ workspace: { id: WS, name: "H", plan: "free" } }));
    expect(t.free).toBe(true);
    expect(t.links.plans).toBe(`/w/${WS}/billing/plans`);
    expect(buildToday(rows()).free).toBe(false);
  });

  it("[T-1108] registration words, day label and language names", () => {
    expect(registrationLine(["registered", "registered"])).toEqual({ text: "Registered", blocked: false });
    expect(registrationLine(["not_required"])).toEqual({ text: "Not required", blocked: false });
    expect(registrationLine(["unknown", "something"])).toEqual({ text: "Unknown", blocked: false });
    expect(registrationLine(["registered", "registered", "registered", "registered", "registered", "unknown"]).text).toBe("5 of 6 registered · Unknown for 1");
    expect(registrationLine(["not_registered", "registered"])).toEqual({ text: "Blocked · 1 of 2 registered · 1 not registered", blocked: true });
    expect(dayLabel("2026-11-30")).toBe("Mon 30 Nov");
    expect(languageName("de")).toBe("German");
    expect(languageName("sv")).toBe("Swedish");
  });
});
