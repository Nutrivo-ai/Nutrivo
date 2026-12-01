import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LegalPage } from "@/components/public/legal/LegalPage";
import { LEGAL_DOCS, LEGAL_ORDER, isLegalKey } from "@/components/public/legal";

// S-LGL-001 /legal/terms, S-LGL-002 /legal/dpa, S-LGL-003 /legal/privacy (T-603), and /legal/sub-processors,
// /legal/cookies and /legal/imprint (Legal 2.0, no screen id yet). Published by the founder on 1 Dec 2026 ("go live
// with clean versions of all [legal documents]. We will update them as we go"): no draft banner, and indexed.
// With cacheComponents, generateStaticParams prerenders the six documents. Any other doc is a 404: without
// ensureStatic = 'navigation' the first request for an unlisted doc would stream the route's fallback shell with a 200
// before notFound() ran (next/dist/docs: route-segment-config/ensureStatic, functions/not-found). 'navigation' makes
// that request wait for the complete render, so notFound() runs before anything is sent.
export const ensureStatic = "navigation";

export function generateStaticParams() {
  return LEGAL_ORDER.map((doc) => ({ doc }));
}

export async function generateMetadata({ params }: PageProps<"/legal/[doc]">): Promise<Metadata> {
  const { doc } = await params;
  if (!isLegalKey(doc)) notFound();
  return {
    title: `${LEGAL_DOCS[doc].title} · Nutrivo`,
  };
}

export default async function LegalDocPage({ params }: PageProps<"/legal/[doc]">) {
  const { doc } = await params;
  if (!isLegalKey(doc)) notFound();
  return <LegalPage doc={doc} />;
}
