import { describe, expect, it } from "vitest";
import { indexingHeaders, indexingRewrites, isIndexable, NOINDEX, ROBOTS_DISALLOW_ALL, ROBOTS_ROUTE } from "./indexing";

const HIDDEN_HEADERS = [{ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] }];
const HIDDEN_REWRITES = [{ source: "/robots.txt", destination: ROBOTS_ROUTE }];

describe("indexing (T-315)", () => {
  it("[T-315] staging, ci, dev and any other set NUTRIVO_ENV are not indexable", () => {
    for (const nutrivoEnv of ["staging", "preview", "ci", "dev", "local", "production", "PROD"]) {
      for (const vercelEnv of [undefined, "production"]) {
        const env = { nutrivoEnv, vercelEnv };
        expect(isIndexable(env), JSON.stringify(env)).toBe(false);
        expect(indexingHeaders(env)).toEqual(HIDDEN_HEADERS);
        expect(indexingRewrites(env)).toEqual(HIDDEN_REWRITES);
      }
    }
  });

  it("[T-315] a Vercel preview is not indexable, whatever NUTRIVO_ENV says", () => {
    for (const nutrivoEnv of [undefined, "", "prod", "staging"]) {
      const env = { nutrivoEnv, vercelEnv: "preview" };
      expect(isIndexable(env), JSON.stringify(env)).toBe(false);
      expect(indexingHeaders(env)).toEqual(HIDDEN_HEADERS);
      expect(indexingRewrites(env)).toEqual(HIDDEN_REWRITES);
    }
  });

  it("[T-315] production keeps its behaviour: no X-Robots-Tag and no robots.txt rewrite", () => {
    for (const vercelEnv of [undefined, "production", "development"]) {
      const env = { nutrivoEnv: "prod", vercelEnv };
      expect(isIndexable(env)).toBe(true);
      expect(indexingHeaders(env)).toEqual([]);
      expect(indexingRewrites(env)).toEqual([]);
    }
  });

  it("[T-315] an unset NUTRIVO_ENV outside a preview behaves like production (never de-index prod by accident)", () => {
    for (const nutrivoEnv of [undefined, ""]) {
      for (const vercelEnv of [undefined, "production"]) {
        const env = { nutrivoEnv, vercelEnv };
        expect(isIndexable(env), JSON.stringify(env)).toBe(true);
        expect(indexingHeaders(env)).toEqual([]);
        expect(indexingRewrites(env)).toEqual([]);
      }
    }
  });

  it("[T-315] robots.txt outside production disallows every path for every agent", () => {
    expect(ROBOTS_DISALLOW_ALL).toBe("User-agent: *\nDisallow: /\n");
    expect(NOINDEX).toBe("noindex, nofollow");
  });
});
