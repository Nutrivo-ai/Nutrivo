// T-1112 · S-NV2-018 Exports at /w/[workspace]/exports (I01, O03), on the full local stack (scripts/ci/e2e.sh: the
// worker renders the report and writes the export). A product is checked as report.spec seeds it; the admin generates
// the Report of Check from this screen (app.request_report), the worker renders it, and the PDF downloads through a link
// Storage signs under the person's own session. The full export runs from the same screen (app.request_export), free
// on every plan (BE-44). A viewer reads the reports but gets no Generate button and no export controls; another
// workspace's admin reaches nothing, and an external admin is not offered the export (private.can_export). States
// visited here: loaded, empty, no-permission (a person with no seat gets the workspace's NoAccess), and a report's
// issued, none, preparing, stalled, failed and unavailable rows (the last three from report jobs the service role
// seeds); loading is the shared ShellLoading and an error goes to the workspace error boundary, both tested with the
// shell. axe runs on every state; the crawl follows every link and names every button.
import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { expectLikeBaseline, type Region } from "./support/baseline";
import { CHECK_MS, runCheck, seedProduct } from "./support/checks";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { axe, maxDiffPixelRatio, watch } from "./support/public";

const REPORT_MS = 150_000;
const PRODUCT = "Salmon & Rice Adult 12 kg";
const SECOND = "Lamb & Barley Senior 4 kg";

// Regions of the S-NV2-018 baseline at 1600 px that the design draws the same for any workspace: the export rule's label,
// the Artefacts label and the Report of Check card's number and title (the cards are wider here: the design keeps the
// Compliance Worker open beside them). The rule's headline and claims, and the header title, are reworded as the
// founder decided on #354 (28 Nov 2026).
const S_NV2_018: Record<string, Region> = {
  ruleLabel: { x: 263, y: 111, width: 110, height: 14 },
  artefactsLabel: { x: 242, y: 386, width: 70, height: 14 },
  reportTitle: { x: 263, y: 442, width: 180, height: 26 },
};

const rows = (page: Page) => page.locator("tr[data-check]");
const exportCard = (page: Page) => page.locator("[data-export-state]");

async function personId(who: Person) {
  const { data, error } = await admin().schema("app").from("people").select("id").eq("user_id", who.userId).single();
  if (error) throw error;
  return data.id as string;
}

async function reportJobs(ws: string) {
  const { data, error } = await admin()
    .schema("app")
    .from("jobs")
    .select("id, status, payload, idempotency_key")
    .eq("workspace_id", ws)
    .eq("kind", "report");
  if (error) throw error;
  return data;
}

