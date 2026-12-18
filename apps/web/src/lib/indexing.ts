// T-315 (staging QA 17 Dec 2026, item 7): staging, preview, CI and dev builds send X-Robots-Tag: noindex, nofollow on
// every response and answer /robots.txt with Disallow: /. The environment is the build's NUTRIVO_ENV, never the
// hostname or VERCEL_ENV: staging is its own Vercel project's Production deploy (#19), so VERCEL_ENV says production
// there too. Only a set value other than "prod" hides the build. Unset changes nothing (no header, no rewrite), as does
// "prod": production must never de-index itself because its build lost the variable (review of PR 640), so this fails
// towards production's earlier behaviour (no X-Robots-Tag, no /robots.txt, a 404). A build that should hide must set
// NUTRIVO_ENV (docs/16).

export const NOINDEX = "noindex, nofollow";
export const ROBOTS_DISALLOW_ALL = "User-agent: *\nDisallow: /\n";
/** The route that serves ROBOTS_DISALLOW_ALL; /robots.txt is rewritten to it outside production. */
export const ROBOTS_ROUTE = "/api/robots";

/** True for "prod" and for an unset or empty NUTRIVO_ENV; false for staging, preview, ci, dev and any other value. */
export function isIndexable(env: string | undefined): boolean {
  return !env || env === "prod";
}

/** next.config.ts headers(): X-Robots-Tag on every path outside production, nothing in production. */
export function indexingHeaders(env: string | undefined) {
  if (isIndexable(env)) return [];
  return [{ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: NOINDEX }] }];
}

/** next.config.ts rewrites(): /robots.txt to the disallow-all route outside production, nothing in production. */
export function indexingRewrites(env: string | undefined) {
  if (isIndexable(env)) return [];
  return [{ source: "/robots.txt", destination: ROBOTS_ROUTE }];
}
