// The home page's sample report (S-WEB-001, decision 4 on issue #370): the synthetic workspace's real report, named by
// SYNTHETIC_VERIFY_REF (docs/24), shown with its reference, issue date and ruleset only when /verify answers for it
// (current or superseded). Unset, unknown or unanswered, the section shows no fields: never a placeholder.
import { verificationFacts, verifyReference, type VerifyOutcome } from "./verify";

export type SampleReport = { reference: string; issued: string; ruleset: string };

/** The fields from the function's own answer; null for anything but a current or superseded report. */
export function sampleFrom(reference: string, outcome: VerifyOutcome): SampleReport | null {
  if (outcome.kind !== "answer" || outcome.verification.status === "unknown") return null;
  const facts = Object.fromEntries(verificationFacts(reference, outcome.verification).map((f) => [f.k, f.v]));
  return { reference, issued: facts.Issued, ruleset: facts.Ruleset };
}

/** Never limited by the page's per-visitor budget: one call per render, from the server, for one fixed reference. */
const unlimited = () => ({ ok: true, retryAfter: 0 });

export async function sampleReport(requestId: string | null, ref = process.env.SYNTHETIC_VERIFY_REF): Promise<SampleReport | null> {
  const reference = ref?.trim();
  if (!reference) return null;
  const outcome = await verifyReference(reference, { requestId, visitor: "nutrivo-home-sample" }, { limit: unlimited });
  return sampleFrom(reference, outcome);
}
