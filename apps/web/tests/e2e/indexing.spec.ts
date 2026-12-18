import { expect, test } from "@playwright/test";

// T-315 (staging QA 17 Dec 2026, item 7): a build with NUTRIVO_ENV set and not prod says noindex, nofollow on every
// response and /robots.txt disallows all. This runs on the CI build (NUTRIVO_ENV=ci) and nightly against staging (make
// acceptance-staging), never against production: it is not @smoke. Production's side (no header, no robots.txt, also
// with NUTRIVO_ENV unset) is proven by src/lib/indexing*.test.ts and src/app/api/robots/route.test.ts.
test.describe("not indexable outside production (T-315)", () => {
  test("[T-315] pages, API routes, 404s and static assets carry X-Robots-Tag: noindex, nofollow", async ({ request }) => {
    const home = await request.get("/");
    expect(home.headers()["x-robots-tag"]).toBe("noindex, nofollow");
    for (const path of ["/pricing", "/sign-in", "/api/health", "/no-such-page-t315"]) {
      const res = await request.get(path, { maxRedirects: 0 });
      expect(res.headers()["x-robots-tag"], path).toBe("noindex, nofollow");
    }
    const asset = (await home.text()).match(/\/_next\/static\/[^"']+\.(?:js|css)/)?.[0];
    expect(asset, "a static asset on /").toBeTruthy();
    const res = await request.get(asset!);
    expect(res.ok()).toBe(true);
    expect(res.headers()["x-robots-tag"]).toBe("noindex, nofollow");
  });

  test("[T-315] /robots.txt disallows every path for every agent", async ({ request }) => {
    const res = await request.get("/robots.txt");
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toMatch(/^text\/plain/);
    expect(res.headers()["x-robots-tag"]).toBe("noindex, nofollow");
    expect(await res.text()).toBe("User-agent: *\nDisallow: /\n");
  });
});
