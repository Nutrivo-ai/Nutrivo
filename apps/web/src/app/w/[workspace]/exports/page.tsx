import * as Sentry from "@sentry/nextjs";
import type { Metadata } from "next";
import { RulesetChip } from "@/components/coverage/RulesetChip";
import { Exports } from "@/components/exports/Exports";
import { Screen } from "@/components/shell";
import { canExport, exportState, readLatestExport } from "@/lib/exports/exports";
import { readLatestRuleset, readReportLines } from "@/lib/exports/reports";
import { createClient } from "@/lib/supabase/server";
import { loadShellContext } from "@/lib/workspace/memberships";

export const metadata: Metadata = { title: "Exports · Nutrivo" };

// S-NV2-018 Exports (spec/screens.yaml; design: product/Nutrivo 2.0.dc.html, screen "exports"). I01 and O03 (T-1112):
// the Report of Check of the latest check of each product, market and language, and the full export. Every read is
// under the person's own session (RLS); the writes are app.request_report and app.request_export, and a download is a
// link Storage signs under the same session, so it never reaches another workspace's object. The full export is read
// only for an internal, unscoped admin (private.can_export), whose card it is. A failed read goes to the workspace
// error boundary; loading.tsx covers the wait.
export default async function Page({ params }: PageProps<"/w/[workspace]/exports">) {
  const { workspace } = await params;
  const supabase = await createClient();
  const context = await loadShellContext(supabase, workspace);
  if (context.kind !== "member") return null; // the workspace layout has already shown NoAccess
  const data = await Sentry.startSpan({ name: "exports.read", op: "db.read" }, async () => {
    // The export card's controls only for whom app.request_export accepts (private.can_export); the rest read a line.
    const exporter = context.current.role === "admin" && (await canExport(supabase, workspace));
    const [{ lines, total }, latest, ruleset] = await Promise.all([
      readReportLines(supabase, workspace),
      exporter ? readLatestExport(supabase, workspace) : Promise.resolve(null),
      readLatestRuleset(supabase),
    ]);
    return { lines, total, ruleset, fullExport: exporter ? exportState(latest, workspace) : null };
  });
  return (
    <Screen
      route="/w/[workspace]/exports"
      crumb="Exports"
      title="Reports of Check and the full export"
      aside={<RulesetChip version={data.ruleset} current />}
    >
      <Exports view={{ workspaceId: workspace, lines: data.lines, total: data.total, fullExport: data.fullExport }} />
    </Screen>
  );
}
