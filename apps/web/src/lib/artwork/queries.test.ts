import { describe, expect, it } from "vitest";
import { readMarketLanguages } from "./queries";

type Row = Record<string, unknown>;

/**
 * A Supabase client stand-in over fixed tables: select, eq, in and order filter like PostgREST, maybeSingle takes the
 * first row. RLS is the database's (the e2e tenant and scope suites); this checks the reader's own filters.
 */
function fakeDb(tables: Record<string, Row[]>) {
  const query = (rows: Row[]) => {
    const q = {
      select: () => q,
      eq: (col: string, v: unknown) => query(rows.filter((r) => r[col] === v)),
      in: (col: string, vs: unknown[]) => query(rows.filter((r) => vs.includes(r[col]))),
      order: (col: string) => query([...rows].sort((a, b) => String(a[col]).localeCompare(String(b[col])))),
      maybeSingle: () => Promise.resolve({ data: rows[0] ?? null, error: null }),
      then: (ok: (v: { data: Row[]; error: null }) => unknown) => Promise.resolve({ data: rows, error: null }).then(ok),
    };
    return q;
  };
  return { schema: () => ({ from: (t: string) => query(tables[t] ?? []) }) } as never;
}

const WS = "11111111-1111-4111-8111-111111111111";
const PRODUCT = "22222222-2222-4222-8222-222222222222";
const jurisdictions = [
  { id: "EU", name: "European Union", parent_id: null, languages: [] },
  { id: "EU-HU", name: "Hungary", parent_id: "EU", languages: ["hu"] },
  { id: "EU-DE", name: "Germany", parent_id: "EU", languages: ["de"] },
  { id: "US", name: "United States", parent_id: null, languages: [] },
  { id: "US-CA", name: "California", parent_id: "US", languages: ["en"] },
];
const productNodes = ["EU-HU", "EU-DE", "US-CA"].map((node_id) => ({ product_id: PRODUCT, node_id }));

describe("T-307 readMarketLanguages", () => {
  it("[T-307] reads each market's official languages for the product, in market order", async () => {
    const db = fakeDb({ workspaces: [{ id: WS, entitled_regions: ["EU", "US"] }], jurisdictions, product_nodes: productNodes });
    expect(await readMarketLanguages(db, WS, PRODUCT)).toEqual([
      { nodeId: "EU-DE", languages: ["de"] },
      { nodeId: "EU-HU", languages: ["hu"] },
      { nodeId: "US-CA", languages: ["en"] },
    ]);
  });
  it("[T-307] leaves out a market whose region the workspace's plan does not hold (J04.must.1)", async () => {
    const db = fakeDb({ workspaces: [{ id: WS, entitled_regions: ["EU"] }], jurisdictions, product_nodes: productNodes });
    expect((await readMarketLanguages(db, WS, PRODUCT)).map((m) => m.nodeId)).toEqual(["EU-DE", "EU-HU"]);
  });
  it("[T-307] reads nothing when the workspace is not readable to the person", async () => {
    const db = fakeDb({ workspaces: [], jurisdictions, product_nodes: productNodes });
    expect(await readMarketLanguages(db, WS, PRODUCT)).toEqual([]);
  });
  it("[T-307] reads only the markets the person's session returns (RLS market scope)", async () => {
    const scoped = productNodes.filter((n) => n.node_id === "EU-HU");
    const db = fakeDb({ workspaces: [{ id: WS, entitled_regions: ["EU", "US"] }], jurisdictions, product_nodes: scoped });
    expect(await readMarketLanguages(db, WS, PRODUCT)).toEqual([{ nodeId: "EU-HU", languages: ["hu"] }]);
  });
});
