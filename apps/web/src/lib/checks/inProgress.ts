// Check in progress (S-CHK-001 to 006, D-33, T-1115; first built as S-NV2-024 in T-1111), D04. The check job (app.jobs,
// kind check) from queued to its terminal state, drawn as the design's four steps:
//   Label read · Panels and languages found · Markets and languages checked · Result.
// Everything comes from what the job and the extraction already hold, nothing is made up:
//   - the worker heartbeats `progress.checks` after every market × printed panel (worker handlers/check.py), over the
//     extraction run's panels and the job's markets in sorted order (engine/store.py), so the total is
//     markets × panels and a market is done once all its panels are;
//   - "Checked in n seconds" is the job's own `updated_at − created_at` (D-33): the worker sets `updated_at` when it
//     marks the job succeeded or failed (worker db.py);
//   - every app.checks row and its findings are written in one transaction at the end, so a failed run saved nothing.
// Naming the market-and-panel pair being checked needs a per-check event (a backend request): counts only until then.
import { RASTER_NO_PANELS } from "@/lib/artwork/describe";
import { describeCheckJob, type CheckJobView } from "./run";
import type { JobRow } from "@/lib/jobs/watch";

export type Counts = { checks: number; clear: number; action: number; notAssessed: number; again: boolean };

export type ProgressView =
  /** `checks` is how many market × panel checks the job has done so far (0 while queued). */
  | { kind: "queued"; retrying: boolean; checks: number }
  | { kind: "running"; checks: number }
  /** Finished with at least one result set Clear or Action needed. */
  | ({ kind: "done" } & Counts)
  /** Finished, and nothing could be assessed: every result set is Not assessed (or there was none). Never Clear. */
  | ({ kind: "withheld" } & Counts)
  /** `checks`: how far it got before it stopped. Nothing of it was saved. */
  | { kind: "failed"; reason: string; checks: number }
  /** Not terminal after the worker's lease (lib/jobs/watch.ts STALLED_AFTER_MS): said, never an endless spinner. */
  | { kind: "stalled"; checks: number }
  /** No row has been read yet and the read failed. */
  | { kind: "unreadable" };

const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.floor(v) : 0);

/** What the screen shows for the job as last read; `initial` is the row the server read, until the watcher has one. */
export function progressView(args: {
  row: JobRow | null;
  initial: JobRow;
  stalled: boolean;
  error: boolean;
}): ProgressView {
  const row = args.row ?? (args.error ? null : args.initial);
  if (!row) return { kind: "unreadable" };
  return fromJob(describeCheckJob(row), num(row.progress?.checks), args.stalled);
}

function fromJob(view: CheckJobView, checks: number, stalled: boolean): ProgressView {
  switch (view.phase) {
    case "done": {
      const counts = { checks: view.checks, clear: view.clear, action: view.action, notAssessed: view.notAssessed, again: view.again };
      return counts.clear + counts.action > 0 ? { kind: "done", ...counts } : { kind: "withheld", ...counts };
    }
    case "failed":
      return { kind: "failed", reason: view.reason, checks };
    case "waiting":
    case "queued":
      if (stalled) return { kind: "stalled", checks: 0 };
      // A queued retry still carries the last attempt's count; this attempt has done nothing yet.
      return { kind: "queued", retrying: view.phase === "queued" && view.retrying, checks: 0 };
    case "running":
      return stalled ? { kind: "stalled", checks } : { kind: "running", checks };
  }
}

/**
 * The finished view, held to the chips' own rule (MarketResult, read from the job's app.checks with Fix mode's rule): a
 * job the engine counted as done, whose every market reads Not assessed by that rule (clear only with nothing withheld
 * and a readable panel), is withheld, so its heading agrees with its chips and it stays for the person to read.
 */
export function settled(view: ProgressView, markets: MarketResult[] | null): ProgressView {
  if (view.kind !== "done" || !markets || markets.length === 0) return view;
  return markets.every((m) => m.state === "not_assessed") ? { ...view, kind: "withheld" } : view;
}

export const isTerminal = (v: ProgressView) => v.kind === "done" || v.kind === "withheld" || v.kind === "failed";

/**
 * The screen moves on to Fix mode (the label report) by itself only when it watched the check finish with results to
 * read: a job already finished when the page opened, a withheld one (whose reasons the person should read here first)
 * and a failed one stay, each with its one action.
 */
export function movesOn(openedTerminal: boolean, view: ProgressView): boolean {
  return !openedTerminal && view.kind === "done";
}

/** How long it took or has taken: "41 seconds", "2 minutes 5 seconds", "1 hour 3 minutes". */
export function elapsed(fromIso: string, nowMs: number): string {
  const from = Date.parse(fromIso);
  const total = Number.isFinite(from) ? Math.max(0, Math.floor((nowMs - from) / 1000)) : 0;
  return duration(total);
}

