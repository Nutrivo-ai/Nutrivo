import { afterEach, describe, expect, it, vi } from "vitest";

const { connection } = vi.hoisted(() => ({ connection: vi.fn(async () => {}) }));
vi.mock("next/server", async (importOriginal) => ({ ...(await importOriginal<typeof import("next/server")>()), connection }));

import { GET } from "./route";

describe("GET /api/robots, served as /robots.txt outside production (T-315)", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("[T-315] staging answers a robots.txt that disallows all", async () => {
    vi.stubEnv("NUTRIVO_ENV", "staging");
    vi.stubEnv("VERCEL_ENV", "production");
    const response = await GET();
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toMatch(/^text\/plain/);
    expect(response.headers.get("x-robots-tag")).toBe("noindex, nofollow");
    expect(await response.text()).toBe("User-agent: *\nDisallow: /\n");
  });

  it("[T-315] a Vercel preview answers a robots.txt that disallows all", async () => {
    vi.stubEnv("NUTRIVO_ENV", undefined);
    vi.stubEnv("VERCEL_ENV", "preview");
    expect(await (await GET()).text()).toBe("User-agent: *\nDisallow: /\n");
  });

  it("[T-315] an unset environment answers 404, like production", async () => {
    vi.stubEnv("VERCEL_ENV", undefined);
    vi.stubEnv("NUTRIVO_ENV", undefined);
    expect((await GET()).status).toBe(404);
  });

  it("[T-315] follows the build's decision, not the runtime env: built for staging, run on Vercel with no NUTRIVO_ENV", async () => {
    vi.stubEnv("NUTRIVO_BUILD_INDEXABLE", "false");
    vi.stubEnv("NUTRIVO_ENV", undefined);
    vi.stubEnv("VERCEL_ENV", "production");
    const response = await GET();
    expect(response.status).toBe(200);
    expect(await response.text()).toBe("User-agent: *\nDisallow: /\n");
  });

  it("[T-315] a prod build answers 404 whatever the runtime env says", async () => {
    vi.stubEnv("NUTRIVO_BUILD_INDEXABLE", "true");
    vi.stubEnv("NUTRIVO_ENV", "staging");
    expect((await GET()).status).toBe(404);
  });

  it("[T-315] production answers 404, as it had no robots.txt before", async () => {
    vi.stubEnv("NUTRIVO_ENV", "prod");
    vi.stubEnv("VERCEL_ENV", "production");
    const response = await GET();
    expect(response.status).toBe(404);
    expect(await response.text()).not.toContain("Disallow");
  });
});
