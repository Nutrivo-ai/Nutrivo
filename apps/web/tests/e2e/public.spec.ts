// The public site's data-bearing routes (T-603): pricing (P02), coverage (P01) and the landing page that shows both.
// Each is compared with its design baseline region by region (the regions the build keeps exactly as drawn; what
// differs on purpose is named beside each list), passes axe, and passes the no-dead-controls crawl.
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { REPO_ROOT } from "../visual/screens";
import { expectLikeBaseline, type Rect } from "./support/baseline";
import { axe, crawl, INVENTED, maxDiffPixelRatio, open, REMOVED_IN_REVIEW } from "./support/public";
import { createClient } from "@supabase/supabase-js";
import { addonAmount, euros, PARTNER, plans, priceLabel } from "../../src/lib/public/pricing";
import { isoDay, shapeCoverage, type Coverage, type Snapshot } from "../../src/lib/public/coverage";
import { haveStack, person, signIn } from "./support/people";
import { START } from "../../src/lib/public/links";

/**
 * Compares the element with the same box of the baseline: `dy` lower down where something above it was omitted, or at
 * the baseline's `y` where data above it makes the route's position vary.
 */
async function likeDesign(
  page: Page,
  testId: string,
  screenId: string,
  at: { dy?: number; y?: number; fractionY?: number; ignore?: string[] } = {},
) {
  const element = page.getByTestId(testId).filter({ visible: true }).first();
  const box = await element.boundingBox();
  if (!box) throw new Error(`${testId} is not rendered`);
  const scroll = await page.evaluate(() => window.scrollY);
  const y = at.y ?? Math.floor(box.y + scroll) + (at.dy ?? 0);
  // `ignore`: test ids inside the element whose box is left out of the comparison (with a pixel's margin for the
  // fractional nudge), for content that differs from the design on purpose.
  const exclude: Rect[] = [];
  for (const id of at.ignore ?? []) {
    const inner = await element.getByTestId(id).boundingBox();
    if (!inner) throw new Error(`${id} is not rendered inside ${testId}`);
    exclude.push({ x: Math.floor(inner.x - box.x) - 1, y: Math.floor(inner.y - box.y) - 1, width: Math.ceil(inner.width) + 2, height: Math.ceil(inner.height) + 2 });
  }
  const region = { x: Math.floor(box.x), y, width: Math.round(box.width), height: Math.round(box.height), fractionY: at.fractionY, exclude };
  await expectLikeBaseline(page, element, screenId, region, maxDiffPixelRatio);
}

/** The "Plans and dials" table of docs/08-billing.md: plan name → price cell. */
function billingTable(): Map<string, string> {
  const doc = fs.readFileSync(path.join(REPO_ROOT, "docs/08-billing.md"), "utf8");
  const section = doc.split("## Plans and dials")[1].split("\n## ")[0];
  const rows = section.split("\n").filter((l) => l.startsWith("| ") && !l.startsWith("| Plan") && !l.startsWith("|---"));
  return new Map(rows.map((l) => l.split("|").map((c) => c.trim())).map((c) => [c[1].replace(/ \(after launch\)$/, ""), c[2]]));
}

