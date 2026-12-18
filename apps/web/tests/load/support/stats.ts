// Pure helpers of the load records (T-1105, issue 348): no Playwright and no files, so vitest can test them
// (stats.test.ts) and support/budgets.ts can use them.

/** Nearest-rank percentile (the value at or below which p% of samples fall); null for no samples. */
export function percentile(samples: number[], p: number): number | null {
  if (!samples.length) return null;
  const sorted = [...samples].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1))];
}

/** Rounded to `step` (0.1 rounds to one decimal); null stays null. */
export function roundTo(n: number | null, step: number): number | null {
  return n == null ? null : Math.round(n / step) / Math.round(1 / step);
}

/** p50 and p95 of samples in ms, to 0.1 ms; null for none. */
export function spread(samples: number[]): { p50_ms: number | null; p95_ms: number | null } {
  return { p50_ms: roundTo(percentile(samples, 50), 0.1), p95_ms: roundTo(percentile(samples, 95), 0.1) };
}

/**
 * Where a p95 above its budget comes from (#560): the tail's shape and when in the run the slow calls fell. `samples`
 * are in run order (null for a call left out, such as a 429); slow means above `limit`. Slow calls bunched in the first
 * quarter point to instances starting up; spread evenly, to a steady cost on some calls.
 */
export function tail(samples: (number | null)[], limit: number): {
  p90_ms: number | null; p99_ms: number | null; max_ms: number | null; slow: number; slow_by_quarter: number[];
} {
  const kept = samples.filter((s): s is number => s != null);
  const quarters = [0, 0, 0, 0];
  samples.forEach((s, i) => {
    if (s != null && s > limit) quarters[Math.min(3, Math.floor((i * 4) / Math.max(1, samples.length)))]++;
  });
  return {
    p90_ms: roundTo(percentile(kept, 90), 0.1), p99_ms: roundTo(percentile(kept, 99), 0.1),
    max_ms: kept.length ? roundTo(Math.max(...kept), 0.1) : null,
    slow: quarters.reduce((a, b) => a + b, 0), slow_by_quarter: quarters,
  };
}

/**
 * The slowest calls above `limit`, slowest first, with when each started and its request id (issue 580): slow calls
 * bunch into one stretch of a run, and their times and ids are what the staging Edge Function and Postgres logs can be
 * searched by. `first_at` and `last_at` bound every slow call, not only the listed ones.
 */
export function slowCalls(calls: { ms: number | null; at: string; request_id: string }[], limit: number, keep = 10): {
  first_at: string | null; last_at: string | null; slowest: { at: string; ms: number; request_id: string }[];
} {
  const slow = calls.filter((c): c is { ms: number; at: string; request_id: string } => c.ms != null && c.ms > limit);
  const ats = slow.map((c) => c.at).sort();
  return {
    first_at: ats[0] ?? null, last_at: ats[ats.length - 1] ?? null,
    slowest: [...slow].sort((a, b) => b.ms - a.ms).slice(0, keep)
      .map((c) => ({ at: c.at, ms: roundTo(c.ms, 0.1) as number, request_id: c.request_id })),
  };
}

/**
 * Milliseconds until call `i` of a run paced at `perMinute` is due, counted from `anchorMs` (0 when it is already due).
 * The anchor is when sampling starts, after any warm-up (#628): an anchor taken before a slow warm-up leaves the first
 * calls overdue, and they all go out at once.
 */
export function dueIn(anchorMs: number, i: number, perMinute: number, nowMs: number): number {
  return Math.max(0, anchorMs + (i * 60_000) / perMinute - nowMs);
}

/** The edge location in a cf-ray header ("8f1c2d3e4a5b6c7d-SEA" is SEA); "none" without one. */
export function edgeOf(ray: string | null | undefined): string {
  const m = /-([A-Z]{3})$/.exec(ray ?? "");
  return m ? m[1] : "none";
}
