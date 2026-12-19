"use client";

import * as Sentry from "@sentry/nextjs";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { ButtonLink, ErrorState, StateGlyph } from "@/components/kit";
import { Screen } from "@/components/shell";
import { languageName } from "@/lib/artwork/describe";
import {
  checkedIn,
  crumbFor,
  titleFor,
  elapsed,
  isSlow,
  isTerminal,
  marketName,
  marketResults,
  movesOn,
  progressView,
  segments,
  settled,
  statusCopy,
  steps,
  stoppedLine,
  SLOW_AFTER_S,
  type CheckScope,
  type MarketResult,
  type ProgressView,
  type StepState,
} from "@/lib/checks/inProgress";
import { useCheckJob } from "@/lib/checks/progress";
import { readJobChecks } from "@/lib/checks/results";
import type { JobRow } from "@/lib/jobs/watch";
import { tileLabel } from "@/lib/report/model";
import { createClient } from "@/lib/supabase/client";

export const ROUTE = "/w/[workspace]/products/[product]/checks/[check]";

/** How long the finished state shows before the screen moves on to Fix mode (straight there under reduced motion). */
export const MOVE_ON_MS = 1_500;

export type CheckInProgressProps = {
  workspaceId: string;
  productId: string;
  product: string;
  /** The checked artwork, as the label being checked; null when the job names none the person can read. */
  artwork: { version: number; fileName: string | null } | null;
  scope: CheckScope;
  rulesetVersion: string | null;
  /** The request_id private.enqueue stamped in the job's payload, so Sentry events carry it end to end (docs/17). */
  requestId: string | null;
  /** The job as the server read it under RLS; the watcher keeps it current over Realtime. */
  initial: JobRow & { created_at: string; updated_at: string };
};

type Results = { status: "loading" } | { status: "ok"; markets: MarketResult[] } | { status: "error" };

/**
 * S-CHK-001 to 006 (D-33): one check job (app.jobs, kind check) from queued to its terminal state as the design's four
 * steps, read under RLS and kept current over Realtime (lib/jobs/watch.ts), then on to Fix mode (the label report).
 */
export function CheckInProgress(props: CheckInProgressProps) {
  const db = useMemo(() => createClient(), []);
  const router = useRouter();
  const [generation, setGeneration] = useState(0);
  const job = useCheckJob(db, props.initial.id, { generation, requestId: props.requestId ?? undefined });
  const raw = progressView({ row: job.row, initial: props.initial, stalled: job.stalled, error: job.error });
  const [openedTerminal] = useState(() => isTerminal(progressView({ row: null, initial: props.initial, stalled: false, error: false })));
  const rawFinished = raw.kind === "done" || raw.kind === "withheld";
  const results = useJobResults(db, props.initial.id, rawFinished, props.requestId);
  // Done or withheld by the chips' own rule, once they are read (lib/checks/inProgress.ts settled).
  const view = settled(raw, results.status === "ok" ? results.markets : null);
  // Until the results are read, the screen still shows the check as running, so neither Finished nor Withheld is ever
  // shown (or announced) and then taken back.
  const settling = rawFinished && results.status === "loading";
  const shown: ProgressView = settling && rawFinished ? { kind: "running", checks: raw.checks } : view;
  const terminal = isTerminal(view);
  const now = useNow(!terminal);
  const reduced = useReducedMotion();
  const createdAt = job.row?.created_at ?? props.initial.created_at;
  const updatedAt = job.row?.updated_at ?? props.initial.updated_at;
  const report = `/w/${props.workspaceId}/products/${props.productId}/report`;
  // On to Fix mode only once the results are read and agree that there is something to fix or keep.
  const moving = movesOn(openedTerminal, view) && results.status === "ok";

  useEffect(() => {
    if (!moving) return;
    const t = setTimeout(() => router.push(report), reduced ? 0 : MOVE_ON_MS);
    return () => clearTimeout(t);
  }, [moving, reduced, report, router]);

  useEffect(() => {
    if (view.kind === "stalled") Sentry.captureMessage("check job not terminal after the lease", { level: "warning", tags: { area: "check", job_id: props.initial.id, request_id: props.requestId ?? "none" } });
  }, [view.kind, props.initial.id, props.requestId]);

  const took = terminal && view.kind !== "failed" ? checkedIn(createdAt, updatedAt) : null;
  return (
    // The title follows what the screen shows: never Finished while the results are still read (settling).
    <Screen route={ROUTE} title={titleFor(shown)} crumb={crumbFor(view)} aside={props.rulesetVersion ? <RulesetPin version={props.rulesetVersion} /> : undefined}>
      <CheckProgressView
        workspaceId={props.workspaceId}
        productId={props.productId}
        product={props.product}
        artwork={props.artwork}
        scope={props.scope}
        jobId={props.initial.id}
        view={shown}
        slow={isSlow(view, createdAt, now)}
        took={took}
        // No stamp while the results are read: the screen still shows the check as running, so "finished" would contradict it.
        stamp={now === null || settling ? null : stampFor(view, createdAt, updatedAt, now)}
        results={results.status === "ok" ? results.markets : null}
        resultsUnreadable={results.status === "error"}
        settling={settling}
        moving={moving}
        report={report}
        onCheckAgain={() => setGeneration((g) => g + 1)}
      />
    </Screen>
  );
}

