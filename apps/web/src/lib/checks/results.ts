// The finished check's own results (S-CHK-004): the app.checks rows the job wrote (job_id), one per market × printed
// panel, with how many Action needed findings each carries. Read under RLS, so a market outside the person's scope is
// not returned (T-409). The chips are per market (lib/checks/inProgress.ts marketResults). A panel reads Label clear by
// the same rule as Fix mode (lib/report/fix.ts): the engine's own clear, nothing withheld and the panel readable;
// anything else that is not Action needed reads Not assessed, never Clear (CLAUDE.md 3).
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";
import type { JobCheck } from "./inProgress";

type Db = SupabaseClient<Database>;

type Row = {
  node_id: string;
  language: string | null;
  label_state: string;
  withheld_rule_keys: string[] | null;
  artwork_panels: { status: string } | null;
  check_findings: { count: number }[] | null;
};

export function toJobChecks(rows: Row[]): JobCheck[] {
  return rows.map((r) => ({
    nodeId: r.node_id,
    language: r.language,
    // As Fix mode: a panel that is not readable reads Not assessed ("Couldn't read"), whatever the engine counted.
    labelState: !readable(r) ? "not_assessed" : r.label_state === "action" ? "action" : clear(r) ? "clear" : "not_assessed",
    open: readable(r) ? r.check_findings?.[0]?.count ?? 0 : 0,
  }));
}

function readable(r: Row): boolean {
  return r.artwork_panels?.status === "extracted";
}

function clear(r: Row): boolean {
  return r.label_state === "clear" && (r.withheld_rule_keys ?? []).length === 0 && readable(r);
}

export async function readJobChecks(db: Db, jobId: string): Promise<JobCheck[]> {
  const { data, error } = await db
    .schema("app")
    .from("checks")
    .select("node_id, language, label_state, withheld_rule_keys, artwork_panels!checks_panel_id_fkey(status), check_findings(count)")
    .eq("job_id", jobId)
    .eq("check_findings.state", "action");
  if (error) throw error;
  return toJobChecks((data ?? []) as unknown as Row[]);
}
