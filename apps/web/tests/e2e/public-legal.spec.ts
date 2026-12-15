// S-LGL-001…003 and the three documents Legal 2.0 adds (/legal/sub-processors, /legal/cookies, /legal/imprint, which
// have no design frame, so spec/screens.yaml gives them no screen id; S-LGL-001 notes). The first three are built from
// design/public/Nutrivo Legal - Terms, DPA, Privacy.dc.html. These screens have no acceptance IDs, so the titles name
// the screen or the route.
import { expect, test } from "@playwright/test";
import { expectLikeBaseline, type Region } from "./support/baseline";
import { INVENTED, axe, crawl, maxDiffPixelRatio, open } from "./support/public";

// Deliberate departures (founder, 1 Dec 2026: legal 2.0 published; docs/20-frontend.md "Legal 2.0"). The design draws
// draft 1.0 under a "Draft for review by Swedish counsel" banner. The published 2.0 has no banner, so the title block,
// the four facts, every section and the contact block sit at other heights and carry other words: the banner, title,
// section and contact comparisons are dropped. What is still as drawn is the legal header (wordmark, "LEGAL", the sticky
// frame and its rule), compared at 1600 px with the nav left out: the nav holds six tabs where the design draws three.
const HEADER: Region = { x: 0, y: 0, width: 1600, height: 57, exclude: [{ x: 600, y: 0, width: 1000, height: 57 }] };

const ROUTES = [
  { screen: "S-LGL-001", url: "/legal/terms", tab: "Terms of Service", title: "Terms of Service" },
  { screen: "S-LGL-002", url: "/legal/dpa", tab: "Data Processing Agreement", title: "Data Processing Agreement" },
  { screen: "S-LGL-003", url: "/legal/privacy", tab: "Privacy Policy", title: "Privacy Policy" },
  { screen: null, url: "/legal/sub-processors", tab: "Sub-processors", title: "Sub-processor list" },
  { screen: null, url: "/legal/cookies", tab: "Cookies", title: "Cookie notice" },
  { screen: null, url: "/legal/imprint", tab: "Company information", title: "Company information" },
] as const;

for (const r of ROUTES) {
  const name = r.screen ? `${r.screen} ${r.url}` : r.url;
  test.describe(name, () => {
    if (r.screen) {
      const screen = r.screen;
      test(`${name} matches its baseline at 1600 px: the legal header (title, sections and contact are deliberate departures)`, async ({ page }) => {
        const { status } = await open(page, r.url);
        expect(status).toBe(200);
        await expectLikeBaseline(page, page.getByTestId("legal-header"), screen, HEADER, maxDiffPixelRatio);
      });
    }

    test(`${name} passes axe with nothing serious or critical`, async ({ page }) => {
      await open(page, r.url);
      await axe(page);
    });

    test(`${name} has no dead controls`, async ({ page }) => {
      await crawl(page, r.url);
    });

    test(`${name} is titled, versioned, and its tab is the current page`, async ({ page }) => {
      const { status } = await open(page, r.url);
      expect(status).toBe(200);
      await expect(page).toHaveTitle(new RegExp(`^${r.title}`));
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(r.title);
      await expect(page.getByTestId("legal-contact")).toContainText("Version 2.5 · 8 December 2026");
      const nav = page.locator('nav[aria-label="Legal documents"] a');
      await expect(nav).toHaveText(ROUTES.map((x) => x.tab));
      const current = page.locator('nav[aria-label="Legal documents"] a[aria-current="page"]');
      await expect(current).toHaveCount(1);
      await expect(current).toHaveText(r.tab);
      await expect(current).toHaveAttribute("href", r.url);
      await expect(page.getByRole("link", { name: "Nutrivo home" })).toHaveAttribute("href", "/");
    });

    test(`${name} has no draft banner and is indexable`, async ({ page }) => {
      await open(page, r.url);
      await expect(page.getByTestId("legal-draft-banner")).toHaveCount(0);
      const body = await page.locator("body").innerText();
      for (const phrase of ["Draft for review", "draft 1.0", "[OPEN", "BUILD BEFORE LAUNCH", "counsel"]) expect(body, phrase).not.toContain(phrase);
      const robots = page.locator('meta[name="robots"]');
      if (await robots.count()) await expect(robots).not.toHaveAttribute("content", /noindex/);
    });

    test(`${name} names no invented figure and never Ireland as the hosting location`, async ({ page }) => {
      await open(page, r.url);
      const text = await page.locator("body").innerText();
      for (const phrase of INVENTED) expect(text, phrase).not.toContain(phrase);
      // Our own hosting is Frankfurt (D-02): no statement of where the service is hosted names Ireland. Where a model
      // call or a sub-processor may run is stated as such (DPA 6.2 lists the AWS EU inference Regions, the
      // sub-processor list says Langfuse is hosted in the EU but may process outside it, D-17), never in a hosting statement or a Supabase, Vercel or
      // Render row.
      for (const p of await page.locator('main p:not([role="cell"])').allInnerTexts()) {
        if (/hosted|[Hh]osting/.test(p)) expect(p, p).not.toMatch(/Ireland|eu-west-1/);
      }
      for (const row of await page.locator('[role="table"] [role="row"]').allInnerTexts()) {
        if (/Supabase|Vercel|Render/.test(row)) expect(row, row).not.toMatch(/Ireland|eu-west-1/);
      }
    });
  });
}

test("S-LGL /legal/unknown is a 404", async ({ page }) => {
  const response = await page.goto("/legal/unknown");
  expect(response?.status()).toBe(404);
});
