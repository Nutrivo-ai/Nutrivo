import { describe, expect, it } from "vitest";
import { dueIn, edgeOf, percentile, roundTo, slowCalls, spread, tail } from "./stats";

describe("load record helpers (issue 348)", () => {
  it("percentile is nearest-rank, null for no samples", () => {
    const xs = Array.from({ length: 100 }, (_, i) => i + 1);
    expect(percentile(xs, 95)).toBe(95);
    expect(percentile(xs, 50)).toBe(50);
    expect(percentile([3, 1, 2], 100)).toBe(3);
    expect(percentile([7], 95)).toBe(7);
    expect(percentile([], 95)).toBeNull();
  });

  it("tail says how slow the slowest calls were and in which quarter of the run they fell (#560)", () => {
    const runs = [900, 50, null, 60, 70, 80, 400, 90];
    expect(tail(runs, 300)).toEqual({ p90_ms: 900, p99_ms: 900, max_ms: 900, slow: 2, slow_by_quarter: [1, 0, 0, 1] });
    expect(tail([], 300)).toEqual({ p90_ms: null, p99_ms: null, max_ms: null, slow: 0, slow_by_quarter: [0, 0, 0, 0] });
  });

  it("slowCalls lists the slowest calls with their start and request id, and bounds every slow call (issue 580)", () => {
    const calls = [
      { ms: 900.04, at: "2026-12-12T16:30:50.000Z", request_id: "load-0" },
      { ms: 50, at: "2026-12-12T16:30:10.000Z", request_id: "load-1" },
      { ms: null, at: "2026-12-12T16:30:20.000Z", request_id: "load-2" },
      { ms: 400, at: "2026-12-12T16:30:40.000Z", request_id: "load-3" },
      { ms: 2000, at: "2026-12-12T16:30:45.000Z", request_id: "load-4" },
    ];
    expect(slowCalls(calls, 300, 2)).toEqual({
      first_at: "2026-12-12T16:30:40.000Z", last_at: "2026-12-12T16:30:50.000Z",
      slowest: [
        { at: "2026-12-12T16:30:45.000Z", ms: 2000, request_id: "load-4" },
        { at: "2026-12-12T16:30:50.000Z", ms: 900, request_id: "load-0" },
      ],
    });
    expect(slowCalls([], 300)).toEqual({ first_at: null, last_at: null, slowest: [] });
  });

  it("spread gives p50 and p95 to 0.1 ms, nulls for no samples", () => {
    expect(spread([10.04, 20.06, 30.01, 40, 500.55])).toEqual({ p50_ms: 30, p95_ms: 500.6 });
    expect(spread([])).toEqual({ p50_ms: null, p95_ms: null });
    expect(roundTo(null, 0.1)).toBeNull();
  });

  it("edgeOf reads the edge location from cf-ray, and none without one", () => {
    expect(edgeOf("8f1c2d3e4a5b6c7d-SEA")).toBe("SEA");
    expect(edgeOf("8f1c2d3e4a5b6c7d-FRA")).toBe("FRA");
    expect(edgeOf(null)).toBe("none");
    expect(edgeOf(undefined)).toBe("none");
    expect(edgeOf("")).toBe("none");
    expect(edgeOf("8f1c2d3e4a5b6c7d")).toBe("none");
    expect(edgeOf("8f1c2d3e4a5b6c7d-sea")).toBe("none");
  });
  it("dueIn paces calls from the anchor, so a warm-up taken before it cannot make them overdue (#628)", () => {
    // 1000 a minute: one call every 60 ms from the anchor.
    expect(dueIn(10_000, 0, 1000, 10_000)).toBe(0);
    expect(dueIn(10_000, 15, 1000, 10_000)).toBe(900);
    expect(dueIn(10_000, 15, 1000, 10_500)).toBe(400);
    expect(dueIn(10_000, 15, 1000, 11_000)).toBe(0);
    // Anchored 1.5 s before sampling began (a slow warm-up counted in), calls 0..25 are all due at once.
    const overdue = Array.from({ length: 30 }, (_, i) => dueIn(10_000, i, 1000, 11_500)).filter((w) => w === 0);
    expect(overdue).toHaveLength(26);
  });
});
