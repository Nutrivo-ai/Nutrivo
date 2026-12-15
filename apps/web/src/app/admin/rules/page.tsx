import { ScreenHeader } from "@/components/shell";
import { readAcceptedRules, readDetectors, readJurisdictions, readLinkableTerms, readProposedFixtures, readRuleQueue } from "@/lib/admin/reads";
import { staffReader } from "@/lib/admin/server";
import { RuleQueue } from "./RuleQueue";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Rule review queue · Nutrivo" };

// The rule review queue (no design yet, #35 question 1): each K01/K02 candidate with its two independent extractions
// side by side, the stored source they came from, and the docs/12 checklist. Accepting is the person's click on
// app.accept_candidate: params, article and excerpt come only from the extraction they choose; the person adds what
// the extraction does not hold (title, shape, domain and node for a new rule key, applicability, effect, dates, and the
// term links, D-31, and for a mandatory_particular the accepted detectors, D-46, T-219). Accepted rules are re-linked
// below the queue (app.relink_rule, T-211), and their proposed fixtures are confirmed or rejected there
// (app.decide_rule_fixture, incident 360).
export default async function RulesPage() {
  const db = await staffReader();
  const [candidates, nodes, terms, { accepted: detectors }, rules, fixtures] = await Promise.all([
    readRuleQueue(db),
    readJurisdictions(db),
    readLinkableTerms(db),
    readDetectors(db),
    readAcceptedRules(db),
    readProposedFixtures(db),
  ]);
  return (
    <>
      <ScreenHeader crumb="Content operations · K01–K02" title="Rule review queue" />
      <RuleQueue candidates={candidates} nodes={nodes} terms={terms} detectors={detectors} rules={rules} fixtures={fixtures} />
    </>
  );
}
