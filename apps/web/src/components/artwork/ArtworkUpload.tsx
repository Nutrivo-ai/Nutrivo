"use client";

import posthog from "posthog-js";
import * as Sentry from "@sentry/nextjs";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Button, ErrorState, LoadingState, NoPermissionState, cx } from "@/components/kit";
import { cardStatus, fileLine, showsUploadResult, unlocks, type UploadedResult } from "@/lib/artwork/describe";
import { useExtractJob, type JobView } from "@/lib/artwork/progress";
import { readArtworkVersionNumber, type ArtworkSummary } from "@/lib/artwork/queries";
import {
  ACCEPT_ATTR,
  RASTER_NOTICE,
  rejectionMessage,
  uploadArtwork,
  type RegisterFailure,
  type UploadStage,
} from "@/lib/artwork/upload";
import { retryExtraction, type RetryRefusal } from "@/lib/artwork/retry";
import { resolveRequestId } from "@/lib/observability/request-id";
import { createClient } from "@/lib/supabase/client";

const STAGE_LABEL: Record<UploadStage, string> = {
  checking: "Checking the file",
  hashing: "Fingerprinting the file",
  uploading: "Uploading",
  registering: "Registering the artwork",
};

// incident 655: once an extraction is done, the server's read is asked again this often, this many times in all, until it names
// the version just read; then the screen says it could not show the result (docs/18: bounded, and a visible end).
export const REFRESH_EVERY_MS = 4_000;
export const REFRESH_TRIES = 8;

const TONE: Record<string, string> = {
  clear: "text-clear",
  action: "text-action",
  blocked: "text-blocked",
  neutral: "text-n600",
};

type State =
  | { step: "idle" }
  | { step: "rejected"; message: string }
  | { step: "uploading"; stage: UploadStage; fileName: string }
  | { step: "failed"; failure: RegisterFailure }
  | { step: "extracting"; artworkVersionId: string; fileName: string };

/**
 * S-NV2-002 "1 · What you have": the Artwork card. Empty, it takes a file (drop or choose); then it shows the upload
 * stages, then extraction progress from app.jobs, then the extraction's result with a link to what ran per panel.
 */