test.describe("pricing (P02)", () => {
  test("[P02.main] Pricing page: every plan with its price from config, the term toggle, and calls to action that go somewhere", async ({ page }) => {
    const { errors, status } = await open(page, "/pricing");
    expect(status).toBe(200);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Check one recipe free. Then decide.");
    for (const p of plans) {
      await expect(page.getByTestId(`plan-${p.key}`).getByTestId("price")).toHaveText(priceLabel(p.key, "month"));
    }
    const monthly = page.getByRole("button", { name: "Monthly" });
    const annual = page.getByRole("button", { name: /^Annual/ });
    await expect(monthly).toHaveAttribute("aria-pressed", "true");
    await annual.click();
    await expect(annual).toHaveAttribute("aria-pressed", "true");
    for (const p of plans) {
      await expect(page.getByTestId(`plan-${p.key}`).getByTestId("price")).toHaveText(priceLabel(p.key, "year"));
    }
    await expect(page.getByTestId("plan-standard")).toContainText(`A second region for ${euros(addonAmount("region", "standard", "year")!)} a year`);
    await monthly.click();
    await expect(page.getByTestId("plan-basic").getByTestId("price")).toHaveText(priceLabel("basic", "month"));

    await expect(page.getByRole("link", { name: "Check your first recipe", exact: true })).toHaveAttribute("href", START);
    await expect(page.getByRole("link", { name: "Talk to us", exact: true })).toHaveAttribute("href", /^mailto:/);
    await page.getByRole("link", { name: "Choose Standard" }).click();
    await expect(page).toHaveURL(new RegExp(`${START}$`));
    expect(errors).toEqual([]);
  });

  test("[P02.must.1] Plan names and prices on the pricing page match docs/08-billing.md", async ({ page }) => {
    const table = billingTable();
    await open(page, "/pricing");
    for (const p of plans) {
      const card = page.getByTestId(`plan-${p.key}`);
      await expect(card.getByRole("heading", { level: 3 })).toHaveText(p.name);
      const shown = (await card.getByTestId("price").innerText()).trim();
      expect(table.get(p.name), `${p.name} in docs/08`).toBeDefined();
      expect(table.get(p.name)!.startsWith(shown), `${p.name}: page ${shown}, docs/08 ${table.get(p.name)}`).toBe(true);
    }
    await expect(page.getByTestId("partner").getByRole("heading", { level: 2 })).toHaveText(PARTNER.name);
    expect(table.get(PARTNER.name)).toBe(`${await page.getByTestId("partner-price").innerText()} per ${PARTNER.clientWorkspaces} client workspaces`);
    // Nothing on the page prices a plan that docs/08 does not name.
    for (const name of ["Core", "Portfolio", "Verified"]) await expect(page.getByText(name, { exact: true })).toHaveCount(0);
  });

  // Compared as drawn: header, the plans' heading and term toggle, never/not sold and the close, at the design's own
  // positions. The footer is not compared: its company line reads the founder's details (company.ts, 30 Nov 2026) and
  // links to /about#company. Not compared, because the review on PR #142 and the plan on #60 changed them: the intro
  // (its first card's title), the plan cards (regions as config counts, D-21 editors, nothing after launch), the omitted
  // "A region is sold whole" section, the plan table and growth notes (signing and third-region rows), Partner (after
  // launch, rows docs/08 does not hold) and the answers (the Texas answer).
  test("S-PRC-001 /pricing matches its design baseline at 1600 px, region by region", async ({ page }) => {
    await open(page, "/pricing");
    for (const id of ["header", "ladder-head"]) await likeDesign(page, id, "S-PRC-001");
    // The ladder above holds five plans since D-34, so this section starts at another sub-pixel; the design draws it
    // on a whole pixel.
    await likeDesign(page, "never", "S-PRC-001", { y: 2103, fractionY: 0 });
    await likeDesign(page, "close", "S-PRC-001", { y: 4725 });
  });

  test("/pricing passes axe and has no dead controls", async ({ page }) => {
    await open(page, "/pricing");
    await axe(page);
    await crawl(page, "/pricing");
  });

  test("/pricing shows none of the design's invented claims", async ({ page }) => {
    await open(page, "/pricing");
    const text = await page.locator("body").innerText();
    for (const claim of [...INVENTED, ...REMOVED_IN_REVIEW, "100 RECIPES", "Above 100 recipes", "€14,990", "€129/mo", "Above 25 clients"]) expect(text, claim).not.toContain(claim);
    await expect(page.getByTestId("partner")).toContainText("AFTER LAUNCH");
  });
});

/** The snapshot as anyone reads it: the anon key, no session (the same call the page makes). */
async function snapshot(): Promise<Coverage> {
  const db = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, { auth: { persistSession: false } });
  const { data, error } = await db.rpc("coverage_snapshot");
  if (error) throw error;
  return shapeCoverage(data as Snapshot);
}

