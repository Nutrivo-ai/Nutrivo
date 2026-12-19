// T-303: upload an artwork and extract it (D01), from the product's Upload & scope screen (S-NV2-002, C02), through
// the worker, to what ran per panel (S-NV2-025). Runs on the full local stack (scripts/ci/e2e.sh): Storage, the
// database, the worker's extract handler and the built web app.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { createHash, randomUUID } from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { settled } from "./support/settled";
import { expect, test, type Page } from "@playwright/test";
import { parse } from "yaml";
import { REPO_ROOT } from "../visual/screens";
import { expectLikeBaseline } from "./support/baseline";
import { isLocalDatabase, sql } from "./support/sql";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { FALLBACK_POLL_MS, QUIET_RECHECK_MS, SETTLE_READS_MS } from "../../src/lib/jobs/watch";
import { COPY_DECK_HEADLINE, FAILURE_REMEDY } from "../../src/lib/artwork/describe";
import { RASTER_NOTICE } from "../../src/lib/artwork/upload";

const SYNTH = path.join(REPO_ROOT, "fixtures/synth/out");
const EXTRACTION_MS = 90_000;
const maxDiff = (parse(fs.readFileSync(path.join(REPO_ROOT, "spec/nfr.yaml"), "utf8")) as { quality: { visual_max_diff_pixel_ratio: number } })
  .quality.visual_max_diff_pixel_ratio;
// S-NV2-002 at 1600 px: the "1 · What you have" Artwork card, complete, is the box at x 242, y 116, 294 × 131.
const ARTWORK_CARD = { x: 242, y: 116, width: 294, height: 131, fractionY: 0 };

// S-NV2-025 at 1600 px, compared where T-303 has the data. What is left out is waived on #41
// (https://github.com/Nutrivo-ai/Nutrivo/issues/41#issuecomment-6489086392) until its task lands: the copy-deck
// headline copy, file Size and Fonts embedded, and the text-layer count over the markets' languages (T-401). Since T-309
// (#585) the outlined rows' "From copy deck" cell is compared too: the run's artwork version has a confirmed copy deck
// in Polish and Czech. The headline's copy stays out on purpose: the design's "Content rules ran against the copy you
// provided separately" is not true (copy-deck text is never judged, non-negotiable 4), so the page says
// COPY_DECK_HEADLINE instead (Q6 on #585), a deviation from the design for a founder to confirm. Since T-307 (#194, option 1) the design's Hungarian row is compared too: the product also
// sells in EU-HU, which the file has no panel for, so Hungarian reads Missing from file, Not supplied, Not assessed.
// The state column is drawn since T-304 (D02) and compared since T-306 (#193, option A): the seeded run carries honest
// Not assessed checks, so the Polish and Czech cells match the design. The four live-text cells stay waived on #41: the
// design shows Clear and Action needed there, and the local stack's only ruleset, 0000.00-empty, encodes nothing, so
// private.verdict_guard rightly withholds every verdict (no rule, no verdict). They come out of the waiver with
// option B, a local, accepted, fully encoded fixture ruleset (a db and content follow-up to #193).
const VERDICT = { x: 528, y: 0, width: 98 };
const S_NV2_025 = {
  // The headline frame: its edge and rules. The copy inside is the copy-deck scenario's, and its length sets where the
  // bottom rule falls, so the comparison stops above it.
  headline: { x: 242, y: 91, width: 626, height: 170, fractionY: 0, exclude: [{ x: 12, y: 12, width: 602, height: 158 }] },
  // "What ran, per language panel" and the four live-text rows: Language, Source, Read and Measured.
  table: { x: 242, y: 307, width: 626, height: 205, fractionY: 0, exclude: [{ ...VERDICT, height: 205 }] },
  // The outlined rows, every cell: Language, Source, "From copy deck" (T-309), Measured and state.
  outlined: (y: number) => ({ x: 242, y, width: 626, height: 40, fractionY: 0 }),
  // T-307: the Hungarian row, Missing from file, every cell (the design's seventh row, one row below Czech).
  missing: { x: 242, y: 627, width: 626, height: 40, fractionY: 0 },
  // File as received, without its Size and Fonts embedded rows and the text-layer count.
  facts: {
    x: 890,
    y: 422,
    width: 300,
    height: 263,
    fractionY: 0,
    exclude: [
      { x: 0, y: 77, width: 300, height: 34 },
      { x: 0, y: 145, width: 300, height: 34 },
      { x: 150, y: 179, width: 150, height: 34 },
    ],
  },
};

// The design's markets the default plan ({EU}) holds, one per EU panel language. UK-GB (English) is outside the plan,
// and the page leaves a market outside it out (J04.must.1).
const DESIGN_MARKETS = ["EU-CZ", "EU-DE", "EU-FR", "EU-NL", "EU-PL"];
const EMPTY_RULESET = "0000.00-empty";

