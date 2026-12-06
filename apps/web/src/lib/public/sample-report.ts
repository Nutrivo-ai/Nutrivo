// The home page's sample report (S-WEB-001, decision 4 on issue 370): the synthetic workspace's real report, named by
// SYNTHETIC_VERIFY_REF (docs/24), shown with its reference, issue date and ruleset only when /verify answers that it is
// current. Unset, unknown, superseded or unanswered, the section shows no fields: never a placeholder, and never a
// superseded report under "A report anyone can verify" as if it were current.
import { verificationFacts, verifyReference, type VerifyOutcome } from "./verify";

export type SampleReport = { reference: string; issued: string; ruleset: string };

/** The fields from the function's own answer; null for anything but a current report. */
export function sampleFrom(reference: string, outcome: VerifyOutcome): SampleReport | null {
  if (outcome.kind !== "answer" || outcome.verification.status !== "current") return null;
  const facts = Object.fromEntries(verificationFacts(reference, outcome.verification).map((f) => [f.k, f.v]));
  return { reference, issued: facts.Issued, ruleset: facts.Ruleset };
}

/** Never limited by the page's per-visitor budget: the memo below makes at most one call a minute per server. */
const unlimited = () => ({ ok: true, retryAfter: 0 });

/** How long one answer serves every home-page render on this server, so home traffic never reaches the verify
 * function's per-client or per-instance budget (supabase/functions/verify/verify.js), which real /verify visitors use.
 * The call names its own signed visitor, SAMPLE_VISITOR, so the function counts it apart from every real visitor. */
export const SAMPLE_TTL_MS = 60_000;
/** Not an address, so no visitor's own key (the visitor's address, visitorOf) is ever this one. */
export const SAMPLE_VISITOR = "nutrivo-home-sample";

type Memo = { reference: string; at: number; value: Promise<SampleReport | null> };
let memo: Memo | null = null;

export async function sampleReport(
  requestId: string | null,
  ref = process.env.SYNTHETIC_VERIFY_REF,
  deps: { verify?: typeof verifyReference; now?: () => number } = {},
): Promise<SampleReport | null> {
  const { verify = verifyReference, now = Date.now } = deps;
  const reference = ref?.trim();
  if (!reference) return null;
  const t = now();
  if (memo && memo.reference === reference && t - memo.at < SAMPLE_TTL_MS) return memo.value;
  const value = verify(reference, { requestId, visitor: SAMPLE_VISITOR }, { limit: unlimited })
    .then((outcome) => sampleFrom(reference, outcome))
    .catch(() => null);
  memo = { reference, at: t, value };
  return value;
}

/** Tests only: forget the memo. */
export function resetSampleMemo() {
  memo = null;
}
