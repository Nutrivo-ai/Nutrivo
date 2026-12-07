import { defineConfig, devices } from "@playwright/test";
import { RENDER_ARGS } from "./tests/visual/render";

// BASE_URL points at a deployed environment (make smoke, make acceptance-staging); locally scripts/ci/e2e.sh serves
// the production build on port 3000.
export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: "**/*.spec.ts", // support/*.test.ts are vitest unit tests of the helpers (vitest.config.mts)
  // T-703: the fake Stripe for the local stack's billing tests, when scripts/ci/e2e.sh points STRIPE_API_BASE at it.
  // D-39: the fake PostHog, when it points NEXT_PUBLIC_POSTHOG_HOST at this machine, so posthog-js runs in every test.
  globalSetup: ["./tests/fake-stripe/global-setup.ts", "./tests/fake-posthog/global-setup.ts"],
  // Screenshot assertions name their image under tests/visual/: design baselines (baselines/<screen id>.png, written by
  // `pnpm baselines` from design/) or the kit's own images (kit/<name>.png, written with --update-snapshots).
  snapshotPathTemplate: "{testDir}/../visual/{arg}{ext}",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  // Against a deployment (BASE_URL), a click's answer crosses from the US runner to fra1, a cold function, Supabase,
  // real SMTP for Auth's emails, and then the page's router.refresh(): on staging it often lands after 5 s (#441, #450,
  // #458), so the answer gets 15 s and a test 60 s there. Locally and in CI the defaults (5 s, 30 s) stay. The
  // assertions are the same either way; only how long the remote is waited for changes.
  // The post-deploy @smoke run (make smoke, staging and prod) sets BASE_URL too, so a failing smoke test fails
  // up to 3x later; it passes or fails the same way.
  ...(process.env.BASE_URL ? { timeout: 60_000, expect: { timeout: 15_000 } } : {}),
  use: {
    baseURL: process.env.BASE_URL || "http://localhost:3000",
    trace: "retain-on-failure",
    launchOptions: { args: RENDER_ARGS },
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 1000 } } }],
});
