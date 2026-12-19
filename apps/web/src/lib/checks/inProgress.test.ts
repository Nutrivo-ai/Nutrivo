// T-1115 · Check in progress (S-CHK-001 to 006, D-33; first built as S-NV2-024 in T-1111): the job (app.jobs, kind check)
// as the screen shows it, its four steps from the job's live `progress.checks`, and "Checked in n seconds" from the job's
// own timestamps.
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import type { JobRow } from "@/lib/jobs/watch";
import {
  panelsLine,
  checkedIn,
  crumbFor,
  titleFor,
  elapsed,
  isSlow,
  isTerminal,
  marketName,
  marketResults,
  settled,
  movesOn,
  progressView,
  segments,
  SLOW_AFTER_S,
  statusCopy,
  steps,
  stoppedLine,
  totalChecks,
  type CheckScope,
} from "./inProgress";
import { toJobChecks } from "./results";
import { REPO_ROOT } from "../../../tests/visual/screens";

const job = (extra: Partial<JobRow> = {}): JobRow => ({ id: "j1", status: "queued", progress: {}, last_error: null, attempts: 0, ...extra });
const view = (row: JobRow | null, opts: { stalled?: boolean; error?: boolean; initial?: JobRow } = {}) =>
  progressView({ row, initial: opts.initial ?? job(), stalled: opts.stalled ?? false, error: opts.error ?? false });

// The design's demo: four markets, five printed panels, so the job's total is 20 (spec/screens.yaml S-CHK notes).
const SCOPE: CheckScope = { nodeIds: ["EU-SE", "EU-DE", "EU-FI", "EU-DK"], panels: 5, languages: ["de", "sv", "da", "fi", "en"] };

describe("Check in progress: the job", () => {
  it("[T-1115] queued, then running with the job's live count; a retry waits, and its old count is not shown", () => {
    expect(view(job())).toEqual({ kind: "queued", retrying: false, checks: 0 });
    expect(view(job({ attempts: 1, progress: { checks: 7 } }))).toEqual({ kind: "queued", retrying: true, checks: 0 });
    expect(view(job({ status: "running", progress: { checks: 7 } }))).toEqual({ kind: "running", checks: 7 });
    expect(view(job({ status: "running", progress: { checks: "7" } }))).toEqual({ kind: "running", checks: 0 });
  });

  it("[T-1111] before the watcher reads, the row the server read shows; a failed first read is said, never a spinner", () => {
    expect(view(null, { initial: job({ status: "running" }) })).toEqual({ kind: "running", checks: 0 });
    expect(view(null, { error: true })).toEqual({ kind: "unreadable" });
    expect(view(job({ status: "running" }), { error: true })).toEqual({ kind: "running", checks: 0 });
  });

  it("[T-1115] done carries the job's own counts, result sets per label state, and nothing else", () => {
    const v = view(job({ status: "succeeded", progress: { outcome: "checked", checks: 4, clear: 1, action: 2, not_assessed: 1 } }));
    expect(v).toEqual({ kind: "done", checks: 4, clear: 1, action: 2, notAssessed: 1, again: false });
  });

  it("[D04.must.1] a finished check with nothing assessed is withheld, never Clear", () => {
    const v = view(job({ status: "succeeded", progress: { outcome: "checked", checks: 2, clear: 0, action: 0, not_assessed: 2 } }));
    expect(v.kind).toBe("withheld");
    expect(view(job({ status: "succeeded", progress: { outcome: "checked", checks: 0 } })).kind).toBe("withheld");
  });

  it("[T-1111] the same revision, ruleset and scope asked again says it was already checked", () => {
    const v = view(job({ status: "succeeded", progress: { outcome: "already_checked", checks: 1, clear: 1, action: 0, not_assessed: 0 } }));
    expect(v).toMatchObject({ kind: "done", again: true });
  });

  it("[D04.fail.1] a job failed for no released ruleset (P0003) says so in plain words, with how far it got", () => {
    const v = view(job({ status: "failed", last_error: "NoReleasedRuleset: P0003", attempts: 3, progress: { checks: 2 } }));
    expect(v).toMatchObject({ kind: "failed", checks: 2 });
    expect(v.kind === "failed" && v.reason).toContain("not released");
    expect(view(job({ status: "cancelled" })).kind).toBe("failed");
  });

  it("[T-1111] a job not terminal after the lease is stalled; a terminal one never is", () => {
    expect(view(job({ status: "running", progress: { checks: 3 } }), { stalled: true })).toEqual({ kind: "stalled", checks: 3 });
    expect(view(job(), { stalled: true })).toEqual({ kind: "stalled", checks: 0 });
    expect(view(job({ status: "failed" }), { stalled: true }).kind).toBe("failed");
  });

  it("[T-1115] moves on to Fix mode only when it watched the check finish with results", () => {
    const done = view(job({ status: "succeeded", progress: { checks: 1, clear: 1 } }));
    const withheld = view(job({ status: "succeeded", progress: { checks: 1, not_assessed: 1 } }));
    expect(movesOn(false, done)).toBe(true);
    expect(movesOn(true, done)).toBe(false);
    expect(movesOn(false, withheld)).toBe(false);
    expect(movesOn(false, view(job({ status: "failed" })))).toBe(false);
    expect(movesOn(false, view(job({ status: "running" })))).toBe(false);
    expect([done, withheld].every(isTerminal)).toBe(true);
  });

  it("[T-1111] the crumb follows the state", () => {
    expect(crumbFor({ kind: "running", checks: 0 })).toBe("Check your label · running");
    expect(crumbFor({ kind: "queued", retrying: false, checks: 0 })).toBe("Check your label · queued");
    expect(crumbFor({ kind: "failed", reason: "", checks: 0 })).toBe("Check your label · not completed");
  });
});