function duration(total: number): string {
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return m > 0 ? `${plural(h, "hour")} ${plural(m, "minute")}` : plural(h, "hour");
  if (m > 0) return s > 0 ? `${plural(m, "minute")} ${plural(s, "second")}` : plural(m, "minute");
  return plural(s, "second");
}

/** "Checked in n seconds", from the job's own timestamps (D-33); null when either is missing or unreadable. */
export function checkedIn(createdAt: string | null | undefined, updatedAt: string | null | undefined): string | null {
  const from = createdAt ? Date.parse(createdAt) : NaN;
  const to = updatedAt ? Date.parse(updatedAt) : NaN;
  if (!Number.isFinite(from) || !Number.isFinite(to)) return null;
  return `Checked in ${duration(Math.max(0, Math.round((to - from) / 1000)))}`;
}

/**
 * The screen header's title (T-314, staging QA 17 Dec 2026 item 6): it follows the design's frames (Check queued, Check
 * in progress, Check finished, Check failed) instead of staying on Check in progress once the job has ended. A withheld
 * check has finished too; the eyebrow and the chips say that nothing could be assessed.
 */
export function titleFor(view: ProgressView): string {
  switch (view.kind) {
    case "queued":
      return "Check queued";
    case "running":
    case "stalled":
    case "unreadable":
      return "Check in progress";
    case "done":
    case "withheld":
      return "Check finished";
    case "failed":
      return "Check failed";
  }
}

/** The header crumb per state. */
export function crumbFor(view: ProgressView): string {
  switch (view.kind) {
    case "queued":
      return "Check your label · queued";
    case "running":
    case "stalled":
    case "unreadable":
      return "Check your label · running";
    case "done":
      return "Check your label · checked";
    case "withheld":
      return "Check your label · withheld";
    case "failed":
      return "Check your label · not completed";
  }
}

// ── The steps (S-CHK) ────────────────────────────────────────────────────────────────────────────────────────────

/** spec/nfr.yaml check_completion_p95_s: past it a running check reads "slow" (S-CHK-003). */
export const SLOW_AFTER_S = 120;

export type StepState = "done" | "active" | "waiting" | "stopped";

/** What the job runs over: its markets (sorted, as the worker takes them) and the checked extraction's panels. */
export type CheckScope = {
  nodeIds: string[];
  panels: number;
  languages: string[];
  /** T-313: the checked artwork is an image (PNG, JPEG, HEIC, TIFF). Its one panel row stands for the whole image, so
   * `panels` still sizes the job's count, but no count of panels found is shown. */
  rasterFile?: boolean;
};

/** What the screen says for the panels the check runs over: a count, or none for an image file (T-313). */
export function panelsLine(scope: CheckScope): string {
  return scope.rasterFile ? RASTER_NO_PANELS : plural(scope.panels, "printed panel");
}

export type Segment = { nodeId: string; state: StepState };

export const totalChecks = (scope: CheckScope) => scope.nodeIds.length * scope.panels;

const done = (view: ProgressView, scope: CheckScope): number => {
  if (view.kind === "unreadable") return 0;
  const total = totalChecks(scope);
  return total > 0 ? Math.min(view.checks, total) : view.checks;
};

/** Whether a check still running has passed the p95 completion time since it was requested. */
export function isSlow(view: ProgressView, createdAt: string, nowMs: number | null): boolean {
  if (nowMs === null || (view.kind !== "running" && view.kind !== "stalled")) return false;
  const from = Date.parse(createdAt);
  return Number.isFinite(from) && nowMs - from > SLOW_AFTER_S * 1000;
}

/** One segment per market, from the job's live count: done once all its panels are, the next one active. */
export function segments(view: ProgressView, scope: CheckScope): Segment[] {
  const markets = [...scope.nodeIds].sort();
  const n = done(view, scope);
  const live = view.kind === "running" || view.kind === "stalled";
  return markets.map((nodeId, i) => {
    if (scope.panels <= 0 || view.kind === "queued" || view.kind === "unreadable") return { nodeId, state: "waiting" };
    if (n >= (i + 1) * scope.panels) return { nodeId, state: "done" };
    if (i === Math.floor(n / scope.panels)) {
      if (live) return { nodeId, state: "active" };
      if (view.kind === "failed") return { nodeId, state: "stopped" };
    }
    return { nodeId, state: "waiting" };
  });
}

export type StepKey = "read" | "panels" | "markets" | "result";
export type Step = { key: StepKey; name: string; state: StepState; detail: string };

