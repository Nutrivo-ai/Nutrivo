import type { ReactNode } from "react";
import Link from "next/link";
import { cx, StateGlyph } from "@/components/kit";
import { SiteFooter, SiteHeader } from "@/components/public/site/SiteChrome";
import { Wordmark } from "@/components/shell/Wordmark";
import {
  RESULT_COPY,
  resultKind,
  verificationFacts,
  type ResultKind,
  type Verification,
  type VerifyOutcome,
} from "@/lib/public/verify";

// PublicCardFrame: the frame S-NV2-027 drew (design/product/Nutrivo 2.0.dc.html, screen "verify"), which the shared
// report (/share, I02, T-604) keeps. /verify itself is S-WEB-003 to 009 (below), which supersede S-NV2-027's page.

export type Tone = "clear" | "action" | "none" | "neutral";

export const TONE: Record<Tone, { edge: string; text: string; bg: string }> = {
  clear: { edge: "border-t-clear", text: "text-clear", bg: "bg-clear-bg" },
  action: { edge: "border-t-action", text: "text-action", bg: "bg-action-bg" },
  none: { edge: "border-t-na", text: "text-na", bg: "bg-na-bg" },
  // Not a state of the document: a shared report as it reads (T-604). Ink, never a state colour or the accent.
  neutral: { edge: "border-t-ink", text: "text-ink", bg: "bg-paper" },
};

export const mono = "font-mono uppercase";

export type StateTile = { k: string; v: string; tone: Tone };

/**
 * The public page S-NV2-027 draws: a header strip, the grey frame around one card, and the state tiles under it, 16 px
 * gutters at phone width. /verify and /share (I02, T-604, laid out like this screen) fill the card.
 */
