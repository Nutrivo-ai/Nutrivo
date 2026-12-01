// T-1108: S-TDY-001 to S-TDY-007 Today at /w/[workspace] (D-33), the workspace's start page. A workspace with two
// products: Salmon's Finnish registration is recorded as expired, so Finland reads Blocked (BE-14), and its
// specification expires in 20 days; Lamb is sold in Germany, registered. A second workspace has one product with
// nothing open, a third none at all. Runs on the full local stack (scripts/ci/e2e.sh).
//
// Label findings and rule changes need an encoded ruleset and a published rule diff, which the local stack does not
// hold (0000.00-empty): their rows are covered by src/lib/today/model.test.ts and src/components/today/Today.test.tsx.
// Loading is the workspace loading.tsx, error the workspace error boundary (shell.spec.ts), no permission the layout's
// NoAccess (below).
import { expect, test, type Page } from "@playwright/test";
import { expectLikeBaseline, type Region } from "./support/baseline";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { axe, maxDiffPixelRatio, watch } from "./support/public";

/** Days from today (UTC), as YYYY-MM-DD. */
function day(offset: number) {
  return new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);
}

async function product(who: Person, ws: string, name: string, nodes: string[]) {
  const { data, error } = await who.db.schema("app").rpc("create_product", { p_ws: ws, p_name: name, p_family_name: name, p_stage: "active", p_nodes: nodes });
  if (error) throw error;
  return data as string;
}

async function registration(productId: string, nodeId: string, state: string) {
  const { error } = await admin().schema("app").from("product_nodes").update({ registration_state: state }).eq("product_id", productId).eq("node_id", nodeId);
  if (error) throw error;
}

const today = (page: Page) => page.locator('main[data-screen="S-TDY-001"] [data-region="today"]').filter({ visible: true });
const items = (page: Page) => today(page).locator("li[data-item]");

// S-TDY-003, from the "Nothing open" heading's own top-left corner: the part that depends neither on the width nor on
// the design's demo data (its counts and Norway are illustrations, spec/screens.yaml).
const S_TDY_003: Record<string, Region> = {
  heading: { x: 321, y: 241, width: 160, height: 28, fractionY: 0 },
};
// The same kind of region in the other states: text the design draws verbatim, measured from the design files at their
// spec viewports (S-TDY-007 is one 2740 px strip of six phones; its own coordinates). S-TDY-002's phone shows only demo
// counts and names, and S-TDY-006 is the shell's loading, error and NoAccess (spec/screens.yaml notes), so neither has a
// region of its own here; S-TDY-007 covers the phone.
const REGION: Record<"S-TDY-001" | "S-TDY-004" | "S-TDY-005" | "S-TDY-007", Region> = {
  "S-TDY-001": { x: 1251, y: 236, width: 170, height: 20, fractionY: 0.796875, fractionX: 0.78125 }, // "Label state by market"
  "S-TDY-004": { x: 329, y: 212, width: 360, height: 34, fractionY: 0 }, // "Upload a label to see what needs you"
  "S-TDY-005": { x: 1247, y: 91, width: 85, height: 22, fractionY: 0.796875, fractionX: 0.546875 }, // the Free plan tag
  "S-TDY-007": { x: 78, y: 207, width: 130, height: 22, fractionY: 0 }, // "Nothing open", at 390 px
};

