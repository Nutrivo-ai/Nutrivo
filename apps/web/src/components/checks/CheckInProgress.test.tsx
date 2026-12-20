// T-1115 · Check in progress (S-CHK-001 to 006, D-33): every state of the screen rendered, including those the local
// stack cannot reach end to end (done with verdicts needs an encoded ruleset; failed, slow and stalled need a broken or
// slow worker).
import { readFileSync } from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CheckScope, MarketResult, ProgressView } from "@/lib/checks/inProgress";
import { REPO_ROOT } from "../../../tests/visual/screens";
import { CheckProgressView, readWithRetries, RESULT_RETRIES_MS, stampFor } from "./CheckInProgress";

const WS = "20000000-0000-4000-8111-00000000000a";
const PR = "20000000-0000-4000-8111-00000000000b";
const JOB = "20000000-0000-4000-8111-00000000000c";
const SCOPE: CheckScope = { nodeIds: ["EU-DE", "EU-SE", "EU-DK", "EU-FI"], panels: 5, languages: ["de", "sv", "da", "fi", "en"] };

type Opts = { slow?: boolean; took?: string | null; results?: MarketResult[] | null; moving?: boolean; stamp?: string | null; unreadable?: boolean };

const render = (view: ProgressView, o: Opts = {}) =>
  renderToStaticMarkup(
    <CheckProgressView
      workspaceId={WS}
      productId={PR}
      product="Salmon & Rice Adult 12 kg"
      artwork={{ version: 3, fileName: "salmon-rice-12kg.pdf" }}
      scope={SCOPE}
      jobId={JOB}
      view={view}
      slow={o.slow ?? false}
      took={o.took ?? null}
      stamp={o.stamp ?? null}
      results={o.results ?? null}
      resultsUnreadable={o.unreadable}
      moving={o.moving ?? false}
      report={`/w/${WS}/products/${PR}/report`}
      onCheckAgain={() => {}}
    />,
  );

const finished = { checks: 20, clear: 14, action: 1, notAssessed: 5, again: false };
const RESULTS: MarketResult[] = [
  { nodeId: "EU-DE", state: "action", open: 1, actionLanguages: ["de"] },
  { nodeId: "EU-DK", state: "clear", open: 0, actionLanguages: [] },
  { nodeId: "EU-FI", state: "not_assessed", open: 0, actionLanguages: [] },
  { nodeId: "EU-SE", state: "clear", open: 0, actionLanguages: [] },
];

// T-316: a zone stubbed by a test never leaks into the next one, even when an assertion fails first.
afterEach(() => {
  vi.unstubAllEnvs();
});

