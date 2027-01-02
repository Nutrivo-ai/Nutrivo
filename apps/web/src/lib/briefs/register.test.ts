// T-1136: the brief's register picker offers additives of the product's markets only, each number once.
import { describe, expect, it } from "vitest";
import { onePerNumber, searchRegister } from "./queries";

const PRODUCT = "40000000-0000-4000-8136-000000000001";
const PARENT: Record<string, string | null> = { "EU-DE": "EU", "UK-GB": "UK", "UK-NI": "UK" };
const ADDITIVES = [
  { jurisdiction: "EU", id: "T1", name: "EU only" },
  { jurisdiction: "EU", id: "T2", name: "Both, EU row" },
  { jurisdiction: "UK-GB", id: "T2", name: "Both, GB row" },
  { jurisdiction: "UK-GB", id: "T3", name: "GB only" },
];

/** Answers the three tables the search reads; `in` filters as PostgREST does, every other step is a no-op. */
function db(nodes: string[]) {
  const tables: Record<string, Record<string, unknown>[]> = {
    product_nodes: nodes.map((node_id) => ({ node_id })),
    jurisdictions: Object.entries(PARENT).map(([id, parent_id]) => ({ id, parent_id })),
    feed_additives: ADDITIVES,
    feed_materials: [],
  };
  const from = (table: string) => {
    let rows = tables[table];
    const q = {
      select: () => q, eq: () => q, or: () => q, order: () => q, limit: () => q,
      in: (column: string, values: string[]) => { rows = rows.filter((r) => values.includes(String(r[column]))); return q; },
      then: (done: (r: unknown) => unknown) => Promise.resolve({ data: rows, error: null }).then(done),
    };
    return q;
  };
  return { schema: () => ({ from }) } as unknown as Parameters<typeof searchRegister>[0];
}

const found = async (nodes: string[]) => (await searchRegister(db(nodes), PRODUCT, "test")).map((r) => `${r.ref}: ${r.name}`);

describe("[T-1136] the register picker", () => {
  it("offers an EU product EU additives only", async () => {
    expect(await found(["EU-DE"])).toEqual(["T1: EU only", "T2: Both, EU row"]);
  });
  it("offers a UK-GB product GB additives only", async () => {
    expect(await found(["UK-GB"])).toEqual(["T2: Both, GB row", "T3: GB only"]);
  });
  it("offers a product sold in both the two registers, a shared number once", async () => {
    expect(await found(["EU-DE", "UK-GB"])).toEqual(["T1: EU only", "T2: Both, EU row", "T3: GB only"]);
  });
  it("offers UK-NI none until its register is known, and a product with no market the EU register", async () => {
    expect(await found(["UK-NI"])).toEqual([]);
    expect(await found([])).toEqual(["T1: EU only", "T2: Both, EU row"]);
  });
  it("keeps the first row of a number", () => {
    expect(onePerNumber([{ id: "a", n: 1 }, { id: "a", n: 2 }, { id: "b", n: 3 }])).toEqual([{ id: "a", n: 1 }, { id: "b", n: 3 }]);
  });
});