test.describe("S-TDY-001 Today", () => {
  test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");
  test.describe.configure({ mode: "serial" });

  let editor: Person, viewer: Person, outsider: Person;
  let ws: string, calm: string, fresh: string, salmon: string;

  test.beforeAll(async () => {
    [editor, viewer, outsider] = await Promise.all([person("t1108-editor"), person("t1108-viewer"), person("t1108-outsider")]);
    ws = await workspace(editor, "Halden Today Test");
    calm = await workspace(editor, "Halden Calm Test");
    fresh = await workspace(editor, "Halden Fresh Test");
    await workspace(outsider, "Outsider's own");
    await workspace(viewer, "Viewer's own");
    const { data: v, error } = await admin().schema("app").from("people").select("id").eq("user_id", viewer.userId).single();
    if (error) throw error;
    const grant = await admin().schema("app").from("memberships").insert({ workspace_id: ws, person_id: v.id, role: "viewer" });
    if (grant.error) throw grant.error;

    salmon = await product(editor, ws, "Salmon & Rice Adult 12 kg", ["EU-DE", "EU-FI"]);
    const lamb = await product(editor, ws, "Lamb & Potato Senior 6 kg", ["EU-DE"]);
    await registration(salmon, "EU-FI", "expired");
    await registration(lamb, "EU-DE", "registered");
    const service = admin().schema("app");
    const sup = await service.from("suppliers").insert({ workspace_id: ws, name: "Nordic Marine Proteins" }).select("id").single();
    if (sup.error) throw sup.error;
    const file = "SPEC-salmon-meal-t1108.pdf";
    const doc = await service.from("supplier_documents").insert({
      workspace_id: ws,
      product_id: salmon,
      supplier_id: sup.data.id,
      doc_type: "specification",
      storage_path: `${ws}/documents/${file}`,
      file_sha256: Buffer.from(file).toString("hex").padEnd(64, "0").slice(0, 64),
      uploaded_via: "member",
      scan_status: "clean",
      valid_to: day(20),
    });
    if (doc.error) throw doc.error;

    const quiet = await product(editor, calm, "Duck Training Treats 150 g", ["EU-SE"]);
    await registration(quiet, "EU-SE", "not_required");
  });

  test("[T-1108] open items ranked, each with its reason, market and one action; market cards count registration per product", async ({ page, context, baseURL }) => {
    await signIn(context, viewer, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}`);
    await expect(today(page)).toHaveAttribute("data-today", "open");
    await expect(page.getByRole("heading", { level: 1, name: "Halden Today Test" })).toBeVisible();
    await expect(page.locator('nav[aria-label="Workspace"]:visible a', { hasText: "Today" })).toHaveAttribute("aria-current", "page");
    await expect(today(page).locator('[data-region="lede"]')).toContainText("2 products · 2 markets");

    // Blocked registration first, then the expiring document.
    expect(await items(page).evaluateAll((els) => els.map((e) => e.getAttribute("data-item")))).toEqual(["blocked", "document"]);
    const blocked = items(page).nth(0);
    await expect(blocked).toContainText("Registration expired in Finland");
    await expect(blocked).toContainText("Salmon & Rice Adult 12 kg");
    await expect(blocked.locator('[data-glyph="blocked"]').first()).toBeVisible();
    await expect(blocked.getByRole("link", { name: /^Open registration/ })).toHaveAttribute("href", `/w/${ws}/products/${salmon}/nodes/EU-FI/registration`);
    const doc = items(page).nth(1);
    await expect(doc).toContainText("Supplier document expiring");
    await expect(doc).toContainText("Specification from Nordic Marine Proteins expires on");
    // A viewer cannot request a document, so the row offers the suppliers library to read instead.
    await expect(doc.getByRole("link", { name: /^Open suppliers/ })).toHaveAttribute("href", `/w/${ws}/library/suppliers`);
    await expect(doc.getByRole("link", { name: /^Request document/ })).toHaveCount(0);
    // Registration and document rows are not findings: no provenance tag.
    await expect(today(page).locator("[data-provenance]")).toHaveCount(0);

    // Market cards: registration counted per product, never one word for the market; Not assessed links to its coverage.
    const de = today(page).locator('[data-market-card="EU-DE"]');
    await expect(de.locator("[data-registration]")).toContainText("1 of 2 registered · Unknown for 1");
    await expect(de.getByRole("link")).toHaveAttribute("href", `/w/${ws}/library/coverage/EU-DE`);
    await expect(today(page).locator('[data-market-card="EU-FI"] [data-registration]')).toContainText("Blocked · 1 expired");
    // The empty ruleset backs no verdict, so nothing reads Label clear, and nothing anywhere reads a bare "Clear".
    await expect(today(page).locator('[data-label-state="clear"]')).toHaveCount(0);
    await expect(today(page)).not.toContainText(/\bClear\b/);
    // A viewer cannot add a product, so there is no Upload a label; no briefing before release 1.5.
    await expect(today(page).getByRole("link", { name: "Upload a label" })).toHaveCount(0);
    await expect(today(page)).not.toContainText("Briefing");
    await axe(page);
    await expectLikeBaseline(page, today(page).getByRole("heading", { level: 2, name: "Label state by market" }), "S-TDY-001", REGION["S-TDY-001"], maxDiffPixelRatio);
    expect(errors).toEqual([]);

    await blocked.getByRole("link", { name: /^Open registration/ }).click();
    await expect(page).toHaveURL(new RegExp(`/products/${salmon}/nodes/EU-FI/registration$`));
  });

  test("[T-1108] no dead controls: every control on Today is a link that goes somewhere, and it has no button", async ({ page, context, baseURL }) => {
    await signIn(context, editor, baseURL!);
    for (const id of [ws, calm, fresh]) {
      const errors = watch(page);
      await page.goto(`/w/${id}`);
      await expect(today(page)).toBeVisible();
      const links = today(page).locator("a").filter({ visible: true });
      await expect(links.first()).toBeVisible();
      for (const href of new Set(await links.evaluateAll((els) => els.map((a) => a.getAttribute("href"))))) {
        expect(href, "every link stays on the site").toMatch(/^\//);
        const response = await page.request.get(href!.split("#")[0], { maxRedirects: 0 });
        expect(response.status(), href!).toBeLessThan(400);
      }
      await expect(today(page).locator("button")).toHaveCount(0);
      expect(errors).toEqual([]);
    }
  });

  test("[T-1108] nothing open (S-TDY-003): says so, still shows each market, like the design", async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${calm}`);
    await expect(today(page)).toHaveAttribute("data-today", "nothing-open");
    await expect(today(page).getByRole("heading", { level: 2, name: "Nothing open" })).toBeVisible();
    await expect(items(page)).toHaveCount(0);
    await expect(today(page).locator('[data-market-card="EU-SE"] [data-registration]')).toContainText("Not required");
    await expect(today(page).getByRole("link", { name: "Upload a label" })).toHaveAttribute("href", `/w/${calm}/products/new`);
    await axe(page);
    await expectLikeBaseline(page, today(page).getByRole("heading", { level: 2, name: "Nothing open" }), "S-TDY-003", S_TDY_003.heading, maxDiffPixelRatio);
    expect(errors).toEqual([]);
  });

  test("[T-1108] first time (S-TDY-004): Upload a label only, no sample label", async ({ page, context, baseURL }) => {
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${fresh}`);
    await expect(today(page)).toHaveAttribute("data-today", "first-time");
    await expect(today(page).getByRole("heading", { level: 2, name: "Upload a label to see what needs you" })).toBeVisible();
    await expect(today(page)).not.toContainText("sample label");
    await axe(page);
    await expectLikeBaseline(page, today(page).getByRole("heading", { level: 2, name: "Upload a label to see what needs you" }), "S-TDY-004", REGION["S-TDY-004"], maxDiffPixelRatio);
    await today(page).getByRole("link", { name: "Upload a label" }).click();
    await expect(page).toHaveURL(new RegExp(`/w/${fresh}/products/new$`));
    expect(errors).toEqual([]);
  });

  test("[T-1108] no permission (S-TDY-006): someone outside the workspace reads nothing of it", async ({ page, context, baseURL }) => {
    await signIn(context, outsider, baseURL!);
    await page.goto(`/w/${ws}`);
    await expect(page.getByText("This workspace is not open to you")).toBeVisible();
    await expect(page.getByText("Salmon & Rice Adult 12 kg")).toHaveCount(0);
    await expect(page.locator('[data-region="today"]')).toHaveCount(0);
    await axe(page);
  });

  test("[T-1108] free plan (S-TDY-005): a Free plan tag and See plans for an admin, no allowance numbers", async ({ page, context, baseURL }) => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await signIn(context, editor, baseURL!);
    const errors = watch(page);
    await page.goto(`/w/${ws}`);
    const lede = today(page).locator('[data-region="lede"]');
    await expect(lede.locator('[data-plan="free"]')).toHaveText("Free plan");
    await expect(lede.getByRole("link", { name: "See plans" })).toHaveAttribute("href", `/w/${ws}/billing/plans`);
    // No allowance numbers until T-1117 builds the D-34 plans.
    await expect(lede).not.toContainText(/\d+ (of|\/) \d+|checks? left|remaining/i);
    await axe(page);
    await expectLikeBaseline(page, lede.locator('[data-plan="free"]'), "S-TDY-005", REGION["S-TDY-005"], maxDiffPixelRatio);
    expect(errors).toEqual([]);
  });

  test.describe("at 390 px (S-TDY-002, S-TDY-007)", () => {
    test.use({ viewport: { width: 390, height: 844 } });

    test("[T-1108] the list on a phone: one action per row, 44 px targets, no sideways scroll", async ({ page, context, baseURL }) => {
      await signIn(context, viewer, baseURL!);
      const errors = watch(page);
      await page.goto(`/w/${ws}`);
      await expect(items(page)).toHaveCount(2);
      for (const li of await items(page).all()) {
        await expect(li.getByRole("link")).toHaveCount(1);
        expect((await li.getByRole("link").boundingBox())!.height).toBeGreaterThanOrEqual(44);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
      await axe(page);
      expect(errors).toEqual([]);
    });

    test("[T-1108] nothing open on a phone (S-TDY-007), like the design", async ({ page, context, baseURL }) => {
      await signIn(context, editor, baseURL!);
      const errors = watch(page);
      await page.goto(`/w/${calm}`);
      await expect(today(page)).toHaveAttribute("data-today", "nothing-open");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
      await expectLikeBaseline(page, today(page).getByRole("heading", { level: 2, name: "Nothing open" }), "S-TDY-007", REGION["S-TDY-007"], maxDiffPixelRatio);
      expect(errors).toEqual([]);
    });
  });
});
