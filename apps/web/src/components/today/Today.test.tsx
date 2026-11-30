// T-1108 · Today: every state the page draws, rendered from the model (S-TDY-001, 003, 004, 005). Loading, error and
// no permission are the shell's (S-TDY-006) and are covered in tests/e2e/shell.spec.ts and today.spec.ts.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { buildPlan } from "@/lib/plan/regions";
import { buildToday, type TodayRows } from "@/lib/today/model";
import { TodayView } from "./Today";

const WS = "00000000-0000-4000-8108-000000000001";
const P1 = "10000000-0000-4000-8108-000000000001";
const JOB = "20000000-0000-4000-8108-000000000001";
const jurisdictions = [
  { id: "EU", name: "European Union", parent_id: null, node_type: "region" },
  { id: "EU-DE", name: "Germany", parent_id: "EU", node_type: "country" },
  { id: "EU-FI", name: "Finland", parent_id: "EU", node_type: "country" },
];

function rows(o: Partial<TodayRows> = {}): TodayRows {
  return {
    workspace: { id: WS, name: "Halden Pet Nutrition", plan: "basic" },
    today: "2026-11-30",
    products: [{ id: P1, name: "Salmon & Rice Adult 12 kg", stage: "active", species: "dog", life_stage: "adult", format: "complete feed" }],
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

const open = rows({
  nodes: [
    { product_id: P1, node_id: "EU-DE", label_state: "action", registration_state: "registered", display_state: "action", open_actions: 1, last_check_job_id: JOB },
    { product_id: P1, node_id: "EU-FI", label_state: "not_assessed", registration_state: "expired", display_state: "blocked", open_actions: 0, last_check_job_id: null },
  ],
  checks: [{ job_id: JOB, product_id: P1, node_id: "EU-DE", language: "de", label_state: "action" }],
  findings: [
    {
      id: "f1",
      product_id: P1,
      node_id: "EU-DE",
      rule_key: "eu.767.17.1a",
      state: "action",
      provenance: "model_judgement",
      citation: "Reg. (EC) 767/2009 Art. 17(1)(a)",
      message: "Type of feed missing",
      recommended_action: "Print the type of feed.",
      language: "de",
      checks: { job_id: JOB, language: "de" },
    },
  ],
});

describe("Today view (S-TDY-001 to S-TDY-005)", () => {
  it("[T-1108] unlisted open findings keep the page open, and a market outside the plan reads Not in your plan", () => {
    const base = buildToday(open);
    const de = base.markets[0];
    const today = {
      ...base,
      items: [],
      counts: { blocked: 0, finding: 0, document: 0, rule: 0 },
      unlisted: 2,
      markets: [de, { ...de, nodeId: "US-FED", name: "United States", inPlan: false, label: { clear: 0, action: 0, open: 0, notAssessed: 0 } }],
    };
    const html = renderToStaticMarkup(<TodayView today={today} role="viewer" />);
    expect(html).toContain('data-today="open"');
    expect(html).not.toContain("Nothing open");
    expect(html).toContain("2 open findings are not listed here");
    expect(html).toContain(`href="/w/${WS}/board?view=findings"`);
    expect(html).toContain('data-label-state="not-in-plan"');
  });

  it("[T-1108] a viewer is never offered an editor's action: Re-check and Request document become read actions", () => {
    const base = buildToday(open);
    const rule = {
      ...base.items[0],
      kind: "rule" as const,
      key: "rule:d1:p1",
      action: { label: "Re-check", href: `/w/${WS}/products/${P1}/check`, needs: "editor" as const, read: { label: "Open alert", href: `/w/${WS}/alerts` } },
    };
    const doc = {
      ...base.items[0],
      kind: "document" as const,
      key: "document:d1",
      action: { label: "Request document", href: `/w/${WS}/library/suppliers`, needs: "editor" as const, read: { label: "Open suppliers", href: `/w/${WS}/library/suppliers` } },
    };
    const today = { ...base, items: [doc, rule] };
    const viewer = renderToStaticMarkup(<TodayView today={today} role="viewer" />);
    expect(viewer).not.toContain(`/products/${P1}/check`);
    expect(viewer).not.toContain("Re-check");
    expect(viewer).not.toContain("Request document");
    expect(viewer).toContain(`href="/w/${WS}/alerts"`);
    expect(viewer).toContain("Open suppliers");
    const editor = renderToStaticMarkup(<TodayView today={today} role="editor" />);
    expect(editor).toContain(`href="/w/${WS}/products/${P1}/check"`);
    expect(editor).toContain("Request document");
  });

  it("[T-1108] open items: ranked, each with one primary link; findings carry their real provenance, other rows none", () => {
    const html = renderToStaticMarkup(<TodayView today={buildToday(open)} role="editor" />);
    expect(html).toContain('data-today="open"');
    expect(html).toContain("2 open items");
    expect(html.indexOf('data-item="blocked"')).toBeLessThan(html.indexOf('data-item="finding"'));
    expect(html).toContain("Registration expired in Finland");
    expect(html).toContain('data-provenance="model_judgement"');
    expect(html.match(/data-provenance=/g)).toHaveLength(1);
    expect(html).toContain(`href="/w/${WS}/products/${P1}/report"`);
    expect(html).toContain(`href="/w/${WS}/products/${P1}/nodes/EU-FI/registration"`);
    // Every state shows its glyph; no bare "Clear" anywhere; no button, links only (Today writes nothing).
    expect(html).toContain('data-glyph="blocked"');
    expect(html).toContain('data-glyph="action"');
    expect(html).not.toMatch(/>Clear</);
    expect(html).not.toContain("<button");
    // No briefing and no time estimates before release 1.5 (D-33).
    expect(html).not.toMatch(/Briefing|minutes?\b/i);
    // Market cards: registration per product, Not assessed links to the coverage of its market.
    expect(html).toContain('data-market-card="EU-FI"');
    expect(html).toContain("Blocked · 1 expired");
    expect(html).toContain(`href="/w/${WS}/library/coverage/EU-FI"`);
    expect(html).toContain("Upload a label");
  });

  it("[T-1108] nothing open (S-TDY-003): says so, and still shows each market", () => {
    const calm = rows({
      nodes: [{ product_id: P1, node_id: "EU-DE", label_state: "clear", registration_state: "registered", display_state: "clear", open_actions: 0, last_check_job_id: JOB }],
      checks: [{ job_id: JOB, product_id: P1, node_id: "EU-DE", language: "de", label_state: "clear" }],
    });
    const html = renderToStaticMarkup(<TodayView today={buildToday(calm)} role="viewer" />);
    expect(html).toContain('data-today="nothing-open"');
    expect(html).toContain("Nothing open");
    expect(html).toContain("Label clear · 1 product");
    expect(html).toContain("German panel");
    // A viewer cannot add a product, so there is no Upload a label to press.
    expect(html).not.toContain("Upload a label");
  });

  it("[T-1108] first time (S-TDY-004): Upload a label only, no sample label", () => {
    const html = renderToStaticMarkup(<TodayView today={buildToday(rows({ products: [] }))} role="admin" />);
    expect(html).toContain('data-today="first-time"');
    expect(html).toContain("Upload a label to see what needs you");
    expect(html).toContain(`href="/w/${WS}/products/new"`);
    expect(html).not.toContain("sample label");
    const viewer = renderToStaticMarkup(<TodayView today={buildToday(rows({ products: [] }))} role="viewer" />);
    expect(viewer).not.toContain(`href="/w/${WS}/products/new"`);
  });

  it("[T-1108] free plan (S-TDY-005): the tag, See plans for an admin, no allowance numbers", () => {
    const free = rows({ ...open, workspace: { id: WS, name: "Halden Pet Nutrition", plan: "free" } });
    const html = renderToStaticMarkup(<TodayView today={buildToday(free)} role="admin" />);
    expect(html).toContain("Free plan");
    expect(html).toContain(`href="/w/${WS}/billing/plans"`);
    expect(html).not.toMatch(/labels? left|of 3/i);
    expect(renderToStaticMarkup(<TodayView today={buildToday(free)} role="editor" />)).not.toContain("See plans");
  });
});
