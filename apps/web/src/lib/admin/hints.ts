// T-224 (D-45): the Nutrion reviewer hint sheet, as the /admin rule review reads it. A reviewer aid only: never
// content, never a source, never a verdict input. The sheet (content/candidates/research/nutrion-hints.json) is
// imported by the /admin/rules server component alone; this module only types and selects from it, so it is
// unit-tested without a stack.

export type HintQuote = {
  text: string | null;
  language: string;
  /** verbatim: a substring of the stored consolidated text; drift: not found there; not_checked: see reason. */
  status: "verbatim" | "drift" | "not_checked";
  reason?: string;
  found_in?: string[];
  in_target_units?: boolean;
};

export type Hint = {
  /** Always `nutrion:<uid>`. */
  hint: string;
  quote: HintQuote;
  conflict_notes: { field: string; encoder_note: string | null; verifier_note: string | null }[];
  report_notes: { file: string; text: string }[];
};

export type TargetHints = {
  candidate_source: string;
  checked_against: { celex: string | null; language: string; sha256: string | null } | null;
  hints: Hint[];
};

export type HintSheet = { nutrion_commit: string; targets: Record<string, TargetHints> };

/** Only these fields of a candidate decide whether hints are shown. */
export type HintGate = { ruleKey: string | null; first: unknown; second: unknown };

/**
 * D-45: hints reach the accepting person only after both keys have run, so they can never steer an extraction. A
 * candidate missing either key's output gets none, as does one whose target the sheet does not share.
 */
export function hintsFor(c: HintGate, sheet: HintSheet): TargetHints | null {
  if (!c.first || !c.second || !c.ruleKey) return null;
  const t = sheet.targets[c.ruleKey];
  return t && t.hints.length ? t : null;
}

/** Per candidate id, the hints to show; candidates without both keys are absent from the map. */
export function hintsByCandidate(candidates: (HintGate & { id: string })[], sheet: HintSheet): Record<string, TargetHints> {
  const out: Record<string, TargetHints> = {};
  for (const c of candidates) {
    const h = hintsFor(c, sheet);
    if (h) out[c.id] = h;
  }
  return out;
}

export const QUOTE_STATUS: Record<HintQuote["status"], string> = {
  verbatim: "Quote found verbatim in the stored text",
  drift: "Drift: quote not found in the stored text",
  not_checked: "Quote not checked",
};