/** The clock for the elapsed time: started after mount (no server/client mismatch) and stopped once terminal. */
function useNow(ticking: boolean): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const every = ticking ? setInterval(tick, 1_000) : undefined;
    return () => {
      clearTimeout(first);
      if (every) clearInterval(every);
    };
  }, [ticking]);
  return now;
}

const REDUCED = "(prefers-reduced-motion: reduce)";

/** Whether the person asked for reduced motion; false on the server. */
function useReducedMotion(): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const query = window.matchMedia?.(REDUCED);
      query?.addEventListener("change", onChange);
      return () => query?.removeEventListener("change", onChange);
    },
    () => window.matchMedia?.(REDUCED).matches ?? false,
    () => false,
  );
}

/** The waits before the second and third read of a finished job's results. */
export const RESULT_RETRIES_MS = [1_000, 3_000];

/**
 * A bounded retry (docs/18): `read` is tried once, then once after each wait in `waits`, while `live()` holds; the last
 * error is thrown. `schedule` runs a callback after a delay and returns a way to cancel it (setTimeout in the app).
 */
export function readWithRetries<T>(
  read: () => Promise<T>,
  waits: number[],
  live: () => boolean,
  schedule: (fn: () => void, ms: number) => () => void,
): { result: Promise<T>; cancel: () => void } {
  let cancel = () => {};
  const result = new Promise<T>((resolve, reject) => {
    const attempt = (n: number) =>
      read().then(resolve, (error) => {
        if (!live() || n >= waits.length) return reject(error);
        cancel = schedule(() => attempt(n + 1), waits[n]);
      });
    attempt(0);
  });
  return { result, cancel: () => cancel() };
}

/** The finished job's own app.checks rows, read once it has finished (they are written in one transaction at the end). */
function useJobResults(db: ReturnType<typeof createClient>, jobId: string, finished: boolean, requestId: string | null): Results {
  const [results, setResults] = useState<Results>({ status: "loading" });
  useEffect(() => {
    if (!finished) return;
    let live = true;
    // Three reads, 1 s then 3 s apart; then the error is said, and Fix mode has the results.
    const { result, cancel } = readWithRetries(() => readJobChecks(db, jobId), RESULT_RETRIES_MS, () => live, (fn, ms) => {
      const t = setTimeout(fn, ms);
      return () => clearTimeout(t);
    });
    result.then(
      (checks) => live && setResults({ status: "ok", markets: marketResults(checks) }),
      (error) => {
        if (!live) return;
        Sentry.captureException(error, { tags: { area: "check", job_id: jobId, request_id: requestId ?? "none" } });
        setResults({ status: "error" });
      },
    );
    return () => {
      live = false;
      cancel();
    };
  }, [db, jobId, finished, requestId]);
  return results;
}

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const at = (iso: string) => {
  const t = Date.parse(iso);
  return Number.isFinite(t) ? clock.format(t) : "an unknown time";
};

/** The design's stamp line, from the job's own timestamps; elapsed while it is not finished. */
export function stampFor(view: ProgressView, createdAt: string, updatedAt: string, now: number): string {
  switch (view.kind) {
    case "queued":
      return `Queued at ${at(createdAt)} · ${elapsed(createdAt, now)} elapsed`;
    case "running":
    case "stalled":
    case "unreadable": {
      const slow = isSlow(view, createdAt, now) ? ` · slow after ${elapsed(createdAt, Date.parse(createdAt) + SLOW_AFTER_S * 1000)}` : "";
      return `Requested ${at(createdAt)} · ${elapsed(createdAt, now)} elapsed${slow}`;
    }
    case "done":
    case "withheld":
      return `Requested ${at(createdAt)} · finished ${at(updatedAt)}`;
    case "failed":
      return `Requested ${at(createdAt)} · failed ${at(updatedAt)}`;
  }
}