export function ArtworkUpload({
  workspaceId,
  productId,
  latest,
}: {
  workspaceId: string;
  productId: string;
  latest: ArtworkSummary | null;
}) {
  const router = useRouter();
  const db = useMemo(() => createClient(), []);
  const input = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<State>(
    latest && !latest.run ? { step: "extracting", artworkVersionId: latest.id, fileName: latest.fileName ?? "" } : { step: "idle" },
  );
  const [dragging, setDragging] = useState(false);
  // Bumped by a retry or "Check again": the same job id is watched afresh (lib/jobs/watch.ts).
  const [generation, setGeneration] = useState(0);
  const [retry, setRetry] = useState<{ pending: boolean; refusal: RetryRefusal | null }>({ pending: false, refusal: null });
  const job = useExtractJob(db, state.step === "extracting" ? state.artworkVersionId : null, { generation });

  // incident 655: the card is drawn from the server's `latest`, which names the previous version until a refresh brings the new
  // one back. Each finished extraction (keyed by version and generation, so a retry's run counts too) refreshes the
  // page from an effect, then again until `latest` is this upload's result, and never draws the previous card meanwhile.
  const doneView = state.step === "extracting" && job.view.phase === "done" ? job.view : null;
  const doneId = doneView && state.step === "extracting" ? state.artworkVersionId : null;
  const doneKey = doneId ? `${doneId}:${generation}` : null;
  const [refresh, setRefresh] = useState<{ key: string; tries: number } | null>(null);
  const [versionOf, setVersionOf] = useState<{ id: string; version: number | null } | null>(null);
  const uploaded: UploadedResult | null =
    doneView && doneId
      ? { id: doneId, runId: doneView.runId, version: versionOf?.id === doneId ? versionOf.version : null }
      : null;
  const fresh = uploaded !== null && showsUploadResult(latest, uploaded);
  // The effect below makes the first refresh as soon as a key is done, so a key with no record yet has had one try.
  const tries = !doneKey ? 0 : refresh?.key === doneKey ? refresh.tries : 1;
  const awaiting = uploaded !== null && !fresh;
  const gaveUp = awaiting && tries > REFRESH_TRIES;

  useEffect(() => {
    if (!doneKey || !doneId) return;
    router.refresh();
    let live = true;
    // Its version number: an earlier version's file again (D01.must.4) is not waited for as if it were new.
    readArtworkVersionNumber(db, productId, doneId).then(
      (version) => live && setVersionOf({ id: doneId, version }),
      (error: unknown) => {
        Sentry.captureException(error, { tags: { artwork_version_id: doneId } });
        if (live) setVersionOf({ id: doneId, version: null });
      },
    );
    return () => {
      live = false;
    };
  }, [doneKey, doneId, db, productId, router]);

  useEffect(() => {
    if (!awaiting || !doneKey || tries === 0 || tries > REFRESH_TRIES) return;
    const timer = setTimeout(() => {
      if (tries < REFRESH_TRIES) router.refresh();
      setRefresh({ key: doneKey, tries: tries + 1 });
    }, REFRESH_EVERY_MS);
    return () => clearTimeout(timer);
  }, [awaiting, doneKey, tries, router]);

  useEffect(() => {
    // docs/17: the server read stayed stale for every try, which is what incident 655 saw on staging. Ids only.
    if (gaveUp && doneId) Sentry.captureMessage("artwork result not shown", { level: "warning", tags: { artwork_version_id: doneId } });
  }, [gaveUp, doneId]);

  async function start(file: File) {
    setState({ step: "uploading", stage: "checking", fileName: file.name });
    setRetry({ pending: false, refusal: null });
    const requestId = resolveRequestId(null);
    const result = await Sentry.startSpan({ name: "artwork.upload", op: "upload", attributes: { request_id: requestId } }, () =>
      uploadArtwork(db, { workspaceId, productId, file, requestId }, (stage) =>
        setState({ step: "uploading", stage, fileName: file.name }),
      ),
    );
    if (input.current) input.current.value = "";
    if (!result.ok) {
      if (result.stage === "checking") setState({ step: "rejected", message: rejectionMessage(result.rejection) });
      else {
        if (result.failure.code === "unknown") Sentry.captureMessage("artwork upload failed", { tags: { stage: result.stage, request_id: requestId } });
        setState({ step: "failed", failure: result.failure });
      }
      return;
    }
    if (posthog.__loaded) posthog.capture("artwork_uploaded", { artwork_version_id: result.artworkVersionId, kind: result.kind });
    setState({ step: "extracting", artworkVersionId: result.artworkVersionId, fileName: file.name });
  }

  async function retryFailed(artworkVersionId: string) {
    if (retry.pending) return;
    setRetry({ pending: true, refusal: null });
    const requestId = resolveRequestId(null);
    const result = await Sentry.startSpan(
      { name: "artwork.retry_extraction", op: "rpc", attributes: { request_id: requestId } },
      () => retryExtraction(db, artworkVersionId, requestId),
    );
    if (!result.ok) {
      if (result.refusal.code === "unknown") Sentry.captureMessage("extraction retry failed", { tags: { request_id: requestId } });
      setRetry({ pending: false, refusal: result.refusal });
      return;
    }
    if (posthog.__loaded) posthog.capture("extraction_retried", { artwork_version_id: artworkVersionId });
    setRetry({ pending: false, refusal: null });
    setGeneration((g) => g + 1);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !busy) void start(file);
  }

  const done = doneView !== null;
  const busy =
    state.step === "uploading" ||
    (state.step === "extracting" && job.view.phase !== "done" && job.view.phase !== "failed") ||
    (awaiting && !gaveUp);
  const showLatest = latest?.run && (state.step === "idle" || fresh);
  const choose = () => input.current?.click();

  return (
    <div className="flex flex-col gap-[10px]" data-artwork-upload>
      {showLatest ? <ArtworkCard art={latest} workspaceId={workspaceId} productId={productId} /> : null}

      {state.step === "extracting" && !done ? (
        <ExtractionProgress
          view={job.view}
          error={job.error}
          stalled={job.stalled}
          fileName={state.fileName}
          retry={retry}
          onRetry={() => void retryFailed(state.artworkVersionId)}
          onCheckAgain={() => setGeneration((g) => g + 1)}
        />
      ) : null}

      {state.step === "extracting" && awaiting ? <ResultPending fileName={state.fileName} gaveUp={gaveUp} /> : null}

      {state.step === "uploading" ? (
        <LoadingState label={`${STAGE_LABEL[state.stage]} · ${state.fileName}`}>
          Nothing is counted until the artwork is registered. Leaving this screen before then stops the upload.
        </LoadingState>
      ) : null}

      {state.step === "rejected" ? (
        <ErrorState
          where="ARTWORK · NOT UPLOADED"
          title="This file was not uploaded"
          body={state.message}
          action={{ label: "Choose another file", onClick: choose, variant: "primary" }}
        />
      ) : null}

      {state.step === "failed" ? (
        state.failure.code === "42501" ? (
          <NoPermissionState where="ARTWORK" title={state.failure.title} body={state.failure.body} aside="An admin can change your role." />
        ) : (
          <ErrorState
            where={`ARTWORK · ${state.failure.code}`}
            title={state.failure.title}
            body={state.failure.body}
            action={
              state.failure.code === "P0032"
                ? { label: "See plans", href: `/w/${workspaceId}/billing/plans`, variant: "primary" }
                : state.failure.code === "P0036"
                  ? { label: "Open billing", href: `/w/${workspaceId}/settings/billing`, variant: "primary" }
                  : { label: "Try again", onClick: choose, variant: "primary" }
            }
          />
        )
      ) : null}

      {!busy ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          data-dropzone
          className={cx(
            "border border-dashed py-[13px] px-[14px]",
            dragging ? "border-accent bg-accent-100" : "border-n400 bg-paper",
          )}
        >
          <div className="flex items-baseline gap-[10px]">
            <span className="flex-1 font-medium">{latest ? "Replace the artwork" : "Artwork"}</span>
            {latest ? null : (
              <span className="font-mono text-[10px] tracking-[0.08em] uppercase text-n600">Not uploaded</span>
            )}
          </div>
          <p className="mt-[5px] mb-0 font-mono text-[11px] text-n600">PDF, AI, PNG, JPEG, HEIC or TIFF · up to 50 MB</p>
          <p className="mt-[6px] mb-0 text-[12.5px] leading-[1.45] text-n700">
            {latest
              ? "A new file becomes the next version. Replacing the file costs nothing, and re-checks are unlimited."
              : "Drop the print PDF here, or choose it. Every printed language panel is read from the file itself."}
          </p>
          {/* T-313: said before a file is chosen. No design draws this line, so it takes the hint style above. */}
          <p className="mt-[6px] mb-0 text-[12.5px] leading-[1.45] text-n700" data-raster-notice>
            {RASTER_NOTICE}
          </p>
          <div className="mt-[10px]">
            <Button variant={latest || state.step === "rejected" || state.step === "failed" ? "secondary" : "primary"} onClick={choose}>
              {latest ? "Upload a new version" : "Choose a file"}
            </Button>
          </div>
          <input
            ref={input}
            type="file"
            accept={ACCEPT_ATTR}
            className="sr-only"
            tabIndex={-1}
            aria-label="Artwork file"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void start(file);
            }}
          />
        </div>
      ) : null}
    </div>
  );
}

