import { describe, expect, it, vi } from "vitest";

vi.mock("server-only", () => ({}));
const { readRuleQueue, readWrongExtractions } = await import("./reads");

type Row = { id: string; proposed_rule_key: string; source_id: string; decision: string; created_at: string; source: object; reject_reason?: string; reject_note?: string; extract_again?: boolean };

/** The reads readRuleQueue makes, over synthetic rows; like PostgREST, no response holds more than `cap` rows. */
function fakeDb(candidates: Row[], cap: number) {
  const from = (table: string) => {
    let rows: Row[] = table === "rule_candidates" ? [...candidates] : [];
    let window: [number, number] = [0, Infinity];
    const query = {
      select: () => query,
      in: (column: keyof Row, values: string[]) => ((rows = rows.filter((r) => values.includes(r[column] as string))), query),
      eq: (column: keyof Row, value: unknown) => ((rows = rows.filter((r) => r[column] === value)), query),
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

  it("[K02.main] lists a key rejected as wrong, spent or waiting to be extracted again, until a later candidate of the same text exists", async () => {
    const rejected = (id: string, minute: number, source: string, extract_again: boolean, key: string): Row => ({
      ...row(id, minute, "rejected", source), proposed_rule_key: key, reject_reason: "wrong_extraction", reject_note: `TEST note ${id}`, extract_again,
    });
    const db = fakeDb([
      rejected("spent", 1, "s1", false, "TEST.SPENT"),
      rejected("again", 1, "s1", true, "TEST.AGAIN"),
      rejected("moved", 1, "s1", false, "TEST.MOVED"),
      { ...row("newer", 2, "pending", "s2"), proposed_rule_key: "TEST.MOVED" },
      rejected("redone", 1, "s1", true, "TEST.REDONE"),
      { ...row("retry", 2, "needs_review", "s1"), proposed_rule_key: "TEST.REDONE" },
      { ...row("notrule", 1, "rejected", "s1"), proposed_rule_key: "TEST.NOT", reject_reason: "not_a_rule", extract_again: false },
    ], 1000);
    expect((await readWrongExtractions(db)).map((x) => [x.id, x.again, x.ruleKey, x.note])).toEqual([
      ["spent", false, "TEST.SPENT", "TEST note spent"],
      ["again", true, "TEST.AGAIN", "TEST note again"],
    ]);
  });
});
