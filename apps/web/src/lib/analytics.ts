import posthog, { type PostHogConfig } from "posthog-js";

// PostHog EU (D-17). Only the explicit product events in docs/17 are sent (D-25): every automatic capture is off, so
// nothing on screen (label text, names, emails) reaches PostHog by itself. Session replay is off (docs/17).
// D-39: PostHog stores nothing on the device. Its state (distinct id, session id, super properties, flags) lives in
// page memory only, so no cookie, localStorage or sessionStorage entry is written and none needs consent. A signed-in
// person is tied together by our own login (identifyMember), never by a cookie; a public visitor gets a fresh
// anonymous id on every page load, so it is counted, never followed across visits.
export function posthogOptions(host: string): Partial<PostHogConfig> {
  return {
    api_host: host,
    // D-39: nothing on the device. `memory` keeps identity, session and window ids in the page (posthog-js 1.454.2
    // skips its sessionStorage window id for it), and `disable_persistence` turns off every persistence write and
    // deletes what an earlier configuration stored. Opt-in/opt-out state is written only by opt_in/opt_out, which
    // this app never calls.
    persistence: "memory",
    disable_persistence: true,
    // Person profiles only for identified (signed-in) people; anonymous visitors are events only.
    person_profiles: "identified_only",
    // identify() does not merge the page's throwaway anonymous id into the person, so a memory-only id per page load
    // never piles distinct ids onto one person.
    reuseAnonymousId: true,
    // Referrer and utm parameters are not kept as stored properties.
    save_referrer: false,
    save_campaign_params: false,
    autocapture: false,
    capture_pageview: false,
    capture_pageleave: false,
    capture_heatmaps: false,
    capture_dead_clicks: false,
    capture_exceptions: false,
    capture_performance: false,
    rageclick: false,
    disable_session_recording: true,
    disable_surveys: true,
    disable_product_tours: true,
    disable_conversations: true,
    disable_web_experiments: true,
    // No PostHog script is loaded at run time (replay, surveys, site apps, toolbar), so none can store anything.
    disable_external_dependency_loading: true,
  };
}

// Started once from instrumentation-client.ts. Off without a key and host, and never on the server.
export function initAnalytics(): boolean {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  const host = process.env.NEXT_PUBLIC_POSTHOG_HOST;
  if (!key || !host || typeof window === "undefined") return false;
  posthog.init(key, posthogOptions(host));
  return true;
}

/**
 * D-39: ties a signed-in person's events together by our own login. The distinct id is the auth user id (an opaque
 * uuid) and every later event carries `workspace_id` as a super property, held in page memory only. No email, name or
 * other person property is ever sent. A no-op when PostHog was not started.
 */
export function identifyMember(userId: string, workspaceId?: string | null): boolean {
  if (typeof window === "undefined" || !posthog.__loaded) return false;
  if (posthog.get_distinct_id() !== userId) posthog.identify(userId);
  if (workspaceId) posthog.register({ workspace_id: workspaceId });
  else posthog.unregister("workspace_id");
  return true;
}

/** Forgets the signed-in person when they leave the signed-in pages (sign-out included): a new anonymous id. */
export function forgetMember(): boolean {
  if (typeof window === "undefined" || !posthog.__loaded) return false;
  posthog.reset();
  return true;
}

/** The only product events PostHog receives (docs/17). Properties carry ids and enums, never free text. */
export type ProductEvent = "workspace_created" | "artwork_uploaded" | "check_completed" | "report_shared" | "checkout_started" | "plan_started";

/** Sends one product event from the browser; a no-op when PostHog was not started (no key, tests, the server). */
export function track(event: ProductEvent, properties: Record<string, string | number | boolean>): boolean {
  if (typeof window === "undefined" || !posthog.__loaded) return false;
  posthog.capture(event, properties);
  return true;
}
