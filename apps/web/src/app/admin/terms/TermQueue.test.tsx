// T-233 · /admin/terms (S-NV2-029, K03): a term card says what its entry designates, so two entries printing the same
// string in one language (the Finnish 767/2009's two milk replacer designations, docs/12) are told apart. Rendered
// without a stack; the person's decisions are end to end in tests/e2e/admin.spec.ts. Every string is synthetic, not law.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { TermCandidate } from "@/lib/admin/reads";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {}, push: () => {} }) }));
vi.mock("../actions", () => ({ decideTerm: vi.fn() }));

const { TermQueue } = await import("./TermQueue");

const source = (language: string) => ({
  title: "TEST synthetic act", celex: "TEST-T233", language, kind: "eurlex", retrievedAt: "2026-12-01T00:00:00Z", storedOfficial: true,
});
const term = (over: Partial<TermCandidate>): TermCandidate => ({
  id: "t1", termKey: "complete_milk_replacer_feed", language: "fi", jurisdiction: "EU", term: "TEST juottorehu", kind: "prescribed_designation",
  articleRef: "TEST Art. 15(a)", rulesetVersion: null, createdAt: "2026-12-15T00:00:00Z", source: source("fi"),
  englishReference: "TEST complete milk replacer",
  evidence: {
    unitLabel: "Art. 15", passage: "TEST a) rehun tyyppi: TEST juottorehu", locatedBy: "extraction", replaces: null,
    conditionRequired: false, languageRequired: false, replacedTerm: null, condition: null, languageNamed: null,
  },
  ...over,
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

describe("[T-317] /admin/terms: each card shows the term in its evidence", () => {
  it("[K03.main] [T-317] list entries are plain links that write nothing, and Hold is a link to the next entry", () => {
    const html = renderToStaticMarkup(<TermQueue terms={twins} rules={[]} initial="t1" />);
    // The entry on show is not a control; the other is a link to ?entry=<id>, and no list entry is a button.
    expect(html).toMatch(/<div aria-current="true" data-term-id="t1"/);
    expect(html).toMatch(/<a data-term-id="t2"[^>]*href="\/admin\/terms\?entry=t2">/);
    expect(html).not.toMatch(/<button[^>]*data-term-id/);
    expect(html).toMatch(/<a data-hold="true"[^>]*href="\/admin\/terms\?entry=t2">HOLD FOR REVIEW<\/a>/);
  });

  it("[K03.must.1] [T-317] the excerpt is in the term's own language, with the printed term marked and an exact match", () => {
    const html = renderToStaticMarkup(<TermQueue terms={twins} rules={[]} initial="t1" />);
    expect(html).toMatch(/<blockquote lang="fi" data-excerpt="true"[^>]*><span>TEST a\) rehun tyyppi: <\/span><mark[^>]*>TEST juottorehu<\/mark><\/blockquote>/);
    expect(text(html)).toContain("Excerpt · Art. 15 · Finnish text");
    expect(text(html)).toContain("Exact match in excerptYes");
    expect(html).not.toContain('data-fact="Condition printed"');            // not a linked term
    expect(html).toMatch(/<button[^>]*>ACCEPT<\/button>/);
    expect(html).not.toMatch(/<button[^>]*disabled=""[^>]*>ACCEPT<\/button>/);
  });

  it("[K03.main] [T-317] Accept is disabled for a term with no located evidence, which can only be rejected", () => {
    const html = renderToStaticMarkup(<TermQueue terms={[term({ id: "t5", evidence: null })]} rules={[]} initial="t5" />);
    expect(html).toContain('data-evidence="missing"');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>ACCEPT<\/button>/);
    expect(html).not.toMatch(/<button[^>]*disabled=""[^>]*>REJECT<\/button>/);
  });

  it("[T-317] a linked term says whether its condition is printed, or that the backfill did not record it", () => {
    const linkedTerm = (over: Partial<NonNullable<TermCandidate["evidence"]>>) =>
      term({
        id: "t6", termKey: "protein_pet_food", term: "TEST valkuainen",
        evidence: {
          unitLabel: "Annex II", passage: "TEST raakavalkuainen: TEST valkuainen lemmikkieläinten ruuan osalta",
          locatedBy: "extraction", replaces: "crude_protein", conditionRequired: true, languageRequired: false,
          replacedTerm: "TEST raakavalkuainen", condition: "lemmikkieläinten ruuan osalta", languageNamed: null, ...over,
        },
      });
    const read = text(renderToStaticMarkup(<TermQueue terms={[linkedTerm({})]} rules={[]} initial="t6" />));
    expect(read).toContain("Condition printedYes: lemmikkieläinten ruuan osalta");
    expect(read).toContain("ReplacesTEST raakavalkuainen (crude_protein)");
    const backfilled = text(renderToStaticMarkup(
      <TermQueue terms={[linkedTerm({ locatedBy: "backfill", condition: null, replacedTerm: null })]} rules={[]} initial="t6" />,
    ));
    expect(backfilled).toContain("Condition printedNot recorded (located without a model); check it in the passage above");
    expect(backfilled).toContain("ReplacesNot recorded (crude_protein)");
  });
});

