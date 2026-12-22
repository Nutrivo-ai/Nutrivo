// T-1108 · Today: the reads, under the person's own session, so RLS decides what any of them returns (a family- or
// market-scoped member sees only their products and markets, and their own alert read state). Nothing here writes:
// every action on Today is a link to the screen that does it.
import "server-only";
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";
import { readAlertCards, todayUtc } from "@/lib/alerts/queries";
import { EXPIRING_WITHIN_DAYS } from "@/lib/documents/library";
import { buildPlan } from "@/lib/plan/regions";
import {
  buildToday,
  type TodayCheckRow,
  type TodayDocumentRow,
  type TodayFindingRow,
  type TodayJurisdictionRow,
  type TodayModel,
  type TodayNodeRow,
  type TodayProductRow,
  type TodaySupplierRow,
} from "./model";

type Client = SupabaseClient<Database>;
type Result<T> = { data: T | null; error: { message: string; code?: string } | null };

export class TodayReadError extends Error {
  constructor(what: string, cause: { message: string; code?: string }) {
    super(`could not read Today (${what}): ${cause.code ?? "error"} ${cause.message}`);
    this.name = "TodayReadError";
  }
}

function ok<T>(what: string, r: Result<T>): T {
  if (r.error) throw new TodayReadError(what, r.error);
  return r.data as T;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PAGE = 1000; // PostgREST's max_rows (supabase/config.toml)
const BATCH = 60; // ids per `in` filter, so a URL stays short
/** At most this many open label findings are read; the list shows the first ITEMS_SHOWN items in any case. */
export const FINDINGS_READ_CAP = 5000;

async function paged<T>(what: string, query: (from: number, to: number) => PromiseLike<Result<T[]>>, cap = Infinity): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; from < cap; from += PAGE) {
    const page = ok(what, await query(from, from + PAGE - 1)) ?? [];
    out.push(...page);
    if (page.length < PAGE) break;
  }
  return out.slice(0, cap);
}

function batches<T>(xs: T[], size = BATCH): T[][] {
  return Array.from({ length: Math.ceil(xs.length / size) }, (_, i) => xs.slice(i * size, (i + 1) * size));
}

