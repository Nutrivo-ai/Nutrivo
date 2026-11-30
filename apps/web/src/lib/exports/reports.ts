// I01 · Generate a report, on S-NV2-018 Exports (T-1112). One row per product × market × printed language, from each
// market's current check job (`app.product_nodes.last_check_job_id`, as the label report S-NV2-003 reads it, so an
// older job's panel never reads as current; docs/04), with the state of its Report of Check: issued (the app.reports
// row that pins the check), preparing or failed (the check's `report` job, key `report:<check_id>`, T-408), or none
// yet. Every read is under the person's own session, so RLS decides which products, markets, reports and jobs appear
// (T-409). Older reports of a product stay on its Export, send, share screen (S-NV2-026).
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";

type Client = SupabaseClient<Database>;

/** Rows the screen lists, newest check first; the screen says how many more there are and where they are. */
export const ROWS_SHOWN = 500;
const PAGE = 1000;
const BATCH = 100;

export type NodeRow = { product_id: string; node_id: string; last_check_job_id: string | null };
export type CheckRow = {
  id: string;
  job_id: string | null;
  product_id: string;
  node_id: string;
  language: string | null;
  ruleset_version: string;
  at: string;
};
export type ReportRow = {
  id: string;
  ref: string;
  check_ids: string[];
  ruleset_version: string;
  artwork_sha: string;
  pdf_path: string | null;
  created_at: string;
};
export type ReportJobRow = { id: string; idempotency_key: string; status: string; created_at: string; updated_at: string };

/** A job not finished after the worker's lease is said to take longer than usual, never an endless spinner (docs/04). */
export const STALLED_AFTER_MS = 15 * 60_000;

export type ReportState =
  | { kind: "issued"; reportId: string; ref: string; rulesetVersion: string; artworkSha: string; issuedAt: string; pdf: boolean }
  | { kind: "preparing"; jobId: string; stalled: boolean }
  | { kind: "failed"; jobId: string; failedAt: string }
  /** The job succeeded but no report this person may read pins the check (a short race at most). */
  | { kind: "unavailable"; jobId: string }
  | { kind: "none" };

export type ReportLine = {
  checkId: string;
  productId: string;
  product: string;
  nodeId: string;
  market: string;
  language: string | null;
  rulesetVersion: string;
  checkedAt: string;
  report: ReportState;
};

export class ReportsReadError extends Error {
  constructor(what: string, cause: { message: string; code?: string }) {
    super(`could not read report exports (${what}): ${cause.code ?? "error"} ${cause.message}`);
    this.name = "ReportsReadError";
  }
}

export const reportKey = (checkId: string) => `report:${checkId}`;

/**
 * The current checks: those of each market's last check job, for that market only, newest first. A market with no
 * check yet has none. Each printed language panel of the job is its own check, so its own row.
 */
export function currentChecks(nodes: NodeRow[], checks: CheckRow[]): CheckRow[] {
  const current = new Set(nodes.filter((n) => n.last_check_job_id).map((n) => `${n.last_check_job_id}|${n.product_id}|${n.node_id}`));
  return checks
    .filter((c) => current.has(`${c.job_id}|${c.product_id}|${c.node_id}`))
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at) || a.id.localeCompare(b.id));
}

/** A check's report state: the issued report wins over its job; a job's status otherwise; none when neither exists. */
export function reportState(checkId: string, reports: ReportRow[], jobs: ReportJobRow[], now: Date = new Date()): ReportState {
  const issued = reports
    .filter((r) => r.check_ids.includes(checkId))
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0];
  if (issued) {
    return {
      kind: "issued",
      reportId: issued.id,
      ref: issued.ref,
      rulesetVersion: issued.ruleset_version,
      artworkSha: issued.artwork_sha,
      issuedAt: issued.created_at,
      pdf: !!issued.pdf_path,
    };
  }
  const job = jobs.find((j) => j.idempotency_key === reportKey(checkId));
  if (!job) return { kind: "none" };
  if (job.status === "queued" || job.status === "running") {
    return { kind: "preparing", jobId: job.id, stalled: now.getTime() - Date.parse(job.created_at) > STALLED_AFTER_MS };
  }
  if (job.status === "succeeded") return { kind: "unavailable", jobId: job.id };
  // failed or cancelled: never offered as a download. A failed job stays the check's job (the default PR 195 shipped,
  // still open on issue 188), so the screen says so and offers no retry.
  return { kind: "failed", jobId: job.id, failedAt: job.updated_at };
}

export function reportLines(
  checks: CheckRow[],
  reports: ReportRow[],
  jobs: ReportJobRow[],
  products: Map<string, string>,
  markets: Map<string, string>,
  now: Date = new Date(),
): ReportLine[] {
  return checks
    .filter((c) => products.has(c.product_id))
    .map((c) => ({
      checkId: c.id,
      productId: c.product_id,
      product: products.get(c.product_id)!,
      nodeId: c.node_id,
      market: markets.get(c.node_id) ?? c.node_id,
      language: c.language,
      rulesetVersion: c.ruleset_version,
      checkedAt: c.at,
      report: reportState(c.id, reports, jobs, now),
    }));
}