const DEPTH_LABEL = { complete: "COMPLETE", partial: "PARTIAL", not_encoded: "NOT ENCODED" } as const;

test.describe("coverage (P01)", () => {
  test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");

  test("[P01.main] Public coverage page: every market of the released snapshot, by region, with its detail", async ({ page }) => {
    const coverage = await snapshot();
    expect(coverage.regions.length).toBeGreaterThan(0);
    const { errors, status } = await open(page, "/coverage");
    expect(status).toBe(200);
    await expect(page.getByTestId("generated")).toContainText(`RULESET ${coverage.rulesetVersion}`);
    const tabs = page.getByRole("navigation", { name: "Regions" }).getByRole("link");
    await expect(tabs).toHaveText(coverage.regions.map((r) => r.id));

    for (const region of coverage.regions) {
      await tabs.filter({ hasText: new RegExp(`^${region.id}$`) }).click();
      await expect(page).toHaveURL(new RegExp(`region=${region.id}`));
      await expect(tabs.filter({ hasText: new RegExp(`^${region.id}$`) })).toHaveAttribute("aria-current", "page");
      const rows = page.locator("[data-node]");
      await expect(rows).toHaveCount(region.nodes.length);
      for (const node of region.nodes) {
        const row = page.locator(`[data-node="${node.id}"]`);
        await expect(row).toContainText(node.name);
        await expect(row.locator('[data-col="rules"]')).toHaveText(String(node.rules));
        await expect(row.locator('[data-col="last-checked"]')).toHaveText(isoDay(node.lastChecked));
        await expect(row.locator('[data-col="depth"]')).toHaveText(DEPTH_LABEL[node.depth]);
        await expect(row.locator('[data-col="gaps"]')).toHaveText(node.gaps.length ? node.gaps.join(", ") : "None open.");
      }
      // Its first market is shown in full by default.
      await expect(page.getByTestId("node").getByRole("heading", { level: 2 })).toContainText(region.nodes[0].name);
    }

    // FULL DETAIL opens another market of the region, with its domains, gaps and record.
    const region = coverage.regions[0];
    await page.goto(`/coverage?region=${region.id}`);
    const target = region.nodes[region.nodes.length - 1];
    await page.locator(`[data-node="${target.id}"]`).getByRole("link", { name: /full detail/i }).click();
    await expect(page).toHaveURL(new RegExp(`node=${target.id}`));
    const detail = page.getByTestId("node");
    await expect(detail.getByRole("heading", { level: 2 })).toContainText(target.name);
    await expect(detail.locator("[data-domain]")).toHaveCount(target.domains.length);
    await expect(detail.locator('[data-fact="Rules encoded"]')).toHaveText(String(target.rules));
    await expect(detail.locator('[data-fact="Ruleset binding"]')).toHaveText(coverage.rulesetVersion!);
    await expect(detail.locator('[data-fact="Domains encoded"]')).toHaveText(`${target.domainsEncoded} OF ${target.domains.length}`);
    await expect(detail.locator('[data-fact="Depth"]')).toHaveText(DEPTH_LABEL[target.depth]);
    for (const gap of target.gaps) await expect(page.getByTestId("node-gaps")).toContainText(gap);
    expect(errors).toEqual([]);
  });

  test("[T-314] every coverage row links to its full detail, the market shown included, and UK and US rows show names", async ({ page }) => {
    const coverage = await snapshot();
    for (const region of coverage.regions) {
      await page.goto(`/coverage?region=${region.id}`);
      for (const node of region.nodes) {
        const row = page.locator(`[data-node="${node.id}"]`);
        await expect(row.getByRole("link", { name: `Full detail: ${node.name}` })).toHaveCount(1);
        if (region.id !== "EU") expect(node.name, node.id).not.toBe(node.id);
      }
      // The market shown below is the one its row marks.
      await expect(page.locator(`[data-node="${region.nodes[0].id}"]`).getByRole("link", { name: /full detail/i })).toHaveAttribute("aria-current", "location");
    }
  });

  test("[P01.must.1] The coverage page shows only released coverage: no invented numbers, no named specialists (D-19)", async ({ page }) => {
    const coverage = await snapshot();
    for (const region of coverage.regions) {
      await open(page, `/coverage?region=${region.id}`);
      const text = await page.locator("body").innerText();
      for (const claim of INVENTED) expect(text, claim).not.toContain(claim);
      expect(text, "no coverage percentage").not.toMatch(/\d\s*%/);
      const stats = page.getByTestId("region-stats");
      await expect(stats.locator('[data-stat="Markets in the ruleset"]')).toHaveText(String(region.nodes.length));
      // A market the released snapshot itself lists is named (T-314: US-TX reads "Texas"); that is the ruleset, not a
      // claim beyond it (PR #142), so only such exact market names are let through.
      const listed = new Set(coverage.regions.flatMap((r) => r.nodes.map((n) => n.name)));
      for (const claim of REMOVED_IN_REVIEW.filter((c) => !listed.has(c))) expect(text, claim).not.toContain(claim);
      await expect(stats.locator('[data-stat="Complete"]')).toHaveText(String(region.complete));
      await expect(stats.locator('[data-stat="Partial"]')).toHaveText(String(region.partial));
      await expect(stats.locator('[data-stat="Not encoded"]')).toHaveText(String(region.notEncoded));
      const markets = coverage.regions.reduce((n, r) => n + r.nodes.length, 0);
      await expect(page.getByTestId("market-count").filter({ visible: true })).toHaveText(`${markets} markets`);
      // Every figure in the market table is one the snapshot holds for that market.
      const numbers = await page.locator('[data-col="rules"]').allInnerTexts();
      expect(numbers).toEqual(region.nodes.map((n) => String(n.rules)));
    }
  });

  // Compared as drawn: header, the introduction's text, the three states, method and close. Not compared: the
  // "Never on this page" box and the generated line (they carry the snapshot's count, date and version), the region
  // index and the market in full (the snapshot's own rows), and the footer note. Method and close sit lower than in
  // the design because the table holds every market; they are compared at the design's own position.
  test("S-COV-001 /coverage matches its design baseline at 1600 px, region by region", async ({ page }) => {
    await open(page, "/coverage");
    for (const id of ["header", "lead-text", "states"]) await likeDesign(page, id, "S-COV-001");
    // The design's own tops: 3112.922 and 3628.109 px (measured in the design file at 1600 px).
    await likeDesign(page, "method", "S-COV-001", { y: 3112, fractionY: 0.922 });
    await likeDesign(page, "close", "S-COV-001", { y: 3628, fractionY: 0.109 });
  });

  test("/coverage passes axe and has no dead controls", async ({ page }) => {
    await open(page, "/coverage");
    await axe(page);
    await crawl(page, "/coverage");
  });
});

