import { describe, expect, it, vi } from "vitest";

vi.mock("server-only", () => ({}));
vi.mock("@/lib/alerts/queries", () => ({
  todayUtc: () => "2026-12-22",
  readAlertCards: () => Promise.resolve({ kind: "loaded", cards: [] }),
}));

import { FINDINGS_READ_CAP, readToday } from "./queries";

type Row = Record<string, unknown>;
type Call = { schema: string; table: string; select: string; filters: string[] };

/**
 * A Supabase client stand-in over fixed tables, as in src/lib/board/queries.test.ts: select, eq, neq, in, lte, or,
 * order and range filter like PostgREST (lte and or pass rows through), maybeSingle takes the first row. RLS is the
 * database's (the e2e tenant and scope suites); this checks Today's own queries. Every query is recorded, so a test can
 * assert its shape.
 */
function fakeDb(tables: Record<string, Row[]>) {
  const calls: Call[] = [];
  const query = (call: Call, rows: Row[]) => {
    const next = (filter: string, out: Row[]) => {
      call.filters.push(filter);
      return query(call, out);
    };
    const q = {
      select: (cols: string) => {
        call.select = cols;
        return q;
      },
      eq: (col: string, v: unknown) => next(`eq.${col}`, rows.filter((r) => r[col] === v)),
      neq: (col: string, v: unknown) => next(`neq.${col}`, rows.filter((r) => r[col] !== v)),
      in: (col: string, vs: unknown[]) => next(`in.${col}`, rows.filter((r) => vs.includes(r[col]))),
      lte: (col: string) => next(`lte.${col}`, rows),
      or: () => next("or", rows),
      order: (col: string) => next(`order.${col}`, [...rows].sort((a, b) => String(a[col]).localeCompare(String(b[col])))),
      range: (from: number, to: number) => next("range", rows.slice(from, to + 1)),
      maybeSingle: () => Promise.resolve({ data: rows[0] ?? null, error: null }),
      then: (ok: (v: { data: Row[]; error: null }) => unknown) => Promise.resolve({ data: rows, error: null }).then(ok),
    };
    return q;
  };
  const db = {
    schema: (schema: string) => ({
      from: (table: string) => {
        const call: Call = { schema, table, select: "", filters: [] };
        calls.push(call);
        return query(call, tables[table] ?? []);
      },
    }),
  };
  return { db: db as never, calls };
}

const WS = "11111111-1111-4111-8111-111111111111";
const P1 = "22222222-2222-4222-8222-222222222221";
const P2 = "22222222-2222-4222-8222-222222222222";
const JOB1 = "33333333-3333-4333-8333-333333333331"; // P1's latest check job, EU-DE and US-CA
const JOB_OLD = "33333333-3333-4333-8333-333333333330"; // P1's earlier job: never shown
const JOB2 = "33333333-3333-4333-8333-333333333332"; // P2's latest check job, EU-FR
const jurisdictions = [
  { id: "EU", name: "European Union", parent_id: null, node_type: "region" },
  { id: "EU-DE", name: "Germany", parent_id: "EU", node_type: "country" },
  { id: "EU-FR", name: "France", parent_id: "EU", node_type: "country" },
  { id: "US", name: "United States", parent_id: null, node_type: "region" },
  { id: "US-CA", name: "California", parent_id: "US", node_type: "state" },
];
const node = (product_id: string, node_id: string, job: string) => ({
  product_id, node_id, label_state: "action", registration_state: "registered", display_state: "action",
  open_actions: 1, last_check_job_id: job, workspace_id: WS,
});
const check = (id: string, job_id: string, product_id: string, node_id: string, language: string) => ({
  id, job_id, product_id, node_id, language, label_state: "action",
});
const finding = (id: string, check_id: string, product_id: string, node_id: string, state = "action") => ({
  id, check_id, product_id, node_id, state, rule_key: `EU.TEST.${id}`, provenance: "deterministic_rule",
  citation: "Regulation (EC) No 767/2009, Art. 17", message: `Finding ${id}`, recommended_action: null, language: null,
});

function tables(extra: { check_findings?: Row[] } = {}) {
  return {
    workspaces: [{ id: WS, name: "Workspace", plan: "starter", entitled_regions: ["EU"] }],
    products: [P1, P2].map((id, i) => ({ id, workspace_id: WS, name: `Recipe ${i + 1}`, stage: "launched", species: null, life_stage: null, format: null })),
    product_nodes: [node(P1, "EU-DE", JOB1), node(P1, "US-CA", JOB1), node(P2, "EU-FR", JOB2)],
    jurisdictions,
    checks: [
      check("c-de", JOB1, P1, "EU-DE", "de"),
      check("c-ca", JOB1, P1, "US-CA", "en"),
      check("c-old", JOB_OLD, P1, "EU-DE", "de"),
      check("c-fr", JOB2, P2, "EU-FR", "fr"),
    ],
    check_findings: extra.check_findings ?? [
      finding("f1", "c-de", P1, "EU-DE"),
      finding("f2", "c-fr", P2, "EU-FR"),
      finding("f3", "c-ca", P1, "US-CA"), // the plan holds EU only (J04.must.1)
      finding("f4", "c-old", P1, "EU-DE"), // an older job's finding
      finding("f5", "c-de", P1, "EU-DE", "not_assessed"), // not an action
    ],
    supplier_documents: [],
    suppliers: [],
  };
}

describe("Incident #674 Today findings read", () => {
  it("[#674] reads the jobs' checks, then their findings by check_id: never a checks!inner embed filtered on checks.job_id", async () => {
    const { db, calls } = fakeDb(tables());
    await readToday(db, WS, "2026-12-22");
    const checkReads = calls.filter((c) => c.table === "checks");
    const findingReads = calls.filter((c) => c.table === "check_findings");
    expect(checkReads.length).toBeGreaterThan(0);
    for (const c of checkReads) {
      expect(c.select).toMatch(/\bid\b/);
      expect(c.filters).toContain("in.job_id");
    }
    expect(findingReads.length).toBeGreaterThan(0);
    for (const c of findingReads) {
      expect(c.select).not.toMatch(/checks/);
      expect(c.filters).toEqual(expect.arrayContaining(["in.check_id", "eq.state", "order.id", "range"]));
      expect(c.filters.some((f) => f.includes("job_id"))).toBe(false);
    }
  });

  it("[#674] lists the action findings of each market's latest job in the plan, with the check's panel language", async () => {
    const { db } = fakeDb(tables());
    const page = await readToday(db, WS, "2026-12-22");
    if (page.kind !== "loaded") throw new Error("expected Today");
    const found = page.today.items.filter((i) => i.kind === "finding");
    expect(found.map((i) => [i.key, i.market])).toEqual([
      ["finding:f1", "DE · German panel"],
      ["finding:f2", "FR · French panel"],
    ]);
  });

  it("[#674] still stops at FINDINGS_READ_CAP", async () => {
    const many = Array.from({ length: FINDINGS_READ_CAP + 5 }, (_, i) => finding(`f${String(i).padStart(5, "0")}`, "c-de", P1, "EU-DE"));
    const { db } = fakeDb(tables({ check_findings: many }));
    const page = await readToday(db, WS, "2026-12-22");
    if (page.kind !== "loaded") throw new Error("expected Today");
    expect(page.today.counts.finding).toBe(FINDINGS_READ_CAP);
  });
});
