import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { publicSupabase } from "./build-env";

const canonical = { SUPABASE_URL: "https://right.example", SUPABASE_ANON_KEY: "right-key" };
const leftover = { NEXT_PUBLIC_SUPABASE_URL: "https://old.example", NEXT_PUBLIC_SUPABASE_ANON_KEY: "old-key" };
const right = { url: "https://right.example", anonKey: "right-key" };
const old = { url: "https://old.example", anonKey: "old-key" };

describe("the Supabase project a build points the web at", () => {
  const warn = vi.spyOn(console, "warn");
  beforeEach(() => void warn.mockReset().mockImplementation(() => {}));
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it.each(["staging", "prod"])("a %s build uses Infisical's pair over leftover NEXT_PUBLIC_* values, and names them", (NUTRIVO_ENV) => {
    expect(publicSupabase({ NUTRIVO_ENV, ...canonical, ...leftover })).toEqual(right);
    expect(warn).toHaveBeenCalledOnce();
    const said = String(warn.mock.calls[0][0]);
    expect(said).toContain("NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY");
    for (const value of [...Object.values(canonical), ...Object.values(leftover)]) expect(said).not.toContain(value);
  });

  it("says nothing when they agree or only the canonical names are set", () => {
    expect(publicSupabase({ NUTRIVO_ENV: "prod", ...canonical })).toEqual(right);
    expect(publicSupabase({ NUTRIVO_ENV: "prod", ...canonical, NEXT_PUBLIC_SUPABASE_URL: right.url, NEXT_PUBLIC_SUPABASE_ANON_KEY: right.anonKey })).toEqual(right);
    expect(warn).not.toHaveBeenCalled();
  });

  it("never mixes a deployed build's URL and key from two sources", () => {
    expect(publicSupabase({ NUTRIVO_ENV: "prod", SUPABASE_URL: "https://right.example", ...leftover })).toEqual(old);
  });

  it("keeps NEXT_PUBLIC_* first locally and in CI, falling back to the canonical names", () => {
    for (const NUTRIVO_ENV of [undefined, "dev", "ci"]) {
      expect(publicSupabase({ NUTRIVO_ENV, ...canonical, ...leftover })).toEqual(old);
      expect(publicSupabase({ NUTRIVO_ENV, ...canonical })).toEqual(right);
    }
    expect(publicSupabase({})).toEqual({ url: "", anonKey: "" });
  });

  it("next.config.ts inlines that pair", async () => {
    vi.resetModules();
    for (const [k, v] of Object.entries({ NUTRIVO_ENV: "prod", ...canonical, ...leftover })) vi.stubEnv(k, v);
    const { env } = (await import("../../../next.config")).default;
    expect(env).toMatchObject({ NEXT_PUBLIC_SUPABASE_URL: right.url, NEXT_PUBLIC_SUPABASE_ANON_KEY: right.anonKey });
  });
});
