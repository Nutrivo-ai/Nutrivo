import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026 ("go live with clean versions of all [legal documents]. We will
// update them as we go"). The text is the founder's draft 2.0 of 1 Dec 2026, cleaned so that it promises nothing the
// product does not do today (docs/20-frontend.md, "Legal 2.0"). It has not been reviewed by counsel. Change the wording
// only on the founder's instruction, and give a changed text a new version and date.
//
// Plans and prices in 7.1 and 8.1 are what config/pricing.ts and docs/08-billing.md hold (D-03 as revised by D-34,
// applied in T-1117, version 2.3): the one-recipe Free plan and Starter. legal.test.ts compares the figures with
// config/pricing.ts.
export const TERMS: LegalDoc = {
  tab: "Terms of Service",
  kicker: LEGAL_VERSION,
  title: "Terms of Service",
  intro: "Business customers only.",
  facts: [
    { k: "Provider", v: `${COMPANY_INFO.name}, ${COMPANY_INFO.registeredOffice}` },
    { k: "Customers", v: "Businesses only" },
    { k: "Governing law", v: "Swedish law" },
    { k: "Forum", v: "Stockholm District Court" },
  ],
  contactLine: `Privacy and legal: ${COMPANY_INFO.privacyEmail} · General enquiries: ${COMPANY_INFO.generalEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "Parties and scope", null, [
      { n: "1.1", v: "These terms are between Sunny Ventures AB, organisation number 559429-7151, c/o Karlbergsvägen 48, 113 37 Stockholm, Sweden, trading as \"nutrivo.ai\" and \"Nutrivo\" (\"Nutrivo\", \"the company\", \"we\", \"us\"), and the customer (\"you\")." },
      { n: "1.2", v: "\"You\" means the company or other legal person named as the customer in the workspace's billing details. An individual who accepts these terms confirms that they are authorised to bind that company." },
      { n: "1.3", v: "The service is offered to businesses only. It is not offered to consumers. New accounts cannot be created with consumer or free-mail email addresses, and Microsoft sign-in accepts only work and school accounts." },
      { n: "1.4", v: "These terms, the Data Processing Agreement (\"DPA\") and the order or plan you choose form the whole agreement. If these terms and the DPA conflict on the processing of personal data, the DPA prevails." },
      { n: "1.5", v: "You accept these terms when you create a workspace or continue past the acceptance step." },
    ]),
    sec("02", "What the service does", null, [
      { n: "2.1", v: "Nutrivo checks pet-food label artwork against encoded EU feed law. For each market and each printed language panel it reports one of four states: clear (\"label clear\"), action needed, not assessed, or blocked. \"Not assessed\" is shown as prominently as the others." },
      { n: "2.2", v: "Each result names its rule, its citation and its provenance (deterministic rule, model judgement, authored definition, or not assessed). Provenance is part of the result." },
      { n: "2.3", v: "Where we hold no rule, or only part of the rules, for a jurisdiction or a domain, the result is withheld and links to the coverage gap. A jurisdiction for which we hold no rules never returns a clear result. A withheld or \"not assessed\" result is never a clearance." },
      { n: "2.4", v: "Published coverage states what we hold on a stated date. It is not a warranty of completeness or currency." },
      { n: "2.5", v: "Content is drawn from EU primary law (EUR-Lex) and the EU Register of Feed Additives. At launch the service covers the EU region, with Sweden, Denmark, Finland and Germany as the first markets. The UK and the US are not offered." },
      { n: "2.6", v: "Claims are judged on the printed text in the target language, not on an English text that is then translated." },
      { n: "2.7", v: "Checks and re-checks, viewer seats, supplier links and data export are never metered." },
      { n: "2.8", v: "Registration state is shown separately from the label's state. An unknown registration is never shown as clear." },
    ]),
    sec("03", "Use of AI in the service", null, [
      { n: "3.1", v: "Some findings are produced with the help of a language model (classification of the label, and a general judgement of claims). Such findings are marked \"model judgement\". A model never decides coverage, never writes a rule, and never produces a verdict without a named rule." },
      { n: "3.2", v: "Every rule and prescribed term is taken from a stored official source and accepted by a person before it is used." },
      { n: "3.3", v: "If the model abstains, is below the confidence threshold or fails, the finding is withheld, never passed. At present every claim rule is withheld, so claims are not yet judged." },
      { n: "3.4", v: "Photos and flat images of a pack can be uploaded but are not read yet. Size and height checks are never made on photos." },
      { n: "3.5", v: "Models run on Amazon Web Services Bedrock in EU Regions. Only label content is sent to the model, with no account data (names, emails). Label text itself may contain personal data, such as a responsible operator's name and address. See the DPA and the sub-processor list." },
      { n: "3.6", v: "We do not use your material to train models." },
    ]),
    sec("04", "What the service does not do", null, [
      { n: "4.1", v: "The service is a checking tool. It is not legal advice and creates no lawyer-client relationship." },
      { n: "4.2", v: "We file nothing, pay no fees, do not correspond with any authority on your behalf, and do not act as your agent, importer, distributor or responsible operator." },
      { n: "4.3", v: "We do not confirm that a registration is valid and do not guarantee that any authority will accept a label." },
      { n: "4.4", v: "You remain responsible for your labels and their compliance, and for decisions you take using the service." },
      { n: "4.5", v: "A report is not a certificate issued by Nutrivo, an authority or a notified body, and is not a qualified electronic signature or other trust service under eIDAS. A report reflects only the artwork with the hash shown, checked against the ruleset shown." },
      { n: "4.6", v: "The service does not include review by a human expert. (Paid expert review of a report is planned for a later release.)" },
      { n: "4.7", v: "Public verification of a report confirms the reference, its status, its date and its ruleset version. It does not confirm that a product is compliant and does not show the label, the composition or the findings." },
    ]),
    sec("05", "Accounts, people and suppliers", null, [
      { n: "5.1", v: "You decide who is admitted to your workspace and in which role (admin, portfolio manager, editor, viewer). You may admit external consultants with an end date for their access. At least one active admin must remain." },
      { n: "5.2", v: "Each person uses their own login. Shared logins are not allowed." },
      { n: "5.3", v: "You may send a supplier a link to upload documents. Links expire (by default after 14 days). Uploaded files are scanned for malware before use." },
      { n: "5.4", v: "When you remove a person, their access to your workspace data ends at once. Their open sessions are then ended by a background job, and an access token already issued to them runs until it expires. Their name stays on the checks they ran and the records they created." },
    ]),
    sec("06", "Records that cannot be changed", null, [
      { n: "6.1", v: "Checks, findings, reports, supplier documents, audit events and payment events are kept as insert-only records. Nobody, including us, can change or delete them in the normal running of the service." },
      { n: "6.2", v: "Products and recipes are never deleted; they can be discontinued." },
      { n: "6.3", v: "Verification of a report keeps working after your subscription ends, is cancelled or is unpaid, because third parties may hold the report." },
    ]),
    sec(
      "07",
      "Plans, fees and payment",
      null,
      [
        { n: "7.1", v: "Plans and net prices (euro, excluding VAT):" },
        // Unnumbered in the source: the add-ons line follows the plan table inside 7.1.
        { n: "", v: "Add-ons (Starter has none): Basic recipe €15/month (€150/year), Standard recipe €12/month (€120/year), editor seat €50/month (€500/year). Standard second region: €199/month (€1,990/year), available once a second region exists. Advanced work above the floor is quoted. You are never charged per check." },
        { n: "7.2", v: "Fees are billed in advance, monthly or yearly. A yearly term costs ten months for twelve. Invoices are issued by our payment provider and sent to your finance email." },
        { n: "7.3", v: "Tax: Swedish VAT for Swedish customers; EU reverse charge on a validated VAT number; one-stop-shop VAT for EU customers without one; no VAT outside the EU." },
        { n: "7.4", v: "Overage applies only to recipes, only on monthly terms, and only to a paying subscription that is not overdue. Overage is capped at 1.5 times the plan's list price; above the cap we offer the next plan. A yearly term has no overage." },
        { n: "7.5", v: "You may cancel in the customer portal at any time, effective at the end of the current period. A monthly plan has no minimum term. Fees paid for a current period are not refunded, and a yearly term is not refunded in part on early cancellation, except as stated in 15.3 and in the DPA (objection to a new sub-processor). After cancellation the workspace returns to Free and nothing is deleted." },
        { n: "7.6", v: "If a payment fails, we notify you and retry on days 3 and 7. Access is not restricted for 14 days from the first failure. After that the workspace stops accepting new label artworks until the invoice is paid. Nothing is deleted, and verification keeps working." },
        { n: "7.7", v: "We may change prices on 60 days' notice, effective from your next period." },
      ],
      {
        head: ["Plan", "Price", "Products / recipes", "Editor seats", "Yearly"],
        rows: [
          ["Free", "€0", "one recipe per workspace", "—", "—"],
          ["Starter", "€99/month", "5", "1", "€990"],
          ["Basic", "€249/month", "10", "3", "€2,490"],
          ["Standard", "€499/month", "30", "5", "€4,990"],
          ["Advanced", "from €999/month", "no limit", "no limit", "from €9,990"],
        ],
      },
      "7.1",
    ),
    sec("08", "Free allowance", null, [
      { n: "8.1", v: "The Free plan covers one recipe per workspace, with any number of pack sizes and artwork versions of it and the whole product: every finding, every market in the EU region, and reports you can export, email and share. Re-checks and further markets do not count against it. It needs no card and has no time limit. Nothing is charged automatically. A second recipe needs a paid plan; a workspace that already holds more recipes keeps all of them." },
    ]),
    sec("09", "Your material and our property", null, [
      { n: "9.1", v: "You own your material (products, artwork, recipes, documents and results). You give us the rights needed to provide the service to you." },
      { n: "9.2", v: "We own the service, the software and the rulesets." },
      { n: "9.3", v: "You may export your workspace data free of charge at any time, including after cancellation. An export is a file behind a link valid for 7 days. Only an internal admin with access to the whole workspace can request it." },
      { n: "9.4", v: "You warrant that you have the rights to upload your material and that it does not infringe others' rights." },
    ]),
    sec("10", "Availability and support", null, [
      { n: "10.1", v: "There is no service-level commitment on the Free, Basic or Standard plans. A service level may be agreed in writing on the Advanced plan." },
      { n: "10.2", v: "We give 90 days' notice before removing a material function of a paid plan." },
      { n: "10.3", v: "Support: hello@nutrivo.ai." },
    ]),
    sec("11", "Liability", null, [
      { n: "11.1", v: "Our total liability under or in connection with this agreement is limited to the fees you paid us in the 12 months before the claim arose, and in no case more than EUR 10,000 in aggregate. For a customer on the Free plan it is limited to EUR 100." },
      { n: "11.2", v: "Breaches of data-protection obligations, including under the DPA, fall within the same cap. There is no separate higher cap. A higher data-protection cap may be agreed with an enterprise customer in an individual written agreement." },
      { n: "11.3", v: "We are not liable for indirect loss, lost profit, product recalls, or regulatory fines and penalties." },
      { n: "11.4", v: "The service is a checking tool, not legal advice (section 4). You remain responsible for your labels' compliance. A withheld or \"not assessed\" result is never a clearance, and we are not liable for relying on one as if it were." },
      { n: "11.5", v: "None of these limits applies to loss caused by intent or gross negligence." },
      { n: "11.6", v: "A claim must be made within 12 months of the event giving rise to it." },
    ]),
    sec("12", "Confidentiality", null, [
      { n: "12.1", v: "Each party keeps the other's confidential information confidential and uses it only for this agreement. The duty lasts three years after the agreement ends, and indefinitely for trade secrets." },
    ]),
    sec("13", "Term and termination", null, [
      { n: "13.1", v: "Either party may terminate for material breach not cured within 30 days of written notice." },
      { n: "13.2", v: "On termination your workspace is not deleted; you can still export it. Deletion or return of personal data on termination is governed by the DPA, section 9." },
      { n: "13.3", v: "Verification of reports survives termination." },
    ]),
    sec("14", "Personal data", null, [
      { n: "14.1", v: "For the material in your workspace you are controller and we are processor; the DPA applies. For account, billing and security data we are controller; our privacy policy applies." },
    ]),
    sec("15", "Law, disputes, notices and changes", null, [
      { n: "15.1", v: "These terms are governed by Swedish law, excluding its conflict-of-laws rules and the UN Convention on Contracts for the International Sale of Goods." },
      { n: "15.2", v: "Disputes are settled by the Stockholm District Court (Stockholms tingsrätt) as first instance." },
      { n: "15.3", v: "We may change these terms on 60 days' notice. If a change is to your material disadvantage, you may terminate before it takes effect and receive a refund of the unused prepaid part." },
      { n: "15.4", v: "Notices to us: privacy@nutrivo.ai for privacy and legal matters. Notices to you: the email of your workspace admins and finance contact. General enquiries: hello@nutrivo.ai." },
      { n: "15.5", v: "You may not assign this agreement without our consent. We may assign it to a group company or a buyer of the business." },
    ]),
  ],
};
