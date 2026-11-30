// The finished check's own results (S-CHK-004): the app.checks rows the job wrote (job_id), one per market × printed
// panel, with how many Action needed findings each carries. Read under RLS, so a market outside the person's scope is
// not returned (T-409). The chips are per market (lib/checks/inProgress.ts marketResults).
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";
import type { JobCheck } from "./inProgress";

type Db = SupabaseClient<Database>;

type Row = {
  node_id: string;
  language: string | null;
  label_state: string;
  check_findings: { count: number }[] | null;
};

export function toJobChecks(rows: Row[]): JobCheck[] {
  return rows.map((r) => ({
    nodeId: r.node_id,
    language: r.language,
    labelState: r.label_state === "clear" || r.label_state === "action" ? r.label_state : "not_assessed",
    open: r.check_findings?.[0]?.count ?? 0,
  }));
}

export async function readJobChecks(db: Db, jobId: string): Promise<JobCheck[]> {
  const { data, error } = await db
    .schema("app")
    .from("checks")
    .select("node_id, language, label_state, check_findings(count)")
    .eq("job_id", jobId)
    .eq("check_findings.state", "action");
  if (error) throw error;
  return toJobChecks((data ?? []) as unknown as Row[]);
}
