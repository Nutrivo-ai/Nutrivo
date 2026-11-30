// The company's registered details, in one place for the site footers, /about, the legal pages and invoices. Supplied
// by the founder (30 Nov 2026). This is the provider information an EU online service must make easily and permanently
// available (E-Commerce Directive Art. 5, as implemented in Sweden); /about#company is where it is published in full.
// No phone number is published (founder, 30 Nov 2026).

export const COMPANY_INFO = {
  name: "Sunny Ventures AB",
  tradingAs: "Nutrivo.ai",
  orgNumber: "559429-7151",
  vat: "SE559429715101",
  address: "c/o Karlbergsvägen 48, 113 37 Stockholm, Sweden",
  registeredOffice: "Stockholm",
  representative: "Alexander Baumann",
  privacyEmail: "privacy@nutrivo.ai",
  generalEmail: "hello@nutrivo.ai",
} as const;

/** Where the full company information is published. */
export const COMPANY_HREF = "/about#company";

/** The one-line operator statement the public footers draw. */
export const COMPANY_LINE = `${COMPANY_INFO.name}, trading as ${COMPANY_INFO.tradingAs} · ${COMPANY_INFO.address} · Org. no. ${COMPANY_INFO.orgNumber} · VAT ${COMPANY_INFO.vat}`;