describe("[T-317] evidence helpers", () => {
  it("[T-317] exact match is letter for letter and whole words; the highlight falls back to whitespace", async () => {
    const { exactMatch, highlight } = await import("@/lib/admin/evidence");
    expect(exactMatch("TEST ‘täysrehu’ tai", "täysrehu")).toBe(true);
    expect(exactMatch("TEST täysrehut", "täysrehu")).toBe(false);         // part of a word
    expect(exactMatch("TEST Täysrehu", "täysrehu")).toBe(false);          // case is never folded
    expect(exactMatch("TEST complete  feed", "complete feed")).toBe(false);
    expect(highlight("TEST complete  feed.", "complete feed")).toEqual([
      { text: "TEST ", mark: false }, { text: "complete  feed", mark: true }, { text: ".", mark: false }]);
    expect(highlight("TEST nothing", "absent")).toEqual([{ text: "TEST nothing", mark: false }]);
  });

  it("[K03.main] [T-317] a backfilled linked term shows its whole unit, line by line, with every printing of the term marked", () => {
    const unit = "TEST 4. muu kohta\nTEST 5. raakavalkuainen: TEST valkuainen lemmikkieläinten ruuan osalta\nTEST 6. TEST valkuainen";
    const html = renderToStaticMarkup(
      <TermQueue
        terms={[term({ id: "t7", termKey: "protein_pet_food", term: "TEST valkuainen", evidence: {
          unitLabel: "Annex II", passage: unit, locatedBy: "backfill", replaces: "crude_protein", conditionRequired: true,
          languageRequired: false, replacedTerm: null, condition: null, languageNamed: null } })]}
        rules={[]}
        initial="t7"
      />,
    );
    expect(html).toMatch(/<blockquote lang="fi" data-excerpt="true" class="[^"]*whitespace-pre-line[^"]*">/);
    expect(html).toContain('data-evidence="backfill"');
    expect((html.match(/<mark[^>]*>TEST valkuainen<\/mark>/g) ?? []).length).toBe(2);
    expect(text(html)).toContain("Condition printedNot recorded (located without a model); check it in the passage above");
  });
});

describe("[T-1154] /admin/terms shows the node an entry is decided for", () => {
  it("[T-1154] the card and the list name the node, separately from the source", () => {
    const html = renderToStaticMarkup(<TermQueue terms={[term({ jurisdiction: "CH-CH", source: source("fi") })]} rules={[]} initial="t1" />);
    expect(html).toContain('data-node="CH-CH"');
    expect(text(html)).toContain("Accepted forCH-CH, and only panels of its own tree");
    expect(text(html)).toContain("TEST synthetic act");
  });
});
