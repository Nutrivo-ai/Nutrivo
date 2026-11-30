import type { Metadata } from "next";
import { headers } from "next/headers";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";
import { StateGlyph } from "@/components/kit";
import { DemoCarousel, DemoLabel } from "@/components/public/site/DemoPanels";
import { SiteFooter, SiteHeader, VERIFY } from "@/components/public/site/SiteChrome";
import { checkedIn, DEMO, notAssessedExample } from "@/lib/public/demo";
import { PUBLIC_ROUTES, START, START_LABEL } from "@/lib/public/links";
import { FREE_ARTWORKS, inWords, plan, priceLabel } from "@/lib/public/pricing";
import { sampleReport } from "@/lib/public/sample-report";
import { REQUEST_ID_HEADER } from "@/lib/observability/request-id";

export const metadata: Metadata = {
  title: "Nutrivo · Check your pet food label for every EU market",
  description: "Each printed language panel checked against encoded EU feed law for each market, with the rule and citation behind every result.",
};

// S-WEB-001 (desktop) and S-WEB-002 (phone), P01, P02: design/public/Nutrivo Site.dc.html and Site - Mobile States,
// with the founder's decisions of 30 Nov 2026 (issue 370) and the build notes in spec/screens.yaml:
// - the hero's panels are the engine's answer on the demo pack (lib/public/demo.ts), Not assessed in every panel
//   until a ruleset is released; "Checked in [n] seconds" only if the snapshot timed the check (it does not);
// - "What Not assessed means" is the snapshot's own Not assessed item, with its gap and the coverage page;
// - the sample report shows its reference, date and ruleset only when SYNTHETIC_VERIFY_REF verifies; no QR code;
// - the pricing teaser is Free and Basic from config/pricing.ts (D-03) until D-34 is accepted (T-1117);
// - no proof bar, logos or testimonials. Radii are Cobalt's 3 px (docs/20 §7). This replaces the S-LND-001 page.

const STEPS = [
  { n: "01", title: "Upload the artwork", body: "Each language panel is found and read, then checked for every market you sell in." },
  { n: "02", title: "Fix what’s open, with the rule and citation", body: "Every finding names its rule, its regulation and article, and where it sits on the label." },
  { n: "03", title: "Send a report anyone can verify", body: "Each report carries a reference that a retailer can check online." },
];

const h2 = "m-0 font-semibold text-[24px] md:text-[32px] tracking-[-0.015em] leading-[1.2]";
// The design's 220 px buttons are content-box with 20 px of padding a side: 260 px here (border-box).
const button = "text-center leading-[normal] font-semibold no-underline rounded-control text-paper text-[15px] md:text-[16px] py-[13px] px-[8px] md:py-[14px] md:px-[20px] md:flex-[0_0_260px] focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2";
const link = "text-accent underline hover:text-accent-600 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2";

function NotAssessedChip() {
  return (
    <span data-state="not_assessed" className="inline-flex items-center gap-[6px] py-[3px] px-[10px] rounded-control bg-na-bg text-na font-semibold leading-[normal] text-[14px]">
      <StateGlyph state="not_assessed" size="sm" />
      Not assessed
    </span>
  );
}

