// T-233 · /admin/rules: the rule queue renders one page of 25 cards with its filters and pager, never all ~100 at
// once (staging QA 17 Dec 2026, item 4: 101 cards, about 18.5k DOM nodes). Rendered without a stack; paging and
// filtering in a browser are end to end in tests/e2e/admin.spec.ts. Every row is synthetic, not law.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { RuleCandidate } from "@/lib/admin/reads";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));
vi.mock("../actions", () => ({ acceptCandidate: vi.fn(), rejectCandidate: vi.fn() }));

const { RuleQueue } = await import("./RuleQueue");

const x = { verified: true, found: true, articleRef: "TEST Art. 1", excerpt: "TEST excerpt", params: { value: 1 }, acceptable: true };
const candidates: RuleCandidate[] = Array.from({ length: 101 }, (_, i) => ({
  id: `c${i}`, ruleKey: `TEST.T233.${i}`, article: "TEST Art. 1", decision: "needs_review", agree: true, createdAt: "2026-12-15T00:00:00Z",
  source: { title: "TEST act", celex: "TEST", language: "fi", kind: "eurlex", retrievedAt: null, storedOfficial: true },
  first: x, second: x, existingRule: null, supersededBy: null,
}));
const render = (list: RuleCandidate[]) =>
  renderToStaticMarkup(<RuleQueue candidates={list} nodes={[]} terms={[]} detectors={[]} rules={[]} fixtures={[]} />);

describe("[T-233] /admin/rules at scale", () => {
  it("renders the first 25 of 101 candidates, the filters, the count and the pager", () => {
    const html = render(candidates);
    expect(html.match(/data-candidate="/g)).toHaveLength(25);
    expect(html).toContain('data-candidate="c24"');
    expect(html).not.toContain('data-candidate="c25"');
    expect(html).toContain("Showing 1–25 of 101 candidates.");
    expect(html).toContain('aria-label="Filter the rule queue"');
    for (const name of ["Rule key contains", "Status", "Agreement"]) expect(html).toContain(name);
    expect(html).toContain("Page 1 of 5");
    const previous = html.slice(html.indexOf('data-region="queue-pages"'), html.indexOf("Previous page"));
    expect(previous.slice(previous.lastIndexOf("<button"))).toContain('disabled=""');
    const next = html.slice(html.indexOf("Page 1 of 5"), html.indexOf("Next page"));
    expect(next.slice(next.lastIndexOf("<button"))).not.toContain('disabled=""');
    // The K01 and K02 columns carry their tooltips.
    expect(html).toMatch(/data-code="K01"[^>]*data-tip="K01 · Extract rule candidates/);
  });

  it("shows no pager for one page, and the empty state with no filters for an empty queue", () => {
    const one = render(candidates.slice(0, 3));
    expect(one.match(/data-candidate="/g)).toHaveLength(3);
    expect(one).not.toContain("Rule queue pages");
    const none = render([]);
    expect(none).toContain("No rule candidate is waiting");
    expect(none).not.toContain("Filter the rule queue");
  });
});
