import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. It has not been reviewed by counsel.
export const PRIVACY: LegalDoc = {
  tab: "Privacy Policy",
  kicker: LEGAL_VERSION,
  title: "Privacy Policy",
  intro: "",
  facts: [
    { k: "Controller", v: `${COMPANY_INFO.name}, ${COMPANY_INFO.registeredOffice}` },
    { k: "Contact", v: COMPANY_INFO.privacyEmail },
    { k: "Hosting", v: "Frankfurt, Germany" },
    { k: "Supervisory authority", v: "IMY, Sweden" },
  ],
  contactLine: `Privacy questions and data subject requests: ${COMPANY_INFO.privacyEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "Who we are", null, [
      { n: "1.1", v: "The controller is Sunny Ventures AB, organisation number 559429-7151, c/o Karlbergsvägen 48, 113 37 Stockholm, Sweden, trading as \"nutrivo.ai\" and \"Nutrivo\". Contact for privacy: privacy@nutrivo.ai. The person responsible for data protection is Alexander Baumann." },
      { n: "1.2", v: "We have not appointed a data protection officer, because we are not required to." },
      { n: "1.3", v: "We act in two capacities. For the material customers put into their workspaces, the customer is controller and we are processor under our Data Processing Agreement; ask the customer about that data. This policy covers the data we control: visitors to our website, people who sign up, administer a workspace or pay, billing records, and security and operational logs." },
      { n: "1.4", v: "The service is for businesses. We do not knowingly process data of anyone under eighteen." },
    ]),
    sec("02", "What we collect, why, and for how long", null, [], {
      head: ["Data", "Purpose", "Legal basis", "Retention"],
      rows: [
        ["Name, business email, company, role", "Account and access", "Contract (Art. 6(1)(b))", "While the account exists; deleted on request"],
        ["Sign-in data: email, password hash, OAuth identity (Google or Microsoft work account), sessions, two-factor factors, sign-in times, IP address for rate limiting", "Security, preventing abuse", "Legitimate interest (Art. 6(1)(f))", "As set by the provider"],
        ["Billing entity, address, VAT number, PO reference, finance email, payment records, invoices", "Billing and accounting", "Contract; legal obligation (Art. 6(1)(c))", "7 years (Swedish accounting law)"],
        ["Audit events (who did what, including sign-ins and billing-detail changes with before and after values)", "Integrity of the compliance record; security", "Legitimate interest", "Life of the workspace; cannot be altered"],
        ["Support correspondence", "Answering you", "Legitimate interest", "As long as needed to answer you"],
        ["Product analytics events (eight events: workspace_created, report_shared, artwork_uploaded, check_requested, extraction_retried, product_created_from_artwork, classification_confirmed, registration_recorded; carrying ids such as workspace id and enums, and your user id when you are signed in; nothing is stored on your device)", "Understanding feature use", "Legitimate interest", "As set by the provider"],
        ["Error reports (scrubbed; an opaque user id, no email, no label text)", "Fixing errors and keeping the service reliable", "Legitimate interest", "As set by the provider"],
        ["Server and worker logs (identifiers only)", "Operations and security", "Legitimate interest", "As set by the provider"],
      ],
    }),
    sec("03", "What we do not do", null, [
      { n: "3.1", v: "We do not sell personal data. We do not use advertising trackers or third-party marketing cookies." },
      { n: "3.2", v: "We do not profile people or take automated decisions about them." },
      { n: "3.3", v: "AI. Label text is analysed by language models on AWS Bedrock in EU Regions; only label content is sent, with no account data (names, emails) — label text itself may contain personal data, such as a responsible operator's name and address — and Bedrock is set to keep no request or response data. We do not use your data to train models." },
    ]),
    sec("04", "Who receives your data", "We share controller data only with the service providers that run the service for us: Supabase (database and sign-in, Frankfurt), Vercel (web hosting, Frankfurt), Render (processing worker, Frankfurt), AWS SES (email, Frankfurt), Stripe (payments and invoices), Sentry (error monitoring, EU, Frankfurt) and PostHog (analytics, EU, Frankfurt). If you sign in with Google or Microsoft, that provider confirms your identity to us. See the Sub-processor list for details.", []),
    sec("05", "Where your data is", null, [
      { n: "5.1", v: "Our service is hosted in Frankfurt, Germany." },
      { n: "5.2", v: "We will give 30 days' notice before adding or replacing a provider that processes your data." },
      { n: "5.3", v: "Some of these providers are, or belong to, companies outside the European Economic Area. Any transfer of your data to them is covered by the EU Standard Contractual Clauses, the EU–US Data Privacy Framework where the provider is certified, or both, as each provider's data processing agreement states; the Sub-processor list names the safeguard for each." },
    ]),
    sec("06", "Your rights", null, [
      { n: "6.1", v: "You may ask for access, rectification, erasure, restriction, portability, and object to processing based on legitimate interest. Write to privacy@nutrivo.ai. We answer within one month." },
      { n: "6.2", v: "Limits. We keep accounting records for seven years. Records of checks and audit events cannot be altered; on erasure we remove your name and email and keep a neutral reference (\"Former member #n\") so the record stays intact." },
      { n: "6.3", v: "You may complain to the Swedish Authority for Privacy Protection (Integritetsskyddsmyndigheten, IMY), Box 8114, 104 20 Stockholm, imy@imy.se." },
    ]),
    sec("07", "Security", null, [
      { n: "7.1", v: "Two-factor authentication is available to everyone and required to sign records. Access is separated per workspace by row-level security. Data is encrypted in transit and at rest by our providers. Backups are continuous and kept for 7 days." },
      { n: "7.2", v: "If a breach is likely to result in a risk to your rights, we will notify IMY and, where required, you, as the law requires." },
      { n: "7.3", v: "Report security issues to security@nutrivo.ai." },
    ]),
    sec("08", "Cookies", "See the Cookie notice.", []),
    sec("09", "Changes", "We will publish the date of every change.", []),
  ],
};
