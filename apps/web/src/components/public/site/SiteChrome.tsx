import Link from "next/link";
import { COMPANY_HREF, COMPANY_INFO } from "@/lib/public/company";
import { CONTACT, PUBLIC_ROUTES, SIGN_IN } from "@/lib/public/links";
import { AccountMenu } from "./AccountMenu";
import { MobileMenu } from "./MobileMenu";

// The header and footer of the 1.0 public site (S-WEB-001 to 009, D-33): design/public/Nutrivo Site.dc.html, the
// Verify files and Site - Mobile States. Colours and type are Cobalt's as drawn; the files' 8 px radii are Cobalt's
// 3 px control radius (docs/20 §7, decision 7 on issue 370). The footer links only what exists (decision 6): Status
// and Imprint are left out for 1.0, Sub-processors links its own page (legal 2.0, 1 Dec 2026).

export const VERIFY = "/verify";

export const FOOTER_LINKS = [
  { label: "DPA", href: PUBLIC_ROUTES.dpa },
  { label: "Sub-processors", href: PUBLIC_ROUTES["sub-processors"] },
  { label: "Privacy", href: PUBLIC_ROUTES.privacy },
  { label: "Contact", href: CONTACT },
] as const;

const navLink = "text-ink no-underline hover:text-accent-600 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2";

// The design files' 1280 px containers are content-box with 40 px of padding a side, so their content is 1280 px wide
// inside 1360 px; here (border-box) that is max-w-[1360px] with md:px-[40px]. The home page's sections do the same.
export function SiteHeader({ current, phoneSignIn = true }: { current?: "verify"; phoneSignIn?: boolean }) {
  return (
    <header data-testid="site-header" className="relative border-b border-rule bg-paper">
      <div className="max-w-[1360px] mx-auto flex items-center justify-between gap-[12px] flex-wrap py-[6px] pr-[8px] pl-[16px] md:py-[16px] md:px-[40px]">
        <Link href={PUBLIC_ROUTES.home} className={`${navLink} font-bold text-[18px] md:text-[20px] tracking-[-0.01em] leading-[normal]`}>
          Nutrivo
        </Link>
        <nav aria-label="Main" className="hidden md:flex flex-wrap items-center gap-x-[28px] gap-y-[8px] text-[15px] leading-[normal]">
          <Link href={PUBLIC_ROUTES.pricing} className={navLink}>Pricing</Link>
          <Link href={VERIFY} aria-current={current === "verify" ? "page" : undefined} className={`${navLink}${current === "verify" ? " font-semibold" : ""}`}>
            Verify a report
          </Link>
          <AccountMenu signedOut={<Link href={SIGN_IN} className={`${navLink} py-[9px] px-[16px] border border-rule rounded-control`}>Sign in</Link>} />
        </nav>
        <div className="flex md:hidden items-center gap-[4px]">
          {phoneSignIn && <AccountMenu signedOut={<Link href={SIGN_IN} className={`${navLink} text-[14px] py-[12px] px-[8px]`}>Sign in</Link>} />}
          <MobileMenu items={[{ label: "Pricing", href: PUBLIC_ROUTES.pricing }, { label: "Verify a report", href: VERIFY }]} />
        </div>
      </div>
    </header>
  );
}

export function SiteFooter({ tight = false }: { tight?: boolean }) {
  return (
    <footer data-testid="site-footer" className="border-t border-rule bg-paper">
      <div className={`max-w-[1360px] mx-auto flex flex-col md:flex-row md:flex-wrap md:justify-between md:items-center gap-[12px] md:gap-[16px] pt-[24px] px-[16px] pb-[32px] ${tight ? "md:py-[28px] md:px-[40px]" : "md:pt-[32px] md:px-[40px] md:pb-[48px]"}`}>
        <span className="font-bold text-[15px] leading-[normal]">Nutrivo</span>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-x-[12px] gap-y-[4px] md:flex md:flex-wrap md:gap-x-[24px] md:gap-y-[8px] text-[14px] leading-[normal]">
          {FOOTER_LINKS.map((l) => (
            <a key={l.label} href={l.href} className="text-na underline py-[8px] md:py-0 hover:text-accent-600 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2">
              {l.label}
            </a>
          ))}
        </nav>
        {/* Not in the design: the provider information must be reachable from every public footer (E-Commerce Directive
            Art. 5; founder, 30 Nov 2026, lib/public/company.ts). Its own line, under the links. */}
        <Link
          href={COMPANY_HREF}
          data-testid="company-link"
          className="md:basis-full font-mono text-[11px] leading-[normal] uppercase tracking-[0.08em] text-na underline hover:text-accent-600 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2"
        >
          {COMPANY_INFO.name} · Company information
        </Link>
      </div>
    </footer>
  );
}
