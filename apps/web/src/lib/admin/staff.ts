// T-205: the rules /admin applies before anything is read, and how a staff RPC's refusal is put to the person. Pure
// functions, so they are unit-tested without a stack.
import { mfaGate, type Assurance, type MfaGate } from "@/lib/auth/rules";

/** Staff status comes only from app_metadata.nutrivo_staff, which only the Supabase admin API can set (docs/09). */
export function isStaff(user: { app_metadata?: Record<string, unknown> | null } | null | undefined): boolean {
  return user?.app_metadata?.nutrivo_staff === true;
}

/**
 * #35 Q6 (founder): staff work at aal2 only. A staff member is gated as a signer is (T-103): with a verified factor
 * they prove it (challenge), without one they enrol first.
 */
export function staffMfa(assurance: Assurance): MfaGate {
  return mfaGate(assurance, true);
}

/** /auth/mfa, coming back to the console afterwards. */
export const ADMIN_MFA = `/auth/mfa?next=${encodeURIComponent("/admin")}`;

export type RpcFailure = { code?: string | null; message?: string | null };

export type Refusal = {
  kind: "no-permission" | "refused" | "error";
  /** What the person reads. A refusal carries the database's own reason; it never holds content or a secret. */
  message: string;
};

// The codes a staff RPC refuses with on purpose (T-204, docs/03): the reason is the database's message, shown as is.
const REFUSALS: Record<string, string> = {
  "22023": "Refused",
  P0008: "Refused: an accepted version is never changed",
  P0010: "Refused by BE-10",
  P0038: "Refused: a ruleset holds accepted rule versions only",
  P0039: "Refused by the release gate (K05)",
  P0048: "Refused: a linked term lacks one of the node's languages (D-31)",
  P0052: "Refused: a newer extraction supersedes this candidate (T-221)",
  P0054: "Refused: a linked detector lacks one of the node's languages (D-46)",
};

export function refusal(error: RpcFailure): Refusal {
  const code = error.code ?? "";
  if (code === "42501") return { kind: "no-permission", message: "Only Nutrivo staff can do this." };
  if (code in REFUSALS) {
    const reason = (error.message ?? "").trim();
    return { kind: "refused", message: reason ? `${REFUSALS[code]}: ${reason}` : REFUSALS[code] };
  }
  return { kind: "error", message: "The change was not saved. Nothing was written; try again." };
}

export type ActionResult<T = null> = { ok: true; value: T } | ({ ok: false } & Refusal);

/** The coverage domains (ref.coverage_nodes.domain), in the order the coverage page lists them. */
export const DOMAINS = [
  "mandatory_particulars",
  "composition",
  "claims_wording",
  "type_geometry",
  "language",
  "registration",
] as const;
export const COVERAGE_STATES = ["complete", "partial", "not_encoded"] as const;
export const REASON_CODES = ["not_encoded", "partially_encoded", "data_missing", "out_of_scope", "pending_acceptance"] as const;
export const SHAPES = [
  "threshold",
  "mandatory_particular",
  "prescribed_wording",
  "character_height",
  "additive_condition",
  "claim_judgement",
] as const;
/** Why a rule candidate is rejected (ref.rule_candidates.reject_reason): it decides whether a run extracts it again. */
export type RejectReason = "wrong_extraction" | "not_a_rule";
export const EFFECT_TYPES = [
  "new_obligation",
  "tightened_threshold",
  "withdrawn_authorisation",
  "prescribed_wording",
  "editorial",
] as const;

export const label = (key: string) => key.replace(/_/g, " ");

/** A draft id as app.create_ruleset_draft accepts it: '2026.11-a'. */
export const DRAFT_ID = /^[0-9]{4}\.[0-9]{2}-[a-z0-9]+$/;
/** A gap id as app.open_coverage_gap accepts it: 'GAP-EU-SE-TYPE_GEOMETRY'. */
export const GAP_ID = /^GAP-[A-Z0-9_-]+$/;