export function ArtworkCard({ art, workspaceId, productId }: { art: ArtworkSummary; workspaceId: string; productId: string }) {
  const status = cardStatus(art.run);
  // The card is drawn as S-NV2-002 draws it; the link to S-NV2-025 sits under it, outside the compared region.
  return (
    <>
      <div className="border border-solid border-rule py-[13px] px-[14px]" data-artwork-card={art.run?.status ?? "reading"}>
        <div className="flex items-baseline gap-[10px]">
          <span className="flex-1 font-medium">Artwork</span>
          <span className={cx("font-mono text-[10px] tracking-[0.08em] uppercase", TONE[status.tone])}>{status.label}</span>
        </div>
        <p className="mt-[5px] mb-0 font-mono text-[11px] text-n600 break-words">{fileLine(art)}</p>
        <p className="mt-[6px] mb-0 text-[12.5px] leading-[1.45] text-n700">{unlocks(art)}</p>
      </div>
      {art.run ? (
        <p className="m-0 font-mono text-[10.5px]">
          <a href={`/w/${workspaceId}/products/${productId}/artwork/${art.id}`} className="kit-transition">
            What ran, per panel →
          </a>
        </p>
      ) : null}
    </>
  );
}

/**
 * incident 655: an extraction is done but the page's read does not show its result yet. No design draws these two states, so
 * they take the kit's loading and error states; the error never promises that reading again shows this very file,
 * because the product's newest artwork is what the page shows.
 */
