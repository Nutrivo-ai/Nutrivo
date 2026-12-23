import { describe, expect, it, vi } from "vitest";

vi.mock("server-only", () => ({}));

import { recipeHasArtwork } from "./queries";

type Row = Record<string, unknown>;
type Call = { schema: string; table: string; select: string; filters: string[] };

/**
 * A Supabase client stand-in over fixed tables, as in src/lib/today/queries.test.ts: select, eq, in and limit filter
 * like PostgREST. RLS is the database's (the e2e tenant and scope suites); this checks the read's own shape. Every
 * query is recorded, so a test can assert it.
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
      in: (col: string, vs: unknown[]) => next(`in.${col}`, rows.filter((r) => vs.includes(r[col]))),
      limit: (n: number) => next(`limit.${n}`, rows.slice(0, n)),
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

const FAMILY = "44444444-4444-4444-8444-444444444441";
const OTHER = "44444444-4444-4444-8444-444444444442";
const id = (n: number) => `22222222-2222-4222-8222-${String(n).padStart(12, "0")}`;

describe("recipeHasArtwork (incident #707)", () => {
  it("reads the family's products by family_id, then an artwork by product_id: never an embed filtered on products.family_id", async () => {
    const { db, calls } = fakeDb({
      products: [
        { id: id(1), family_id: FAMILY },
        { id: id(2), family_id: OTHER },
      ],
      artwork_versions: [{ id: "a1", product_id: id(1) }],
    });
    expect(await recipeHasArtwork(db, FAMILY)).toBe(true);
    expect(calls).toEqual([
      { schema: "app", table: "products", select: "id", filters: ["eq.family_id"] },
      { schema: "app", table: "artwork_versions", select: "id", filters: ["in.product_id", "limit.1"] },
    ]);
    expect(calls.some((c) => c.select.includes("!inner") || c.filters.some((f) => f.includes("products.")))).toBe(false);
  });

  it("is false when no product of the family has an artwork, though another family's has", async () => {
    const { db } = fakeDb({
      products: [
        { id: id(1), family_id: FAMILY },
        { id: id(2), family_id: OTHER },
      ],
      artwork_versions: [{ id: "a2", product_id: id(2) }],
    });
    expect(await recipeHasArtwork(db, FAMILY)).toBe(false);
  });

  it("reads no artwork at all for a family with no products it can see", async () => {
    const { db, calls } = fakeDb({ products: [], artwork_versions: [{ id: "a2", product_id: id(2) }] });
    expect(await recipeHasArtwork(db, FAMILY)).toBe(false);
    expect(calls.map((c) => c.table)).toEqual(["products"]);
  });

  it("batches a large family's product ids, and stops at the first batch with an artwork", async () => {
    const products = Array.from({ length: 250 }, (_, i) => ({ id: id(i + 1), family_id: FAMILY }));
    const { db, calls } = fakeDb({ products, artwork_versions: [{ id: "a", product_id: id(150) }] });
    expect(await recipeHasArtwork(db, FAMILY)).toBe(true);
    expect(calls.filter((c) => c.table === "artwork_versions")).toHaveLength(2);
  });
});