// The public home (S-WEB-001, 002; D-33; T-1116), which replaced the S-LND-001 page. Founder decisions of 30 Nov 2026
// on issue #370: the hero is the engine's answer on the demo pack (apps/web/src/content/demo-snapshot.json, held to
// the database by worker/tests/test_demo_snapshot_pg.py), the teaser is Free and Starter as drawn (D-34, T-1117), the footer links only
// what exists.
test.describe("public home (S-WEB-001, P01, P02)", () => {
  test("[P02.must.1] Plan names and prices on the home page's pricing teaser match docs/08-billing.md", async ({ page }) => {
    const table = billingTable();
    await open(page, "/");
    for (const key of ["free", "starter"] as const) {
      const p = plans.find((x) => x.key === key)!;
      const card = page.getByTestId(`teaser-${key}`);
      await expect(card.getByRole("heading", { level: 3 })).toHaveText(p.name);
      const shown = (await card.getByTestId("price").innerText()).trim();
      expect(shown).toBe(priceLabel(key, "month"));
      expect(table.get(p.name)!.startsWith(shown), `${p.name}: page ${shown}, docs/08 ${table.get(p.name)}`).toBe(true);
    }
    // D-34, applied in T-1117: Free is one recipe and Starter is the plan after it.
    await expect(page.getByTestId("teaser-free")).toContainText("One recipe, every EU market, no card");
    await expect(page.getByTestId("teaser-basic")).toHaveCount(0);
  });

  test("[P01.must.1] The public home shows only the engine's answer and released coverage: no invented numbers, no proof bar", async ({ page }) => {
    const demo = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, "apps/web/src/content/demo-snapshot.json"), "utf8")) as {
      ruleset_version: string;
      panels: { code: string; node_id: string; label_state: string; findings: { state: string; gap_id: string | null }[] }[];
    };
    const { errors, status } = await open(page, "/");
    expect(status).toBe(200);
    const panels = page.getByTestId("demo-panel").filter({ visible: true });
    await expect(panels).toHaveCount(demo.panels.length);
    const chips = { clear: "Label clear", not_assessed: "Not assessed" } as Record<string, string>;
    for (const [i, p] of demo.panels.entries()) {
      await expect(panels.nth(i)).toHaveAttribute("data-node", p.node_id);
      const chip = panels.nth(i).getByTestId("demo-chip");
      await expect(chip).toHaveAttribute("data-state", p.label_state);
      if (chips[p.label_state]) await expect(chip).toHaveText(chips[p.label_state]);
      // Never greener than the engine: a panel with a gap never reads Label clear (non-negotiable 3).
      if (p.findings.some((f) => f.state === "not_assessed")) await expect(chip).not.toHaveText(/clear/i);
    }
    // No timing in the snapshot, so no "Checked in [n] seconds"; the caption names the demo data and the ruleset.
    await expect(page.getByTestId("demo-caption")).toHaveText(`Demo data · ruleset ${demo.ruleset_version}`);
    // "What Not assessed means" links the snapshot's own gap to the public coverage page.
    const example = page.getByTestId("na-example");
    const gap = await example.getAttribute("data-gap");
    expect(demo.panels.flatMap((p) => p.findings.map((f) => f.gap_id))).toContain(gap);
    await expect(example.getByRole("link")).toHaveAttribute("href", /^\/coverage\?region=EU&node=EU-[A-Z]{2}#node$/);
    // The sample report: no placeholder ever, and no fields without SYNTHETIC_VERIFY_REF (decision 4).
    const text = await page.locator("body").innerText();
    for (const placeholder of ["[n]", "[reference]", "[date]", "[version]", "[price]", "[allowance]", "[QR code]", "[QR]"]) expect(text, placeholder).not.toContain(placeholder);
    if (!process.env.SYNTHETIC_VERIFY_REF) await expect(page.getByTestId("sample-fields")).toHaveCount(0);
    for (const claim of [...INVENTED, ...REMOVED_IN_REVIEW, "Checked in", "customers", "trusted by", "Status", "Imprint"]) expect(text, claim).not.toContain(claim);
    expect(text, "no coverage percentage").not.toMatch(/\d\s*%/);
    // The footer links what exists (decision 6).
    const footer = page.getByRole("contentinfo").getByRole("navigation", { name: "Footer" });
    await expect(footer.getByRole("link")).toHaveText(["DPA", "Sub-processors", "Privacy", "Contact"]);
    await expect(footer.getByRole("link", { name: "Sub-processors" })).toHaveAttribute("href", "/legal/sub-processors");
    // The provider information, from every public footer (founder, 30 Nov 2026; lib/public/company.ts).
    await expect(page.getByRole("contentinfo").getByTestId("company-link")).toHaveAttribute("href", "/about#company");
    expect(errors).toEqual([]);
  });

  test("[P01.must.1] The coverage gap the home page links to is a gap the released coverage names", async ({ page }) => {
    test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");
    const coverage = await snapshot();
    await open(page, "/");
    const gap = (await page.getByTestId("na-example").getAttribute("data-gap"))!;
    const node = coverage.regions.flatMap((r) => r.nodes).find((n) => n.gaps.includes(gap));
    expect(node, `${gap} is an open gap of the released ruleset`).toBeDefined();
    await page.getByTestId("na-example").getByRole("link").click();
    await expect(page.getByTestId("node-gaps")).toContainText(gap);
  });

  // Compared as drawn (S-WEB-001): the header, the introduction (its start button carries production's pre-launch
  // wording, "Join the pilot", so it is left out) and How it works. Not compared, because the founder's decisions on
  // #370 change them: the demo pack (the engine's Not assessed, not the file's Action and Label clear), the Not
  // assessed example (the snapshot's own gap), the sample report (no placeholders, no QR code), the teaser (Free and
  // Starter) and the footer (no Status, no Imprint). Radii are Cobalt's 3 px where the file draws 8 and 12 px (docs/20 §7).
  test("S-WEB-001 / matches its design baseline at 1600 px, region by region", async ({ page }) => {
    await open(page, "/");
    await likeDesign(page, "site-header", "S-WEB-001", { y: 0 });
    await likeDesign(page, "hero-text", "S-WEB-001", { ignore: ["start-cta"] });
    await likeDesign(page, "how", "S-WEB-001");
  });

  test("/ passes axe and has no dead controls", async ({ page }) => {
    await open(page, "/");
    await axe(page);
    await crawl(page, "/");
  });

  test("S-WEB-002 / on a phone: the panels are a carousel whose dots are buttons, the menu opens, axe and the crawl pass", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { errors } = await open(page, "/");
    const carousel = page.getByRole("region", { name: /Demo pack/ });
    await expect(carousel).toBeVisible();
    await expect(carousel.getByRole("group")).toHaveCount(3);
    const dots = page.getByRole("group", { name: "Choose panel" }).getByRole("button");
    await expect(dots).toHaveCount(3);
    await expect(dots.first()).toHaveAttribute("aria-pressed", "true");
    await dots.nth(2).click();
    await expect(dots.nth(2)).toHaveAttribute("aria-pressed", "true");
    await expect.poll(() => carousel.evaluate((el) => el.scrollLeft)).toBeGreaterThan(0);
    const menu = page.getByRole("button", { name: /^Open menu: Pricing, Verify a report$/ });
    await menu.click();
    await expect(page.getByRole("navigation", { name: "Menu" }).getByRole("link", { name: "Verify a report" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("navigation", { name: "Menu" })).toBeHidden();
    await axe(page);
    expect(errors).toEqual([]);
    await crawl(page, "/");
  });
});

