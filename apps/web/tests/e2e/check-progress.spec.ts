// T-1115 · Check in progress (S-CHK-001 to 006, D-33; first built as S-NV2-024 in T-1111) at
// /w/[workspace]/products/[product]/checks/[check] (D01, D04), on the full local stack. [check] is the app.jobs id of the
// product's check job (issue 353, option b). The page follows the job over Realtime as the design's four steps, from
// the job's live `progress.checks` (the worker heartbeats it after every market × panel), to "Checked in n seconds"
// from the job's own created_at and updated_at, then on to Fix mode (the label report).
//
// The main path runs the real check through the worker; the local stack releases only 0000.00-empty, so it ends
// withheld (every result Not assessed, never Clear). The other states use check job rows the service role writes and
// changes: they are never put on the queue, so the worker never takes them, and Realtime carries each change to the
// page under the jobs read policy (read_scoped). Loading is the shared ShellLoading and a read error goes to the
// workspace error boundary, both tested with the shell; done with verdicts, slow, failed and stalled are also rendered
// in CheckInProgress.test.tsx. Each state's data-independent regions are compared with its S-CHK baseline (S_CHK below); axe runs on every state;
// the crawl follows every link and finds a button only where one is expected.
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { expectLikeBaseline, type Region } from "./support/baseline";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { axe, maxDiffPixelRatio, watch } from "./support/public";

const STEP_MS = 90_000;
const MARKETS = ["EU-AT", "EU-DE"];
const EMPTY = "0000.00-empty";

// The regions of each S-CHK baseline that do not depend on data (docs/20 §4), measured in the design files themselves:
// served and drawn as tests/visual/baselines.spec.ts draws them (1600 × 1000, RENDER_ARGS, fonts ready), so the
// coordinates are the baselines' own. Each design edge falls on a whole pixel, so the route's element is snapped to one. A text region is
// as wide as its text in the design; the steps, counts, chips and timestamps carry the design's demo figures and are
// checked by content instead. S-CHK-006 is the phone strip (2270 px, one 356 px frame per state); the failed frame's
// heading is compared at 390 px.
const WHOLE = { fractionX: 0, fractionY: 0 };
// The eyebrow's box is 18 px (the inherited 1.5 line height) where the design's is 15 px (21 and 18 for the slow note's
// sentence), so its text sits 1.5 px lower:
// placed half a pixel down, its glyphs land on the same whole pixels as the design's, 2 px further into the box.
const EYEBROW = { fractionX: 0, fractionY: 0.5 };
const S_CHK = {
  "S-CHK-001": {
    eyebrow: { x: 660, y: 74, width: 172, height: 17, ...EYEBROW },
    headline: { x: 660, y: 99, width: 256, height: 36, ...WHOLE },
    labelRead: { x: 661, y: 192, width: 818, height: 62, ...WHOLE },
  },
  "S-CHK-002": { eyebrow: { x: 660, y: 74, width: 164, height: 17, ...EYEBROW }, headline: { x: 660, y: 99, width: 111, height: 36, ...WHOLE } },
  "S-CHK-003": {
    eyebrow: { x: 660, y: 74, width: 229, height: 17, ...EYEBROW },
    headline: { x: 660, y: 99, width: 184, height: 36, ...WHOLE },
    slowNote: { x: 679, y: 204, width: 501, height: 21, ...EYEBROW },
  },
  "S-CHK-004": { eyebrow: { x: 660, y: 74, width: 180, height: 17, ...EYEBROW }, labelRead: { x: 661, y: 192, width: 818, height: 62, ...WHOLE } },
  "S-CHK-005": { eyebrow: { x: 660, y: 74, width: 164, height: 17, ...EYEBROW }, headline: { x: 660, y: 99, width: 170, height: 36, ...WHOLE } },
  "S-CHK-006": { failedHeadline: { x: 1777, y: 123, width: 141, height: 29, ...WHOLE } },
} satisfies Record<string, Record<string, Region>>;

type Seeded = { productId: string; artworkId: string };

