import { afterEach, describe, expect, it, vi } from "vitest";

// next.config.ts itself, as `next build` reads it: the header and the rewrite follow the build's NUTRIVO_ENV.
async function load(env: string | undefined) {
  vi.resetModules();
  vi.stubEnv("NUTRIVO_ENV", env);
  const config = (await import("../../next.config")).default;
  return { headers: await config.headers?.(), rewrites: await config.rewrites?.() };
}

describe("next.config.ts indexing (T-315)", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("[T-315] a staging build sends X-Robots-Tag on every path and rewrites /robots.txt", async () => {
    const { headers, rewrites } = await load("staging");
    expect(headers).toContainEqual({ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] });
    expect(JSON.stringify(rewrites)).toContain('"source":"/robots.txt"');
  });

  it("[T-315] a production build and a build with NUTRIVO_ENV unset add neither", async () => {
    for (const env of ["prod", undefined]) {
      const { headers, rewrites } = await load(env);
      expect(JSON.stringify(headers ?? []), String(env)).not.toContain("X-Robots-Tag");
      expect(JSON.stringify(rewrites ?? []), String(env)).not.toContain("robots.txt");
    }
  });
});