describe("Check in progress: time from the job's own timestamps (D-33)", () => {
  it("[T-1115] elapsed time since the check was requested, in words", () => {
    const t0 = Date.parse("2026-11-26T10:00:00Z");
    expect(elapsed("2026-11-26T10:00:00Z", t0 + 41_000)).toBe("41 seconds");
    expect(elapsed("2026-11-26T10:00:00Z", t0 + 1_000)).toBe("1 second");
    expect(elapsed("2026-11-26T10:00:00Z", t0 + 125_000)).toBe("2 minutes 5 seconds");
    expect(elapsed("2026-11-26T10:00:00Z", t0 + 120_000)).toBe("2 minutes");
    expect(elapsed("2026-11-26T10:00:00Z", t0 + 3_780_000)).toBe("1 hour 3 minutes");
    expect(elapsed("2026-11-26T10:00:00Z", t0 - 5_000)).toBe("0 seconds"); // a clock behind the database
    expect(elapsed("not a date", t0)).toBe("0 seconds");
  });

  it("[T-1115] 'Checked in n seconds' is the job's updated_at minus its created_at, never the browser's clock", () => {
    expect(checkedIn("2026-11-26T10:00:00Z", "2026-11-26T10:00:38.400Z")).toBe("Checked in 38 seconds");
    expect(checkedIn("2026-11-26T10:00:00Z", "2026-11-26T10:00:01Z")).toBe("Checked in 1 second");
    expect(checkedIn("2026-11-26T10:00:00Z", "2026-11-26T10:02:05Z")).toBe("Checked in 2 minutes 5 seconds");
    expect(checkedIn("2026-11-26T10:00:00Z", undefined)).toBeNull();
    expect(checkedIn("nope", "2026-11-26T10:00:01Z")).toBeNull();
  });

  it("[T-1115] slow means running past spec/nfr.yaml check_completion_p95_s since it was requested", () => {
    const nfr = readFileSync(path.join(REPO_ROOT, "spec/nfr.yaml"), "utf8");
    expect(Number(/check_completion_p95_s:\s*(\d+)/.exec(nfr)?.[1])).toBe(SLOW_AFTER_S);
    const t0 = Date.parse("2026-11-26T10:00:00Z");
    const running = { kind: "running" as const, checks: 3 };
    expect(isSlow(running, "2026-11-26T10:00:00Z", t0 + SLOW_AFTER_S * 1000)).toBe(false);
    expect(isSlow(running, "2026-11-26T10:00:00Z", t0 + SLOW_AFTER_S * 1000 + 1)).toBe(true);
    expect(isSlow(running, "2026-11-26T10:00:00Z", null)).toBe(false); // before the clock starts
    expect(isSlow({ kind: "done", checks: 1, clear: 1, action: 0, notAssessed: 0, again: false }, "2026-11-26T10:00:00Z", t0 + 999_000)).toBe(false);
  });
});