test.describe("the public header and a signed-in person (T-314)", () => {
  test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");

  test("[T-314] the public header shows a signed-in person their account menu, and a signed-out one Sign in", async ({ page, context, baseURL }) => {
    await page.goto("/coverage");
    await expect(page.getByTestId("header").getByRole("link", { name: "Sign in" })).toBeVisible();
    await expect(page.getByTestId("account-menu")).toHaveCount(0);

    const who = await person("t314-public-menu");
    await signIn(context, who, baseURL!);
    for (const route of ["/coverage", "/pricing", "/faq", "/"]) {
      await page.goto(route);
      const menu = page.getByTestId("account-menu").first();
      await expect(menu, route).toBeVisible();
      await expect(page.getByRole("link", { name: "Sign in" }).filter({ visible: true }), route).toHaveCount(0);
    }
    await page.goto("/coverage");
    const menu = page.getByTestId("account-menu");
    await menu.getByRole("button", { name: "Account" }).click();
    await expect(menu).toContainText(`SIGNED IN AS ${who.email.toUpperCase()}`);
    await expect(menu.getByRole("link", { name: "Open Nutrivo" })).toHaveAttribute("href", "/auth/continue");
    await expect(menu.getByRole("link", { name: "Your account" })).toHaveAttribute("href", "/account");
    await axe(page);
    await page.keyboard.press("Escape");
    await expect(menu.getByRole("link", { name: "Open Nutrivo" })).toBeHidden();
    await menu.getByRole("button", { name: "Account" }).click();
    await menu.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/sign-in$/);
  });
});
