import { describe, expect, it, vi } from "vitest";

vi.mock("server-only", () => ({}));
const { readRuleQueue } = await import("./reads");

type Row = { id: string; proposed_rule_key: string; source_id: string; decision: string; created_at: string; source: object };

/** The reads readRuleQueue makes, over synthetic rows; like PostgREST, no response holds more than `cap` rows. */
function fakeDb(candidates: Row[], cap: number) {
  const from = (table: string) => {
    let rows: Row[] = table === "rule_candidates" ? [...candidates] : [];
    let window: [number, number] = [0, Infinity];
    const query = {
      select: () => query,
      in: (column: keyof Row, values: string[]) => ((rows = rows.filter((r) => values.includes(r[column] as string))), query),
      order: (column: keyof Row, o?: { ascending?: boolean }) => {
        if (column === "created_at") rows.sort((a, b) => a.created_at.localeCompare(b.created_at) * (o?.ascending === false ? -1 : 1));
        return query;
      },
      limit: (n: number) => ((window = [0, n - 1]), query),
      range: (a: number, b: number) => ((window = [a, b]), query),
      then: (done: (r: { data: Row[]; error: null }) => unknown) =>
        Promise.resolve({ data: rows.slice(window[0], Math.min(window[1] + 1, window[0] + cap)), error: null }).then(done),
    };
    return query;
  };
  return { schema: () => ({ from }) } as unknown as Parameters<typeof readRuleQueue>[0];
}

describe("[K02.must.1] issue 736: the rule queue marks superseded candidates however many rows their keys hold", () => {
  const at = (minute: number) => new Date(Date.UTC(2026, 10, 1, 0, minute)).toISOString();
  const text = (celex: string) => ({ title: "TEST act", kind: "eurlex", language: "sv", celex, url: "https://example.test/t736", retrieved_at: null, sha256: "aa", storage_path: "x" });
  const row = (id: string, minute: number, decision: string, source_id: string, celex = "TEST-T736"): Row => ({
    id, proposed_rule_key: "TEST.T736.AGAIN", source_id, decision, created_at: at(minute), source: text(celex),
  });

  it("marks the oldest queued row when more than 1,000 newer rows share its key", async () => {
    // Decided rows of other versions fill more than one response between the two copies of the same text.
    const filler = Array.from({ length: 1100 }, (_, i) => row(`f${i}`, 10 + i, "rejected", `other${i}`, `TEST-OTHER-${i}`));
    const queue = await readRuleQueue(fakeDb([row("old", 0, "pending", "s1"), ...filler, row("new", 5000, "pending", "s2")], 1000));
    expect(queue.map((c) => [c.id, c.supersededBy])).toEqual([["old", "new"], ["new", null]]);
  });
});
