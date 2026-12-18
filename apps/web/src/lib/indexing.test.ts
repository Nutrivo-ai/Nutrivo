import { describe, expect, it } from "vitest";
import { indexingHeaders, indexingRewrites, isIndexable, NOINDEX, ROBOTS_DISALLOW_ALL, ROBOTS_ROUTE } from "./indexing";

describe("indexing (T-315)", () => {
  it("[T-315] staging, preview, ci, dev and any other set environment are not indexable", () => {
    for (const env of ["staging", "preview", "ci", "dev", "local", "production", "PROD"]) {
      expect(isIndexable(env), String(env)).toBe(false);
      expect(indexingHeaders(env)).toEqual([{ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] }]);
      expect(indexingRewrites(env)).toEqual([{ source: "/robots.txt", destination: ROBOTS_ROUTE }]);
    }
  });

  it("[T-315] production keeps its behaviour: no X-Robots-Tag and no robots.txt rewrite", () => {
    expect(isIndexable("prod")).toBe(true);
    expect(indexingHeaders("prod")).toEqual([]);
    expect(indexingRewrites("prod")).toEqual([]);
  });

  it("[T-315] an unset environment behaves like production: no header, no rewrite (never de-index prod by accident)", () => {
    for (const env of [undefined, ""]) {
      expect(isIndexable(env), JSON.stringify(env)).toBe(true);
      expect(indexingHeaders(env)).toEqual([]);
      expect(indexingRewrites(env)).toEqual([]);
    }
  });

  it("[T-315] robots.txt outside production disallows every path for every agent", () => {
    expect(ROBOTS_DISALLOW_ALL).toBe("User-agent: *\nDisallow: /\n");
    expect(NOINDEX).toBe("noindex, nofollow");
  });
});
