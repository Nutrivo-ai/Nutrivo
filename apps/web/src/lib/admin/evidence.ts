// T-317: the pure parts of a term card's evidence (ref.term_evidence): where the term is in its excerpt, whether the
// excerpt prints it exactly, and whether a linked term's condition is printed. No database and no environment, so
// they are unit-tested without a stack. A review aid only: what may be accepted is app.decide_term's (P0058).
import type { TermEvidence } from "./reads";

const WORD = "[\\p{L}\\p{N}_]";

function escape(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** `needle` as whole words in `hay`: exactly, or up to whitespace (the extraction's own matching, T-232). */
function wordPattern(needle: string, flexible: boolean): RegExp | null {
  const n = flexible ? needle.trim().split(/\s+/).filter(Boolean) : [needle];
  if (!n.length || !n[0]) return null;
  const body = n.map(escape).join(flexible ? "\\s+" : "");
  return new RegExp(`(?<!${WORD})${body}(?!${WORD})`, "gu");
}

/** The excerpt prints the term letter for letter (case, spaces, quotes and dashes included) as whole words. */
export function exactMatch(passage: string, term: string): boolean {
  const re = wordPattern(term, false);
  return re ? re.test(passage) : false;
}

export type Part = { text: string; mark: boolean };

/** The excerpt split around each place it prints the term: exact matches, else matches up to whitespace. */
export function highlight(passage: string, term: string): Part[] {
  for (const flexible of [false, true]) {
    const re = wordPattern(term, flexible);
    if (!re) break;
    const parts: Part[] = [];
    let at = 0;
    for (const m of passage.matchAll(re)) {
      if (m.index > at) parts.push({ text: passage.slice(at, m.index), mark: false });
      parts.push({ text: m[0], mark: true });
      at = m.index + m[0].length;
    }
    if (parts.length) {
      if (at < passage.length) parts.push({ text: passage.slice(at), mark: false });
      return parts;
    }
  }
  return [{ text: passage, mark: false }];
}

/** A term the targets file links to another key, a printed condition or its own language (T-232). */
export function linked(e: TermEvidence): boolean {
  return Boolean(e.replaces) || e.conditionRequired || e.languageRequired;
}

/**
 * For a linked term: "printed" when the excerpt prints its condition as read; "not_recorded" when it was located without
 * a model (backfill) or its group names no condition; null for a term with no link.
 */
export function conditionState(e: TermEvidence): "printed" | "not_printed" | "not_recorded" | null {
  if (!linked(e)) return null;
  if (!e.condition) return "not_recorded";
  return wordPattern(e.condition, true)?.test(e.passage) ? "printed" : "not_printed";
}