/** The four steps of the design, each done, active, waiting or stopped. */
export function steps(view: ProgressView, scope: CheckScope, took: string | null): Step[] {
  const queued = view.kind === "queued" || view.kind === "unreadable";
  const pre: StepState = queued ? "waiting" : "done";
  // No panels read (the checked artwork has no finished extraction the page can read): not shown as done.
  const panelsState: StepState = queued || scope.panels === 0 ? "waiting" : "done";
  const total = totalChecks(scope);
  const n = done(view, scope);
  const finished = view.kind === "done" || view.kind === "withheld";
  const markets: StepState = queued ? "waiting" : finished ? "done" : view.kind === "failed" ? "stopped" : "active";
  return [
    { key: "read", name: "Label read", state: pre, detail: queued ? "" : "Read" },
    {
      key: "panels",
      name: "Panels and languages found",
      state: panelsState,
      detail:
        panelsState === "waiting"
          ? ""
          : scope.rasterFile
            ? RASTER_NO_PANELS
            : `${plural(scope.panels, "panel")} · ${plural(scope.languages.length, "language")}`,
    },
    { key: "markets", name: "Markets and languages checked", state: markets, detail: total > 0 ? `${n} of ${total}` : `${n}` },
    { key: "result", name: "Result", state: finished ? "done" : "waiting", detail: finished && took ? took : "" },
  ];
}

export type Copy = { eyebrow: string; headline: string; sub: string };

/** The status block's eyebrow, headline and line, as the design words each state. */
export function statusCopy(view: ProgressView, scope: CheckScope, opts: { slow: boolean; took: string | null; open: number | null }): Copy {
  const total = totalChecks(scope);
  const n = done(view, scope);
  const count = total > 0 ? `${n} of ${total} market and language check${total === 1 ? "" : "s"} done.` : `${plural(n, "market and language check")} done.`;
  switch (view.kind) {
    case "queued":
      return {
        eyebrow: view.retrying ? "Queued · trying again" : "Queued",
        headline: "Queued",
        sub: view.retrying ? "The last attempt stopped; the engine tries again shortly." : "Waiting for the engine to start this check.",
      };
    case "running":
      return opts.slow
        ? { eyebrow: "Running · slow", headline: "Still checking", sub: `This is taking longer than usual. ${count}` }
        : { eyebrow: "Running", headline: "Checking the label", sub: count };
    case "stalled":
      return { eyebrow: "Running · slow", headline: "Still checking", sub: `This is taking longer than usual. ${count}` };
    case "done": {
      const open = opts.open && opts.open > 0 ? ` ${plural(opts.open, "open item")} to fix.` : "";
      return { eyebrow: view.again ? `Finished · ${AGAIN}` : "Finished", headline: opts.took ?? "Checked", sub: `${count}${open}` };
    }
    case "withheld":
      // Withheld is always named, also when the same check was asked again (T-1111 review).
      return {
        eyebrow: view.again ? `Withheld · nothing could be assessed · ${AGAIN}` : "Withheld · nothing could be assessed",
        headline: opts.took ?? "Checked",
        sub: `${count} Nothing could be assessed, so no answer was given. Nothing is Clear.`,
      };
    case "failed":
      return { eyebrow: "Failed", headline: "Check failed", sub: "The engine stopped before the check finished." };
    case "unreadable":
      return { eyebrow: "Progress", headline: "Progress cannot be read just now", sub: "The check carries on whether or not this screen can read it." };
  }
}

/** A finished job returned again for the same request: the result is the earlier run's. */
const AGAIN = "already checked: this revision, ruleset and scope";

/** The failed alert's first line: how far it got, and that nothing of it was saved. */
export function stoppedLine(view: ProgressView, scope: CheckScope): string {
  const total = totalChecks(scope);
  const at = total > 0 ? `${done(view, scope)} of ${total}` : `${done(view, scope)}`;
  return `Market and language checks stopped at ${at}. No results were saved from this run.`;
}

// ── The finished chips: per market, from the job's own app.checks rows ──────────────────────────────────────────────

export type JobCheck = { nodeId: string; language: string | null; labelState: "clear" | "action" | "not_assessed"; open: number };

export type MarketResult = { nodeId: string; state: "clear" | "action" | "not_assessed"; open: number; actionLanguages: (string | null)[] };

/**
 * A market's label state over its panels: Action needed when any panel needs action, Not assessed when any panel was
 * not assessed, and Label clear only when every panel is clear (never Clear by default, CLAUDE.md 3).
 */
export function marketResults(checks: JobCheck[]): MarketResult[] {
  const by = new Map<string, JobCheck[]>();
  for (const c of checks) by.set(c.nodeId, [...(by.get(c.nodeId) ?? []), c]);
  return [...by.keys()].sort().map((nodeId) => {
    const rows = by.get(nodeId)!;
    const action = rows.filter((r) => r.labelState === "action");
    const state = action.length > 0 ? "action" : rows.some((r) => r.labelState !== "clear") || rows.length === 0 ? "not_assessed" : "clear";
    return { nodeId, state, open: action.reduce((n, r) => n + r.open, 0), actionLanguages: action.map((r) => r.language) };
  });
}

const regions = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });

/** A market's name: EU-DE reads Germany; any node that is not one country reads as its id. */
export function marketName(nodeId: string): string {
  const match = /^EU-([A-Z]{2})$/.exec(nodeId);
  if (!match) return nodeId;
  try {
    return regions.of(match[1]) ?? nodeId;
  } catch {
    return nodeId;
  }
}

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
