// incident 655: S-NV2-002's Artwork card once an extraction is done and the page's read has not caught up. Both states render
// (docs/20: every state), neither shows the previous version's card, and the error never promises this very file.
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { REFRESH_EVERY_MS, REFRESH_TRIES, ResultPending } from "./ArtworkUpload";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));
vi.mock("@/lib/supabase/client", () => ({ createClient: () => ({}) }));

describe("the Artwork card after an extraction, before its result is read back (incident 655)", () => {
  it("[incident 655] while the page's read catches up: a loading state naming the file just read, no card", () => {
    const html = renderToStaticMarkup(<ResultPending fileName="salmon-rice-12kg-v7.pdf" gaveUp={false} />);
    expect(html).toContain("Showing the result · salmon-rice-12kg-v7.pdf");
    expect(html).toContain("Its result appears here in a moment.");
    expect(html).not.toContain("data-artwork-card");
    expect(html).not.toMatch(/Complete/);
  });

  it("[incident 655] after every try: an error that says nothing is lost and offers to read the page again", () => {
    const html = renderToStaticMarkup(<ResultPending fileName="salmon-rice-12kg-v7.pdf" gaveUp onReadAgain={() => {}} />);
    expect(html).toContain("ARTWORK · NOT SHOWN");
    expect(html).toContain("The result could not be shown");
    expect(html).toContain("salmon-rice-12kg-v7.pdf was read, and nothing is lost or counted twice");
    // The page shows the product's newest artwork, which need not be this file (D01.must.4), so it never says it will.
    expect(html).toContain("shows the product&#x27;s current artwork");
    expect(html).not.toMatch(/shows (it|this file)/);
    expect(html).toMatch(/<button[^>]*>[^<]*Read the page again/);
    expect(html).not.toContain("data-artwork-card");
  });

  it("[incident 655] the wait is bounded: a handful of reads over about half a minute, then the error (docs/18)", () => {
    expect(REFRESH_TRIES).toBeGreaterThan(1);
    expect(REFRESH_TRIES * REFRESH_EVERY_MS).toBeLessThanOrEqual(60_000);
  });
});
