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
  use: {
    baseURL: process.env.BASE_URL || "http://localhost:3000",
    trace: "retain-on-failure",
    launchOptions: { args: RENDER_ARGS },
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1600, height: 1000 } } }],
});
