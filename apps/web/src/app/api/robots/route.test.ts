import { afterEach, describe, expect, it, vi } from "vitest";

const { connection } = vi.hoisted(() => ({ connection: vi.fn(async () => {}) }));
vi.mock("next/server", async (importOriginal) => ({ ...(await importOriginal<typeof import("next/server")>()), connection }));

import { GET } from "./route";

describe("GET /api/robots, served as /robots.txt outside production (T-315)", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("[T-315] staging answers a robots.txt that disallows all", async () => {
    vi.stubEnv("NUTRIVO_ENV", "staging");
    const response = await GET();
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toMatch(/^text\/plain/);
    expect(response.headers.get("x-robots-tag")).toBe("noindex, nofollow");
    expect(await response.text()).toBe("User-agent: *\nDisallow: /\n");
  });

  it("[T-315] an unset environment disallows all too", async () => {
    vi.stubEnv("NUTRIVO_ENV", undefined);
    expect(await (await GET()).text()).toContain("Disallow: /");
  });

  it("[T-315] production answers 404, as it had no robots.txt before", async () => {
    vi.stubEnv("NUTRIVO_ENV", "prod");
    const response = await GET();
    expect(response.status).toBe(404);
    expect(await response.text()).not.toContain("Disallow");
  });
});