/**
 * The design's partial extraction, then its check, as rows the worker writes: four live-text panels and two outlined
 * ones, then one check per panel × market at the local stack's only ruleset, 0000.00-empty. Every node × domain there
 * is not_encoded, so every check is Not assessed with a withheld finding per coverage row, carrying its gap_id
 * (engine/core.py evaluate_check, engine/store.py PgCheckStore.write). Coverage is read from ref, never made up here.
 */
async function seedDesignRun(workspaceId: string, productId: string) {
  const service = admin().schema("app");
  const nodes = await service.from("product_nodes").insert(DESIGN_MARKETS.map((node_id) => ({ workspace_id: workspaceId, product_id: productId, node_id })));
  if (nodes.error) throw nodes.error;
  const sha = randomUUID().replace(/-/g, "").padEnd(64, "0");
  const av = await service
    .from("artwork_versions")
    .insert({
      workspace_id: workspaceId,
      product_id: productId,
      version: 1,
      file_sha256: sha,
      storage_path: `${workspaceId}/${productId}/${sha}.pdf`,
      file_name: "SR-ADULT-12KG-v4.pdf",
      mime_type: "application/pdf",
      page_count: 3,
      is_new_artwork: true,
      created_at: "2026-08-24T09:12:00Z",
    })
    .select("id")
    .single();
  if (av.error) throw av.error;
  const run = await service
    .from("extraction_runs")
    .insert({
      workspace_id: workspaceId,
      product_id: productId,
      artwork_version_id: av.data.id,
      engine: "pdfium",
      engine_version: "e2e",
      idempotency_key: `e2e:${av.data.id}`,
      status: "partial",
      failure_codes: ["outlined_text"],
      started_at: "2026-08-24T09:12:00Z",
      finished_at: "2026-08-24T09:12:30Z",
    })
    .select("id")
    .single();
  if (run.error) throw run.error;
  const design: [string, number | null][] = [["de", 214], ["fr", 209], ["nl", 198], ["en-GB", 186], ["pl", null], ["cs", null]];
  const base = { workspace_id: workspaceId, product_id: productId, artwork_version_id: av.data.id, extraction_run_id: run.data.id };
  const panels = await service
    .from("artwork_panels")
    .insert(
      design.map(([language, strings], i) => ({
        ...base,
        page: Math.floor(i / 2),
        panel_index: i,
        bbox_mm: [0, 0, 10, 10],
        language,
        status: strings == null ? "not_assessable" : "extracted",
        failure_code: strings == null ? "outlined_text" : null,
      })),
    )
    .select("id, panel_index");
  if (panels.error) throw panels.error;
  for (const p of panels.data) {
    const strings = design[p.panel_index][1] ?? 0;
    if (!strings) continue;
    const rows = Array.from({ length: strings }, (_, n) => ({
      workspace_id: workspaceId,
      product_id: productId,
      panel_id: p.id,
      text: `string ${n}`,
      bbox_mm: [0, 0, 1, 1],
    }));
    const inserted = await service.from("text_objects").insert(rows);
    if (inserted.error) throw inserted.error;
  }
  await seedEmptyRulesetCheck(workspaceId, productId, av.data.id, sha, panels.data.map((p) => ({ id: p.id, language: design[p.panel_index][0] })));
  seedConfirmedCopyDeck(workspaceId, productId, av.data.id);
  return av.data.id as string;
}

/** The check job's rows at 0000.00-empty, as PgCheckStore.write leaves them: checks, findings, then product_nodes. */
/**
 * T-309: the design's copy deck for the outlined Polish and Czech panels, read and confirmed by a person, as
 * app.confirm_copy_deck leaves it. Written as postgres: a deck and its confirmation are never the service role's to
 * write (T-308), and the upload and mapping screens wait for their design (T-312).
 */
function seedConfirmedCopyDeck(workspaceId: string, productId: string, artworkVersionId: string) {
  const sha = createHash("sha256").update(`t309:${artworkVersionId}`).digest("hex");
  sql(`do $$
declare
  ws uuid := '${workspaceId}'; prod uuid := '${productId}'; av uuid := '${artworkVersionId}';
  deck uuid := gen_random_uuid(); rd uuid := gen_random_uuid(); conf uuid := gen_random_uuid();
  me uuid := (select person_id from app.memberships where workspace_id = '${workspaceId}' and role = 'admin' limit 1);
begin
  insert into app.copy_decks (id, workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_name, file_format)
    values (deck, ws, prod, av, '${sha}', ws::text || '/' || prod::text || '/' || av::text || '/${sha}.xlsx',
            'SR-ADULT-12KG-copy.xlsx', 'xlsx');
  insert into app.copy_deck_reads (id, workspace_id, product_id, copy_deck_id, status, text_count, languages, reader_version)
    values (rd, ws, prod, deck, 'read', 2, '{cs,pl}', 'e2e');
  insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
    values (ws, prod, deck, rd, 0, 'Karma pełnoporcjowa dla psów dorosłych', '{"kind":"sheet_cell"}', 'pl', 'species_and_use', 0.95),
           (ws, prod, deck, rd, 1, 'Kompletní krmivo pro dospělé psy', '{"kind":"sheet_cell"}', 'cs', 'species_and_use', 0.95);
  insert into app.copy_deck_confirmations (id, workspace_id, product_id, copy_deck_id, read_id, languages, corrected, confirmed_by)
    values (conf, ws, prod, deck, rd, '{cs,pl}', 0, me);
  insert into app.copy_deck_mappings (workspace_id, product_id, copy_deck_id, confirmation_id, text_id, language, section, corrected)
    select ws, prod, deck, conf, t.id, t.language, t.section, false from app.copy_deck_texts t where t.read_id = rd;
end $$;`);
}

