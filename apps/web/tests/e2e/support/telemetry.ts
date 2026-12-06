// Which browser requests are our own telemetry, not a write to Nutrivo (N02.must.1: switching writes nothing).
//
// - PostHog (D-25, D-39): its calls go to the PostHog host the build was given. The specs get it as
//   NEXT_PUBLIC_POSTHOG_HOST (scripts/ci/e2e.sh); against staging (make acceptance-staging) Infisical holds the canonical
//   POSTHOG_HOST (config/secrets.yaml), which next.config.ts inlines for the browser the same way.
// - Sentry (docs/17): staging samples every transaction (tracesSampleRate 1.0), so a client-side navigation posts a
//   transaction envelope to Sentry's ingest. Only an envelope that carries no error is telemetry: an `event` item is an
//   error the page reported, which a test must see, so it is never left out.
//
// Kept apart from the specs so the classification has unit tests (telemetry.test.ts).

type Env = Record<string, string | undefined>;

const SENTRY_ENVELOPE = /^https:\/\/[a-z0-9.-]+\.sentry\.io\/api\/\d+\/envelope\/?(\?|$)/;
// Item types that carry an error. A user-feedback item ("feedback") would count as telemetry: add it here if the
// feedback widget is ever enabled.
const ERROR_ITEMS = new Set(["event"]);

/** The item types of a Sentry envelope body: newline-delimited JSON, an envelope header, then a header per item. */
export function envelopeItemTypes(body: string | null): string[] {
  if (!body) return [];
  const types: string[] = [];
  for (const line of body.split("\n").slice(1)) {
    if (!line.startsWith("{")) continue;
    try {
      const header = JSON.parse(line) as { type?: unknown };
      if (typeof header.type === "string") types.push(header.type);
    } catch {
      // An item's payload that is not JSON (an attachment) is not a header.
    }
  }
  return types;
}

/** The PostHog host this run's build reports to, or "" when analytics is off. */
export function posthogHost(env: Env = process.env): string {
  return (env.NEXT_PUBLIC_POSTHOG_HOST || env.POSTHOG_HOST || "").replace(/\/$/, "");
}

/**
 * True when a non-GET request is analytics or error-monitoring traffic rather than a write: a call to PostHog, or a
 * Sentry envelope with no error in it (a transaction, a session, a client report). A Sentry envelope whose items cannot
 * be read, or that carries an error, is not telemetry.
 */
export function isTelemetry(url: string, body: string | null, env: Env = process.env): boolean {
  const posthog = posthogHost(env);
  if (posthog && (url === posthog || url.startsWith(`${posthog}/`))) return true;
  if (!SENTRY_ENVELOPE.test(url)) return false;
  const types = envelopeItemTypes(body);
  return types.length > 0 && types.every((t) => !ERROR_ITEMS.has(t));
}
