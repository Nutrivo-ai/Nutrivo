// T-315 (staging QA 17 Dec 2026, item 7): only production may be indexed. Staging, preview, CI and dev builds send
// X-Robots-Tag: noindex, nofollow on every response and answer /robots.txt with Disallow: /. The environment comes from
// NUTRIVO_ENV, the same switch Stripe's live keys and /kit use (lib/billing/stripe.ts, app/kit/layout.tsx), never from
// the hostname or VERCEL_ENV: staging is its own Vercel project's Production deploy (#19), so VERCEL_ENV says
// production there too. Anything but "prod", unset included, counts as not production, so a build that lost its
// environment hides itself rather than inviting crawlers. Production keeps its earlier behaviour: no X-Robots-Tag and
// no /robots.txt (a 404), since next.config.ts adds neither the header nor the rewrite there.

export const NOINDEX = "noindex, nofollow";
export const ROBOTS_DISALLOW_ALL = "User-agent: *\nDisallow: /\n";
/** The route that serves ROBOTS_DISALLOW_ALL; /robots.txt is rewritten to it outside production. */
export const ROBOTS_ROUTE = "/api/robots";

export function isIndexable(env: string | undefined): boolean {
  return env === "prod";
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