// ─── D-31 · term links (T-211) ────────────────────────────────────────────────────────────────────
// A rule judges printed text only through accepted register terms, linked by the person who accepts it. Which link
// fields each shape takes mirrors private.term_link_fields (T-209); the database checks them again.
export const SCOPES = ["each_panel_in_node_language", "any_panel"] as const;
export const MATCHES = ["case_folded", "exact"] as const;
export type LinkKind = "detect" | "wording" | "none";

export function linkKind(shape: string | null | undefined): LinkKind {
  if (shape === "prescribed_wording") return "wording";
  if (shape === "mandatory_particular" || shape === "threshold" || shape === "character_height") return "detect";
  return "none";
}

/** Every link field of any shape: what an extraction never holds, and what a re-link replaces. */
const LINK_FIELDS = ["detect", "scope", "term_key", "alternative_term_keys", "match"];

export type Links = Record<string, unknown>;
export type CurrentLinks = {
  detect: string[];
  /** D-46: accepted structured detectors a mandatory_particular is detected by (detect.detector_keys). */
  detectors: string[];
  scope: string | null;
  termKey: string | null;
  alternatives: string[];
  match: string | null;
};

/** D-46: only a mandatory_particular links structured detectors (private.check_term_links). */
export const takesDetectors = (shape: string | null | undefined) => shape === "mandatory_particular";

const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x !== "") : []);

/** The links a stored rule version carries, read back from its params. */
export function currentLinks(params: unknown): CurrentLinks {
  const p = params && typeof params === "object" && !Array.isArray(params) ? (params as Record<string, unknown>) : {};
  const detect = p.detect && typeof p.detect === "object" && !Array.isArray(p.detect) ? (p.detect as Record<string, unknown>) : {};
  return {
    detect: strings(detect.term_keys),
    detectors: strings(detect.detector_keys),
    scope: typeof p.scope === "string" ? p.scope : null,
    termKey: typeof p.term_key === "string" && p.term_key !== "" ? p.term_key : null,
    alternatives: strings(p.alternative_term_keys),
    match: typeof p.match === "string" ? p.match : null,
  };
}

export function hasLinks(params: unknown): boolean {
  const p = params && typeof params === "object" && !Array.isArray(params) ? (params as Record<string, unknown>) : {};
  return LINK_FIELDS.some((f) => f in p);
}

/**
 * The links the person chose in a form: `link_detect` (several), `link_detector` (several, a mandatory_particular
 * only, D-46), `link_scope`, `link_term_key`, `link_alternatives`
 * (several) and `link_match`. No key chosen means no links (the rule stays withheld until re-linked); a mode is sent
 * only with its key, and the default mode is left out, as the engine assumes it.
 */
export function linksFromForm(shape: string | null | undefined, form: { getAll(name: string): FormDataEntryValue[] }):
  { ok: true; links: Links | null } | { ok: false; message: string } {
  const all = (name: string) => [...new Set(form.getAll(name).filter((v): v is string => typeof v === "string" && v.trim() !== "").map((v) => v.trim()))];
  const one = (name: string) => all(name)[0] ?? null;
  const kind = linkKind(shape);
  if (kind === "detect") {
    const keys = all("link_detect");
    const detectors = takesDetectors(shape) ? all("link_detector") : [];
    if (keys.length === 0 && detectors.length === 0) return { ok: true, links: null };
    const detect: Record<string, string[]> = {};
    if (keys.length) detect.term_keys = keys;
    if (detectors.length) detect.detector_keys = detectors;
    const links: Links = { detect };
    const scope = one("link_scope");
    if (shape === "mandatory_particular" && scope && scope !== SCOPES[0]) links.scope = scope;
    return { ok: true, links };
  }
  if (kind === "wording") {
    const termKey = one("link_term_key");
    const alternatives = all("link_alternatives").filter((k) => k !== termKey);
    if (!termKey) {
      return alternatives.length
        ? { ok: false, message: "Refused: choose the prescribed term before the wordings also permitted." }
        : { ok: true, links: null };
    }
    const links: Links = { term_key: termKey };
    if (alternatives.length) links.alternative_term_keys = alternatives;
    const match = one("link_match");
    if (match && match !== MATCHES[0]) links.match = match;
    return { ok: true, links };
  }
  return { ok: true, links: null };
}

