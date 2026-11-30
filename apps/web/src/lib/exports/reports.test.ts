import { describe, expect, it } from "vitest";
import {
  STALLED_AFTER_MS,
  batched,
  paged,
  currentChecks,
  reportKey,
  reportLines,
  reportState,
  type CheckRow,
  type ReportJobRow,
  type ReportRow,
} from "./reports";

const check = (id: string, product: string, node: string, language: string | null, at: string, job = "j-now"): CheckRow => ({
  id,
  job_id: job,
  product_id: product,
  node_id: node,
  language,
  ruleset_version: "2026.08-b",
  at,
});

const report = (id: string, checkIds: string[], createdAt: string, pdf: string | null = `ws/p/${id}.pdf`): ReportRow => ({
  id,
  ref: `REF${id.toUpperCase()}ABCDEFGHIJKLMNOPQRS`,
  check_ids: checkIds,
  ruleset_version: "2026.08-b",
  artwork_sha: "a".repeat(64),
  pdf_path: pdf,
  created_at: createdAt,
});

const QUEUED_AT = "2026-11-20T10:00:00Z";
const SOON = new Date(Date.parse(QUEUED_AT) + 60_000);

const job = (id: string, checkId: string, status: string): ReportJobRow => ({
  id,
  idempotency_key: reportKey(checkId),
  status,
  created_at: QUEUED_AT,
  updated_at: QUEUED_AT,
});

describe("[T-1112] current checks: each market's last check job, as the label report reads it", () => {
  const nodes = [
    { product_id: "p1", node_id: "EU-DE", last_check_job_id: "j2" },
    { product_id: "p1", node_id: "EU-AT", last_check_job_id: "j1" },
    { product_id: "p2", node_id: "EU-DE", last_check_job_id: null },
  ];

  it("keeps every panel of the market's last job, newest first, and nothing of an older job", () => {
    const rows = currentChecks(nodes, [
      check("c1", "p1", "EU-DE", "de", "2026-11-01T10:00:00Z", "j1"), // older job: its panel is not current
      check("c1fr", "p1", "EU-DE", "fr", "2026-11-01T10:00:00Z", "j1"), // a panel the newer job no longer has
      check("c2", "p1", "EU-DE", "de", "2026-11-03T10:00:00Z", "j2"),
      check("c3", "p1", "EU-DE", "en", "2026-11-03T10:00:00Z", "j2"),
      check("c4", "p1", "EU-AT", "de", "2026-11-01T10:00:00Z", "j1"),
    ]);
    expect(rows.map((r) => r.id)).toEqual(["c2", "c3", "c4"]);
  });

  it("lists nothing for a market with no check yet, nor a job's checks of another market", () => {
    expect(currentChecks(nodes, [check("c5", "p2", "EU-DE", "de", "2026-11-01T10:00:00Z", "j3")])).toEqual([]);
    expect(currentChecks(nodes, [check("c6", "p1", "EU-FR", "fr", "2026-11-01T10:00:00Z", "j2")])).toEqual([]);
  });
});

describe("[T-1112] a check's report state", () => {
  it("is issued when a report pins the check, whatever its job says, and the newest report wins", () => {
    const state = reportState(
      "c1",
      [report("r1", ["c1"], "2026-11-01T00:00:00Z"), report("r2", ["c0", "c1"], "2026-11-02T00:00:00Z")],
      [job("j1", "c1", "failed")],
    );
    expect(state).toMatchObject({ kind: "issued", reportId: "r2", pdf: true });
  });

  it("offers no download when the report has no stored PDF", () => {
    expect(reportState("c1", [report("r1", ["c1"], "2026-11-01T00:00:00Z", null)], [])).toMatchObject({ kind: "issued", pdf: false });
  });

  it("is preparing while the check's job is queued or running", () => {
    expect(reportState("c1", [], [job("j1", "c1", "queued")], SOON)).toEqual({ kind: "preparing", jobId: "j1", stalled: false });
    expect(reportState("c1", [], [job("j1", "c1", "running")], SOON)).toEqual({ kind: "preparing", jobId: "j1", stalled: false });
  });

  it("is stalled, never an endless spinner, once the job is past the worker's lease", () => {
    const late = new Date(Date.parse(QUEUED_AT) + STALLED_AFTER_MS + 1);
    expect(reportState("c1", [], [job("j1", "c1", "queued")], late)).toEqual({ kind: "preparing", jobId: "j1", stalled: true });
  });

  it("is failed for a failed or cancelled job, shown as is with no retry (issue 188)", () => {
    for (const status of ["failed", "cancelled"]) {
      expect(reportState("c1", [], [job("j1", "c1", status)])).toMatchObject({ kind: "failed", jobId: "j1" });
    }
  });

  it("is unavailable, not failed, for a succeeded job whose report this person cannot read", () => {
    expect(reportState("c1", [], [job("j1", "c1", "succeeded")])).toEqual({ kind: "unavailable", jobId: "j1" });
  });

  it("is none when neither a report nor a job exists, and ignores another check's job", () => {
    expect(reportState("c1", [], [job("j2", "c2", "succeeded")])).toEqual({ kind: "none" });
  });
});

describe("[T-1112] report lines", () => {
  it("names the product and market, falls back to the node id, and drops a check whose product is not readable", () => {
    const lines = reportLines(
      [check("c1", "p1", "EU-DE", "de", "2026-11-03T00:00:00Z"), check("c2", "p9", "EU-AT", "de", "2026-11-02T00:00:00Z"), check("c3", "p1", "EU-XX", "de", "2026-11-01T00:00:00Z")],
      [],
      [],
      new Map([["p1", "Harrow Adult Chicken"]]),
      new Map([["EU-DE", "Germany"]]),
    );
    expect(lines.map((l) => [l.checkId, l.product, l.market])).toEqual([
      ["c1", "Harrow Adult Chicken", "Germany"],
      ["c3", "Harrow Adult Chicken", "EU-XX"],
    ]);
  });
});

describe("[T-1112] reads are complete past PostgREST's 1,000-row cap", () => {
  // A fake query over `rows` that, like PostgREST with max_rows, never returns more than `cap` rows per request.
  const source = (rows: number[], cap: number) => (from: number, to: number) =>
    Promise.resolve({ data: rows.slice(from, Math.min(to + 1, from + cap)), error: null });

  it("pages until a short page, so 2,345 rows all arrive", async () => {
    const rows = Array.from({ length: 2345 }, (_, i) => i);
    expect(await paged("rows", source(rows, 1000))).toEqual(rows);
  });

  it("pages within every batch of ids, so one batch over the cap loses nothing", async () => {
    const ids = Array.from({ length: 250 }, (_, i) => `j${i}`);
    // Each job id has 12 checks, so every batch of 100 ids holds 1,200 rows: more than one response carries.
    const rowsOf = (batch: string[]) => batch.flatMap((id) => Array.from({ length: 12 }, (_, k) => `${id}:${k}`));
    const got = await batched("checks", ids, (batch, from, to) =>
      Promise.resolve({ data: rowsOf(batch).slice(from, Math.min(to + 1, from + 1000)), error: null }),
    );
    expect(got).toHaveLength(250 * 12);
    expect(new Set(got).size).toBe(250 * 12);
  });

  it("raises a read error rather than return part of the rows", async () => {
    await expect(paged("rows", () => Promise.resolve({ data: null, error: { message: "boom", code: "XX000" } }))).rejects.toThrow(
      /could not read report exports \(rows\)/,
    );
  });
});
