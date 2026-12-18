// T-233: the internal codes the /admin screens print, each with the one line a tooltip shows. The wording is taken
// from where each code is defined: the workflow titles (docs/workflows/K01–K05), the backend rows the workflows cite
// (BE-xx), docs/02-decisions.md (D-xx) and the withheld reason codes of docs/03-data-model.md. Process codes only:
// nothing here is regulatory content.
export const CODES: Record<string, string> = {
  K01: "K01 · Extract rule candidates: the first independent extraction from a stored official text.",
  K02: "K02 · Second extraction and agreement: an independent second read, compared with the first.",
  K03: "K03 · Term register: a person accepts each language's prescribed term from that language's text.",
  K04: "K04 · Coverage management: which node and domain are encoded, edited on a ruleset draft.",
  K05: "K05 · Release a ruleset: the release gate, refused until the draft's fixture run passed.",
  "BE-09": "BE-09 · Editorial diffs create no alert.",
  "BE-10": "BE-10 · Coverage is complete only when every member rule of the node and domain is accepted and tested.",
  "BE-11": "BE-11 · A term is never derived from an English row or translated: only its own language's official text.",
  "D-31": "D-31 · A rule judges printed text only through accepted term register entries, read in the panel's language.",
  "D-45": "D-45 · Nutrion is research input only, never content, a source or a verdict input.",
  "D-46": "D-46 · A detector is accepted reference data, never a code path or model output.",
  not_encoded: "not_encoded · Withheld: no rule is encoded for this node and domain.",
  partially_encoded: "partially_encoded · Withheld: some of this node and domain's rules are not encoded yet.",
  data_missing: "data_missing · Withheld: a fact the rule needs is missing or unknown, so nothing is guessed.",
  not_detected: "not_detected · Withheld: no accepted structured detector matched the panel; never failed.",
  out_of_scope: "out_of_scope · Withheld: outside what Nutrivo assesses.",
  pending_acceptance: "pending_acceptance · Withheld: the rule is extracted but no person has accepted it yet.",
};

const PATTERN = new RegExp(`(${Object.keys(CODES).map((k) => `\\b${k}\\b`).join("|")})`, "g");

/** Text split into plain parts and known codes, so each code can carry its tooltip. */
export function splitCodes(text: string): { text: string; code: boolean }[] {
  return text
    .split(PATTERN)
    .filter((part) => part !== "")
    .map((part) => ({ text: part, code: Object.hasOwn(CODES, part) }));
}