async function seedEmptyRulesetCheck(
  workspaceId: string,
  productId: string,
  artworkVersionId: string,
  sha: string,
  panels: { id: string; language: string }[],
) {
  const service = admin().schema("app");
  const coverage = await admin()
    .schema("ref")
    .from("coverage_nodes")
    .select("node_id, domain, state, gap_id")
    .eq("ruleset_version", EMPTY_RULESET)
    .in("node_id", DESIGN_MARKETS)
    .order("node_id")
    .order("domain");
  if (coverage.error) throw coverage.error;
  // The honest baseline: nothing is encoded, so nothing here can be Clear (non-negotiable 3).
  expect(coverage.data.length).toBeGreaterThan(0);
  for (const c of coverage.data) expect([c.state, c.gap_id ? "gap" : null]).toEqual(["not_encoded", "gap"]);
  const job = await service
    .from("jobs")
    .insert({
      workspace_id: workspaceId,
      kind: "check",
      status: "succeeded",
      idempotency_key: `e2e:check:${artworkVersionId}`,
      payload: { product_id: productId, artwork_version_id: artworkVersionId, ruleset_version: EMPTY_RULESET, node_ids: DESIGN_MARKETS },
    })
    .select("id")
    .single();
  if (job.error) throw job.error;
  for (const node_id of DESIGN_MARKETS) {
    const checks = await service
      .from("checks")
      .insert(
        panels.map((p) => ({
          workspace_id: workspaceId,
          job_id: job.data.id,
          product_id: productId,
          node_id,
          artwork_version_id: artworkVersionId,
          panel_id: p.id,
          language: p.language,
          artwork_sha: sha,
          ruleset_version: EMPTY_RULESET,
          label_state: "not_assessed",
        })),
      )
      .select("id, panel_id, language");
    if (checks.error) throw checks.error;
    const findings = checks.data.flatMap((check) =>
      coverage.data
        .filter((c) => c.node_id === node_id)
        .map((c) => ({
          workspace_id: workspaceId,
          check_id: check.id,
          product_id: productId,
          node_id,
          rule_key: null,
          gap_id: c.gap_id,
          kind: c.domain === "registration" ? "registration" : "label",
          state: "not_assessed",
          provenance: "not_assessed",
          reason_code: "not_encoded",
          message: `Not assessed (${c.domain}).`,
          citation: null,
          panel_id: check.panel_id,
          language: check.language,
        })),
    );
    const inserted = await service.from("check_findings").insert(findings);
    if (inserted.error) throw inserted.error;
  }
  const updated = await service
    .from("product_nodes")
    .update({ label_state: "not_assessed", ruleset_version: EMPTY_RULESET, open_actions: 0, last_check_job_id: job.data.id })
    .eq("product_id", productId)
    .in("node_id", DESIGN_MARKETS);
  if (updated.error) throw updated.error;
}

function fixture(name: string) {
  const file = path.join(SYNTH, `${name}.pdf`);
  if (!fs.existsSync(file)) {
    // The synthetic labels are generated, never committed (fixtures/synth/README.md).
    execFileSync("uv", ["run", "python", "../fixtures/synth/generate.py", "--out", "../fixtures/synth/out"], {
      cwd: path.join(REPO_ROOT, "worker"),
      stdio: "inherit",
    });
  }
  return file;
}

function watch(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => r.status() >= 500 && errors.push(`${r.status()} ${r.url()}`));
  return errors;
}

