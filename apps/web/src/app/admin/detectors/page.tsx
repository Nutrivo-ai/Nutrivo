import { ScreenHeader } from "@/components/shell";
import { readDetectors } from "@/lib/admin/reads";
import { staffReader } from "@/lib/admin/server";
import { DetectorQueue } from "./DetectorQueue";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Detector acceptance queue · Nutrivo" };

// T-219 (D-46, K02): a person accepts or rejects each structured detector candidate K01/K02 extracted (T-218), with its
// source, article reference and verbatim excerpt. No design file draws this screen; like /admin/rules (#35 question 1)
// it follows the term acceptance queue (S-NV2-029) and the kit. Read as the service role after the staff check;
// decisions go through app.decide_detector under the person's own session. Accepted detectors are linked to a
// mandatory_particular in /admin/rules, when accepting or re-linking it.
export default async function DetectorsPage({ searchParams }: PageProps<"/admin/detectors">) {
  const { detector } = await searchParams;
  const db = await staffReader();
  const { candidates, accepted } = await readDetectors(db);
  return (
    <>
      <ScreenHeader crumb="Content operations · structured detectors" title="Detector acceptance queue" />
      <DetectorQueue candidates={candidates} accepted={accepted} initial={typeof detector === "string" ? detector : null} />
    </>
  );
}
