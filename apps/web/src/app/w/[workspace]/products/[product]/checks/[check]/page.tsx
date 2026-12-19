import * as Sentry from "@sentry/nextjs";
import { CheckInProgress } from "@/components/checks/CheckInProgress";
import { NoPermissionState } from "@/components/kit";
import { Screen } from "@/components/shell";
import { isUuid, readArtwork, readPanels, readProduct } from "@/lib/artwork/queries";
import { isRasterFile } from "@/lib/artwork/describe";
import type { JobRow, JobStatus } from "@/lib/jobs/watch";
import { createClient } from "@/lib/supabase/server";
import { ShellReadError } from "@/lib/workspace/memberships";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Check in progress · Nutrivo" };

type Db = Awaited<ReturnType<typeof createClient>>;

// Check in progress: S-CHK-001 to 006 (D-33, T-1115; design: product/Nutrivo Check in Progress*.dc.html), first built
// as S-NV2-024 in T-1111. D01, D04.
// [check] is the app.jobs id of the product's check job (issue 353, option b): RunCheck comes here after app.request_check.
// Everything is read under the person's session: a job of another workspace or product, or one about a market outside
// their scope (app.jobs read_scoped, T-409), is not returned, and reads the same as one that never existed. A read
// failure goes to the workspace error boundary, and loading.tsx covers the wait.
export default async function Page({ params }: PageProps<"/w/[workspace]/products/[product]/checks/[check]">) {
  const { workspace, product: productId, check } = await params;
  const db = await createClient();
  const data = await Sentry.startSpan({ name: "check_progress.read", op: "db.read" }, () => read(db, workspace, productId, check));
  if (!data) {
    return (
      <Screen route="/w/[workspace]/products/[product]/checks/[check]">
        <div className="max-w-[640px]" data-region="check-not-found">
          <NoPermissionState
            where="CHECK"
            title="This check is not one you can open"
            body="It may belong to another product or workspace, cover a market outside your scope, or the link may be wrong. Nothing about it is shown."
            aside="An admin of this workspace can change your market scope."
          />
        </div>
      </Screen>
    );
  }
  return <CheckInProgress workspaceId={workspace} productId={productId} {...data} />;
}

async function read(db: Db, workspaceId: string, productId: string, jobId: string) {
  if (!isUuid(jobId) || !isUuid(productId)) return null;
  const product = await readProduct(db, workspaceId, productId);
  if (!product) return null;
  const { data: job, error } = await db
    .schema("app")
    .from("jobs")
    .select("id, kind, status, progress, last_error, attempts, created_at, updated_at, node_ids, payload")
    .eq("id", jobId)
    .eq("kind", "check")
    .eq("product_id", product.id)
    .eq("workspace_id", workspaceId)
    .maybeSingle();
  if (error) throw new ShellReadError("check job", error);
  if (!job) return null;
  const payload = (job.payload ?? {}) as { artwork_version_id?: string; ruleset_version?: string; request_id?: string };
  const label = await checkedLabel(db, product.id, payload.artwork_version_id);
  return {
    product: product.name,
    artwork: label.artwork,
    // The worker takes the markets in sorted order (worker handlers/check.py), each against every panel.
    scope: { nodeIds: [...new Set(job.node_ids ?? [])].sort(), panels: label.panels, languages: label.languages, rasterFile: label.rasterFile },
    rulesetVersion: typeof payload.ruleset_version === "string" ? payload.ruleset_version : null,
    // private.enqueue stamps the request that queued the job; carried on so the watcher's events keep it (docs/17).
    requestId: typeof payload.request_id === "string" ? payload.request_id : null,
    initial: {
      id: job.id,
      status: job.status as JobStatus,
      progress: (job.progress ?? {}) as Record<string, unknown>,
      last_error: job.last_error,
      attempts: job.attempts,
      created_at: job.created_at,
      updated_at: job.updated_at,
    } satisfies JobRow & { created_at: string; updated_at: string },
  };
}

/**
 * The checked artwork and its extraction's panels: the job runs every market against every panel of the run (worker
 * engine/store.py), so their count makes the total; the languages found are those of the extracted panels.
 */
async function checkedLabel(db: Db, productId: string, artworkId: string | undefined) {
  const none = { artwork: null, panels: 0, languages: [] as string[], rasterFile: false };
  if (!artworkId) return none;
  const artwork = await readArtwork(db, productId, artworkId);
  if (!artwork) return none;
  const found = { ...none, artwork: { version: artwork.version, fileName: artwork.fileName }, rasterFile: isRasterFile(artwork.mimeType) };
  const run = artwork.run;
  // As the worker (engine/store.py): the latest run counts once it is no longer queued or running, whatever its outcome.
  if (!run || run.status === "queued" || run.status === "running") return found;
  const panels = await readPanels(db, run.id);
  const languages = [...new Set(panels.filter((p) => p.status === "extracted" && p.language).map((p) => p.language!))];
  return { ...found, panels: panels.length, languages };
}
