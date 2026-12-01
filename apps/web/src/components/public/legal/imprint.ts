import { COMPANY_INFO } from "@/lib/public/company";
import { LEGAL_VERSION, sec, type LegalDoc } from "./types";

// Legal 2.0, published by the founder on 1 Dec 2026; see terms.ts. The details are read from COMPANY_INFO
// (lib/public/company.ts), the same source as /about#company, the public footers and invoices. The source's
// Register row is left out until the register is named. It has not been reviewed by counsel.
export const IMPRINT: LegalDoc = {
  tab: "Company information",
  kicker: LEGAL_VERSION,
  title: "Company information",
  intro: "Provider information under Article 5 of the E-Commerce Directive (2000/31/EC) and the Swedish e-handelslagen.",
  facts: [
    { k: "Company", v: COMPANY_INFO.name },
    { k: "Organisation number", v: COMPANY_INFO.orgNumber },
    { k: "VAT number", v: COMPANY_INFO.vat },
    { k: "Registered office", v: COMPANY_INFO.registeredOffice },
  ],
  contactLine: `Privacy and legal: ${COMPANY_INFO.privacyEmail} · General enquiries: ${COMPANY_INFO.generalEmail}`,
  version: LEGAL_VERSION,
  sections: [
    sec("01", "The company", null, [], {
      head: ["Item", "Details"],
      rows: [
        ["Company", `${COMPANY_INFO.name}, a Swedish limited company (aktiebolag)`],
        ["Trading as", "nutrivo.ai, Nutrivo"],
        ["Address", COMPANY_INFO.address],
        ["Registered office (säte)", COMPANY_INFO.registeredOffice],
        ["Organisation number", COMPANY_INFO.orgNumber],
        ["VAT number", COMPANY_INFO.vat],
        ["Legal representative", COMPANY_INFO.representative],
        ["Email", `${COMPANY_INFO.privacyEmail} (privacy and legal) · ${COMPANY_INFO.generalEmail} (general enquiries)`],
      ],
    }),
    sec("02", "Where these details appear", "No phone number is published. Share capital is not shown. These details are published at nutrivo.ai/about#company, linked from every public footer, and are used on invoices and emails.", []),
  ],
};