export default function HomePage() {
  const caption = [checkedIn(DEMO), "Demo data"].filter(Boolean).join(" · ");
  const example = notAssessedExample(DEMO);
  const tiers = (["free", "basic"] as const).map((key) => {
    const p = plan(key);
    const allowance =
      key === "free"
        ? `${inWords(FREE_ARTWORKS)[0].toUpperCase()}${inWords(FREE_ARTWORKS).slice(1)} label artworks, ${inWords(p.regionsMax)} region, no card`
        : `Per month: up to ${p.recipes} recipes in ${inWords(p.regionsIncluded)} region`;
    return { key, name: p.name, price: priceLabel(key, "month"), allowance };
  });
  return (
    <div className="font-head text-ink bg-paper">
      <SiteHeader />
      <main id="main">
        <section aria-labelledby="hero-h" data-testid="hero" className="max-w-[1360px] mx-auto flex flex-wrap items-center gap-[18px] md:gap-[56px] pt-[32px] px-[16px] pb-[28px] md:pt-[88px] md:px-[40px] md:pb-[72px]">
          <div data-testid="hero-text" className="flex-[1_1_480px] flex flex-col gap-[18px] md:gap-[24px]">
            <h1 id="hero-h" className="m-0 font-semibold text-[31px] md:text-[52px] leading-[1.12] md:leading-[1.08] tracking-[-0.02em] md:tracking-[-0.025em]">
              Check your pet food label for every EU market, in every language. Every finding cited.
            </h1>
            <p className="m-0 text-[16px] md:text-[19px] leading-[1.5] text-na max-w-[540px]">
              Nutrivo checks each printed language panel against encoded EU feed law for each market, and shows the rule and citation behind every result.
            </p>
            <div className="grid grid-cols-2 gap-[10px] md:flex md:flex-wrap md:gap-[12px]">
              <Link href={START} data-testid="start-cta" className={`${button} bg-accent hover:bg-accent-600`}>{START_LABEL}</Link>
              <Link href={PUBLIC_ROUTES.pricing} className={`${button} bg-ink hover:bg-n800`}>See pricing</Link>
            </div>
          </div>
          <figure data-testid="demo" className="flex-[1_1_560px] m-0 flex flex-col gap-[10px] min-w-0">
            <div className="hidden md:block">
              <DemoLabel panels={DEMO.panels} />
            </div>
            <div className="md:hidden flex flex-col gap-[10px]">
              <DemoCarousel panels={DEMO.panels} />
            </div>
            <figcaption data-testid="demo-caption" className="font-mono text-[12px] leading-[normal] text-na text-center md:text-left">
              {caption} · ruleset {DEMO.ruleset_version}
            </figcaption>
          </figure>
        </section>

        <section aria-labelledby="how-h" data-testid="how" className="bg-panel border-y border-rule">
          <div className="max-w-[1360px] mx-auto flex flex-col gap-[14px] md:gap-[32px] py-[32px] px-[16px] md:py-[72px] md:px-[40px]">
            <h2 id="how-h" className={h2}>How it works</h2>
            <ol className="list-none m-0 p-0 flex flex-col gap-[10px] md:grid md:grid-cols-3 md:gap-[24px]">
              {STEPS.map((s) => (
                <li key={s.n} className="bg-paper border border-rule rounded-control p-[16px] md:p-[28px] flex md:flex-col gap-[12px] md:gap-[10px]">
                  <span className="font-mono text-[13px] leading-[normal] text-na">{s.n}</span>
                  <div className="flex flex-col gap-[10px]">
                    <h3 className="m-0 font-semibold text-[16px] md:text-[20px] leading-[normal]">{s.title}</h3>
                    <p className="m-0 hidden md:block text-[15px] leading-[1.5] text-na">{s.body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="na-h" data-testid="not-assessed" className="max-w-[1360px] mx-auto flex flex-wrap items-center gap-[12px] md:gap-[48px] py-[32px] px-[16px] md:py-[80px] md:px-[40px]">
          <div className="flex-[1_1_480px] flex flex-col gap-[12px] md:gap-[14px]">
            <h2 id="na-h" className={h2}>What “Not assessed” means</h2>
            <p className="m-0 text-[16px] md:text-[19px] leading-[1.5]">When no accepted rule covers something yet, we say Not assessed and show the gap. We never guess.</p>
          </div>
          {example && (
            <div data-testid="na-example" data-gap={example.gapId} className="flex-[1_1_480px] md:border md:border-rule md:rounded-control md:p-[24px] flex flex-col gap-[12px]">
              <span className="hidden md:block font-mono text-[11px] leading-[normal] text-na uppercase tracking-[0.08em]">{example.panel}</span>
              {example.domain && (
                <p className="hidden md:block m-0 text-[16px] leading-[normal] bg-panel rounded-control py-[8px] px-[12px]">
                  {example.domain}: {example.description}
                </p>
              )}
              <div className="flex flex-wrap items-center gap-[8px] md:gap-[10px]">
                <NotAssessedChip />
                <Link href={example.href} className={`${link} text-[14px]`}>
                  Not yet in the accepted rulebook · see the coverage gap <span className="font-mono">{example.gapId}</span>
                </Link>
              </div>
            </div>
          )}
        </section>

        <section aria-labelledby="ver-h" data-testid="sample" className="bg-panel border-y border-rule">
          <div className="max-w-[1360px] mx-auto flex flex-wrap items-center gap-[14px] md:gap-[56px] py-[32px] px-[16px] md:py-[80px] md:px-[40px]">
            <div data-testid="sample-report" className="flex-[1_1_520px] bg-paper border border-rule rounded-control p-[16px] md:p-[32px] flex flex-col gap-[14px]">
              <div className="flex flex-col gap-[4px]">
                <span className="font-bold text-[14px] md:text-[16px] leading-[normal]">Nutrivo · Label report</span>
                <span className="text-[12px] md:text-[14px] leading-[normal] text-na">Sample report · demo data</span>
              </div>
              <Suspense fallback={null}>
                <SampleFields />
              </Suspense>
              <div aria-hidden="true" className="border-t border-rule pt-[12px] flex flex-col gap-[8px]">
                {[90, 76, 84].map((w) => <div key={w} className="h-[7px] bg-rule rounded-[2px]" style={{ width: `${w}%` }} />)}
              </div>
            </div>
            <div className="flex-[1_1_440px] flex flex-col gap-[14px]">
              <h2 id="ver-h" className={h2}>A report anyone can verify</h2>
              <p className="m-0 text-[16px] md:text-[19px] leading-[1.5]">A retailer enters the reference at nutrivo.ai/verify and sees whether it’s current.</p>
              <Link href={VERIFY} className={`${link} text-[16px] font-semibold`}>Verify a report</Link>
            </div>
          </div>
        </section>

        <section aria-labelledby="price-h" data-testid="pricing" className="max-w-[1360px] mx-auto flex flex-col gap-[12px] md:gap-[28px] py-[32px] px-[16px] md:py-[80px] md:px-[40px]">
          <div className="flex flex-wrap justify-between items-baseline gap-[12px]">
            <h2 id="price-h" className={h2}>Pricing</h2>
            <Link href={PUBLIC_ROUTES.pricing} className={`${link} hidden md:inline text-[16px] font-semibold`}>See pricing</Link>
          </div>
          <div className="flex flex-col gap-[12px] md:grid md:grid-cols-2 md:gap-[24px] md:max-w-[880px]">
            {tiers.map((t) => (
              <div key={t.key} data-testid={`teaser-${t.key}`} className="border border-rule rounded-control p-[18px] md:p-[28px] flex flex-col gap-[6px] md:gap-[10px]">
                <h3 className="m-0 font-semibold text-[17px] md:text-[20px] leading-[normal]">{t.name}</h3>
                <span data-testid="price" className="font-semibold text-[22px] md:text-[28px] leading-[normal]">{t.price}</span>
                <span className="text-[14px] md:text-[15px] leading-[normal] text-na">{t.allowance}</span>
              </div>
            ))}
          </div>
          <Link href={PUBLIC_ROUTES.pricing} className={`${link} md:hidden text-[16px] font-semibold py-[8px]`}>See pricing</Link>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}

/** Reference, issue date and ruleset of the synthetic workspace's real report, only once it verifies (decision 4). */
async function SampleFields() {
  await connection();
  const sample = await sampleReport((await headers()).get(REQUEST_ID_HEADER));
  if (!sample) return null;
  return (
    <dl data-testid="sample-fields" className="m-0 grid grid-cols-1 md:grid-cols-3 gap-[10px] text-[13px]">
      {[
        { k: "Reference", v: sample.reference, mono: true },
        { k: "Issued", v: sample.issued, mono: false },
        { k: "Ruleset", v: sample.ruleset, mono: false },
      ].map((f) => (
        <div key={f.k} className="flex flex-col gap-[2px]">
          <dt className="font-mono text-[10px] uppercase text-na">{f.k}</dt>
          <dd className={`m-0 [overflow-wrap:anywhere] ${f.mono ? "font-mono text-[15px] font-medium" : ""}`}>{f.v}</dd>
        </div>
      ))}
    </dl>
  );
}
