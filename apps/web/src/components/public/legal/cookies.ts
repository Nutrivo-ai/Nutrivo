import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. Only "What runs today" is published: the founder
// has not chosen between a consent banner and a cookieless configuration. It has not been reviewed by counsel.
// PostHog's options are in src/lib/analytics.ts (no autocapture, no pageviews, no session recording, no heatmaps).
export const COOKIES: LegalDoc = {
  tab: "Cookies",
  kicker: LEGAL_VERSION,
  title: "Cookie notice",
  intro: "",
  facts: [
    { k: "Sign-in session", v: "Strictly necessary" },
    { k: "Product analytics", v: "PostHog" },
    { k: "Error monitoring", v: "Sentry" },
    { k: "Advertising cookies", v: "None" },
  ],
  contactLine: `Privacy questions: ${COMPANY_INFO.privacyEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "What runs today", "There are no advertising or third-party marketing cookies. There is currently no consent mechanism.", [], {
      head: ["Technology", "Where", "Purpose", "Storage", "Necessary?"],
      rows: [
        ["Supabase sign-in session", "The app, after sign-in", "Keep you signed in", "First-party cookies (the session may be split across several cookies)", "Strictly necessary"],
        ["PostHog (product analytics)", "Every page, including public marketing pages", "Eight product events (workspace_created, report_shared, artwork_uploaded, check_requested, extraction_retried, product_created_from_artwork, classification_confirmed, registration_recorded); no autocapture, no pageviews, no session recording, no heatmaps", "Library default: an anonymous identifier, normally in a first-party cookie or local storage", "Not strictly necessary"],
        ["Sentry browser SDK (error monitoring)", "Every page", "Report errors; no personal data by default, no session replay", "Not yet confirmed", "Not yet confirmed"],
      ],
    }),
  ],
};