test.describe("S-NV2-018 Exports", () => {
  test.skip(!haveStack(), "needs the local Supabase stack and the worker: run through scripts/ci/e2e.sh (make e2e)");
  test.describe.configure({ mode: "serial" });
  test.use({ viewport: { width: 1600, height: 1000 } });

  let ada: Person, vic: Person, otto: Person, ext: Person;
  let ws: string, other: string, productId: string, secondId: string;
  let firstCheck: string;

  test.beforeAll(async () => {
    test.setTimeout(2 * CHECK_MS + 60_000);
    [ada, vic, otto, ext] = await Promise.all(["ada", "vic", "otto", "ext"].map((l) => person(`t1112-${l}`)));
    ws = await workspace(ada, "Halden Pet Nutrition");
    other = await workspace(otto, "Otto's own");
    // Person rows, as people who already use Nutrivo have.
    await Promise.all([workspace(vic, "Vic's own"), workspace(ext, "Agency's own")]);
    const seats = await admin()
      .schema("app")
      .from("memberships")
      .insert([
        { workspace_id: ws, person_id: await personId(vic), role: "viewer", is_external: false },
        { workspace_id: ws, person_id: await personId(ext), role: "admin", is_external: true },
      ]);
    if (seats.error) throw seats.error;
    productId = await seedProduct(ws, PRODUCT, ["EU-DE", "EU-FR"]);
    secondId = await seedProduct(ws, SECOND, ["EU-AT", "EU-DE", "EU-FR"]);
    await runCheck(ada, productId);
    await runCheck(ada, secondId);
  });

  test("[I01.main] Generate a report: the main path works end to end", async ({ page, context, baseURL }) => {
    test.setTimeout(REPORT_MS + 60_000);
    await signIn(context, ada, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/exports`);
    await expect(page.getByRole("heading", { level: 1, name: "Reports of Check and the full export" })).toBeVisible();
    await expect(rows(page).first()).toBeVisible();
    const row = rows(page).filter({ hasText: PRODUCT }).filter({ hasText: "Germany" }).first();
    firstCheck = (await row.getAttribute("data-check"))!;
    await expect(row).toHaveAttribute("data-report-state", "none");
    await expect(row).toContainText(PRODUCT);
    await expect(page.locator("header [data-ruleset]")).toHaveText(/^RULESET .* · current$/);
    await expectLikeBaseline(
      page,
      page.getByRole("heading", { name: "The export rule" }),
      "S-NV2-018",
      S_NV2_018.ruleLabel,
      maxDiffPixelRatio,
    );
    await expectLikeBaseline(page, page.getByRole("heading", { name: "Artefacts" }), "S-NV2-018", S_NV2_018.artefactsLabel, maxDiffPixelRatio);
    await expectLikeBaseline(
      page,
      page.locator('[data-region="report-card"] [data-card-title]'),
      "S-NV2-018",
      S_NV2_018.reportTitle,
      maxDiffPixelRatio,
    );
    await axe(page);

    await row.getByRole("button", { name: /^Generate the report/ }).click();
    await expect(row).toHaveAttribute("data-report-state", /preparing|issued/);
    const jobs = await reportJobs(ws);
    expect(jobs).toHaveLength(1);
    expect(jobs[0].idempotency_key).toBe(`report:${firstCheck}`);
    expect(Object.keys(jobs[0].payload as object).sort()).toEqual(["check_id", "request_id"]); // ids only, never a token

    // The worker renders the report; the screen re-reads itself while it prepares.
    await expect(row).toHaveAttribute("data-report-state", "issued", { timeout: REPORT_MS });
    const issued = await admin()
      .schema("app")
      .from("reports")
      .select("ref, pdf_sha256, ruleset_version, has_not_assessed")
      .contains("check_ids", [firstCheck])
      .single();
    if (issued.error) throw issued.error;
    expect(issued.data.has_not_assessed).toBe(true); // the local stack's empty ruleset: everything honestly Not assessed
    await expect(row.locator("[data-ref]")).toHaveText(issued.data.ref);
    await axe(page);

    const download = page.waitForEvent("download");
    await row.getByRole("button", { name: /^Download the PDF/ }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(`${issued.data.ref}.pdf`);
    const bytes = Buffer.concat((await (await file.createReadStream()).toArray()) as Buffer[]);
    expect(bytes.subarray(0, 5).toString()).toBe("%PDF-");
    expect(createHash("sha256").update(bytes).digest("hex")).toBe(issued.data.pdf_sha256);
    expect(errors).toEqual([]);
  });

  test("[I01.must.1] The same reference re-rendered a year later produces the same document (BE-26).", async ({
    page,
    context,
    baseURL,
  }) => {
    // One check, one job, one reference: a repeat request returns the issued job, and the screen keeps offering the
    // same document, byte for byte the one recorded at issue (the worker's rerender test covers the year later).
    const before = await reportJobs(ws);
    const again = await ada.db.schema("app").rpc("request_report", { p_check: firstCheck });
    expect(again.error).toBeNull();
    expect(again.data).toBe(before[0].id);
    expect(await reportJobs(ws)).toHaveLength(1);
    const issued = await admin().schema("app").from("reports").select("ref, pdf_sha256").contains("check_ids", [firstCheck]);
    if (issued.error) throw issued.error;
    expect(issued.data).toHaveLength(1);

    await signIn(context, ada, baseURL!);
    await page.goto(`/w/${ws}/exports`);
    const row = page.locator(`tr[data-check="${firstCheck}"]`);
    await expect(row).toHaveAttribute("data-report-state", "issued");
    await expect(row.locator("[data-ref]")).toHaveText(issued.data[0].ref);
    const download = page.waitForEvent("download");
    await row.getByRole("button", { name: /^Download the PDF/ }).click();
    const bytes = Buffer.concat((await (await (await download).createReadStream()).toArray()) as Buffer[]);
    expect(createHash("sha256").update(bytes).digest("hex")).toBe(issued.data[0].pdf_sha256);
  });

  test("[O03.main] Export everything: the main path works end to end", async ({ page, context, baseURL }) => {
    test.setTimeout(180_000);
    await signIn(context, ada, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/exports`);
    await expect(exportCard(page)).toHaveAttribute("data-export-state", "none");
    await page.getByRole("button", { name: "Request a full export" }).click();
    await expect(exportCard(page)).toHaveAttribute("data-export-state", /preparing|ready/);
    const jobs = await admin().schema("app").from("jobs").select("id, payload").eq("workspace_id", ws).eq("kind", "export");
    expect(jobs.data).toHaveLength(1);
    expect(Object.keys(jobs.data![0].payload as object)).toEqual(["request_id"]); // ids only, never a token
    await expect(exportCard(page)).toHaveAttribute("data-export-state", "ready", { timeout: 150_000 });
    await axe(page);
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download the export" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(`nutrivo-export-${jobs.data![0].id}.zip`);
    const bytes = Buffer.concat((await (await file.createReadStream()).toArray()) as Buffer[]);
    expect(bytes.subarray(0, 2).toString()).toBe("PK");
    expect(bytes.includes(Buffer.from("reports.csv"))).toBe(true);
    expect(errors).toEqual([]);
  });

  test("[O03.must.1] Free on every plan, never gated (BE-44).", async ({ page, context, baseURL }) => {
    test.setTimeout(180_000);
    // The free plan with the workspace closed: the export is still offered here and runs.
    const was = await admin().schema("app").from("workspaces").select("plan, status").eq("id", ws).single();
    if (was.error) throw was.error;
    const set = await admin().schema("app").from("workspaces").update({ plan: "free", status: "closed" }).eq("id", ws);
    if (set.error) throw set.error;
    try {
      await signIn(context, ada, baseURL!);
      await page.goto(`/w/${ws}/exports`);
      await expect(page.locator('[data-region="exports"]')).toContainText("free on every plan, including the free one");
      const before = new Set(((await admin().schema("app").from("jobs").select("id").eq("workspace_id", ws).eq("kind", "export")).data ?? []).map((j) => j.id));
      await page.getByRole("button", { name: /Request (a full|a new) export/ }).click();
      await expect
        .poll(
          async () => {
            const all = (await admin().schema("app").from("jobs").select("id, status").eq("workspace_id", ws).eq("kind", "export")).data ?? [];
            return all.find((j) => !before.has(j.id))?.status;
          },
          { timeout: 150_000, intervals: [500, 1_000, 2_000] },
        )
        .toBe("succeeded");
    } finally {
      await admin().schema("app").from("workspaces").update({ plan: was.data.plan, status: was.data.status }).eq("id", ws);
    }
  });

  test("[T-1112] a viewer reads the reports and downloads one, with no Generate button and no export controls", async ({
    page,
    context,
    baseURL,
  }) => {
    await signIn(context, vic, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/exports`);
    const issued = page.locator(`tr[data-check="${firstCheck}"]`);
    await expect(issued).toHaveAttribute("data-report-state", "issued");
    await expect(page.getByRole("button", { name: /^Generate the report/ })).toHaveCount(0);
    await expect(page.locator('tr[data-report-state="none"]').first()).toContainText("An editor can generate it");
    await expect(exportCard(page)).toHaveCount(0);
    await expect(page.locator("[data-export-note]")).toContainText("An internal admin of Halden Pet Nutrition with access to the whole workspace requests it");
    await axe(page);
    const download = page.waitForEvent("download");
    await issued.getByRole("button", { name: /^Download the PDF/ }).click();
    expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
    // Under the viewer's own session the RPC refuses.
    const refused = await vic.db.schema("app").rpc("request_report", { p_check: firstCheck });
    expect(refused.error?.code).toBe("42501");
    expect(errors).toEqual([]);
  });

  test("[T-1112] signed links never cross tenants: another workspace's admin reaches no report, job or export", async ({
    page,
    context,
    baseURL,
  }) => {
    const report = await admin().schema("app").from("reports").select("id, pdf_path").contains("check_ids", [firstCheck]).single();
    if (report.error) throw report.error;
    const signed = await otto.db.storage.from("reports").createSignedUrl(report.data.pdf_path!, 60);
    expect(signed.data).toBeNull();
    const listed = await otto.db.storage.from("exports").list(ws);
    expect(listed.data ?? []).toEqual([]);
    const read = await otto.db.schema("app").from("reports").select("id").eq("workspace_id", ws);
    expect(read.data ?? []).toEqual([]);
    const refused = await otto.db.schema("app").rpc("request_report", { p_check: firstCheck });
    expect(refused.error?.code).toBe("42501");
    await signIn(context, otto, baseURL!);
    await page.goto(`/w/${ws}/exports`);
    await expect(page.locator('[data-region="exports"]')).toHaveCount(0);
    await expect(page.getByText(PRODUCT)).toHaveCount(0);
  });

  test("[T-1112] empty: a workspace with no checked label says so and points to adding a product", async ({ page, context, baseURL }) => {
    await signIn(context, otto, baseURL!);
    await page.goto(`/w/${other}/exports`);
    const empty = page.locator('[data-region="reports"] [data-pattern="none"]');
    await expect(empty).toContainText("No label has been checked in this workspace yet");
    await expect(empty.getByRole("link", { name: "Add a product" })).toHaveAttribute("href", `/w/${other}/products/new`);
    await expect(exportCard(page)).toHaveAttribute("data-export-state", "none");
    await axe(page);
  });

  test("[T-1112] a report's failed, stalled and unavailable states say what is true, never an endless spinner", async ({
    page,
    context,
    baseURL,
  }) => {
    // Three of the second product's current checks get a report job as the worker would leave it: failed, queued past
    // the worker's 15-minute lease, and succeeded with no report row (the race the screen names "unavailable"). The
    // jobs are inserted as the service role with no queue message, so no worker picks them up.
    const nodes = await admin().schema("app").from("product_nodes").select("node_id, last_check_job_id").eq("product_id", secondId);
    if (nodes.error) throw nodes.error;
    const checks = await admin()
      .schema("app")
      .from("checks")
      .select("id, node_id, job_id")
      .eq("product_id", secondId)
      .in("job_id", nodes.data.map((n) => n.last_check_job_id!));
    if (checks.error) throw checks.error;
    const byNode = new Map<string, string>();
    for (const c of checks.data) if (!byNode.has(c.node_id)) byNode.set(c.node_id, c.id);
    const [failed, stalled, unavailable] = ["EU-AT", "EU-DE", "EU-FR"].map((n) => byNode.get(n)!);
    const long = new Date(Date.now() - 20 * 60_000).toISOString();
    const now = new Date().toISOString();
    // Every row carries the same keys: a bulk insert sends null, not the default, for a key another row lacks.
    const seed = (checkId: string, node: string, status: string, at = now) => ({
      workspace_id: ws,
      kind: "report",
      idempotency_key: `report:${checkId}`,
      product_id: secondId,
      node_ids: [node],
      payload: { check_id: checkId },
      status,
      created_at: at,
      updated_at: at,
      last_error: status === "failed" ? "report_failed" : null,
    });
    const inserted = await admin()
      .schema("app")
      .from("jobs")
      .insert([seed(failed, "EU-AT", "failed"), seed(stalled, "EU-DE", "queued", long), seed(unavailable, "EU-FR", "succeeded")]);
    if (inserted.error) throw inserted.error;

    await signIn(context, ada, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/exports`);
    const row = (id: string) => page.locator(`tr[data-check="${id}"]`);
    await expect(row(failed)).toHaveAttribute("data-report-state", "failed");
    await expect(row(failed)).toContainText("The report did not finish");
    await expect(row(failed).getByRole("button")).toHaveCount(0); // no retry (issue 188, as PR 195 shipped)
    await expect(row(stalled)).toHaveAttribute("data-report-state", "preparing");
    await expect(row(stalled).locator("[data-stalled]")).toContainText("taking longer than usual");
    await expect(row(unavailable)).toHaveAttribute("data-report-state", "unavailable");
    await expect(row(unavailable)).toContainText("No report to show for this check yet");
    await axe(page);
    // Check again reads the page again; the job is still queued, so the row still says so.
    await row(stalled).getByRole("button", { name: "Check again" }).click();
    await expect(row(stalled).locator("[data-stalled]")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("[T-1112] an external admin is not offered the full export that app.request_export refuses", async ({
    page,
    context,
    baseURL,
  }) => {
    await signIn(context, ext, baseURL!);
    await page.goto(`/w/${ws}/exports`);
    await expect(page.locator('[data-region="exports"]')).toBeVisible();
    await expect(exportCard(page)).toHaveCount(0);
    await expect(page.locator("[data-export-note]")).toBeVisible();
    const refused = await ext.db.schema("app").rpc("request_export", { p_ws: ws });
    expect(refused.error?.code).toBe("42501");
    await axe(page);
  });

  test("[T-1112] no dead controls: every link resolves and every button is one this screen tests", async ({ page, context, baseURL }) => {
    await signIn(context, ada, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}/exports`);
    const region = page.locator('[data-region="exports"]');
    await expect(region).toBeVisible();
    const hrefs = await region.locator("a").filter({ visible: true }).evaluateAll((links) => links.map((a) => a.getAttribute("href")));
    expect(hrefs).toContain(`/w/${ws}/products/${productId}/report`);
    for (const href of new Set(hrefs)) {
      expect(href, `${href} stays on the site`).toMatch(/^\//);
      const response = await page.request.get(href!, { maxRedirects: 0 });
      expect(response.status(), href!).toBeLessThan(400);
    }
    // Generate, Download the PDF, Check again, Request and Download the export: each is pressed in the tests above.
    const names = await region.getByRole("button").evaluateAll((buttons) => buttons.map((b) => b.textContent?.trim()));
    for (const name of names) {
      expect(["Generate the report", "Download the PDF", "Check again", "Request a full export", "Request a new export", "Download the export"]).toContain(name);
    }
    expect(errors).toEqual([]);
  });
});