async function axe(page: Page) {
  await settled(page);
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

/**
 * A product to upload into. No RPC creates a product yet (C02 step 2 needs one; asked on #41), so the test makes it as
 * the service role; the app itself never writes products.
 */
async function product(workspaceId: string, name: string) {
  const service = admin();
  const fam = await service.schema("app").from("families").insert({ workspace_id: workspaceId, name }).select("id").single();
  if (fam.error) throw fam.error;
  const prod = await service
    .schema("app")
    .from("products")
    .insert({ workspace_id: workspaceId, family_id: fam.data.id, name, stage: "in_development" })
    .select("id")
    .single();
  if (prod.error) throw prod.error;
  return prod.data.id as string;
}

test.describe("upload and extract", () => {
  test.skip(!haveStack(), "needs the local Supabase stack and the worker: run through scripts/ci/e2e.sh (make e2e)");
  test.describe.configure({ mode: "serial" });

  let editor: Person, viewer: Person;
  let ws: string;

  test.beforeAll(async () => {
    [editor, viewer] = await Promise.all([person("t303-editor"), person("t303-viewer")]);
    ws = await workspace(editor, "Halden Upload Test");
    await workspace(viewer, "Viewer's own"); // app.people rows are made by the RPCs; this one makes the viewer's
    const service = admin();
    const { data: v, error } = await service.schema("app").from("people").select("id").eq("user_id", viewer.userId).single();
    if (error) throw error;
    const grant = await service.schema("app").from("memberships").insert({ workspace_id: ws, person_id: v.id, role: "viewer" });
    if (grant.error) throw grant.error;
    // Each test's product is its own recipe. This spec tests uploads, not the free allowance (B02 is products.spec.ts),
    // so the workspace gets room for its recipes rather than Free's one (D-34, T-1117).
    const room = await service.schema("app").from("allowances").update({ recipes_allowed: 100 }).eq("workspace_id", ws);
    if (room.error) throw room.error;
  });

  const card = (page: Page) => page.locator("[data-artwork-card]").filter({ visible: true });

  test("[D01.main] Upload artwork and extract: the main path works end to end", async ({ page, context, baseURL }) => {
    test.setTimeout(EXTRACTION_MS + 60_000);
    const productId = await product(ws, "Salmon & Rice Adult 12 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    await expect(page.getByRole("heading", { level: 1, name: "Salmon & Rice Adult 12 kg" })).toBeVisible();
    await expect(page.getByText("Not uploaded")).toBeVisible();
    await axe(page);

    // Choose the file: signed upload, register_artwork, then extraction progress over app.jobs.
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    // Named as the design names it, so the card can be compared with S-NV2-002.
    const named = { name: "salmon-rice-12kg-v7.pdf", mimeType: "application/pdf", buffer: fs.readFileSync(fixture("clean_3lang")) };
    await (await chooser).setFiles(named);
    await expect(card(page)).toHaveAttribute("data-artwork-card", "succeeded", { timeout: EXTRACTION_MS });
    await expect(card(page)).toContainText("Complete");
    await expect(card(page)).toContainText("salmon-rice-12kg-v7.pdf · vector text extracted");
    await axe(page);
    await page.reload(); // the card as a later visit draws it, without the upload control's transient state
    await expectLikeBaseline(page, card(page), "S-NV2-002", ARTWORK_CARD, maxDiff);

    // The database holds what the screen says: one version, one run, three panels with text objects.
    const service = admin();
    const versions = await service.schema("app").from("artwork_versions").select("id, storage_path, file_sha256").eq("product_id", productId);
    expect(versions.data).toHaveLength(1);
    const [av] = versions.data!;
    expect(av.storage_path).toBe(`${ws}/${productId}/${av.file_sha256}.pdf`);
    const job = await service.schema("app").from("jobs").select("status, progress").eq("idempotency_key", `extract:${av.id}`).single();
    expect(job.data).toMatchObject({ status: "succeeded", progress: { stage: "done", panels: 3, panels_extracted: 3 } });

    // What ran, per panel.
    await page.getByRole("link", { name: "What ran, per panel →" }).click();
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/products/${productId}/artwork/${av.id}$`));
    await expect(page.getByRole("heading", { level: 1, name: "Extraction" })).toBeVisible();
    await expect(page.locator('[data-run-status="succeeded"]')).toContainText("3 of 3 panels");
    const rows = page.locator("tr[data-panel]");
    await expect(rows).toHaveCount(3);
    await expect(rows.and(page.locator('[data-panel-status="extracted"]'))).toHaveCount(3);
    await expect(page.getByText("Not assessed because of this file")).toHaveCount(0);
    await axe(page);
    await page.getByRole("link", { name: "← Back to upload & scope" }).click();
    await expect(page).toHaveURL(new RegExp(`/products/${productId}/check$`));
    expect(errors).toEqual([]);
  });

  test("[D01.fail.1][T-313] a raster upload is told what it gets before a file is chosen, and is never counted as panels", async ({
    page,
    context,
    baseURL,
  }) => {
    test.setTimeout(EXTRACTION_MS + 60_000);
    const productId = await product(ws, "Photo Adult 2 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    // Before any file is chosen, the drop zone says photos are not read and asks for the print PDF with live text.
    const notice = page.locator("[data-dropzone] [data-raster-notice]");
    await expect(notice).toHaveText(RASTER_NOTICE);
    await axe(page);

    // An image still uploads, to its Not readable result.
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    // A 1 × 1 PNG: the worker types it by its signature and never reads its pixels (docs/06 "Raster uploads").
    const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");
    await (await chooser).setFiles({ name: "pack-photo.png", mimeType: "image/png", buffer: png });
    await expect(card(page)).toHaveAttribute("data-artwork-card", "failed", { timeout: EXTRACTION_MS });
    await expect(card(page)).toContainText("Not readable");
    await expect(card(page)).toContainText("pack-photo.png · raster image · no live text");

    await page.getByRole("link", { name: "What ran, per panel →" }).click();
    const headline = page.locator('[data-run-status="failed"]');
    await expect(headline).toHaveText("Not readable · image file · no panels read");
    await expect(page.locator("[data-artwork-headline]")).toContainText("not read at launch");
    // The remedy: the print PDF with live text.
    await expect(page.getByText(FAILURE_REMEDY.rasterised)).toBeVisible();
    await expect(page.getByText(/\b\d+ of \d+ panels?\b/)).toHaveCount(0);
    await expect(page.getByText("No panels read · image file")).toBeVisible();
    const rows = page.locator("tr[data-panel]");
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText("Whole image");
    await expect(rows.first()).toHaveAttribute("data-panel-state", "not_assessed");
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[C02.fail.1] An unsupported file type is rejected before upload.", async ({ page, context, baseURL }) => {
    const productId = await product(ws, "Lamb Adult 3 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    const sent: string[] = [];
    page.on("request", (r) => {
      if (/\/storage\/v1\/|register_artwork/.test(r.url())) sent.push(`${r.method()} ${r.url()}`);
    });
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    await (await chooser).setFiles({ name: "label.pdf", mimeType: "application/pdf", buffer: Buffer.from("GIF89a, renamed") });
    await expect(page.getByText("This file was not uploaded")).toBeVisible();
    await expect(page.getByText("This is not a PDF, Illustrator, PNG, JPEG, HEIC or TIFF file.")).toBeVisible();
    await axe(page);
    expect(sent).toEqual([]);
    const listed = await admin().storage.from("artwork").list(`${ws}/${productId}`);
    expect(listed.data ?? []).toEqual([]);
    const versions = await admin().schema("app").from("artwork_versions").select("id").eq("product_id", productId);
    expect(versions.data).toEqual([]);

    // The state's one action opens the file chooser again.
    const again = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose another file" }).click();
    await again;
    expect(errors).toEqual([]);
  });

  test("a partly outlined artwork persists what was read and names what was not", async ({ page, context, baseURL }) => {
    test.setTimeout(EXTRACTION_MS + 60_000);
    const productId = await product(ws, "Grain Free Adult 2 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    await (await chooser).setFiles(fixture("mixed_9panels"));
    await expect(card(page)).toHaveAttribute("data-artwork-card", "partial", { timeout: EXTRACTION_MS });
    await expect(card(page)).toContainText("Partial");
    await page.getByRole("link", { name: "What ran, per panel →" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Partial extraction" })).toBeVisible();
    await expect(page.locator("tr[data-panel]")).toHaveCount(9);
    await expect(page.locator('tr[data-panel-status="not_assessable"]').first()).toContainText("Not measured");
    await expect(page.getByText("Not assessed because of this file")).toBeVisible();
    await expect(page.getByText("How to get the geometry check")).toBeVisible();
    await axe(page);
    await page.getByRole("link", { name: "Upload another file" }).click();
    await expect(page).toHaveURL(new RegExp(`/products/${productId}/check$`));
    // Back on the upload screen, the card shows the partial result and the next version can be uploaded.
    await expect(page.getByRole("button", { name: "Upload a new version" })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("[T-309] S-NV2-025 matches its design baseline at 1600 px where T-303, T-306 and T-309 have the data (waived parts on #41)", async ({ page, context, baseURL }) => {
    // #625: the confirmed copy deck is seeded as postgres through sql(), which runs only on the local stack's database
    // (a deck and its confirmation are never the service role's to write, T-308). Against staging it is skipped, not failed.
    test.skip(
      !!process.env.DATABASE_URL && !isLocalDatabase(process.env.DATABASE_URL),
      "seeds the confirmed copy deck as postgres, which only the local stack allows (#625)",
    );
    const productId = await product(ws, "Salmon & Rice Adult Dry 12 kg");
    const artworkId = await seedDesignRun(ws, productId);
    // T-307: a market the file has no language for, as the design's Hungarian row. It has no check of its own. The seed
    // gives every panel a language, the outlined ones included (the design's file, as a person's panel-language
    // correction, T-1206, would leave it); the worker gives an outlined panel 'und', and then nothing is listed as
    // missing (describe.test.ts), because that panel may be the missing language.
    const hu = await admin().schema("app").from("product_nodes").insert({ workspace_id: ws, product_id: productId, node_id: "EU-HU" });
    if (hu.error) throw hu.error;
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/artwork/${artworkId}`);
    await expect(page.getByRole("heading", { level: 1, name: "Partial extraction" })).toBeVisible();
    await expect(page.locator("tr[data-panel]")).toHaveCount(6);
    // Every panel is Not assessed at 0000.00-empty with its gaps' reason, never Clear; the outlined ones keep theirs.
    for (const i of [0, 1, 2, 3, 4, 5]) {
      const row = page.locator(`tr[data-panel="${i}"]`);
      await expect(row).toHaveAttribute("data-panel-state", "not_assessed");
      await expect(row).toHaveAttribute("data-reason-codes", i >= 4 ? "outlined_text not_encoded" : "not_encoded");
      await expect(row.locator("td").last()).toContainText("Not assessed");
    }
    // [T-307] Missing from file: Hungarian, once, Not assessed with its reason code, and named under Not assessed.
    const missing = page.locator("tr[data-panel-missing]");
    await expect(missing).toHaveCount(1);
    await expect(missing).toHaveAttribute("data-panel-missing", "hu");
    await expect(missing).toHaveAttribute("data-panel-state", "not_assessed");
    await expect(missing).toHaveAttribute("data-reason-codes", "language_not_in_file");
    await expect(missing).toContainText("Hungarian");
    await expect(missing).toContainText("Missing from file");
    await expect(missing).toContainText("Not supplied");
    // Contract 4 exception (founder, 13 Dec 2026, #194): no stored finding, so no gap_id; it says so, like the engine's withholds.
    await expect(missing.locator("td[data-gap-id]")).toHaveAttribute("data-gap-id", "");
    await expect(missing).toContainText("no coverage gap recorded");
    await expect(page.getByText("Hungarian panel entirely — not present in the file")).toBeVisible();
    // [T-309] The outlined Polish and Czech panels read From copy deck (Q3 on #585), and stay Not measured and Not
    // assessed: the copy deck's text is never judged. The headline says so instead of the design's copy (Q6).
    for (const i of [4, 5]) {
      const cell = page.locator(`tr[data-panel="${i}"] td[data-text-source]`);
      await expect(cell).toHaveAttribute("data-text-source", "copy_deck");
      await expect(cell).toHaveText("From copy deck");
      await expect(page.locator(`tr[data-panel="${i}"]`)).toContainText("Not measured");
    }
    await expect(page.locator("[data-artwork-headline]")).toContainText(COPY_DECK_HEADLINE);
    await expect(page.locator("[data-artwork-headline]")).not.toContainText("Content rules ran");
    await axe(page);
    await expectLikeBaseline(page, page.locator("[data-artwork-headline]"), "S-NV2-025", S_NV2_025.headline, maxDiff);
    await expectLikeBaseline(page, page.locator("[data-panel-table]"), "S-NV2-025", S_NV2_025.table, maxDiff);
    await expectLikeBaseline(page, page.locator('tr[data-panel="4"]'), "S-NV2-025", S_NV2_025.outlined(511), maxDiff);
    await expectLikeBaseline(page, page.locator('tr[data-panel="5"]'), "S-NV2-025", S_NV2_025.outlined(569), maxDiff);
    await expectLikeBaseline(page, missing, "S-NV2-025", S_NV2_025.missing, maxDiff);
    await expectLikeBaseline(page, page.locator("[data-file-facts]"), "S-NV2-025", S_NV2_025.facts, maxDiff);
    expect(errors).toEqual([]);
  });

  test("a viewer sees the no-permission state, and an unknown product reads as not found", async ({ page, context, baseURL }) => {
    const productId = await product(ws, "Senior 7+ 12 kg");
    await signIn(context, viewer, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    await expect(page.getByText("Your role cannot open Upload & scope")).toBeVisible();
    await expect(page.locator("[data-dropzone]")).toHaveCount(0);
    await expect(page.locator("input[type=file]")).toHaveCount(0);
    await axe(page);
    await signIn(context, editor, baseURL!);
    await page.goto(`/w/${ws}/products/${randomUUID()}/check`);
    await expect(page.getByText("This product is not in this workspace")).toBeVisible();
    await page.goto(`/w/${ws}/products/${productId}/artwork/${randomUUID()}`);
    await expect(page.getByText("This artwork is not in this workspace")).toBeVisible();
    await axe(page);
    await page.getByRole("link", { name: "Open the board" }).click();
    await expect(page).toHaveURL(new RegExp(`/w/${ws}/board$`));
    expect(errors).toEqual([]);
  });

  test("no dead controls on Upload & scope: every button and link in the screen does something", async ({ page, context, baseURL }) => {
    const productId = await product(ws, "Puppy Chicken 2 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    const controls = page.locator('main[data-screen="S-NV2-002"]').locator("a, button").filter({ visible: true });
    // T-401 added the markets and stage controls beside the artwork card, and, on the free plan with one label left
    // (earlier tests here used two), the last-label panel's two controls; T-402 the classification editor's button;
    // T-505 the closing bar's Run the check.
    await expect(page.getByRole("button", { name: "Choose a file" })).toBeVisible();
    // textContent, not innerText: the classification button is set in uppercase by CSS.
    const names = (await controls.evaluateAll((els) => els.map((e) => e.textContent ?? ""))).map((t) => t.trim()).sort();
    expect(names.filter((n) => !["See what a plan costs for this workspace", "Not now"].includes(n))).toEqual([
      "Add markets",
      "Change stage",
      "Choose a file",
      "Confirm or correct these values",
      "Run the check",
    ]);
    // T-505: Run the check is disabled, with its reason, until the product has an extracted artwork and a market.
    await expect(page.getByRole("button", { name: "Run the check" })).toBeDisabled();
    await expect(page.locator("[data-run-blocked]")).toHaveText(/Upload the artwork first/);
    if (names.includes("Not now")) {
      await expect(page.getByRole("link", { name: "See what a plan costs for this workspace" })).toHaveAttribute("href", `/w/${ws}/billing/plans`);
      await page.getByRole("button", { name: "Not now" }).click();
      await expect(page.locator("[data-last-label]")).toHaveCount(0);
    }
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    await chooser;
    await page.getByRole("button", { name: "Add markets" }).click();
    await expect(page.getByRole("checkbox", { name: "DE", exact: true })).toBeVisible();
    // Change stage is disabled until another stage is picked, then submits.
    await expect(page.getByRole("button", { name: "Change stage" })).toBeDisabled();
    await page.getByLabel("Change to").selectOption("active");
    await expect(page.getByRole("button", { name: "Change stage" })).toBeEnabled();
    // T-402: "3 · Which rulebook applies" opens the classification editor (its own spec covers the save).
    await page.getByRole("button", { name: "Confirm or correct these values" }).click();
    await expect(page.getByRole("form", { name: "Confirm the classification" })).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
    await expect(page.getByRole("form", { name: "Confirm the classification" })).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  // T-305: app.jobs is in the supabase_realtime publication, so progress arrives over Realtime under RLS and the web
  // no longer re-reads the job every 2 s. The register_artwork request's x-request-id reaches the job's payload.
  test("[T-305][D01.main] upload progress arrives over Realtime, with no steady re-read, and the job carries the request id", async ({
    page,
    context,
    baseURL,
  }) => {
    test.setTimeout(EXTRACTION_MS + 60_000);
    const productId = await product(ws, "Realtime progress 3 kg");
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    const jobReads: string[] = [];
    let requestId: string | undefined;
    let socket = false;
    // Joins of the job's channel (topic realtime:job:<id>, lib/jobs/useJob.ts): the first, and one per rejoin after the
    // channel dropped. Issue #559: on staging the channel dropped once mid-extraction and the watcher, as designed,
    // read again when it was live (7 reads), which a fixed bound of 4 counted as a steady re-read.
    let joins = 0;
    page.on("websocket", (w) => {
      if (!w.url().includes("/realtime/v1/websocket")) return;
      socket = true;
      w.on("framesent", (f) => {
        const text = typeof f.payload === "string" ? f.payload : f.payload.toString("utf8");
        if (text.includes("phx_join") && text.includes("realtime:job:")) joins++;
      });
    });
    page.on("request", (r) => {
      if (/\/rest\/v1\/jobs\b/.test(r.url()) && r.method() === "GET") jobReads.push(r.url());
      if (/\/rest\/v1\/rpc\/register_artwork/.test(r.url())) requestId = r.headers()["x-request-id"];
    });
    await page.goto(`/w/${ws}/products/${productId}/check`);
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose a file" }).click();
    const started = Date.now();
    await (await chooser).setFiles({ name: "realtime-3kg.pdf", mimeType: "application/pdf", buffer: fs.readFileSync(fixture("clean_3lang")) });
    await expect(card(page)).toHaveAttribute("data-artwork-card", "succeeded", { timeout: EXTRACTION_MS });
    const elapsed = Date.now() - started;

    expect(socket).toBe(true);
    expect(joins).toBeGreaterThanOrEqual(1);
    // What lib/jobs/watch.ts reads, and nothing more: one read to find the job; per join of its channel, one read when
    // the subscription is live and the settle reads; one quiet re-check per QUIET_RECHECK_MS without a change; and,
    // only if the channel dropped, a fallback read per FALLBACK_POLL_MS until it was live again. With one join and an
    // extraction under 30 s that is the 4 of before; a steady 2 s re-read would exceed it many times over.
    const perJoin = 1 + SETTLE_READS_MS.length;
    const quiet = Math.floor(elapsed / QUIET_RECHECK_MS);
    const fallback = joins > 1 ? Math.floor(elapsed / FALLBACK_POLL_MS) : 0;
    expect(jobReads.length, `${jobReads.length} reads, ${joins} joins, ${elapsed} ms`).toBeLessThanOrEqual(1 + perJoin * joins + quiet + fallback);
    expect(requestId).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    const service = admin().schema("app");
    const av = await service.from("artwork_versions").select("id").eq("product_id", productId).single();
    const job = await service.from("jobs").select("payload").eq("idempotency_key", `extract:${av.data!.id}`).single();
    expect(job.data!.payload).toEqual({ artwork_version_id: av.data!.id, request_id: requestId });
    expect(errors).toEqual([]);
  });

  test("[T-305][D01.main] a failed extraction offers a retry that runs the same job again to the end", async ({ page, context, baseURL }) => {
    test.setTimeout(EXTRACTION_MS + 60_000);
    const productId = await product(ws, "Retry extraction 5 kg");
    // A file that is stored and registered, and a job the worker gave up on: as if Storage had been unreachable.
    const buffer = fs.readFileSync(fixture("clean_3lang"));
    const sha = createHash("sha256").update(buffer).digest("hex");
    const storagePath = `${ws}/${productId}/${sha}.pdf`;
    const service = admin();
    const up = await service.storage.from("artwork").upload(storagePath, buffer, { contentType: "application/pdf", upsert: true });
    if (up.error) throw up.error;
    const av = await service
      .schema("app")
      .from("artwork_versions")
      .insert({ workspace_id: ws, product_id: productId, version: 1, file_sha256: sha, storage_path: storagePath,
                file_name: "retry-5kg.pdf", mime_type: "application/pdf", is_new_artwork: false })
      .select("id")
      .single();
    if (av.error) throw av.error;
    const failed = await service
      .schema("app")
      .from("jobs")
      .insert({ kind: "extract", workspace_id: ws, idempotency_key: `extract:${av.data.id}`, status: "failed", attempts: 5,
                payload: { artwork_version_id: av.data.id }, last_error: `artwork version ${av.data.id}: the file is missing from storage` })
      .select("id")
      .single();
    if (failed.error) throw failed.error;

    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/products/${productId}/check`);
    await expect(page.getByText("This artwork could not be read")).toBeVisible();
    await expect(page.getByText("The file never reached storage")).toBeVisible();
    await axe(page);

    let requestId: string | undefined;
    page.on("request", (r) => {
      if (/\/rest\/v1\/rpc\/retry_extraction/.test(r.url())) requestId = r.headers()["x-request-id"];
    });
    await page.getByRole("button", { name: "Retry extraction" }).click();
    await expect(card(page)).toHaveAttribute("data-artwork-card", "succeeded", { timeout: EXTRACTION_MS });
    await expect(page.getByText("This artwork could not be read")).toHaveCount(0);

    const job = await service.schema("app").from("jobs").select("id, status, payload").eq("idempotency_key", `extract:${av.data.id}`).single();
    expect(job.data).toMatchObject({ id: failed.data.id, status: "succeeded", payload: { artwork_version_id: av.data.id, request_id: requestId } });
    const audit = await service.schema("app").from("audit_events").select("kind").eq("object_id", failed.data.id).eq("kind", "extraction.retried");
    expect(audit.data).toHaveLength(1);
    expect(errors).toEqual([]);
  });

  test("[T-305] a change to the job reaches the screen over Realtime, with no read of app.jobs", async ({ page, context, baseURL }) => {
    test.setTimeout(60_000);
    const productId = await product(ws, "Realtime only 1 kg");
    // A registered artwork whose job stays queued: no pgmq message, so the worker never takes it.
    const service = admin().schema("app");
    const sha = randomUUID().replace(/-/g, "").padEnd(64, "0");
    const av = await service
      .from("artwork_versions")
      .insert({ workspace_id: ws, product_id: productId, version: 1, file_sha256: sha, storage_path: `${ws}/${productId}/${sha}.pdf`,
                file_name: "realtime-1kg.pdf", mime_type: "application/pdf", is_new_artwork: false })
      .select("id")
      .single();
    if (av.error) throw av.error;
    const job = await service
      .from("jobs")
      .insert({ kind: "extract", workspace_id: ws, idempotency_key: `extract:${av.data.id}`, payload: { artwork_version_id: av.data.id } })
      .select("id")
      .single();
    if (job.error) throw job.error;

    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    const jobReads: number[] = [];
    page.on("request", (r) => {
      if (/\/rest\/v1\/jobs\b/.test(r.url()) && r.method() === "GET") jobReads.push(Date.now());
    });
    await page.goto(`/w/${ws}/products/${productId}/check`);
    await expect(page.getByText("Queued for extraction · realtime-1kg.pdf")).toBeVisible();
    // Past the settle reads: a 2 s poll would have read about six times by now.
    await page.waitForTimeout(9_000);
    expect(jobReads.length).toBeLessThanOrEqual(4);
    const before = jobReads.length;

    const up = await service.from("jobs").update({ status: "running", progress: { stage: "extracting" } }).eq("id", job.data.id);
    if (up.error) throw up.error;
    await expect(page.getByText("Finding panels, languages and text · realtime-1kg.pdf")).toBeVisible({ timeout: 10_000 });
    expect(jobReads.length).toBe(before); // delivered by Realtime, not read
    expect(errors).toEqual([]);
  });
});
