import { afterEach, describe, expect, it, vi } from "vitest";

// next.config.ts itself, as `next build` reads it: the header and the rewrite follow the build's NUTRIVO_ENV.
async function load(env: string | undefined, vercelEnv?: string) {
  vi.resetModules();
  vi.stubEnv("NUTRIVO_ENV", env);
  vi.stubEnv("VERCEL_ENV", vercelEnv);
  const config = (await import("../../next.config")).default;
  return { headers: await config.headers?.(), rewrites: await config.rewrites?.(), env: config.env ?? {} };
}

describe("next.config.ts indexing (T-315)", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("[T-315] a staging build sends X-Robots-Tag on every path and rewrites /robots.txt", async () => {
    const { headers, rewrites, env } = await load("staging");
    expect(env.NUTRIVO_BUILD_INDEXABLE).toBe("false"); // inlined for /api/robots, which runs without NUTRIVO_ENV
    expect(headers).toContainEqual({ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] });
    expect(JSON.stringify(rewrites)).toContain('"source":"/robots.txt"');
  });

  it("[T-315] a Vercel preview build sends X-Robots-Tag and rewrites /robots.txt, even with NUTRIVO_ENV unset", async () => {
    const { headers, rewrites } = await load(undefined, "preview");
    expect(headers).toContainEqual({ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] });
    expect(JSON.stringify(rewrites)).toContain('"source":"/robots.txt"');
  });

  it("[T-315] a production build and a build with NUTRIVO_ENV unset add neither", async () => {
    for (const env of ["prod", undefined]) {
      const { headers, rewrites, env: inlined } = await load(env, "production");
      expect(inlined.NUTRIVO_BUILD_INDEXABLE, String(env)).toBe("true");
      expect(JSON.stringify(headers ?? []), String(env)).not.toContain("X-Robots-Tag");
      expect(JSON.stringify(rewrites ?? []), String(env)).not.toContain("robots.txt");
    }
  });
});
