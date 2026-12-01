// Playwright global setup (D-39): when NEXT_PUBLIC_POSTHOG_HOST points at this machine (scripts/ci/e2e.sh sets it for
// the local stack), start the fake PostHog there for the whole run. Against a deployed environment (BASE_URL) nothing
// starts: that build talks to its own PostHog.
import { startFakePostHog } from "./server";

export default async function globalSetup() {
  const host = process.env.NEXT_PUBLIC_POSTHOG_HOST;
  if (!host || process.env.BASE_URL) return;
  const url = new URL(host);
  if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") return;
  const server = await startFakePostHog(Number(url.port || 80));
  return async () => {
    await server.close();
  };
}
