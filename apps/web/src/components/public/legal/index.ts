import { COOKIES } from "./cookies";
import { DPA } from "./dpa";
import { IMPRINT } from "./imprint";
import { PRIVACY } from "./privacy";
import { SUBPROCESSORS } from "./subprocessors";
import { TERMS } from "./terms";
import type { LegalDoc } from "./types";

// The six published documents of Legal 2.0 (founder, 1 Dec 2026), in the order the legal nav draws them. The first
// three are the Legal design file's (const DOCS and ORDER there); the last three have no design and follow its shape.
// The key is the route segment: /legal/<key>.
export const LEGAL_DOCS = {
  terms: TERMS,
  dpa: DPA,
  privacy: PRIVACY,
  "sub-processors": SUBPROCESSORS,
  cookies: COOKIES,
  imprint: IMPRINT,
} as const satisfies Record<string, LegalDoc>;
export type LegalKey = keyof typeof LEGAL_DOCS;
export const LEGAL_ORDER: LegalKey[] = ["terms", "dpa", "privacy", "sub-processors", "cookies", "imprint"];

export const isLegalKey = (key: string): key is LegalKey => Object.hasOwn(LEGAL_DOCS, key);

export { LEGAL_VERSION } from "./types";
export type { LegalDoc } from "./types";
