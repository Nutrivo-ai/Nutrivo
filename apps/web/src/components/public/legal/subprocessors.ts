import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. Annex III of the DPA. Each vendor's contracting
// entity is from the founder's vendor-DPA tracker (6 Dec 2026). The transfer-mechanism column stays out until it is
// recorded. It has not been reviewed by counsel (not a launch gate, D-20). A change to this list is given 30 days' notice (DPA 5.2).
export const SUBPROCESSORS: LegalDoc = {
  tab: "Sub-processors",
  kicker: `DPA Annex III · ${LEGAL_VERSION}`,
  title: "Sub-processor list",
  intro: "These providers process personal data on behalf of our customers. The service is hosted in Frankfurt, Germany. We give 30 days' notice before adding or replacing one.",
  facts: [
    { k: "Hosting", v: "Frankfurt, Germany" },
    { k: "Model inference", v: "AWS EU Regions" },
    { k: "Notice of changes", v: "30 days" },
    { k: "Contact", v: COMPANY_INFO.privacyEmail },
  ],
  contactLine: `Data protection: ${COMPANY_INFO.privacyEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "Sub-processors", null, [], {
      head: ["Vendor", "Purpose", "Data", "Location"],
      rows: [
        ["Supabase (Supabase Pte. Ltd.), on AWS", "Database, sign-in, file storage, queues, server functions", "All customer data in the service", "Frankfurt (eu-central-1). Two server functions (supplier upload and the payment webhook) are not yet pinned to Frankfurt and may run in the region nearest the caller."],
        ["Amazon Web Services – Bedrock (AWS EMEA SARL)", "Language-model inference (label text)", "Label content only, with no account data (names, emails); label text may contain personal data such as a responsible operator's name and address; retention set to none", "Called from Frankfurt through the AWS EU inference profile, which may process in eu-central-1 (Frankfurt), eu-north-1, eu-south-1, eu-south-2, eu-west-1 or eu-west-3; our worker refuses non-EU inference profiles"],
        ["Amazon Web Services – SES (AWS EMEA SARL)", "Transactional email", "Recipient email, message content", "Frankfurt (eu-central-1)"],
        ["Vercel (Vercel Inc.)", "Web application hosting", "Request data, session cookies, rendered pages", "Frankfurt (fra1)"],
        ["Render (Render Services, Inc.)", "Processing worker (extraction, checks, reports, email, export, malware scan)", "All customer data the worker reads", "Frankfurt"],
        ["Sentry (Functional Software, Inc.)", "Error and performance monitoring", "Scrubbed events: ids, workspace hash, opaque user id; no email, tokens or label text", "EU region, Frankfurt"],
        ["PostHog (PostHog, Inc.)", "Product analytics", "Eight events (workspace_created, report_shared, artwork_uploaded, check_requested, extraction_retried, product_created_from_artwork, classification_confirmed, registration_recorded) with ids and enums; user id when signed in; nothing stored on the device", "EU cloud, Frankfurt"],
        ["Langfuse (ClickHouse, Inc.)", "Tracing and evaluation of model calls", "Label text and model outputs, with no account data (names, emails); label text may contain personal data", "EU – Langfuse cloud, eu-west-1 (Ireland). This is the vendor's own location; customer data is hosted in Frankfurt."],
        ["Stripe (Stripe Payments Europe, Ltd.)", "Payments, subscriptions, invoices, VAT", "Legal name, address, VAT number, company id, PO reference, finance email; card data (never stored by us)", "—"],
      ],
    }),
    sec("02", "Not sub-processors", "Google and Microsoft, when used for sign-in, act as the customer's own identity providers. The Anthropic API is not used for customer data.", []),
  ],
};