describe("Check in progress: the steps (S-CHK-001 to 005)", () => {
  it("[T-1115] the total is markets × printed panels, as the engine checks them", () => {
    expect(totalChecks(SCOPE)).toBe(20);
  });

  it("[T-1115] running: one segment per market in the worker's order, done once all its panels are, the next active", () => {
    const s = segments({ kind: "running", checks: 7 }, SCOPE);
    expect(s).toEqual([
      { nodeId: "EU-DE", state: "done" },
      { nodeId: "EU-DK", state: "active" },
      { nodeId: "EU-FI", state: "waiting" },
      { nodeId: "EU-SE", state: "waiting" },
    ]);
    expect(segments({ kind: "running", checks: 10 }, SCOPE).map((x) => x.state)).toEqual(["done", "done", "active", "waiting"]);
    expect(segments({ kind: "running", checks: 99 }, SCOPE).every((x) => x.state === "done")).toBe(true);
  });

  it("[T-1115] queued: every step and market waits; failed: the market it stopped in is Stopped", () => {
    expect(segments({ kind: "queued", retrying: false, checks: 0 }, SCOPE).every((x) => x.state === "waiting")).toBe(true);
    expect(steps({ kind: "queued", retrying: false, checks: 0 }, SCOPE, null).map((x) => x.state)).toEqual(["waiting", "waiting", "waiting", "waiting"]);
    const failed = { kind: "failed" as const, reason: "r", checks: 6 };
    expect(segments(failed, SCOPE).map((x) => x.state)).toEqual(["done", "stopped", "waiting", "waiting"]);
    expect(steps(failed, SCOPE, null).map((x) => x.state)).toEqual(["done", "done", "stopped", "waiting"]);
    expect(stoppedLine(failed, SCOPE)).toBe("Market and language checks stopped at 6 of 20. No results were saved from this run.");
  });

  it("[T-1115] running: the steps as they complete, with the panels and languages found and the live count", () => {
    const s = steps({ kind: "running", checks: 12 }, SCOPE, null);
    expect(s.map((x) => [x.name, x.state, x.detail])).toEqual([
      ["Label read", "done", "Read"],
      ["Panels and languages found", "done", "5 panels · 5 languages"],
      ["Markets and languages checked", "active", "12 of 20"],
      ["Result", "waiting", ""],
    ]);
    expect(statusCopy({ kind: "running", checks: 12 }, SCOPE, { slow: false, took: null, open: null })).toEqual({
      eyebrow: "Running",
      headline: "Checking the label",
      sub: "12 of 20 market and language checks done.",
    });
  });

  it("[T-1115] slow: still checking, said plainly", () => {
    const c = statusCopy({ kind: "running", checks: 16 }, SCOPE, { slow: true, took: null, open: null });
    expect(c).toMatchObject({ eyebrow: "Running · slow", headline: "Still checking" });
    expect(c.sub).toContain("This is taking longer than usual. 16 of 20");
  });

  it("[T-1115] finished: Checked in n seconds as the headline and the Result step, with the open items", () => {
    const done = { kind: "done" as const, checks: 20, clear: 19, action: 1, notAssessed: 0, again: false };
    expect(steps(done, SCOPE, "Checked in 38 seconds").map((x) => x.state)).toEqual(["done", "done", "done", "done"]);
    expect(steps(done, SCOPE, "Checked in 38 seconds")[3].detail).toBe("Checked in 38 seconds");
    expect(statusCopy(done, SCOPE, { slow: false, took: "Checked in 38 seconds", open: 1 })).toEqual({
      eyebrow: "Finished",
      headline: "Checked in 38 seconds",
      sub: "20 of 20 market and language checks done. 1 open item to fix.",
    });
  });

  it("[D04.must.1] withheld says nothing is Clear, and is named also when asked again", () => {
    const withheld = { kind: "withheld" as const, checks: 20, clear: 0, action: 0, notAssessed: 20, again: true };
    const c = statusCopy(withheld, SCOPE, { slow: false, took: "Checked in 4 seconds", open: 0 });
    expect(c.eyebrow).toMatch(/^Withheld · nothing could be assessed · already checked/);
    expect(c.sub).toContain("Nothing is Clear.");
  });
});

