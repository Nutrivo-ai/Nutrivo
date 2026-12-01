// D-39: analytics without device storage. A public page and a signed-in workspace page are loaded with PostHog and
// Sentry running, and neither leaves anything in cookies, localStorage or sessionStorage: after sign-in only the
// Supabase auth cookies (sb-*) exist. On the local stack (scripts/ci/e2e.sh) posthog-js runs against the fake PostHog
// (tests/fake-posthog), so the test also sees that it ran and that a signed-in person is identified by their user id
// with the workspace id, never by email. D-40: /.well-known/security.txt names the security contact.
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { haveStack, person, signIn, workspace } from "./support/people";

const POSTHOG_HOST = process.env.NEXT_PUBLIC_POSTHOG_HOST ?? "";
const FAKE_POSTHOG = !process.env.BASE_URL && /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(POSTHOG_HOST);
const TRACKER = /posthog|^ph_|sentry/i;

type Seen = { path: string; body: string };

async function posthogRequests(page: Page): Promise<Seen[]> {
  const response = await page.request.get(`${POSTHOG_HOST}/__fake/requests`);
  return (await response.json()) as Seen[];
}

async function deviceStorage(page: Page, context: BrowserContext) {
  const web = await page.evaluate(() => ({
    documentCookie: document.cookie,
    local: Object.keys(window.localStorage),
    session: Object.keys(window.sessionStorage),
  }));
  const cookies = (await context.cookies()).map((c) => c.name);
  return { ...web, cookies };
}

/** Lets posthog-js start, call /flags and flush its queue, so anything it would store has been stored. */
async function letAnalyticsRun(page: Page, before: number) {
  if (FAKE_POSTHOG) await expect.poll(async () => (await posthogRequests(page)).length, { timeout: 15_000 }).toBeGreaterThan(before);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(4_000); // posthog-js flushes its request queue every 3 s
}

test.describe("D-39 analytics store nothing on the device", () => {
  // posthog-js drops events from browsers that look like bots: a headless user agent or brand, or navigator.webdriver,
  // which Playwright sets. A desktop Chrome user agent and webdriver read as false let these tests see what it sends;
  // the product never turns that filter off.
  test.use({
    userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
  });
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(Navigator.prototype, "webdriver", { get: () => false });
      Object.defineProperty(Navigator.prototype, "userAgentData", { get: () => undefined });
    });
  });

  test("a public page leaves no cookie, localStorage or sessionStorage entry", async ({ page, context }) => {
    const before = FAKE_POSTHOG ? (await posthogRequests(page)).length : 0;
    const response = await page.goto("/");
    expect(response?.status()).toBe(200);
    await letAnalyticsRun(page, before);
    const stored = await deviceStorage(page, context);
    expect(stored.local).toEqual([]);
    expect(stored.session).toEqual([]);
    expect(stored.cookies).toEqual([]);
    expect(stored.documentCookie).toBe("");
    // A reload is a new anonymous visitor: nothing carried the old id over.
    await page.reload();
    await letAnalyticsRun(page, 0);
    expect(await deviceStorage(page, context)).toEqual(stored);
  });

  test("a signed-in workspace page keeps only the Supabase auth cookies, and PostHog knows the person by user id", async ({
    page,
    context,
    baseURL,
  }) => {
    test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");
    const who = await person("storage");
    const ws = await workspace(who, "Storage check");
    await signIn(context, who, baseURL!);
    const before = FAKE_POSTHOG ? (await posthogRequests(page)).length : 0;

    const response = await page.goto(`/w/${ws}`);
    expect(response?.status()).toBe(200);
    await letAnalyticsRun(page, before);

    const stored = await deviceStorage(page, context);
    expect(stored.local).toEqual([]);
    expect(stored.session).toEqual([]);
    expect(stored.cookies.length).toBeGreaterThan(0);
    expect(stored.cookies.filter((name) => !name.startsWith("sb-"))).toEqual([]);
    expect(stored.cookies.filter((name) => TRACKER.test(name))).toEqual([]);
    expect(stored.documentCookie.split(";").map((c) => c.trim().split("=")[0]).filter((n) => n && !n.startsWith("sb-"))).toEqual([]);

    if (FAKE_POSTHOG) {
      await expect
        .poll(async () => (await posthogRequests(page)).slice(before).some((r) => r.body.includes("$identify")), { timeout: 15_000 })
        .toBe(true);
      const sent = (await posthogRequests(page)).slice(before).map((r) => r.body).join("\n");
      expect(sent).toContain(who.userId);
      expect(sent).toContain(ws);
      expect(sent).not.toContain(who.email);
      expect(sent).not.toContain(who.email.split("@")[0]);
    }
  });
});

test("D-40 GET /.well-known/security.txt answers 200 text/plain with the security contact", async ({ request }) => {
  const response = await request.get("/.well-known/security.txt");
  expect(response.status()).toBe(200);
  expect(response.headers()["content-type"]).toMatch(/^text\/plain/);
  const lines = (await response.text()).split("\n");
  expect(lines).toContain("Contact: mailto:security@nutrivo.ai");
  expect(lines).toContain("Canonical: https://nutrivo.ai/.well-known/security.txt");
  expect(lines.some((l) => /^Expires: \d{4}-\d{2}-\d{2}T/.test(l))).toBe(true);
});