/** A product with one extracted German panel, as the extract job writes it. */
async function seedProduct(ws: string, name: string, markets: string[]): Promise<Seeded> {
  const service = admin().schema("app");
  const fam = await service.from("families").insert({ workspace_id: ws, name }).select("id").single();
  if (fam.error) throw fam.error;
  const prod = await service.from("products").insert({ workspace_id: ws, family_id: fam.data.id, name, stage: "in_development" }).select("id").single();
  if (prod.error) throw prod.error;
  const productId = prod.data.id as string;
  const nodes = await service.from("product_nodes").insert(markets.map((node_id) => ({ product_id: productId, node_id, workspace_id: ws })));
  if (nodes.error) throw nodes.error;
  const sha = randomUUID().replace(/-/g, "").padEnd(64, "0");
  const av = await service
    .from("artwork_versions")
    .insert({ workspace_id: ws, product_id: productId, version: 1, file_sha256: sha, storage_path: `${ws}/${productId}/${sha}.pdf`, file_name: "label.pdf", mime_type: "application/pdf", page_count: 1, is_new_artwork: true })
    .select("id")
    .single();
  if (av.error) throw av.error;
  const now = new Date().toISOString();
  const run = await service
    .from("extraction_runs")
    .insert({ workspace_id: ws, product_id: productId, artwork_version_id: av.data.id, engine: "pdfium", engine_version: "e2e", idempotency_key: `e2e:${av.data.id}`, status: "succeeded", started_at: now, finished_at: now })
    .select("id")
    .single();
  if (run.error) throw run.error;
  const panel = await service
    .from("artwork_panels")
    .insert({ workspace_id: ws, product_id: productId, artwork_version_id: av.data.id, extraction_run_id: run.data.id, page: 0, panel_index: 0, bbox_mm: [0, 0, 105, 297], language: "de", language_confidence: 0.99, status: "extracted" })
    .select("id")
    .single();
  if (panel.error) throw panel.error;
  const text = await service.from("text_objects").insert({
    workspace_id: ws, product_id: productId, panel_id: panel.data.id, text: "Alleinfuttermittel für ausgewachsene Hunde",
    bbox_mm: [8, 14, 97, 22], font_name: "Inter", font_size_pt: 9, x_height_mm: 1.6, cap_height_mm: 2.2, is_ocr: false, confidence: 1, reading_order: 1,
  });
  if (text.error) throw text.error;
  return { productId, artworkId: av.data.id as string };
}

type JobChange = { status?: string; progress?: Record<string, string | number>; last_error?: string; attempts?: number; updated_at?: string };

/** A check job row as app.request_check writes it, never queued: the service role moves it through its states. */
async function seedJob(ws: string, s: Seeded, nodes: string[], row: JobChange & { agoSeconds?: number } = {}) {
  const created = new Date(Date.now() - (row.agoSeconds ?? 0) * 1000);
  const { data, error } = await admin()
    .schema("app")
    .from("jobs")
    .insert({
      workspace_id: ws,
      kind: "check",
      idempotency_key: `e2e-t1115:${randomUUID()}`,
      product_id: s.productId,
      node_ids: nodes,
      payload: { product_id: s.productId, artwork_version_id: s.artworkId, ruleset_version: EMPTY, node_ids: nodes },
      status: row.status ?? "queued",
      progress: row.progress ?? {},
      last_error: row.last_error ?? null,
      attempts: row.attempts ?? 0,
      created_at: created.toISOString(),
      updated_at: row.updated_at ?? created.toISOString(),
    })
    .select("id, created_at")
    .single();
  if (error) throw error;
  return { id: data.id as string, createdAt: data.created_at as string };
}

async function setJob(id: string, change: JobChange) {
  const { error } = await admin().schema("app").from("jobs").update(change).eq("id", id);
  if (error) throw error;
}

const later = (iso: string, seconds: number) => new Date(Date.parse(iso) + seconds * 1000).toISOString();
const region = (page: Page) => page.locator('[data-region="check-progress"]');
const step = (page: Page, key: string) => page.locator(`[data-step="${key}"]`);
// The check's own status block (role=status): the shell's loading placeholders are role=status too while they last.
const checkStatus = (page: Page) => page.locator('[role="status"][data-check-status]');
// The failed alert (role=alert): Next's route announcer is role=alert too.
const failedAlert = (page: Page) => page.locator('[role="alert"][data-check-failed]');
const eyebrow = (page: Page) => checkStatus(page).locator(":scope > span").first();
const headline = (page: Page) => checkStatus(page).locator("h2");

