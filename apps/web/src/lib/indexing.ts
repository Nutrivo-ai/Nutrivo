// T-315 (staging QA 17 Dec 2026, item 7): staging, preview, CI and dev builds send X-Robots-Tag: noindex, nofollow on
// every response and answer /robots.txt with Disallow: /. Two build-time signals hide a build:
// - NUTRIVO_ENV set to anything but "prod". scripts/deploy/vercel.sh exports it as the target (staging or prod),
//   scripts/ci/e2e.sh as ci. Staging is never recognised by its hostname or VERCEL_ENV: it is its own Vercel project's
//   Production deploy (#19), so VERCEL_ENV says production there.
// - VERCEL_ENV "preview": the Git-connected previews Vercel builds for each branch of the nutrivo project. Vercel sets it
//   on every preview build; the deploy jobs only ever make --prod deploys, where it is "production".
// Anything else, NUTRIVO_ENV unset included, changes nothing (no header, no rewrite), as does "prod": production must
// never de-index itself because its build lost the variable (review of PR 640), so this fails towards production's
// earlier behaviour (no X-Robots-Tag, no /robots.txt, a 404).

export const NOINDEX = "noindex, nofollow";
export const ROBOTS_DISALLOW_ALL = "User-agent: *\nDisallow: /\n";
/** The route that serves ROBOTS_DISALLOW_ALL; /robots.txt is rewritten to it outside production. */
export const ROBOTS_ROUTE = "/api/robots";

/** next.config.ts env key holding the build's decision ("true" | "false"), inlined into server code at build time. */
export const BUILD_INDEXABLE_KEY = "NUTRIVO_BUILD_INDEXABLE";

/** The build-time environment the decision reads; the default is this process's. */
export type IndexingEnv = { nutrivoEnv?: string; vercelEnv?: string };
const current = (): IndexingEnv => ({ nutrivoEnv: process.env.NUTRIVO_ENV, vercelEnv: process.env.VERCEL_ENV });

/** False for a Vercel preview and for a set NUTRIVO_ENV other than "prod"; true otherwise (prod, or unset). */
export function isIndexable({ nutrivoEnv, vercelEnv }: IndexingEnv = current()): boolean {
  if (vercelEnv === "preview") return false;
  return !nutrivoEnv || nutrivoEnv === "prod";
}

/** next.config.ts headers(): X-Robots-Tag on every path outside production, nothing in production. */
export function indexingHeaders(env: IndexingEnv = current()) {
  if (isIndexable(env)) return [];
  return [{ source: "/:path*", headers: [{ key: "X-Robots-Tag", value: NOINDEX }] }];
}

/** next.config.ts rewrites(): /robots.txt to the disallow-all route outside production, nothing in production. */
export function indexingRewrites(env: IndexingEnv = current()) {
  if (isIndexable(env)) return [];
  return [{ source: "/robots.txt", destination: ROBOTS_ROUTE }];
}

/**
 * The decision as built, for code that runs at request time (/api/robots). On Vercel the runtime has no NUTRIVO_ENV
 * (scripts/deploy/vercel.sh exports it into `vercel build` only), so it reads the value next.config.ts inlined under
 * BUILD_INDEXABLE_KEY. Next.js replaces only the literal process.env.NUTRIVO_BUILD_INDEXABLE, hence no lookup by key.
 * Where nothing was inlined (unit tests) it decides from this process's environment.
 */
export function builtIndexable(): boolean {
  const built = process.env.NUTRIVO_BUILD_INDEXABLE;
  if (built === "true") return true;
  if (built === "false") return false;
  return isIndexable();
}
