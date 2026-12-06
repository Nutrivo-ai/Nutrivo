import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { VerifyPage } from "@/components/verify/VerifyScreen";
import { normaliseRef } from "@/lib/public/verify";

// S-WEB-003 (design/public/Nutrivo Verify.dc.html): the form before a reference is entered. The form submits here
// (GET ?ref=), and the answer lives at /verify/<ref>, the address a report's reader is given.
export const metadata: Metadata = { title: "Verify a report · Nutrivo", referrer: "no-referrer" };

type Search = Promise<{ ref?: string | string[] }>;

// The form is rendered once, in the static shell; only the redirect waits on the search params. A whole page as the
// Suspense fallback put a second form in the DOM while the streamed one was swapped in, so #ref, #ref-help and #main
// were briefly duplicated (the nightly of 1 Dec 2026, issue 435).
export default function VerifyFormPage({ searchParams }: { searchParams: Search }) {
  return (
    <VerifyPage reference="">
      <Suspense fallback={null}>
        <RedirectToAnswer searchParams={searchParams} />
      </Suspense>
    </VerifyPage>
  );
}

async function RedirectToAnswer({ searchParams }: { searchParams: Search }) {
  const reference = normaliseRef((await searchParams).ref);
  if (reference) redirect(`/verify/${encodeURIComponent(reference)}`);
  return null;
}