function RulesetPin({ version }: { version: string }) {
  return (
    <span data-ruleset className="font-mono text-[10.5px] tracking-[0.04em] text-n700 border border-rule py-[6px] px-[9px]">
      RULESET {version} · pinned
    </span>
  );
}

const mono = "font-mono tracking-[0.04em]";

/** The screen without its data plumbing, so every state renders in a unit test. */
export function CheckProgressView({
  workspaceId,
  productId,
  product,
  artwork,
  scope,
  jobId,
  view,
  slow,
  took,
  stamp,
  results,
  resultsUnreadable = false,
  settling = false,
  moving,
  report,
  onCheckAgain,
}: {
  workspaceId: string;
  productId: string;
  product: string;
  artwork: CheckInProgressProps["artwork"];
  scope: CheckScope;
  jobId: string;
  view: ProgressView;
  slow: boolean;
  /** "Checked in n seconds", from the job's timestamps, once it has finished. */
  took: string | null;
  stamp: string | null;
  results: MarketResult[] | null;
  resultsUnreadable?: boolean;
  /** Finished, with its results not read yet: the heading may still turn from Finished to Withheld (lib/checks/inProgress.ts settled). */
  settling?: boolean;
  moving: boolean;
  report: string;
  onCheckAgain: () => void;
}) {
  const productHref = `/w/${workspaceId}/products/${productId}`;
  const open = results ? results.reduce((n, r) => n + r.open, 0) : null;
  const copy = statusCopy(view, scope, { slow, took, open });
  const finished = view.kind === "done" || view.kind === "withheld";
  const list = steps(view, scope, took);
  const marketSegments = segments(view, scope);
  return (
    <div data-region="check-progress" data-progress={view.kind} data-slow={slow ? "true" : undefined} className="flex flex-wrap gap-[40px] items-start">
      <aside aria-label="Label being checked" className="hidden md:flex flex-[1_1_300px] max-w-[340px] flex-col gap-[12px]">
        <div
          data-label-artwork
          className="aspect-[3/4] border border-dashed border-rule rounded-control bg-panel flex flex-col items-center justify-center gap-[6px] p-[16px] text-center font-mono text-[12px] text-n600"
        >
          {artwork ? (
            <>
              <span>Artwork v{artwork.version}</span>
              {artwork.fileName ? <span className="break-all">{artwork.fileName}</span> : null}
            </>
          ) : (
            <span>The checked artwork</span>
          )}
        </div>
        <span className="text-[17px] font-semibold">{product}</span>
        <span className={`${mono} text-[12px] text-n600`}>
          {plural(scope.nodeIds.length, "market")} · {plural(scope.panels, "printed panel")}
        </span>
      </aside>

      <section aria-labelledby="chk-h" className="flex-[999_1_560px] min-w-0 max-w-[820px] flex flex-col gap-[16px] md:gap-[24px]">
        <div
          role="status"
          aria-live="polite"
          // Held from screen readers until the results are read, so a job that settles as withheld is never announced as Finished first.
          aria-busy={settling || undefined}
          data-check-status
          data-check-terminal={finished ? view.kind : undefined}
          className="flex flex-col gap-[6px] md:gap-[8px]"
        >
          <span className={`${mono} text-[11px] md:text-[12px] text-n600 uppercase tracking-[0.08em]`}>Label check · {copy.eyebrow}</span>
          <h2 id="chk-h" className="m-0 text-[24px] md:text-[30px] leading-[1.2] font-semibold tracking-normal md:tracking-[-0.015em]">
            {copy.headline}
          </h2>
          <p className="m-0 text-[15px] md:text-[16px] leading-[1.5] text-n600">{copy.sub}</p>
        </div>

        {slow || view.kind === "stalled" ? (
          <div data-slow-note className="border border-rule rounded-control bg-panel py-[14px] px-[18px] flex flex-wrap gap-[8px_16px] items-center justify-between">
            <span className="text-[14px]">The check keeps running if you leave this page. Its result will be on the product.</span>
            <a href={productHref} className="text-[14px] font-medium">
              Back to product
            </a>
          </div>
        ) : null}

        {view.kind === "stalled" ? (
          <ErrorState
            where="CHECK · STILL RUNNING"
            title="This is taking longer than usual"
            body="The check has not finished yet. Nothing is lost and nothing was counted; the worker picks it up again on its own, and leaving this screen does not stop it."
            action={{ label: "Check again", onClick: onCheckAgain }}
          />
        ) : null}

        {view.kind === "unreadable" ? (
          <ErrorState
            where="CHECK · PROGRESS"
            title="Progress cannot be read just now"
            body="The check carries on whether or not this screen can read it. Nothing was counted."
            action={{ label: "Check again", onClick: onCheckAgain }}
          />
        ) : null}

        {view.kind === "failed" ? (
          <div role="alert" data-check-failed className="border border-rule rounded-control p-[18px] flex flex-col gap-[12px]">
            <span className="text-[15px]">{stoppedLine(view, scope)}</span>
            <span className={`${mono} text-[12px] text-n600`}>
              {view.reason} · Error reference {jobId}
            </span>
            {/* No Retry check: app.request_check returns this same failed job until the artwork, ruleset, classification,
                markets or formula change, so a button here could not start a new check (issue 369, PR 413). */}
            <p data-check-again className="m-0 text-[13.5px] leading-[1.5] text-n700">
              A new check starts when the label or its scope changes: upload a new revision or change the markets on the product.
            </p>
            <a href={productHref} className="self-start min-h-[44px] inline-flex items-center text-[14px] font-medium px-[8px] -mx-[8px]">
              Back to product
            </a>
          </div>
        ) : null}

        <ol aria-label="Check steps" className="list-none m-0 p-0 border border-rule rounded-control">
          {list.map((s) => (
            <li key={s.key} data-step={s.key} data-state={s.state} className="flex gap-[12px] md:gap-[14px] p-[14px] md:py-[18px] md:px-[20px] border-t border-rule">
              <span className="flex-[0_0_20px] md:flex-[0_0_22px] pt-[1px]">
                <StepGlyph state={s.state} />
              </span>
              <div className="flex-1 min-w-0 flex flex-col gap-[6px]">
                <div className="flex flex-wrap justify-between gap-[8px]">
                  <span className={`text-[14px] md:text-[15px] font-semibold ${s.state === "waiting" ? "text-n600" : "text-ink"}`}>{s.name}</span>
                  <span data-step-detail className={`${mono} text-[12px] md:text-[13px] whitespace-nowrap ${s.state === "waiting" ? "text-n600" : "text-ink"}`}>
                    {s.detail}
                  </span>
                </div>

                {s.key === "panels" && s.state === "done" && scope.languages.length > 0 ? (
                  <span data-languages className="text-[13px] text-n600">
                    {scope.languages.map((l) => languageName(l)).join(" · ")}
                  </span>
                ) : null}

                {s.key === "markets" && marketSegments.length > 0 ? (
                  <>
                    <div aria-hidden="true" className="grid gap-[3px] md:gap-[4px] mt-[4px]" style={{ gridTemplateColumns: `repeat(${marketSegments.length}, minmax(0, 1fr))` }}>
                      {marketSegments.map((m) => (
                        <div key={m.nodeId} data-segment={m.state} className={`h-[6px] rounded-[3px] ${SEGMENT[m.state]}`} />
                      ))}
                    </div>
                    <ul data-markets className="hidden md:flex list-none mt-[6px] mb-0 p-0 flex-col gap-[6px]">
                      {marketSegments.map((m) => (
                        <li key={m.nodeId} data-market={m.nodeId} className="flex justify-between text-[14px]">
                          <span>{marketName(m.nodeId)}</span>
                          <span className={`${mono} text-[12px] ${m.state === "waiting" ? "text-n600" : "text-ink"}`}>{MARKET_STATUS[m.state]}</span>
                        </li>
                      ))}
                    </ul>
                    <span className={`${mono} hidden md:inline text-[11px] text-n600`}>
                      Each market is checked against every printed panel; the job reports how many are done.
                    </span>
                  </>
                ) : null}

                {s.key === "result" && finished ? <Chips results={results} unreadable={resultsUnreadable} /> : null}
              </div>
            </li>
          ))}
        </ol>

        {finished ? (
          <div className="flex flex-wrap items-center gap-[12px]">
            <ButtonLink href={report} variant="primary" size="md" className="min-h-[44px] inline-flex items-center max-md:w-full max-md:justify-center">
              Open Fix mode
            </ButtonLink>
            {moving ? (
              <span data-moving-on className="text-[14px] text-n600 max-md:w-full max-md:text-center">
                Opening Fix mode…
              </span>
            ) : null}
          </div>
        ) : null}

        {stamp ? (
          <span data-stamp className={`${mono} text-[11px] md:text-[12px] text-n600`}>
            {stamp}
          </span>
        ) : null}
      </section>
    </div>
  );
}