// ─── T-217 · a claim rule's labelled examples and min_confidence (issue 427) ───────────────────────────────────────────
// The act prints a claim rule's question and criteria (extracted, T-213) but neither labelled examples nor a
// confidence threshold: the accepting person enters both here (founder decision of 7 Dec 2026, option (a)), never a
// model. min_confidence is prefilled with the founder-set default and can be changed per rule; below it the model's
// answer is withheld, never passed. private.check_claim_judgement checks them again.
export const DEFAULT_MIN_CONFIDENCE = 0.8;
export const CLAIM_LABELS = ["permitted", "prohibited", "needs_evidence"] as const;

export type ClaimExample = { lang: string; text: string; label: (typeof CLAIM_LABELS)[number] };
export type Judgement = { min_confidence: number; examples: ClaimExample[] };

/**
 * The judgement params the person entered: `min_confidence`, and each example row's `example_lang.<row>`,
 * `example_text.<row>` and `example_label.<row>`. Named per row, so a select left on its placeholder (which submits
 * nothing) can never shift another row's value into this one. A row with no text and no label is ignored (its
 * language is prefilled). Null for any shape but claim_judgement.
 */
export function judgementFromForm(shape: string | null | undefined,
  form: { getAll(name: string): FormDataEntryValue[]; keys(): Iterable<string> }):
  { ok: true; judgement: Judgement | null } | { ok: false; message: string } {
  if (shape !== "claim_judgement") return { ok: true, judgement: null };
  const value = (name: string) => { const v = form.getAll(name)[0]; return typeof v === "string" ? v.trim() : ""; };
  const raw = value("min_confidence");
  const mc = Number(raw);
  if (raw === "" || !Number.isFinite(mc) || mc <= 0 || mc > 1) {
    return { ok: false, message: "Refused: min_confidence is a number above 0 and at most 1." };
  }
  const rows: string[] = [];
  for (const key of form.keys()) {
    const m = /^example_(?:lang|text|label)\.([0-9]+)$/.exec(key);
    if (m && !rows.includes(m[1])) rows.push(m[1]);
  }
  const examples: ClaimExample[] = [];
  for (const [n, row] of rows.entries()) {
    const lang = value(`example_lang.${row}`), text = value(`example_text.${row}`), lbl = value(`example_label.${row}`);
    if (!text && !lbl) continue; // an added row left as it was (its language is prefilled)
    if (!/^[a-z]{2}$/.test(lang) || !text || !(CLAIM_LABELS as readonly string[]).includes(lbl)) {
      return { ok: false, message: `Refused: example ${n + 1} needs its printed language, the text as printed and a label.` };
    }
    examples.push({ lang, text, label: lbl as ClaimExample["label"] });
  }
  if (examples.length === 0) return { ok: false, message: "Refused: enter at least one labelled example." };
  return { ok: true, judgement: { min_confidence: mc, examples } };
}

// ─── D-46 · structured detectors (T-219) ─────────────────────────────────────────────────────────────
export const DETECTOR_KINDS: Record<string, string> = {
  quantity_with_unit: "A number with a unit from the accepted list",
  identifier_pattern: "An identifier in the format the source text prints",
  presence_of_code: "Code-like characters next to an accepted prefix",
};

type DetectorFacts = {
  language: string | null;
  source: { storedOfficial: boolean; language: string | null } | null;
  acceptedAlready: boolean;
};

/**
 * Why a detector candidate cannot be accepted, or null when it can. Mirrors app.decide_detector, which checks again:
 * only from a stored official text in the detector's own language (any, for a language-neutral one), and one accepted
 * detector per key and language.
 */
export function detectorBlocked(d: DetectorFacts): string | null {
  if (!d.source?.storedOfficial) return "Its source is not a stored official text, so it cannot be accepted. Reject it.";
  if (d.language !== null && d.source.language !== d.language) {
    return "Its source is not the stored official text in the detector's own language, so it cannot be accepted (BE-11). Reject it, and extract it again from that language's text.";
  }
  if (d.acceptedAlready) return "A detector is already accepted for this key and language. Reject this one, or keep it held.";
  return null;
}
