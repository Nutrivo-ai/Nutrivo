// T-219 · /admin/detectors (D-46, K02): the states of the detector queue rendered without a stack. The main path, the
// person's decisions and the links are end to end in tests/e2e/admin.spec.ts. Every row here is synthetic, not law.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { DetectorCandidate, LinkableDetector } from "@/lib/admin/reads";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));
vi.mock("../actions", () => ({ decideDetector: vi.fn() }));

const { DetectorQueue } = await import("./DetectorQueue");

const source = (language: string, storedOfficial = true) => ({
  title: "TEST synthetic act", celex: "TEST-T219", language, kind: "eurlex", retrievedAt: "2026-12-01T00:00:00Z", storedOfficial,
});
const read = { kind: "quantity_with_unit", params: { units: ["TESTg"] }, articleRef: "TEST Art. 1", excerpt: "TEST excerpt", verified: true, promptVersion: "detector_extraction.v1" };
const candidate = (over: Partial<DetectorCandidate> = {}): DetectorCandidate => ({
  id: "d1", detectorKey: "test_net_quantity", kind: "quantity_with_unit", params: { units: ["TESTg"] }, language: "sv", jurisdiction: "EU",
  articleRef: "TEST Art. 1(1)", excerpt: "TEST verbatim excerpt", createdAt: "2026-12-15T00:00:00Z", source: source("sv"),
  first: read, second: { ...read, promptVersion: "detector_extraction_secondary.v1" }, acceptedAlready: false, ...over,
});
const render = (candidates: DetectorCandidate[], accepted: LinkableDetector[] = []) =>
  renderToStaticMarkup(<DetectorQueue candidates={candidates} accepted={accepted} initial={null} />);

describe("[T-219] /admin/detectors states", () => {
  it("empty: says nothing is waiting and nothing is accepted without a person", () => {
    const html = render([]);
    expect(html).toContain("No detector is waiting for acceptance");
    expect(html).toContain("Nothing is accepted without a person");
    expect(html).toContain("No detector is accepted yet");
    expect(html).not.toContain("data-detector-detail");
  });

  it("[K02.main] loaded: the candidate's source, article reference, verbatim excerpt and both keys' reads", () => {
    const html = render([candidate()]);
    expect(html).toContain('data-detector-detail="d1"');
    expect(html).toContain("TEST verbatim excerpt");
    expect(html).toContain("TEST synthetic act, TEST Art. 1(1)");
    expect(html).toContain("First key (K01)");
    expect(html).toContain("Second key (K02)");
    expect(html).toContain("detector_extraction_secondary.v1");
    expect(html).toMatch(/<button[^>]*>ACCEPT<\/button>/);
    expect(html).not.toMatch(/<button[^>]*disabled=""[^>]*>ACCEPT/);
  });

  it("[K02.must.1] offers no Accept for a detector whose source is not its language's stored official text", () => {
    for (const c of [candidate({ source: source("en") }), candidate({ source: source("sv", false) }), candidate({ acceptedAlready: true })]) {
      const html = render([c]);
      expect(html).toContain("data-detector-blocked");
      expect(html).toMatch(/<button[^>]*disabled=""[^>]*>ACCEPT<\/button>/);
    }
  });

  it("lists the accepted detectors with the languages they serve", () => {
    const html = render([], [{ detectorKey: "test_lot", kind: "presence_of_code", languages: ["sv", null] }]);
    expect(html).toContain('data-accepted-detector="test_lot"');
    expect(html).toContain("SV, ANY");
  });
});

describe("[T-1154] /admin/detectors shows the node a detector is decided for", () => {
  it("[T-1154] the card and the list name the node", () => {
    const html = render([candidate({ jurisdiction: "CH-CH" })]);
    expect(html).toContain('data-node="CH-CH"');
    expect(html.replace(/<[^>]+>/g, "")).toContain("Accepted forCH-CH, and only panels of its own tree");
  });
});
