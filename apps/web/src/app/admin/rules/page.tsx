import { ScreenHeader } from "@/components/shell";
import { readAcceptedRules, readDetectors, readJurisdictions, readLinkableTerms, readProposedFixtures, readRuleQueue, readWrongExtractions } from "@/lib/admin/reads";
import { hintsByCandidate, type HintSheet } from "@/lib/admin/hints";
import { staffReader } from "@/lib/admin/server";
// T-224 (D-45): the Nutrion reviewer hint sheet, bundled into the build and read here only.
import sheet from "../../../../../../content/candidates/research/nutrion-hints.json";
import { RuleQueue } from "./RuleQueue";
import type { Metadata } from "next";
import { WithCodes } from "@/components/admin/CodeTip";

export const metadata: Metadata = { title: "Rule review queue · Nutrivo" };

// The rule review queue (no design yet, #35 question 1): each K01/K02 candidate with its two independent extractions
// side by side, the stored source they came from, and the docs/12 checklist. Accepting is the person's click on
// app.accept_candidate: params, article and excerpt come only from the extraction they choose; the person adds what
// the extraction does not hold (title, shape, domain and node for a new rule key, applicability, effect, dates, and the
// term links, D-31, and for a mandatory_particular the accepted detectors, D-46, T-219). Accepted rules are re-linked
// below the queue (app.relink_rule, T-211), and their proposed fixtures are confirmed or rejected there
// (app.decide_rule_fixture, incident 360). T-224: a candidate both keys have read gets the Nutrion
// reviewer hints for its target, collapsed; the others get none, and the sheet never leaves this file.
export default async function RulesPage() {
  const db = await staffReader();
  const [candidates, nodes, terms, { accepted: detectors }, rules, fixtures, rejected] = await Promise.all([
    readRuleQueue(db),
    readJurisdictions(db),
    readLinkableTerms(db),
    readDetectors(db),
    readAcceptedRules(db),
    readProposedFixtures(db),
    readWrongExtractions(db),
  ]);
  return (
    <>
      <ScreenHeader crumb={<WithCodes text="Content operations · K01–K02" />} title="Rule review queue" />
      <RuleQueue candidates={candidates} hints={hintsByCandidate(candidates, sheet as HintSheet)} nodes={nodes} terms={terms} detectors={detectors} rules={rules} fixtures={fixtures} rejected={rejected} />
    </>
  );
}