test.describe("S-CHK Check in progress", () => {
  test.skip(!haveStack(), "needs the local Supabase stack and the worker: run through scripts/ci/e2e.sh (make e2e)");
  test.describe.configure({ mode: "serial" });
  test.use({ viewport: { width: 1600, height: 1000 } });

  let editor: Person, scoped: Person;
  let ws: string, seeded: Seeded;
  const url = (job: string) => `/w/${ws}/products/${seeded.productId}/checks/${job}`;

  test.beforeAll(async () => {
    [editor, scoped] = await Promise.all([person("t1115-editor"), person("t1115-scoped")]);
    ws = await workspace(editor, "Halden Check Progress");
    await workspace(scoped, "Scoped editor's own"); // makes the scoped editor's app.people row
    const service = admin().schema("app");
    const p = await service.from("people").select("id").eq("user_id", scoped.userId).single();
    if (p.error) throw p.error;
    const grant = await service.from("memberships").insert({ workspace_id: ws, person_id: p.data.id, role: "editor", scope_node_ids: ["EU-DE"] });
    if (grant.error) throw grant.error;
    seeded = await seedProduct(ws, "Salmon & Rice Adult 12 kg", MARKETS);
  });

  test("[D04.main] Run a check: the main path works end to end, from Run the check through the steps to Fix mode", async ({ page, context, baseURL }) => {
    test.setTimeout(STEP_MS + 60_000);
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${seeded.productId}/check`);
    await page.locator("[data-run-check]").getByRole("button", { name: "Run the check" }).click();
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/products/${seeded.productId}/checks/[0-9a-f-]{36}$`));
    const jobId = page.url().split("/").pop()!;
    // The job is the one app.request_check queued for this product.
    const job = await admin().schema("app").from("jobs").select("kind, product_id, node_ids, payload").eq("id", jobId).single();
    if (job.error) throw job.error;
    expect({ kind: job.data.kind, product_id: job.data.product_id, node_ids: job.data.node_ids }).toEqual({ kind: "check", product_id: seeded.productId, node_ids: MARKETS });
    // The request id Run the check sent travels with the job, where this page reads it for its Sentry events (docs/17).
    expect((job.data.payload as { request_id?: unknown }).request_id).toEqual(expect.any(String));
    // The worker finishes it; on the empty ruleset every result is withheld (D04.must.1), and the page says so.
    await expect(region(page)).toHaveAttribute("data-progress", "withheld", { timeout: STEP_MS });
    const status = page.locator("[data-check-terminal]");
    await expect(status).toContainText("Nothing is Clear.");
    await expect(status.getByRole("heading", { level: 2 })).toHaveText(/^Checked in \d+ (second|minute)/);
    // Two markets × one printed panel: the job's total, all four steps done.
    await expect(step(page, "markets")).toContainText("2 of 2");
    await expect(step(page, "panels")).toContainText("1 panel · 1 language");
    await expect(step(page, "panels")).toContainText("German");
    for (const key of ["read", "panels", "markets", "result"]) await expect(step(page, key)).toHaveAttribute("data-state", "done");
    await expect(step(page, "result")).toContainText(/Checked in \d+/);
    // The chips are per market from the job's own checks: both Not assessed, none Label clear.
    await expect(page.locator('[data-chip="not_assessed"]')).toContainText("Not assessed · Austria, Germany");
    await expect(page.locator('[data-chip="not_assessed"] [data-glyph="not_assessed"]')).toHaveCount(1);
    await expect(page.locator('[data-chip="clear"]')).toHaveCount(0);
    await expect(page.locator("[data-ruleset]")).toContainText(`RULESET ${EMPTY}`);
    await axe(page);
    await page.getByRole("link", { name: "Open Fix mode" }).click();
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/products/${seeded.productId}/report$`));
    expect(errors).toEqual([]);
  });

  test("[T-1115] queued, then running over Realtime: each market × panel counted as it completes, like the S-CHK-001 baseline", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { agoSeconds: 41 });
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(url(job.id));
    await expect(region(page)).toHaveAttribute("data-progress", "queued");
    await expect(checkStatus(page)).toContainText("Label check · Queued");
    await expect(page.locator('[data-step][data-state="waiting"]')).toHaveCount(4);
    await expect(page.locator("[data-stamp]")).toHaveText(/^Queued at \d\d:\d\d:\d\d UTC · .+ elapsed$/);
    await expectLikeBaseline(page, eyebrow(page), "S-CHK-002", S_CHK["S-CHK-002"].eyebrow, maxDiffPixelRatio);
    await expectLikeBaseline(page, headline(page), "S-CHK-002", S_CHK["S-CHK-002"].headline, maxDiffPixelRatio);
    await axe(page);

    await setJob(job.id, { status: "running", progress: { checks: 1 } });
    await expect(region(page)).toHaveAttribute("data-progress", "running", { timeout: 15_000 });
    await expect(checkStatus(page)).toContainText("Checking the label");
    await expect(checkStatus(page)).toContainText("1 of 2 market and language checks done.");
    await expect(step(page, "markets")).toHaveAttribute("data-state", "active");
    await expect(page.locator('[data-market="EU-AT"]')).toContainText("Checked");
    await expect(page.locator('[data-market="EU-DE"]')).toContainText("Checking");
    await expect(page.locator("[data-stamp]")).toHaveText(/^Requested \d\d:\d\d:\d\d UTC · .+ elapsed$/);
    // Nothing is a verdict until the job has finished.
    await expect(page.locator("[data-chips]")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Open Fix mode" })).toHaveCount(0);
    await expectLikeBaseline(page, step(page, "read"), "S-CHK-001", S_CHK["S-CHK-001"].labelRead, maxDiffPixelRatio);
    await expectLikeBaseline(page, eyebrow(page), "S-CHK-001", S_CHK["S-CHK-001"].eyebrow, maxDiffPixelRatio);
    await expectLikeBaseline(page, headline(page), "S-CHK-001", S_CHK["S-CHK-001"].headline, maxDiffPixelRatio);
    await axe(page);

    await setJob(job.id, { progress: { checks: 2 } });
    await expect(step(page, "markets")).toContainText("2 of 2", { timeout: 15_000 });
    await expect(page.locator('[data-market="EU-DE"]')).toContainText("Checked");
    expect(errors).toEqual([]);
  });

  test("[T-1115] reduced motion: the running step holds still, and it pulses otherwise", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 } });
    await signIn(context, editor, baseURL!);
    await page.goto(url(job.id));
    const live = page.locator('[data-step-glyph="active"]');
    await expect(live).toHaveCount(1);
    await expect.poll(() => live.evaluate((el) => getComputedStyle(el).animationName)).toBe("chk-pulse");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await expect.poll(() => live.evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
    await expect.poll(() => page.locator('[data-segment="active"]').evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
  });

  test("[T-1115] slow (S-CHK-003): past the p95 completion time it says so, and the check runs on if the person leaves", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 }, agoSeconds: 200 });
    await signIn(context, editor, baseURL!);
    await page.goto(url(job.id));
    await expect(region(page)).toHaveAttribute("data-slow", "true");
    await expect(checkStatus(page)).toContainText("Label check · Running · slow");
    await expect(checkStatus(page)).toContainText("Still checking");
    await expect(page.locator("[data-slow-note]")).toContainText("The check keeps running if you leave this page.");
    await expect(page.locator("[data-slow-note]").getByRole("link", { name: "Back to product" })).toHaveAttribute("href", `/w/${ws}/products/${seeded.productId}`);
    await expect(page.locator("[data-stamp]")).toContainText("slow after 2 minutes");
    await expectLikeBaseline(page, eyebrow(page), "S-CHK-003", S_CHK["S-CHK-003"].eyebrow, maxDiffPixelRatio);
    await expectLikeBaseline(page, headline(page), "S-CHK-003", S_CHK["S-CHK-003"].headline, maxDiffPixelRatio);
    await expectLikeBaseline(page, page.locator("[data-slow-note] > span"), "S-CHK-003", S_CHK["S-CHK-003"].slowNote, maxDiffPixelRatio);
    await axe(page);
  });

  test("[T-1115] finished (S-CHK-004), watched over Realtime: Checked in n seconds from the job's own timestamps, then on to Fix mode", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 } });
    await signIn(context, editor, baseURL!);
    await page.goto(url(job.id));
    await expect(region(page)).toHaveAttribute("data-progress", "running");
    await setJob(job.id, { status: "succeeded", progress: { outcome: "checked", checks: 2, clear: 1, action: 1, not_assessed: 0 }, updated_at: later(job.createdAt, 38) });
    await expect(page.locator('[data-check-terminal="done"]')).toBeVisible({ timeout: 15_000 });
    await expect(page.locator('[data-check-terminal="done"]').getByRole("heading", { level: 2 })).toHaveText("Checked in 38 seconds");
    await expect(step(page, "result")).toContainText("Checked in 38 seconds");
    await expect(page.locator("[data-stamp]")).toHaveText(/^Requested \d\d:\d\d:\d\d UTC · finished \d\d:\d\d:\d\d UTC$/);
    await expect(page.locator("[data-moving-on]")).toHaveText("Opening Fix mode…");
    await axe(page);
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/products/${seeded.productId}/report$`), { timeout: 10_000 });
  });

  test("[T-1115] finished (S-CHK-004) opened after it finished: it stays, with Open Fix mode, like the baseline", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "succeeded", progress: { outcome: "checked", checks: 2, clear: 1, action: 1, not_assessed: 0 }, agoSeconds: 60 });
    await signIn(context, editor, baseURL!);
    await page.goto(url(job.id));
    await expect(page.locator('[data-check-terminal="done"]')).toBeVisible();
    await expect(page.locator("[data-moving-on]")).toHaveCount(0);
    const openFix = page.getByRole("link", { name: "Open Fix mode" });
    await expect(openFix).toHaveAttribute("href", `/w/${ws}/products/${seeded.productId}/report`);
    await expectLikeBaseline(page, eyebrow(page), "S-CHK-004", S_CHK["S-CHK-004"].eyebrow, maxDiffPixelRatio);
    await expectLikeBaseline(page, step(page, "read"), "S-CHK-004", S_CHK["S-CHK-004"].labelRead, maxDiffPixelRatio);
    await axe(page);
    await expect(page).toHaveURL(new RegExp(`/checks/${job.id}$`));
  });

  test("[T-1115] finished under reduced motion goes straight on to Fix mode", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 } });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await signIn(context, editor, baseURL!);
    await page.goto(url(job.id));
    await expect(region(page)).toHaveAttribute("data-progress", "running");
    await setJob(job.id, { status: "succeeded", progress: { outcome: "checked", checks: 2, clear: 1, action: 1, not_assessed: 0 }, updated_at: later(job.createdAt, 5) });
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/products/${seeded.productId}/report$`), { timeout: 15_000 });
  });

  test("[D04.fail.1] failed (S-CHK-005) for no released ruleset: an alert with how far it got and Back to product, no Retry check (issue 369)", async ({ page, context, baseURL }) => {
    const job = await seedJob(ws, seeded, MARKETS, { status: "failed", last_error: "NoReleasedRuleset: P0003", attempts: 3, progress: { checks: 1 }, agoSeconds: 60 });
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(url(job.id));
    await expect(region(page)).toHaveAttribute("data-progress", "failed");
    const alert = failedAlert(page);
    await expect(alert).toContainText("Market and language checks stopped at 1 of 2. No results were saved from this run.");
    await expect(alert).toContainText("not released");
    await expect(alert).toContainText(`Error reference ${job.id}`);
    await expect(step(page, "markets")).toHaveAttribute("data-state", "stopped");
    await expect(alert.getByRole("link", { name: "Back to product" })).toHaveAttribute("href", `/w/${ws}/products/${seeded.productId}`);
    await expect(page.getByRole("link", { name: "Open Fix mode" })).toHaveCount(0);
    await expectLikeBaseline(page, eyebrow(page), "S-CHK-005", S_CHK["S-CHK-005"].eyebrow, maxDiffPixelRatio);
    await expectLikeBaseline(page, headline(page), "S-CHK-005", S_CHK["S-CHK-005"].headline, maxDiffPixelRatio);
    await axe(page);
    // No Retry check: app.request_check would hand back this same failed job (issue 369). The alert says what starts a new one.
    await expect(alert.getByRole("button")).toHaveCount(0);
    await expect(alert).toContainText("upload a new revision or change the markets");
    expect(errors).toEqual([]);
  });

  test("[T-1111] no-permission: a job about a market outside the person's scope, or of another product, shows nothing", async ({ page, context, baseURL }) => {
    const austria = await seedJob(ws, seeded, ["EU-AT"], { status: "running" });
    await signIn(context, scoped, baseURL!);
    await page.goto(url(austria.id));
    await expect(page.getByText("This check is not one you can open")).toBeVisible();
    await expect(region(page)).toHaveCount(0);
    await expect(page.getByText("Salmon & Rice Adult 12 kg")).toHaveCount(0);
    await axe(page);
    // A job id under another product, and something that is not an id, read the same.
    const other = await seedProduct(ws, "Kitten Salmon 400 g", MARKETS);
    await page.goto(`/w/${ws}/products/${other.productId}/checks/${austria.id}`);
    await expect(page.getByText("This check is not one you can open")).toBeVisible();
    await page.goto(`/w/${ws}/products/${seeded.productId}/checks/not-a-job`);
    await expect(page.getByText("This check is not one you can open")).toBeVisible();
  });

  test("[T-1115] no dead controls: every link on each state resolves, and no state has a button", async ({ page, context, baseURL }) => {
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    const states: { job: string; buttons: string[] }[] = [
      { job: (await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 }, agoSeconds: 200 })).id, buttons: [] },
      { job: (await seedJob(ws, seeded, MARKETS, { status: "succeeded", progress: { outcome: "checked", checks: 2, not_assessed: 2 } })).id, buttons: [] },
      { job: (await seedJob(ws, seeded, MARKETS, { status: "failed", last_error: "boom" })).id, buttons: [] },
    ];
    for (const { job, buttons } of states) {
      await page.goto(url(job));
      await expect(region(page)).toBeVisible();
      const hrefs = await region(page)
        .locator("a")
        .filter({ visible: true })
        .evaluateAll((links) => links.map((a) => a.getAttribute("href")));
      for (const href of new Set(hrefs)) {
        expect(href, `${href} stays on the site`).toMatch(/^\//);
        const response = await page.request.get(href!, { maxRedirects: 0 });
        expect(response.status(), href!).toBeLessThan(400);
      }
      await expect(region(page).locator("button")).toHaveText(buttons);
    }
    expect(errors).toEqual([]);
  });

  test.describe("on a phone (S-CHK-006)", () => {
    test.use({ viewport: { width: 390, height: 844 } });

    test("[T-1115] 390 px: the status, the steps with their segments, and the one action, without the label column", async ({ page, context, baseURL }) => {
      const running = await seedJob(ws, seeded, MARKETS, { status: "running", progress: { checks: 1 } });
      await signIn(context, editor, baseURL!);
      await page.goto(url(running.id));
      await expect(checkStatus(page)).toContainText("Checking the label");
      await expect(page.locator('[data-step]')).toHaveCount(4);
      await expect(page.locator("[data-segment]")).toHaveCount(2);
      await expect(page.getByRole("complementary", { name: "Label being checked" })).toBeHidden();
      await expect(page.locator("[data-markets]")).toBeHidden();
      const width = await page.evaluate(() => document.documentElement.scrollWidth);
      expect(width, "nothing scrolls sideways").toBeLessThanOrEqual(390);
      await axe(page);

      const failed = await seedJob(ws, seeded, MARKETS, { status: "failed", last_error: "boom", progress: { checks: 1 } });
      await page.goto(url(failed.id));
      const back = failedAlert(page).getByRole("link", { name: "Back to product" });
      await expect(back).toBeVisible();
      await expect(headline(page)).toHaveText("Check failed");
      await expectLikeBaseline(page, headline(page), "S-CHK-006", S_CHK["S-CHK-006"].failedHeadline, maxDiffPixelRatio);
      expect((await back.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      await axe(page);
    });
  });
});
