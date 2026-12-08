import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. Annex III of the DPA. Each vendor's contracting
// entity and transfer safeguard are from the founder's vendor-DPA tracker (6 Dec 2026), each read from the vendor's own
// DPA, with the Data Privacy Framework status checked on dataprivacyframework.gov that day. It has not been reviewed by counsel (not a launch gate, D-20). A change to this list is given 30 days' notice (DPA 5.2).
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
      head: ["Vendor", "Purpose", "Data", "Location", "Transfer safeguard"],
      rows: [
        ["Supabase (Supabase Pte. Ltd.), on AWS", "Database, sign-in, file storage, queues, server functions", "All customer data in the service", "Frankfurt (eu-central-1). Two server functions (supplier upload and the payment webhook) are not yet pinned to Frankfurt and may run in the region nearest the caller.", "EU Standard Contractual Clauses"],
        ["Amazon Web Services – Bedrock (AWS EMEA SARL)", "Language-model inference (label text)", "Label content only, with no account data (names, emails); label text may contain personal data such as a responsible operator's name and address; retention set to none", "Called from Frankfurt through the AWS EU inference profile, which may process in eu-central-1 (Frankfurt), eu-north-1, eu-south-1, eu-south-2, eu-west-1 or eu-west-3; our worker refuses non-EU inference profiles", "EU Standard Contractual Clauses"],
        ["Amazon Web Services – SES (AWS EMEA SARL)", "Transactional email", "Recipient email, message content", "Frankfurt (eu-central-1)", "EU Standard Contractual Clauses"],
        ["Vercel (Vercel Inc.)", "Web application hosting", "Request data, session cookies, rendered pages", "Frankfurt (fra1)", "EU Standard Contractual Clauses"],
        ["Render (Render Services, Inc.)", "Processing worker (extraction, checks, reports, email, export, malware scan)", "All customer data the worker reads", "Frankfurt", "EU–US Data Privacy Framework; EU Standard Contractual Clauses where it does not apply"],
        ["Sentry (Functional Software, Inc.)", "Error and performance monitoring", "Scrubbed events: ids, workspace hash, opaque user id; no email, tokens or label text", "EU region, Frankfurt", "EU–US Data Privacy Framework and EU Standard Contractual Clauses"],
        ["PostHog (PostHog, Inc.)", "Product analytics", "Eight events (workspace_created, report_shared, artwork_uploaded, check_requested, extraction_retried, product_created_from_artwork, classification_confirmed, registration_recorded) with ids and enums; user id when signed in; nothing stored on the device", "EU cloud, Frankfurt", "EU–US Data Privacy Framework and EU Standard Contractual Clauses"],
        ["Langfuse (ClickHouse; contracting entity to be confirmed)", "Tracing of model calls", "Ids, model, prompt version, input hash, token counts, latency and the size of each model call; no label text, no model answers and no account data (names, emails)", "Hosted in the EU (Langfuse EU Cloud). Its DPA (section 6.1) allows processing outside the hosting region where reasonably necessary, so its processing is not limited to the EU.", "EU–US Data Privacy Framework (ClickHouse, Inc. is certified, checked 6 December 2026); EU Standard Contractual Clauses if the Data Privacy Framework lapses"],
        ["Stripe (Stripe Payments Europe, Ltd.)", "Payments, subscriptions, invoices, VAT", "Legal name, address, VAT number, company id, PO reference, finance email; card data (never stored by us)", "—", "EU–US Data Privacy Framework and EU Standard Contractual Clauses"],
      ],
    }),
    sec("02", "Not sub-processors", "Google and Microsoft, when used for sign-in, act as the customer's own identity providers. The Anthropic API is not used for customer data.", []),
  ],
};
