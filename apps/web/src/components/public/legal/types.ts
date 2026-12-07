// The shape of one legal document, first drawn by the design file's <script> (design/public/Nutrivo Legal - Terms, DPA,
// Privacy.dc.html): a header, four facts, numbered sections of clauses with an optional table, and a contact block.
// Legal 2.0 (founder, 1 Dec 2026) adds `tableAfter`, so a table can follow the clause that introduces it.

export type Clause = { n: string; v: string };
export type Table = { head: string[]; rows: string[][] };
export type Section = { n: string; k: string; lead: string | null; clauses: Clause[]; table?: Table; tableAfter?: string };

export type LegalDoc = {
  tab: string;
  kicker: string;
  title: string;
  intro: string;
  facts: { k: string; v: string }[];
  contactLine: string;
  version: string;
  sections: Section[];
};

/** The version every published document carries (founder, 1 Dec 2026). A changed text gets a new version and date. */
export const LEGAL_VERSION = "Version 2.2 · 6 December 2026";

/**
 * The design's own helper, so the data modules read like the design file. The table follows the clause numbered
 * `tableAfter` when that is given, else the last clause.
 */
export const sec = (n: string, k: string, lead: string | null, clauses: Clause[], table?: Table, tableAfter?: string): Section => ({
  n,
  k,
  lead,
  clauses,
  table,
  ...(tableAfter ? { tableAfter } : {}),
});
