import * as Sentry from "@sentry/nextjs";
import { Screen } from "@/components/shell";
import { Today } from "@/components/today/Today";
import { createClient } from "@/lib/supabase/server";
import { readToday } from "@/lib/today/queries";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Today · Nutrivo" };

// T-1108 · S-TDY-001 to S-TDY-007 Today (D-33; design/product/Nutrivo Today*.dc.html), which supersedes Home's page
// content (S-NV2-001, S-ONB-007) at this route: the workspace's ranked open items and the label state of each market,
// read under RLS. A read failure goes to the workspace error boundary and loading.tsx covers the wait (S-TDY-006); a
// workspace the person is not in is the layout's NoAccess.
export default async function Page({ params }: PageProps<"/w/[workspace]">) {
  const { workspace } = await params;
  const supabase = await createClient();
  const page = await Sentry.startSpan({ name: "today.read", op: "db.read" }, () => readToday(supabase, workspace));
  if (page.kind === "not-found") return null; // the workspace layout has already shown NoAccess
  const { today } = page;
  // Withhold rather than guess (docs/18): an action finding with no rule is left out of Today, and seen here.
  if (today.withheld.length) {
    Sentry.captureMessage("today: action findings without a rule withheld", { level: "warning", extra: { workspace, findings: today.withheld } });
  }
  return (
    <Screen route="/w/[workspace]" crumb={`Today · ${today.day}`} title={today.name}>
      <Today today={today} />
    </Screen>
  );
}