export function ResultPending({ fileName, gaveUp, onReadAgain }: { fileName: string; gaveUp: boolean; onReadAgain?: () => void }) {
  return gaveUp ? (
    <ErrorState
      where="ARTWORK · NOT SHOWN"
      title="The result could not be shown"
      body={`${fileName} was read, and nothing is lost or counted twice, but this screen could not load the result. Reading the page again shows the product's current artwork.`}
      action={{ label: "Read the page again", onClick: onReadAgain ?? (() => window.location.reload()), variant: "primary" }}
    />
  ) : (
    <LoadingState label={`Showing the result · ${fileName}`}>The file has been read. Its result appears here in a moment.</LoadingState>
  );
}

function ExtractionProgress({
  view,
  error,
  stalled,
  fileName,
  retry,
  onRetry,
  onCheckAgain,
}: {
  view: JobView;
  error: boolean;
  stalled: boolean;
  fileName: string;
  retry: { pending: boolean; refusal: RetryRefusal | null };
  onRetry: () => void;
  onCheckAgain: () => void;
}) {
  if (retry.pending) return <LoadingState label={`Queuing the extraction again · ${fileName}`} />;
  if (retry.refusal) {
    return retry.refusal.code === "42501" ? (
      <NoPermissionState where="ARTWORK · EXTRACTION" title={retry.refusal.title} body={retry.refusal.body} aside="An admin can change your role." />
    ) : (
      <ErrorState
        where={`ARTWORK · EXTRACTION · ${retry.refusal.code}`}
        title={retry.refusal.title}
        body={retry.refusal.body}
        action={{ label: "Retry extraction", onClick: onRetry, variant: "primary" }}
      />
    );
  }
  if (view.phase === "failed") {
    return (
      <ErrorState
        where="ARTWORK · EXTRACTION"
        title="This artwork could not be read"
        body={view.reason}
        action={{ label: "Retry extraction", onClick: onRetry, variant: "primary" }}
      />
    );
  }
  // docs/18: a job that is still not finished after the worker's lease is a visible state, never an endless spinner.
  if (stalled) {
    return (
      <ErrorState
        where="ARTWORK · EXTRACTION"
        title="This is taking longer than usual"
        body={`${fileName} is still waiting to be read. Nothing is lost and nothing was counted twice; the worker picks it up again on its own, and leaving this screen does not stop it.`}
        action={{ label: "Check again", onClick: onCheckAgain, variant: "secondary" }}
      />
    );
  }
  const label =
    view.phase === "running"
      ? view.label
      : view.phase === "queued" && view.retrying
        ? "Waiting to try again"
        : "Queued for extraction";
  return (
    <LoadingState label={`${label} · ${fileName}`}>
      {error
        ? "Progress cannot be read just now; extraction carries on, and this card updates when it can."
        : "Leaving this screen does not stop it. Panels and languages appear here when it finishes."}
    </LoadingState>
  );
}