function ok<T>(what: string, r: { data: T | null; error: { message: string; code?: string } | null }): T {
  if (r.error) throw new ReportsReadError(what, r.error);
  return r.data as T;
}

export type ReportLines = { lines: ReportLine[]; total: number };

function batches<T>(xs: T[], size = BATCH): T[][] {
  return Array.from({ length: Math.ceil(xs.length / size) }, (_, i) => xs.slice(i * size, (i + 1) * size));
}

type Page<T> = PromiseLike<{ data: T[] | null; error: { message: string; code?: string } | null }>;

/**
 * Every row of a query, a page at a time: PostgREST returns at most `max_rows` (1,000) per request, so a read that
 * stops at the first response can drop rows silently. The query must have a stable order.
 */
export async function paged<T>(what: string, query: (from: number, to: number) => Page<T>, page = PAGE): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; ; from += page) {
    const rows = ok(what, await query(from, from + page - 1)) ?? [];
    out.push(...rows);
    if (rows.length < page) return out;
  }
}

/** `paged` over the ids in batches of 100, so neither a URL nor one response grows without bound. */
export async function batched<T>(
  what: string,
  ids: string[],
  query: (batch: string[], from: number, to: number) => Page<T>,
  page = PAGE,
): Promise<T[]> {
  const pages = await Promise.all(batches(ids).map((b) => paged<T>(what, (from, to) => query(b, from, to), page)));
  return pages.flat();
}

export async function readReportLines(supabase: Client, workspaceId: string): Promise<ReportLines> {
  const app = supabase.schema("app");
  const nodes = await paged<NodeRow>("markets", (from, to) =>
    app
      .from("product_nodes")
      .select("product_id, node_id, last_check_job_id")
      .eq("workspace_id", workspaceId)
      .not("last_check_job_id", "is", null)
      .order("product_id")
      .order("node_id")
      .range(from, to),
  );
  const jobIds = [...new Set(nodes.map((n) => n.last_check_job_id!))];
  if (!jobIds.length) return { lines: [], total: 0 };
  const checkRows = await batched<CheckRow>("checks", jobIds, (b, from, to) =>
    app
      .from("checks")
      .select("id, job_id, product_id, node_id, language, ruleset_version, at")
      .eq("workspace_id", workspaceId)
      .in("job_id", b)
      .order("id")
      .range(from, to),
  );
  const all = currentChecks(nodes, checkRows);
  const checks = all.slice(0, ROWS_SHOWN);
  if (!checks.length) return { lines: [], total: 0 };
  const ids = checks.map((c) => c.id);
  const productIds = [...new Set(checks.map((c) => c.product_id))];
  const nodeIds = [...new Set(checks.map((c) => c.node_id))];
  const [reports, jobs, products, markets] = await Promise.all([
    batched<ReportRow>("reports", ids, (b, from, to) =>
      app
        .from("reports")
        .select("id, ref, check_ids, ruleset_version, artwork_sha, pdf_path, created_at")
        .eq("workspace_id", workspaceId)
        .overlaps("check_ids", b)
        .order("id")
        .range(from, to),
    ),
    batched<ReportJobRow>("report jobs", ids.map(reportKey), (b, from, to) =>
      app
        .from("jobs")
        .select("id, idempotency_key, status, created_at, updated_at")
        .eq("workspace_id", workspaceId)
        .eq("kind", "report")
        .in("idempotency_key", b)
        .order("id")
        .range(from, to),
    ),
    batched<{ id: string; name: string }>("products", productIds, (b, from, to) =>
      app.from("products").select("id, name").eq("workspace_id", workspaceId).in("id", b).order("id").range(from, to),
    ),
    batched<{ id: string; name: string }>("markets", nodeIds, (b, from, to) =>
      supabase.schema("ref").from("jurisdictions").select("id, name").in("id", b).order("id").range(from, to),
    ),
  ]);
  return {
    lines: reportLines(
      checks,
      reports,
      jobs,
      new Map(products.map((p) => [p.id, p.name])),
      new Map(markets.map((j) => [j.id, j.name])),
    ),
    total: all.length,
  };
}

/** The latest released ruleset, for the header's chip (as the label report and the board read it). */
export async function readLatestRuleset(supabase: Client): Promise<string | null> {
  const rows = ok(
    "ruleset",
    await supabase
      .schema("ref")
      .from("ruleset_versions")
      .select("id")
      .not("released_at", "is", null)
      .order("released_at", { ascending: false })
      .limit(1),
  );
  return rows?.[0]?.id ?? null;
}
