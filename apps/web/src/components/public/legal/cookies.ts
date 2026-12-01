import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. 2.1: the cookieless configuration (D-39, founder,
// 1 Dec 2026) is live, so analytics and error monitoring store nothing on the device. Not yet reviewed by counsel.
// PostHog's options are in src/lib/analytics.ts (no autocapture, no pageviews, no session recording, no heatmaps).
export const COOKIES: LegalDoc = {
  tab: "Cookies",
  kicker: LEGAL_VERSION,
  title: "Cookie notice",
  intro: "",
  facts: [
    { k: "Sign-in session", v: "Strictly necessary" },
    { k: "Product analytics", v: "Nothing stored" },
    { k: "Error monitoring", v: "Nothing stored" },
    { k: "Advertising cookies", v: "None" },
  ],
  contactLine: `Privacy questions: ${COMPANY_INFO.privacyEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "What runs today", "We use one kind of cookie: the session cookies that keep you signed in. Our product analytics and error monitoring store nothing on your device. There are no advertising or third-party marketing cookies.", [], {
      head: ["Technology", "Where", "Purpose", "Storage", "Necessary?"],
      rows: [
        ["Supabase sign-in session", "The app, after sign-in", "Keep you signed in", "First-party cookies (the session may be split across several cookies)", "Strictly necessary"],
        ["PostHog (product analytics)", "Every page, including public marketing pages", "Eight product events (workspace_created, report_shared, artwork_uploaded, check_requested, extraction_retried, product_created_from_artwork, classification_confirmed, registration_recorded); no autocapture, no pageviews, no session recording, no heatmaps", "Nothing stored on your device: held in memory for the open page only. When you are signed in, events carry your user id and workspace id, never your name or email", "No device storage"],
        ["Sentry browser SDK (error monitoring)", "Every page", "Report errors; no personal data by default, no session replay", "Nothing stored on your device", "No device storage"],
      ],
    }),
  ],
};