describe("Check in progress view (S-CHK)", () => {
  it("[D04.main] running (S-CHK-001): the steps as they complete, the live count per market, a status region", () => {
    const html = render({ kind: "running", checks: 7 }, { stamp: "Requested 10:00:00 UTC · 41 seconds elapsed" });
    expect(html).toContain('role="status"');
    expect(html).toContain("Label check · Running");
    expect(html).toContain("Checking the label");
    expect(html).toContain("7 of 20 market and language checks done.");
    expect(html).toMatch(/data-step="read" data-state="done"/);
    expect(html).toMatch(/data-step="panels" data-state="done"/);
    expect(html).toMatch(/data-step="markets" data-state="active"/);
    expect(html).toMatch(/data-step="result" data-state="waiting"/);
    expect(html).toContain("5 panels · 5 languages");
    // The languages found, from the extraction's panels, by name.
    expect(html).toContain("German · Swedish · Danish · Finnish · English");
    expect(html.match(/data-segment="done"/g)).toHaveLength(1);
    expect(html.match(/data-segment="active"/g)).toHaveLength(1);
    expect(html).toContain("Germany");
    expect(html).toContain("41 seconds elapsed");
    // Nothing in progress borrows a verdict colour, and no result is shown before there is one.
    expect(html).not.toMatch(/text-(clear|action|blocked)\b/);
    expect(html).not.toContain("data-chips");
    expect(html).not.toContain("Open Fix mode");
  });

  it("[T-1115] the active step pulses only through chk-live, which globals.css animates only without reduced motion", () => {
    const html = render({ kind: "running", checks: 7 });
    expect(html).toContain('aria-label="In progress"');
    expect(html).toMatch(/class="[^"]*chk-live/);
    const css = readFileSync(path.join(REPO_ROOT, "apps/web/src/app/globals.css"), "utf8");
    const animated = css.split("\n").filter((l) => /\.chk-live\s*\{[^}]*animation/.test(l));
    expect(animated).toHaveLength(1);
    const before = css.slice(0, css.indexOf(animated[0]));
    expect(before.slice(before.lastIndexOf("@media")).startsWith("@media (prefers-reduced-motion: no-preference)")).toBe(true);
  });

  it("[T-1115] queued (S-CHK-002): every step waits, and no count is invented", () => {
    const html = render({ kind: "queued", retrying: false, checks: 0 });
    expect(html).toContain("Label check · Queued");
    expect(html).toContain("Waiting for the engine to start this check.");
    expect(html.match(/data-state="waiting"/g)).toHaveLength(4);
    expect(html).not.toContain("German · Swedish");
    expect(html).not.toContain("chk-live");
  });

  it("[T-1115] slow (S-CHK-003): still checking, and leaving the page does not stop it", () => {
    const html = render({ kind: "running", checks: 16 }, { slow: true });
    expect(html).toContain("Label check · Running · slow");
    expect(html).toContain("Still checking");
    expect(html).toContain("The check keeps running if you leave this page.");
    expect(html).toContain(`href="/w/${WS}/products/${PR}"`);
  });

  it("[T-1115] finished (S-CHK-004): Checked in n seconds, per-market chips with glyphs, Open Fix mode", () => {
    const html = render({ kind: "done", ...finished }, { took: "Checked in 38 seconds", results: RESULTS, moving: true });
    expect(html).toContain("Label check · Finished");
    expect(html).toContain("Checked in 38 seconds");
    expect(html).toContain("1 open item to fix.");
    expect(html.match(/data-state="done"/g)).toHaveLength(4);
    for (const s of ["action", "clear", "not_assessed"]) expect(html).toContain(`data-glyph="${s}"`);
    expect(html).toContain("Action needed · 1 open · Germany (German)");
    // A clear label says nothing about registration (CLAUDE.md 8): never a bare Clear.
    expect(html).toContain("Label clear · Denmark, Sweden");
    expect(html).toContain("Not assessed · Finland");
    expect(html).not.toContain('data-glyph="blocked"');
    expect(html).toContain(`href="/w/${WS}/products/${PR}/report"`);
    expect(html).toContain(">Open Fix mode<");
    expect(html).toContain("Opening Fix mode…");
  });

  it("[D04.must.1] withheld: nothing reads Clear, it stays, and Fix mode gives each reason", () => {
    const html = render(
      { kind: "withheld", checks: 20, clear: 0, action: 0, notAssessed: 20, again: false },
      { took: "Checked in 4 seconds", results: RESULTS.map((r) => ({ ...r, state: "not_assessed" as const, open: 0, actionLanguages: [] })) },
    );
    expect(html).toContain("Withheld · nothing could be assessed");
    expect(html).toContain("Nothing is Clear.");
    expect(html).not.toContain("Label clear");
    expect(html).not.toContain("Opening Fix mode");
    expect(html).toContain(">Open Fix mode<");
    // It names no cause: a coverage gap, an unavailable model or an unreadable panel can each withhold.
    expect(html).not.toMatch(/encoded|model|coverage gap/i);
  });

  it("[D04.must.1] withheld with no result set written says so", () => {
    const html = render({ kind: "withheld", checks: 0, clear: 0, action: 0, notAssessed: 0, again: false }, { results: [] });
    expect(html).toContain("No result set was written");
    expect(html).toContain("0 of 20");
  });

  it("[T-1115] finished, the results not readable: said, never a guess", () => {
    const html = render({ kind: "done", ...finished }, { took: "Checked in 38 seconds", unreadable: true });
    expect(html).toContain("cannot be read just now");
    expect(html).not.toContain("data-chips");
  });

  it("[D04.fail.1] failed (S-CHK-005): an alert with how far it got, the reason and the job reference and Back to product (no Retry check, issue 369)", () => {
    const html = render({ kind: "failed", reason: "The ruleset this check was pinned to is not released, so nothing was assessed.", checks: 6 });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Check failed");
    expect(html).toContain("Market and language checks stopped at 6 of 20. No results were saved from this run.");
    expect(html).toContain("not released");
    expect(html).toContain(`Error reference ${JOB}`);
    expect(html).not.toContain("Retry check");
    expect(html).not.toContain("<button");
    expect(html).toContain("upload a new revision or change the markets");
    expect(html).toContain(`href="/w/${WS}/products/${PR}"`);
    expect(html).toMatch(/data-step="markets" data-state="stopped"/);
    expect(html).toContain('data-segment="stopped"');
    expect(html).not.toContain("Open Fix mode");
  });

  it("[T-1111] stalled and unreadable: said, with Check again, never an endless spinner", () => {
    expect(render({ kind: "stalled", checks: 3 })).toContain("This is taking longer than usual");
    expect(render({ kind: "stalled", checks: 3 })).toContain(">Check again<");
    expect(render({ kind: "unreadable" })).toContain("Progress cannot be read just now");
  });

  it("[T-1115] the stamp is the job's own timestamps: requested and finished or failed", () => {
    const created = "2026-11-26T10:00:00Z";
    const updated = "2026-11-26T10:00:38Z";
    const now = Date.parse(created) + 41_000;
    expect(stampFor({ kind: "running", checks: 1 }, created, updated, now)).toBe("Requested 10:00:00 UTC · 41 seconds elapsed");
    expect(stampFor({ kind: "queued", retrying: false, checks: 0 }, created, updated, now)).toBe("Queued at 10:00:00 UTC · 41 seconds elapsed");
    expect(stampFor({ kind: "running", checks: 1 }, created, updated, Date.parse(created) + 130_000)).toMatch(/slow after 2 minutes$/);
    expect(stampFor({ kind: "done", ...finished }, created, updated, now)).toBe("Requested 10:00:00 UTC · finished 10:00:38 UTC");
    expect(stampFor({ kind: "failed", reason: "r", checks: 1 }, created, updated, now)).toBe("Requested 10:00:00 UTC · failed 10:00:38 UTC");
  });

  it("[T-316] the stamp is in UTC and says so, whatever the browser's zone", () => {
    const created = "2026-12-18T23:59:58Z";
    const updated = "2026-12-19T00:00:31Z";
    for (const tz of ["Europe/Berlin", "America/Los_Angeles", "UTC"]) {
      vi.stubEnv("TZ", tz);
      expect(stampFor({ kind: "done", ...finished }, created, updated, Date.parse(updated))).toBe(
        "Requested 23:59:58 UTC · finished 00:00:31 UTC",
      );
    }
  });

  it("[D04.must.1] a finished job whose results are not read yet holds its status from screen readers", () => {
    const html = renderToStaticMarkup(
      <CheckProgressView workspaceId={WS} productId={PR} product="P" artwork={null} scope={SCOPE} jobId={JOB}
        view={{ kind: "done", ...finished }} slow={false} took="Checked in 38 seconds" stamp={null} results={null}
        settling moving={false} report="/r" onCheckAgain={() => {}} />,
    );
    expect(html).toMatch(/role="status"[^>]*aria-busy="true"/);
  });

  it("[T-1115] the results are read up to three times, 1 s then 3 s apart, and a read that succeeds on a retry is used", async () => {
    vi.useFakeTimers();
    try {
      expect(RESULT_RETRIES_MS).toEqual([1_000, 3_000]);
      const schedule = (fn: () => void, ms: number) => {
        const t = setTimeout(fn, ms);
        return () => clearTimeout(t);
      };
      // Fails twice, then succeeds: the third read's rows are the result.
      let calls = 0;
      const flaky = () => (++calls < 3 ? Promise.reject(new Error("read")) : Promise.resolve(["rows"]));
      const ok = readWithRetries(flaky, RESULT_RETRIES_MS, () => true, schedule).result;
      await vi.advanceTimersByTimeAsync(999);
      expect(calls).toBe(1);
      await vi.advanceTimersByTimeAsync(1);
      expect(calls).toBe(2);
      await vi.advanceTimersByTimeAsync(3_000);
      await expect(ok).resolves.toEqual(["rows"]);
      expect(calls).toBe(3);

      // Always fails: three reads, then the last error.
      let tries = 0;
      const down = readWithRetries(() => (tries++, Promise.reject(new Error("down"))), RESULT_RETRIES_MS, () => true, schedule).result;
      const caught = down.catch((e: Error) => e.message);
      await vi.advanceTimersByTimeAsync(4_000);
      expect(await caught).toBe("down");
      expect(tries).toBe(3);

      // Left the page: no further read.
      let reads = 0;
      let live = true;
      const gone = readWithRetries(() => (reads++, Promise.reject(new Error("x"))), RESULT_RETRIES_MS, () => live, schedule);
      const settledGone = gone.result.catch(() => "stopped");
      live = false;
      await vi.advanceTimersByTimeAsync(4_000);
      expect(await settledGone).toBe("stopped");
      expect(reads).toBe(1);
    } finally {
      vi.useRealTimers();
    }
  });
});
