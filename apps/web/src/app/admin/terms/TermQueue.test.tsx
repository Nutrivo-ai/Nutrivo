// T-233 · /admin/terms (S-NV2-029, K03): a term card says what its entry designates, so two entries printing the same
// string in one language (the Finnish 767/2009's two milk replacer designations, docs/12) are told apart. Rendered
// without a stack; the person's decisions are end to end in tests/e2e/admin.spec.ts. Every string is synthetic, not law.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { TermCandidate } from "@/lib/admin/reads";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));
vi.mock("../actions", () => ({ decideTerm: vi.fn() }));

const { TermQueue } = await import("./TermQueue");

const source = (language: string) => ({
  title: "TEST synthetic act", celex: "TEST-T233", language, kind: "eurlex", retrievedAt: "2026-12-01T00:00:00Z", storedOfficial: true,
});
const term = (over: Partial<TermCandidate>): TermCandidate => ({
  id: "t1", termKey: "complete_milk_replacer_feed", language: "fi", term: "TEST juottorehu", kind: "prescribed_designation",
  articleRef: "TEST Art. 15(a)", rulesetVersion: null, createdAt: "2026-12-15T00:00:00Z", source: source("fi"),
  englishReference: "TEST complete milk replacer", ...over,
});
const twins = [
  term({ id: "t1" }),
  term({ id: "t2", termKey: "complementary_milk_replacer_feed", englishReference: "TEST complementary milk replacer" }),
];
const text = (html: string) => html.replace(/<[^>]+>/g, "").replace(/&#x27;/g, "'");

describe("[T-233] /admin/terms cards", () => {
  it("[K03.main] Term register: each card says what its entry designates, and identical wordings are told apart", () => {
    const first = renderToStaticMarkup(<TermQueue terms={twins} rules={[]} initial="t1" />);
    // Both list items carry their own designation, not only the shared string.
    expect(first).toContain('data-designates="complete_milk_replacer_feed"');
    expect(first).toContain('data-designates="complementary_milk_replacer_feed"');
    expect(text(first)).toContain("Designates: Complete milk replacer feed (complete_milk_replacer_feed)");
    expect(text(first)).toContain("The Finnish text prints the same wording for complementary_milk_replacer_feed (complementary milk replacer feed)");
    const second = renderToStaticMarkup(<TermQueue terms={twins} rules={[]} initial="t2" />);
    expect(text(second)).toContain("Designates: Complementary milk replacer feed (complementary_milk_replacer_feed)");
    expect(text(second)).toContain("same wording for complete_milk_replacer_feed (complete milk replacer feed)");
    // A wording no other entry of the language prints gets no note.
    const alone = renderToStaticMarkup(<TermQueue terms={[term({ id: "t3", termKey: "complete_feed", term: "TEST täysrehu" })]} rules={[]} initial={null} />);
    expect(alone).not.toContain("data-same-wording");
  });

  it("[K03.must.1] Never derived from an English row or translated (BE-11): the designation is the stored key, never the English row", () => {
    const html = renderToStaticMarkup(<TermQueue terms={[term({ id: "t1", englishReference: "TEST english words" })]} rules={[]} initial="t1" />);
    // The heading is the Finnish string; the English row stays in its reference-only fact and is not the designation.
    expect(text(html)).toContain("Designates: Complete milk replacer feed");
    expect(text(html)).not.toContain("Designates: TEST english words");
    expect(html).toMatch(/<h2 lang="fi"[^>]*>TEST juottorehu<\/h2>/);
    // An entry from another language's text still cannot be accepted, with BE-11 carrying its tooltip.
    const derived = renderToStaticMarkup(<TermQueue terms={[term({ id: "t9", source: source("en") })]} rules={[]} initial="t9" />);
    expect(derived).toContain('data-be11="refused"');
    expect(derived).toMatch(/<abbr[^>]*data-code="BE-11"[^>]*data-tip="BE-11 · [^"]+"[^>]*>BE-11<\/abbr>/);
    expect(derived).toMatch(/<button[^>]*disabled=""[^>]*>ACCEPT<\/button>/);
  });
});