export function PublicCardFrame({
  heading,
  intro,
  cardLabel,
  cardKicker,
  testId,
  footnote,
  states,
  statesLabel,
  children,
}: {
  heading: string;
  intro: string;
  cardLabel: string;
  cardKicker: string;
  testId: string;
  footnote: string;
  states: StateTile[];
  statesLabel: string;
  children?: ReactNode;
}) {
  return (
    <div className="min-h-screen flex flex-col bg-paper text-ink text-[14px]">
      <header className="flex items-end justify-between gap-[20px] border-b border-ink bg-paper py-[14px] px-[16px] md:px-[26px]">
        <div>
          <p className={cx(mono, "m-0 text-[10px] tracking-[0.14em] text-accent")}>Public · no account</p>
          <h1 className="mt-[4px] mb-0 text-[22px] font-semibold leading-[1.1] tracking-[-0.02em]">{heading}</h1>
        </div>
        <Link href="/" aria-label="Nutrivo home" className="focus-visible:outline-2 focus-visible:outline-accent">
          <Wordmark size="header" />
        </Link>
      </header>
      <main id="main" className="flex-1 py-[24px] px-[16px] md:px-[26px]">
        <p className="mt-0 mb-[16px] text-[13px] leading-[1.55] text-n600 max-w-[76ch]">{intro}</p>
        <div className="border border-ink bg-panel py-[34px] px-[12px] md:px-[40px] pb-[40px]">
          <div data-testid={testId} className="max-w-[640px] mx-auto">
            <section aria-label={cardLabel} className="bg-paper border border-ink py-[30px] px-[18px] md:px-[34px]">
              <p className="m-0 flex items-end gap-[4px] font-head text-[20px] font-semibold tracking-[-0.045em] leading-none">
                <span>nutrivo</span>
                <span aria-hidden="true" className="inline-block w-[6px] h-[6px] bg-accent mb-[2px]" />
              </p>
              <p className={cx(mono, "mt-[4px] mb-0 text-[10px] tracking-[0.1em] text-n600")}>{cardKicker}</p>
              {children}
              <p className="mt-[18px] mb-0 text-[12.5px] leading-[1.6] text-n700">{footnote}</p>
            </section>
            <ul className="list-none p-0 mx-0 mb-0 mt-[20px] grid grid-cols-1 sm:grid-cols-3 gap-[12px]" aria-label={statesLabel}>
              {states.map((s) => (
                <li key={s.k} className={cx("border border-rule border-t-[3px] py-[12px] px-[14px] bg-paper", TONE[s.tone].edge)}>
                  <p className={cx(mono, "m-0 text-[10px] tracking-[0.08em]", TONE[s.tone].text)}>{s.k}</p>
                  <p className="mt-[6px] mb-0 text-[12px] leading-[1.5] text-n700">{s.v}</p>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </main>
    </div>
  );
}

// ── /verify (I04, S-WEB-003 to 009, D-33): design/public/Nutrivo Verify*.dc.html ───────────────────────────────────
// The files' copy, with the build notes' changes (spec/screens.yaml): the help line names the report's footer (the
// report carries no QR code yet), Superseded reads that the rules changed, and Unavailable points at no status page.
// The files' 8 and 12 px radii are Cobalt's 3 px (docs/20 §7). The page shows only what the function answers.

export const HELP = "The reference is printed in the footer of every page of the report.";
export const DISCLAIMER = "Nutrivo reports are generated automatically. They’re not a certificate, an authority’s decision or legal advice.";

/** The verify page: the site's header and footer, the heading and the reference form; the answer goes under it. */
export function VerifyPage({ reference, children }: { reference: string; children?: ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col font-head text-ink bg-paper">
      <SiteHeader current="verify" phoneSignIn={false} />
      <main id="main" data-testid="verify-screen" className="flex-1 w-full max-w-[720px] mx-auto box-border flex flex-col gap-[16px] md:gap-[28px] py-[28px] px-[16px] md:pt-[72px] md:px-[32px] md:pb-[80px]">
        <div data-testid="verify-head" className="flex flex-col gap-[10px]">
          <h1 className="m-0 font-semibold text-[28px] md:text-[40px] tracking-[-0.015em] md:tracking-[-0.02em] leading-[normal]">Verify a report</h1>
          <p className="hidden md:block m-0 text-[17px] leading-[1.5] text-na">Check whether a Nutrivo label report is current. No account needed.</p>
        </div>
        <form action="/verify" method="get" data-testid="verify-form" className="flex flex-col gap-[6px] md:gap-[8px]">
          <label htmlFor="ref" className="text-[15px] font-semibold leading-[normal]">Report reference</label>
          {/* Phone: input, help, button (S-WEB-002); desktop: input and button in a row, the help under them. */}
          <div className="flex flex-col gap-[6px] md:grid md:grid-cols-[minmax(0,1fr)_140px] md:gap-x-[10px] md:gap-y-[8px]">
            <input
              id="ref"
              name="ref"
              defaultValue={reference}
              required
              aria-describedby="ref-help"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              maxLength={64}
              className="md:col-start-1 md:row-start-1 min-w-0 font-mono text-[17px] py-[12px] px-[12px] md:px-[14px] min-h-[48px] box-border border border-na rounded-control text-ink bg-paper focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"
            />
            <span id="ref-help" className="md:col-span-2 md:row-start-2 text-[13px] md:text-[14px] leading-[normal] text-na">{HELP}</span>
            <button
              type="submit"
              className="md:col-start-2 md:row-start-1 text-[16px] font-semibold min-h-[48px] border-0 rounded-control bg-accent text-paper cursor-pointer mt-[4px] md:mt-0 hover:bg-accent-600 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"
            >
              Verify
            </button>
          </div>
        </form>
        {children}
      </main>
      <SiteFooter tight />
    </div>
  );
}

const ICON: Record<"verified" | "superseded" | "neutral" | "loading", ReactNode> = {
  verified: <><circle cx="8" cy="8" r="6.5" /><path d="M5 8.2l2 2 4-4.2" /></>,
  superseded: <><circle cx="8" cy="8" r="6.5" /><path d="M8 4.5V8l2.5 1.5" /></>,
  neutral: <><circle cx="8" cy="8" r="6.5" /><path d="M8 4.8v4M8 10.8v.4" /></>,
  loading: <circle cx="8" cy="8" r="6.5" strokeDasharray="2 2" />,
};

function iconOf(kind: ResultKind) {
  if (kind === "current") return "verified";
  if (kind === "superseded") return "superseded";
  if (kind === "loading") return "loading";
  return "neutral";
}

/** One result card (S-WEB-004 to 009): an icon, the eyebrow, the title, and for a report its fields and chip. */
function ResultCard({ kind, reference, verification }: { kind: ResultKind; reference: string; verification?: Verification }) {
  const copy = RESULT_COPY[kind];
  const facts = verification ? verificationFacts(reference, verification) : [];
  const answered = kind === "current" || kind === "superseded" || kind === "unknown";
  return (
    <>
      <section
        aria-live="polite"
        aria-labelledby="res-h"
        data-testid={answered ? "verify-result" : kind === "loading" ? "verify-loading" : "verify-error"}
        data-status={kind}
        className="border border-rule rounded-control bg-paper p-[16px] md:p-[28px] flex flex-col gap-[10px] md:gap-[16px]"
      >
        <div className="flex gap-[14px] items-start">
          <span className="hidden md:block flex-[0_0_28px] pt-[2px]">
            <svg width="28" height="28" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true" className={kind === "loading" ? "text-na" : "text-ink"}>
              {ICON[iconOf(kind)]}
            </svg>
          </span>
          {/* The file sets the role on the h2, which would stop it being a heading; it is set on the words instead. */}
          <div role={copy.role} className="flex flex-col gap-[6px]">
            <span className="font-mono text-[11px] md:text-[12px] leading-[normal] text-na uppercase tracking-[0.08em]">{copy.eyebrow}</span>
            <h2 id="res-h" className="m-0 text-[20px] md:text-[24px] leading-[1.25] font-semibold tracking-normal">{copy.title}</h2>
            {copy.sub && <p className="m-0 text-[15px] md:text-[16px] leading-[1.5] text-na">{copy.sub}</p>}
          </div>
        </div>
        {facts.length > 0 && (
          <dl className="m-0 flex flex-col md:grid md:grid-cols-3 gap-[4px] md:gap-[12px] border-t border-rule pt-[10px] md:pt-[16px]">
            {facts.map((f) => (
              <div key={f.k} className="flex flex-row md:flex-col gap-[6px] md:gap-[2px] items-baseline md:items-start">
                <dt className="font-mono text-[11px] leading-[normal] text-na uppercase">{f.k}</dt>
                <dd className={cx("m-0 text-[14px] md:text-[15px] leading-[normal] [overflow-wrap:anywhere]", f.k === "Reference" && "font-mono")}>{f.v}</dd>
              </div>
            ))}
          </dl>
        )}
        {verification && verification.status !== "unknown" && verification.has_not_assessed && (
          <span data-testid="verify-na" data-state="not_assessed" className="self-start inline-flex items-center gap-[6px] py-[3px] px-[10px] rounded-control bg-na-bg text-na text-[13px] md:text-[14px] font-semibold leading-[normal]">
            <StateGlyph state="not_assessed" size="sm" />
            Lists items not assessed
          </span>
        )}
        {kind === "loading" && (
          <div aria-busy="true" className="flex flex-col gap-[8px]">
            <div className="h-[12px] w-[60%] rounded-control bg-panel" />
            <div className="h-[12px] w-[40%] rounded-control bg-panel" />
          </div>
        )}
      </section>
      <p className="m-0 text-[13px] md:text-[14px] leading-[1.5] text-na">{DISCLAIMER}</p>
    </>
  );
}

/** The answer under the form: Verified, Superseded or No verified report, or why there is no answer just now. */
export function VerifyResult({ reference, outcome }: { reference: string; outcome: VerifyOutcome }) {
  return (
    <ResultCard kind={resultKind(outcome)} reference={reference} verification={outcome.kind === "answer" ? outcome.verification : undefined} />
  );
}

/** Loading (S-WEB-009): neutral, never the accent, in the place the answer will take. */
export function VerifyLoading() {
  return <ResultCard kind="loading" reference="" />;
}