describe("Check in progress: the finished chips, per market from the job's own checks", () => {
  it("[D04.must.1] a market is Label clear only when every panel is clear; any action or Not assessed wins", () => {
    const ok = { withheld_rule_keys: [], artwork_panels: { status: "extracted" } };
    const rows = toJobChecks([
      { node_id: "EU-DE", language: "de", label_state: "action", ...ok, check_findings: [{ count: 1 }] },
      { node_id: "EU-DE", language: "en", label_state: "clear", ...ok, check_findings: [{ count: 0 }] },
      { node_id: "EU-SE", language: "sv", label_state: "clear", ...ok, check_findings: [] },
      { node_id: "EU-FI", language: "fi", label_state: "clear", ...ok, check_findings: null },
      { node_id: "EU-FI", language: "sv", label_state: "not_assessed", ...ok, check_findings: [{ count: 0 }] },
      { node_id: "EU-DK", language: "da", label_state: "something new", ...ok, check_findings: null },
    ]);
    expect(marketResults(rows)).toEqual([
      { nodeId: "EU-DE", state: "action", open: 1, actionLanguages: ["de"] },
      { nodeId: "EU-DK", state: "not_assessed", open: 0, actionLanguages: [] },
      { nodeId: "EU-FI", state: "not_assessed", open: 0, actionLanguages: [] },
      { nodeId: "EU-SE", state: "clear", open: 0, actionLanguages: [] },
    ]);
  });

  it("[D04.must.1] a panel reads clear by Fix mode's rule: the engine's clear with nothing withheld and the panel readable", () => {
    const row = { node_id: "EU-SE", language: "sv", label_state: "clear", check_findings: null };
    const state = (r: Partial<{ withheld_rule_keys: string[] | null; artwork_panels: { status: string } | null }>) =>
      marketResults(toJobChecks([{ ...row, withheld_rule_keys: [], artwork_panels: { status: "extracted" }, ...r }]))[0].state;
    expect(state({})).toBe("clear");
    expect(state({ withheld_rule_keys: ["eu.767.claim.x"] })).toBe("not_assessed");
    expect(state({ artwork_panels: { status: "not_assessable" } })).toBe("not_assessed");
    expect(state({ artwork_panels: null })).toBe("not_assessed");
    // An unreadable panel the engine counted as Action needed reads Not assessed, as Fix mode's "Couldn't read" does.
    const unreadable = toJobChecks([{ ...row, label_state: "action", withheld_rule_keys: [], artwork_panels: { status: "not_assessable" }, check_findings: [{ count: 2 }] }]);
    expect(marketResults(unreadable)).toEqual([{ nodeId: "EU-SE", state: "not_assessed", open: 0, actionLanguages: [] }]);
  });

  it("[T-1115] markets read by name; a node that is not one country keeps its id", () => {
    expect(marketName("EU-DE")).toBe("Germany");
    expect(marketName("EU-SE")).toBe("Sweden");
    expect(marketName("EU")).toBe("EU");
  });
});

describe("Check in progress: the finished view agrees with its chips", () => {
  const counts = { checks: 4, clear: 4, action: 0, notAssessed: 0, again: false };
  const na = (nodeId: string) => ({ nodeId, state: "not_assessed" as const, open: 0, actionLanguages: [] });

  it("[D04.must.1] engine-clear panels that withheld rules read withheld, never Finished, and the screen stays", () => {
    const view = settled({ kind: "done", ...counts }, [na("EU-DE"), na("EU-SE")]);
    expect(view.kind).toBe("withheld");
    expect(movesOn(false, view)).toBe(false);
  });

  it("[T-1115] a market that reads clear or needs action keeps the job done; unread results change nothing", () => {
    const done = { kind: "done" as const, ...counts };
    expect(settled(done, [na("EU-DE"), { nodeId: "EU-SE", state: "clear", open: 0, actionLanguages: [] }]).kind).toBe("done");
    expect(settled(done, null).kind).toBe("done");
    expect(settled(done, []).kind).toBe("done");
    expect(settled({ kind: "running", checks: 1 }, [na("EU-DE")]).kind).toBe("running");
  });

  it("[T-1115] with no panels read, Panels and languages found is not shown as done", () => {
    const none = { ...SCOPE, panels: 0, languages: [] };
    expect(steps({ kind: "running", checks: 0 }, none, null).find((x) => x.key === "panels")).toEqual({
      key: "panels",
      name: "Panels and languages found",
      state: "waiting",
      detail: "",
    });
  });

  it("[D01.fail.1][T-313] an image file's one row is not shown as a count of printed panels found", () => {
    const image = { ...SCOPE, panels: 1, languages: [], rasterFile: true };
    expect(steps({ kind: "running", checks: 0 }, image, null).find((x) => x.key === "panels")?.detail).toBe("No panels read · image file");
    expect(panelsLine(image)).toBe("No panels read · image file");
    expect(panelsLine(SCOPE)).toBe("5 printed panels");
  });
});

describe("titleFor: the heading changes when the check ends (T-314)", () => {
  it("[T-314] the heading leaves Check in progress once the check finishes, as the design's frames", () => {
    expect(titleFor({ kind: "queued", retrying: false, checks: 0 })).toBe("Check queued");
    expect(titleFor({ kind: "running", checks: 2 })).toBe("Check in progress");
    expect(titleFor({ kind: "done", checks: 5, clear: 1, action: 0, notAssessed: 0 } as never)).toBe("Check finished");
    expect(titleFor({ kind: "withheld", checks: 5, clear: 0, action: 0, notAssessed: 5 } as never)).toBe("Check finished");
    expect(titleFor({ kind: "failed" } as never)).toBe("Check failed");
  });
});