const SEGMENT: Record<StepState, string> = {
  done: "bg-ink",
  active: "bg-accent chk-live",
  waiting: "bg-rule",
  stopped: "bg-n500",
};

const MARKET_STATUS: Record<StepState, string> = { done: "Checked", active: "Checking", waiting: "Waiting", stopped: "Stopped" };

/** The step's mark, as the design draws it; the active one pulses only when motion is allowed (globals.css). */
function StepGlyph({ state }: { state: StepState }) {
  const common = { width: 20, height: 20, viewBox: "0 0 16 16", role: "img" as const, "data-step-glyph": state };
  switch (state) {
    case "done":
      return (
        <svg {...common} aria-label="Done" fill="none" stroke="currentColor" strokeWidth={1.6} className="text-ink">
          <circle cx="8" cy="8" r="6.5" />
          <path d="M5 8.2l2 2 4-4.2" />
        </svg>
      );
    case "active":
      return (
        <svg {...common} aria-label="In progress" className="text-accent chk-live">
          <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth={1.6} />
          <circle cx="8" cy="8" r="3" fill="currentColor" />
        </svg>
      );
    case "waiting":
      return (
        <svg {...common} aria-label="Waiting" fill="none" stroke="currentColor" strokeWidth={1.4} strokeDasharray="2 2" className="text-n600">
          <circle cx="8" cy="8" r="6.5" />
        </svg>
      );
    case "stopped":
      return (
        <svg {...common} aria-label="Stopped" fill="none" stroke="currentColor" strokeWidth={1.6} className="text-ink">
          <circle cx="8" cy="8" r="6.5" />
          <path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8" />
        </svg>
      );
  }
}