function addDays(day: string, days: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export type TodayPage = { kind: "not-found" } | { kind: "loaded"; today: TodayModel };

export async function readToday(supabase: Client, workspaceId: string, today: string = todayUtc()): Promise<TodayPage> {
  if (!UUID.test(workspaceId)) return { kind: "not-found" };
  const app = supabase.schema("app");
  const ref = supabase.schema("ref");

  const ws = ok<{ id: string; name: string; plan: string; entitled_regions: string[] | null } | null>(
    "workspace",
    await app.from("workspaces").select("id, name, plan, entitled_regions").eq("id", workspaceId).maybeSingle(),
  );
  if (!ws) return { kind: "not-found" };

  const [products, nodes, jurisdictions, alerts] = await Promise.all([
    paged<TodayProductRow>("products", (from, to) =>
      app
        .from("products")
        .select("id, name, stage, species, life_stage, format")
        .eq("workspace_id", workspaceId)
        .neq("stage", "discontinued")
        .order("id")
        .range(from, to),
    ),
    paged<TodayNodeRow>("markets", (from, to) =>
      app
        .from("product_nodes")
        .select("product_id, node_id, label_state, registration_state, display_state, open_actions, last_check_job_id")
        .eq("workspace_id", workspaceId)
        .order("product_id")
        .order("node_id")
        .range(from, to),
    ),
    paged<TodayJurisdictionRow>("jurisdictions", (from, to) =>
      ref.from("jurisdictions").select("id, name, parent_id, node_type").order("id").range(from, to),
    ),
    readAlertCards(supabase, workspaceId, today),
  ]);

  const live = new Set(products.map((p) => p.id));
  const jobs = [...new Set(nodes.filter((n) => live.has(n.product_id)).map((n) => n.last_check_job_id).filter((j): j is string => !!j))];
  const productIds = [...live];
  const until = addDays(today, EXPIRING_WITHIN_DAYS);

  // Incident 674 (follow-up to 661): first the jobs' checks (checks_job), then their findings by check_id
  // (check_findings_check), with each check's {job_id, language} reattached. One check_findings read embedding
  // checks!inner and filtered on checks.job_id is a LATERAL subquery PostgREST limits, so Postgres walks
  // check_findings_pkey in id order across every workspace's findings, running the RLS helpers on each row: the board
  // hit the 8 s statement_timeout that way (NUTRIVO-WEB-Z), and Today, reading only 'action' findings, scans further
  // for each page. Each read here touches only the person's own jobs' rows.
  const checksAndFindings = (async () => {
    const checks: (TodayCheckRow & { id: string })[] = [];
    for (const b of batches(jobs)) {
      checks.push(
        ...(await paged<TodayCheckRow & { id: string }>("checks", (from, to) =>
          app.from("checks").select("id, job_id, product_id, node_id, language, label_state").in("job_id", b).order("id").range(from, to),
        )),
      );
    }
    const checkOf = new Map(checks.map((c) => [c.id, { job_id: c.job_id, language: c.language }]));
    const findings: TodayFindingRow[] = [];
    for (const b of batches(checks.map((c) => c.id))) {
      const left = FINDINGS_READ_CAP - findings.length;
      if (left <= 0) break;
      const read = await paged<Omit<TodayFindingRow, "checks"> & { check_id: string }>(
        "findings",
        (from, to) =>
          app
            .from("check_findings")
            .select("id, check_id, product_id, node_id, rule_key, state, provenance, citation, message, recommended_action, language")
            .in("check_id", b)
            .eq("state", "action")
            .order("id")
            .range(from, to),
        left,
      );
      findings.push(...read.map(({ check_id, ...f }) => ({ ...f, checks: checkOf.get(check_id) ?? null })));
    }
    return { checks, findings };
  })();

  const [{ checks, findings }, expiring] = await Promise.all([
    checksAndFindings,
    // Clean supplier documents of a product that have expired or expire within the notice window.
    (async () => {
      const out: TodayDocumentRow[] = [];
      for (const b of batches(productIds)) {
        out.push(
          ...(await paged<TodayDocumentRow>("documents", (from, to) =>
            app
              .from("supplier_documents")
              .select("id, product_id, doc_type, valid_to, scan_status, supplier_id, created_at")
              .eq("workspace_id", workspaceId)
              .in("product_id", b)
              .eq("scan_status", "clean")
              .lte("valid_to", until)
              .order("id")
              .range(from, to),
          )),
        );
      }
      return out;
    })(),
  ]);

  // The documents that may replace an expiring one: clean, of the same products, valid for longer or with no expiry.
  const touched = [...new Set(expiring.map((d) => d.product_id).filter((p): p is string => !!p))];
  const [replacements, suppliers] = await Promise.all([
    (async () => {
      const out: TodayDocumentRow[] = [];
      for (const b of batches(touched)) {
        out.push(
          ...(await paged<TodayDocumentRow>("documents", (from, to) =>
            app
              .from("supplier_documents")
              .select("id, product_id, doc_type, valid_to, scan_status, supplier_id, created_at")
              .eq("workspace_id", workspaceId)
              .in("product_id", b)
              .eq("scan_status", "clean")
              .or(`valid_to.is.null,valid_to.gt.${until}`)
              .order("id")
              .range(from, to),
          )),
        );
      }
      return out;
    })(),
    (async () => {
      const ids = [...new Set(expiring.map((d) => d.supplier_id).filter((s): s is string => !!s))];
      const out: TodaySupplierRow[] = [];
      for (const b of batches(ids)) out.push(...(ok("suppliers", await app.from("suppliers").select("id, name").in("id", b)) ?? []));
      return out;
    })(),
  ]);

  return {
    kind: "loaded",
    today: buildToday({
      workspace: { id: ws.id, name: ws.name, plan: ws.plan },
      today,
      products,
      nodes,
      jurisdictions,
      checks,
      findings,
      documents: [...expiring, ...replacements],
      suppliers,
      alerts: alerts.kind === "loaded" ? alerts.cards : [],
      plan: buildPlan(ws.entitled_regions ?? [], jurisdictions),
    }),
  };
}
