import * as Sentry from "@sentry/nextjs";
import { headers } from "next/headers";
import { FixError } from "@/components/report/FixStates";
import { FixMode } from "@/components/report/FixMode";
import { REQUEST_ID_HEADER, resolveRequestId } from "@/lib/observability/request-id";
import { readFix, type FixPage } from "@/lib/report/fix-queries";
import { createClient } from "@/lib/supabase/server";
import type { Metadata } from "next";

export const metadata: Metadata = { title: "Label report · Nutrivo" };

// S-FIX-001 to S-FIX-013 · the label report as Fix mode (spec/screens.yaml; design: product/Nutrivo Fix Mode*.dc.html),
// D-33, T-1114; D07 and D08. Each market's latest check, one result set per market × printed language panel, read under
// RLS; ?job=<id> opens an older check job of the product read-only (S-FIX-004). loading.tsx covers the wait (S-FIX-010);
// a read that fails shows S-FIX-011 with this response's own request id, never a made-up one.
export default async function Page({ params, searchParams }: PageProps<"/w/[workspace]/products/[product]/report">) {
  const [{ workspace, product }, query, h] = await Promise.all([params, searchParams, headers()]);
  const job = typeof query.job === "string" ? query.job : null;
  const requestId = resolveRequestId(h.get(REQUEST_ID_HEADER));
  const supabase = await createClient();
  let page: FixPage;
  try {
    page = await Sentry.startSpan({ name: "report.read", op: "db.read", attributes: { request_id: requestId } }, () =>
      readFix(supabase, workspace, product, job),
    );
  } catch (error) {
    Sentry.captureException(error, { tags: { screen: "S-FIX-011", request_id: requestId } });
    return <FixError route="/w/[workspace]/products/[product]/report" requestId={requestId} />;
  }
  if (page.kind === "loaded" && page.model.ungapped > 0) {
    // #46 question 4: a withheld finding without a coverage gap cannot link to one. Seen, never silent.
    Sentry.captureMessage("label report: withheld findings without a coverage gap", {
      level: "warning",
      tags: { screen: "S-FIX-001", request_id: requestId },
      extra: { product, ungapped: page.model.ungapped },
    });
  }
  if (page.kind === "loaded" && (page.model.collapsed > 0 || page.model.uncited > 0)) {
    // Seen, never silent: a market × panel with two checks in one job shows the later one, and a finding with no stored
    // citation shows none. Neither should happen; both are reported here rather than masked.
    Sentry.captureMessage("label report: collapsed checks or findings without a citation", {
      level: "warning",
      tags: { screen: "S-FIX-001", request_id: requestId },
      extra: { product, collapsed: page.model.collapsed, uncited: page.model.uncited },
    });
  }
  return <FixMode route="/w/[workspace]/products/[product]/report" workspaceId={workspace} productId={product} page={page} />;
}