/** The result per market from the job's own checks, each chip with its glyph and name (never colour alone). */
function Chips({ results, unreadable }: { results: MarketResult[] | null; unreadable: boolean }) {
  if (unreadable) {
    return <span className="text-[13px] text-n600">The results per market cannot be read just now; Fix mode has them.</span>;
  }
  if (!results) return null;
  if (results.length === 0) {
    return <span className="text-[13px] text-n600">No result set was written, so nothing was assessed. Nothing is Clear.</span>;
  }
  const action = results.filter((r) => r.state === "action");
  const clear = results.filter((r) => r.state === "clear");
  const na = results.filter((r) => r.state === "not_assessed");
  const chips = [
    action.length > 0 && {
      state: "action" as const,
      text: `${tileLabel("action")} · ${action.reduce((n, r) => n + r.open, 0)} open · ${action.map(pairsOf).join(", ")}`,
      tone: "bg-action-bg text-action",
    },
    clear.length > 0 && { state: "clear" as const, text: `${tileLabel("clear")} · ${clear.map((r) => marketName(r.nodeId)).join(", ")}`, tone: "bg-clear-bg text-clear" },
    na.length > 0 && { state: "not_assessed" as const, text: `${tileLabel("not_assessed")} · ${na.map((r) => marketName(r.nodeId)).join(", ")}`, tone: "bg-na-bg text-na" },
  ].filter(Boolean) as { state: "action" | "clear" | "not_assessed"; text: string; tone: string }[];
  return (
    <ul data-chips className="list-none m-0 mt-[2px] p-0 flex flex-wrap gap-[6px] md:gap-[8px] text-[13px]">
      {chips.map((c) => (
        <li key={c.state} data-chip={c.state} className={`inline-flex items-center gap-[6px] py-[3px] px-[9px] rounded-control font-semibold ${c.tone}`}>
          <StateGlyph state={c.state} size="sm" />
          {c.text}
        </li>
      ))}
    </ul>
  );
}

/** "Germany (German)" for each panel that needs action in a market. */
function pairsOf(r: MarketResult): string {
  const languages = [...new Set(r.actionLanguages.map((l) => (l ? languageName(l) : null)).filter(Boolean))];
  return languages.length > 0 ? `${marketName(r.nodeId)} (${languages.join(", ")})` : marketName(r.nodeId);
}

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
