import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. The DPA's Annex III is the sub-processor list
// (subprocessors.ts), published at /legal/sub-processors. It has not been reviewed by counsel.
export const DPA: LegalDoc = {
  tab: "Data Processing Agreement",
  kicker: `GDPR Art. 28 · ${LEGAL_VERSION}`,
  title: "Data Processing Agreement",
  intro: "Between the customer (controller, \"you\") and Sunny Ventures AB, organisation number 559429-7151, c/o Karlbergsvägen 48, 113 37 Stockholm, Sweden, trading as \"nutrivo.ai\" and \"Nutrivo\" (processor, \"we\"). Annexes I, II and III form part of this agreement.",
  facts: [
    { k: "Controller", v: "You, the customer" },
    { k: "Processor", v: COMPANY_INFO.name },
    { k: "Hosting", v: "Frankfurt, Germany" },
    { k: "Model inference", v: "AWS EU Regions" },
  ],
  contactLine: `Data protection: ${COMPANY_INFO.privacyEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "Roles", null, [
      { n: "1.1", v: "For the material in your workspace (products, artwork, recipes, documents, results) and the personal data of the people you admit or contact through the service, you are controller and we are processor." },
      { n: "1.2", v: "For the identity and contact details of workspace admins and payers, billing records and security and operational logs, we are an independent controller under our privacy policy." },
      { n: "1.3", v: "You give instructions by using the service and by the settings you choose in it, and in writing. We process personal data only on your documented instructions, unless EU or Swedish law requires otherwise; we will tell you of such a requirement unless the law forbids it." },
      { n: "1.4", v: "We will tell you if, in our opinion, an instruction infringes data-protection law." },
    ]),
    sec("02", "Details of processing", "See Annex I. We do not knowingly process special categories of personal data. We do not profile people or take automated decisions about people.", []),
    sec("03", "Security", null, [
      { n: "3.1", v: "We implement the measures in Annex II and will not reduce the overall level of protection during the term." },
    ]),
    sec("04", "Personnel", null, [
      { n: "4.1", v: "People who process personal data for us are bound by confidentiality." },
      { n: "4.2", v: "Our staff do not access the content of your workspace unless you ask us to." },
      { n: "4.3", v: "One named pet-food regulatory expert under contract with us (\"Nutrivo Expert\") works inside our own systems and is bound by the same confidentiality and access rules as our staff. No sub-processor is added for this." },
    ]),
    sec("05", "Sub-processors", null, [
      { n: "5.1", v: "You give general authorisation to the sub-processors in Annex III." },
      { n: "5.2", v: "We will tell you of any intended addition or replacement at least 30 days in advance. You may object on reasonable data-protection grounds. If we cannot resolve the objection, you may terminate the affected service and receive a refund of the unused prepaid fees." },
      { n: "5.3", v: "We impose data-protection obligations on each sub-processor equivalent to this agreement and remain responsible for them." },
    ]),
    sec("06", "Location and transfers", null, [
      { n: "6.1", v: "Customer data is hosted in Frankfurt, Germany (database, storage, web functions and processing worker)." },
      { n: "6.2", v: "Model inference runs on AWS Bedrock in AWS EU Regions under the EU cross-Region inference profile; our worker refuses non-EU inference profiles. The profile may process a request in eu-central-1 (Frankfurt), eu-north-1 (Stockholm), eu-south-1 (Milan), eu-south-2 (Spain), eu-west-1 (Ireland) or eu-west-3 (Paris)." },
      { n: "6.3", v: "Two server functions (supplier upload and the payment webhook) are not yet pinned to Frankfurt and may run in the region nearest the caller." },
      { n: "6.4", v: "We will tell you before we move hosting out of Frankfurt. Hosting is where data is stored; some sub-processors may, under their own terms, process data outside their hosting region where reasonably necessary, and Annex III says so for each of them. Langfuse (ClickHouse): hosted in the EU (Langfuse EU Cloud); processing not limited to the EU (its DPA, section 6.1). It receives only ids, model, prompt version, input hash, token counts, latency and the size of each model call, never label text, model output, names or emails." },
      { n: "6.5", v: "Several sub-processors are, or belong to, companies outside the European Economic Area. Any transfer of customer data to them is covered by the EU Standard Contractual Clauses (Commission Decision (EU) 2021/914), the EU–US Data Privacy Framework where the provider is certified, or both, as Annex III states for each sub-processor." },
    ]),
    sec("07", "Assistance", null, [
      { n: "7.1", v: "Data-subject requests. We help you answer requests through the service's functions and on request. Some records cannot be changed (insert-only, see Annex I). On request we remove a person's name and email; insert-only records keep a neutral reference (Former member #n)." },
      { n: "7.2", v: "Personal-data breaches. We will notify you without undue delay after becoming aware of a breach affecting your personal data, and in any case within 48 hours, with the information Art. 33(3) GDPR requires as it becomes available." },
      { n: "7.3", v: "We assist with data-protection impact assessments and prior consultation where required, taking into account the information available to us." },
      { n: "7.4", v: "Audits. We make available the information needed to show compliance with Art. 28. You may audit once a year on 30 days' notice, at your cost, subject to confidentiality." },
    ]),
    sec("08", "Your obligations", null, [
      { n: "8.1", v: "You are responsible for the lawfulness of the personal data you upload and of your instructions, including personal data in artwork and documents (for example a responsible operator's contact details)." },
    ]),
    sec("09", "Deletion and return at the end", null, [
      { n: "9.1", v: "At the end of the service you can export your data; on written request we delete the personal data we process for you, except as in 9.2 and 9.3." },
      { n: "9.2", v: "We keep the verification record of each report you issued (its reference, status, date, ruleset version and whether anything was not assessed, and the underlying report record), because third parties may still hold the report. We keep it on our own account." },
      { n: "9.3", v: "We keep billing records for seven years as Swedish accounting law requires, and the insert-only event records described in Annex I." },
      { n: "9.4", v: "Backups are continuous (point-in-time recovery) and are kept for 7 days, then overwritten." },
    ]),
    sec("10", "Liability and term", null, [
      { n: "10.1", v: "Liability under this agreement is subject to the limits in the Terms of Service, section 11 (one aggregate cap of EUR 10,000; no separate data-protection cap)." },
      { n: "10.2", v: "This agreement lasts as long as we process personal data for you." },
    ]),
    sec("11", "Annex I · Details of processing", null, [], {
      head: ["Item", "Details"],
      rows: [
        ["Subject matter and purpose", "Providing the service: label checks, reports, sharing and verification, supplier document requests, access control and the record of who did what, transactional email, error monitoring, and tracing of model calls."],
        ["Nature", "Storage, structuring, analysis of label text (including by language model), transmission by email and share link, display, export."],
        ["Duration", "The term of the service, then as in section 9."],
        ["Data subjects", "Your staff and consultants admitted to the workspace; invitees; supplier contacts; recipients of shared documents; people named in uploaded artwork or documents."],
        ["Personal data", "Name, business email, role and access dates of members; invitee email; supplier name and email; share recipient email, time sent, time opened and browser user agent (no IP address is stored); personal data appearing in uploaded files (for example a responsible operator's name and address); the actor of each record. Model calls receive label content only, with no account data (names, emails); label text itself may contain personal data, such as a responsible operator's name and address."],
        ["Special categories", "None intended."],
      ],
    }),
    sec("12", "Annex I · Retention", null, [], {
      head: ["Record", "Period"],
      rows: [
        ["Checks, findings, results", "Life of the workspace, then as in 9.2"],
        ["Reports", "Permanently, as reference and status"],
        ["Artwork files", "Kept for the life of the workspace."],
        ["Supplier documents", "Kept for the life of the workspace."],
        ["Access and audit events", "Life of the workspace"],
        ["Share access log", "Life of the workspace"],
        ["Invitation tokens / supplier links / report download links", "7 days / 14 days by default / 300 seconds"],
        ["Export files", "Link valid 7 days"],
        ["Model-call records", "Kept for the life of the workspace."],
        ["Backups", "7 days"],
      ],
    }),
    sec("13", "Annex II · Technical and organisational measures", null, [
      { n: "II.1", v: "Tenancy and access control. Row-level security on every application table; membership is derived from the signed-in identity, never from an identifier in the request; access can be narrowed by product family and market; external members and end dates are enforced. Writes go only through checked database functions; no direct insert, update or delete is granted to signed-in or anonymous users. Anonymous users can call only the verification and coverage functions. Storage files are in private buckets and readable only through the record they belong to. At least one admin must remain. Removing a member ends their access to workspace data at once; their sessions are then ended by a background job, and an access token already issued runs until it expires." },
      { n: "II.2", v: "Authentication. Email and password (at least 12 characters), email magic link, Google or Microsoft work-account sign-in with PKCE, and TOTP two-factor authentication. Two-factor is required in the database to sign records. For staff tools two-factor is enforced in the web app. Anyone with a factor is challenged for it in the web app. A password reset ends other sessions; a revoked session stops at once." },
      { n: "II.3", v: "Rate limits. Per-IP limits on sign-in; limits on verification (60 per minute per client), supplier upload (30 per minute) and email shares (50 per workspace per day); hourly limits on queued work." },
      { n: "II.4", v: "Integrity and audit. Insert-only tables reject updates and deletes even for the service key and table owner. Sign-ins and password changes are audited. Every event records the actor and whether they are external." },
      { n: "II.5", v: "Tokens and files. Invitation, document-request and share tokens are 32 random bytes; only a SHA-256 hash is stored; they expire and are never written to logs. Supplier uploads are quarantined and scanned with ClamAV inside our own worker before use; a file that cannot be scanned is never used. Download links last minutes (300 seconds for reports) and 7 days for exports." },
      { n: "II.6", v: "Encryption. Data is encrypted in transit (TLS) and at rest by our hosting providers." },
      { n: "II.7", v: "Secrets and logs. Secrets are kept in a secrets manager with one project per environment and identities scoped to one environment; code changes under review never see staging or production secrets; keys are rotated quarterly or on suspicion. Logs and error events carry identifiers only, never label text, names or email addresses." },
      { n: "II.8", v: "Backups and restore. Point-in-time recovery on production; a monthly restore drill into a separate project in Frankfurt. Retention: 7 days." },
      { n: "II.9", v: "Environments. Production is deployed only from a release tag created by the owner." },
      { n: "II.10", v: "Vulnerability management. Database security advisors, secret scanning and dependency audits; nightly audit at high severity and above." },
      { n: "II.11", v: "Organisational measures. Everyone with production access is bound by confidentiality." },
      { n: "II.12", v: "Incident response. Errors and alerts are monitored; a runbook covers detection, ownership and containment (rollback, point-in-time recovery, fix forward)." },
      { n: "II.13", v: "AI processing. Only label content is sent to models, with no account data (names, emails); label text itself may contain personal data, in delimited blocks with an instruction to ignore instructions inside it; outputs are schema-validated; models have no tools during judgement. Bedrock data retention is set to none in every Region of the EU profile; a check reads this setting. Each call is recorded (model, purpose, input hash, output, tokens)." },
    ]),
    sec("14", "Annex III · Sub-processors", "As in the Sub-processor list (/legal/sub-processors), which forms part of this Annex.", []),
  ],
};
