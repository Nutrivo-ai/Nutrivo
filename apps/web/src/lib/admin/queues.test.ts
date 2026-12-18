// T-233 · admin review queues at scale (staging QA 17 Dec 2026, items 4 and 8): paging and filters of the rule queue,
// what a term entry designates, the draft ID and gap example defaults, and the code tooltips. Pure, no stack.
import { describe, expect, it } from "vitest";
import { CODES, splitCodes } from "./codes";
import { NO_FILTER, QUEUE_PAGE_SIZE, checkedShape, contradictionText, extraction, staleUnsuperseded, defaultDraftId, designation, gapExample, matchesFilter, pageOfCandidate, queuePage, sameWording, type Queued } from "./model";

const queue: Queued[] = Array.from({ length: 101 }, (_, i) => ({
  id: `c${i}`,
  ruleKey: i % 10 === 0 ? `TEST.T233.LABEL.${i}` : `TEST.T233.OTHER.${i}`,
  decision: i % 2 ? "pending" : "needs_review",
  agree: i % 3 === 0 ? true : i % 3 === 1 ? false : null,
  supersededBy: i === 7 ? "c8" : null,
}));

describe("[T-233] rule queue: 25 cards a page, filtered by rule key, status and agreement", () => {
  it("pages 101 candidates into 25, 25, 25, 25 and 1, and clamps a page out of range", () => {
    expect(QUEUE_PAGE_SIZE).toBe(25);
    const first = queuePage(queue, NO_FILTER, 1);
    expect(first).toMatchObject({ page: 1, pages: 5, from: 1, to: 25, total: 101 });
    expect(first.items.map((c) => c.id)).toEqual(queue.slice(0, 25).map((c) => c.id));
    expect(queuePage(queue, NO_FILTER, 5)).toMatchObject({ page: 5, from: 101, to: 101 });
    expect(queuePage(queue, NO_FILTER, 99).page).toBe(5);
    expect(queuePage(queue, NO_FILTER, 0).page).toBe(1);
    expect(queuePage([], NO_FILTER, 1)).toMatchObject({ items: [], page: 1, pages: 1, from: 0, to: 0, total: 0 });
  });

  it("filters by rule key (contains, any case), status and agreement, together", () => {
    expect(queuePage(queue, { ...NO_FILTER, key: "t233.label" }, 1).total).toBe(11);
    expect(queue.filter((c) => matchesFilter(c, { ...NO_FILTER, agreement: "agree" })).every((c) => c.agree === true)).toBe(true);
    expect(queue.filter((c) => matchesFilter(c, { ...NO_FILTER, agreement: "disagree" })).every((c) => c.agree === false)).toBe(true);
    expect(queue.filter((c) => matchesFilter(c, { ...NO_FILTER, agreement: "second_pending" })).every((c) => c.agree === null)).toBe(true);
    // A superseded candidate is its own status, not Pending.
    expect(queue.filter((c) => matchesFilter(c, { ...NO_FILTER, status: "superseded" })).map((c) => c.id)).toEqual(["c7"]);
    expect(queue.filter((c) => matchesFilter(c, { ...NO_FILTER, status: "pending" })).map((c) => c.id)).not.toContain("c7");
    const both = queue.filter((c) => matchesFilter(c, { key: "LABEL", status: "needs_review", agreement: "agree" }));
    expect(both.map((c) => c.id)).toEqual(["c0", "c30", "c60", "c90"]);
  });

  it("finds the page a #c-<id> link points at, or null when the filter hides it", () => {
    expect(pageOfCandidate(queue, NO_FILTER, "c0")).toBe(1);
    expect(pageOfCandidate(queue, NO_FILTER, "c26")).toBe(2);
    expect(pageOfCandidate(queue, NO_FILTER, "c100")).toBe(5);
    expect(pageOfCandidate(queue, { ...NO_FILTER, key: "LABEL" }, "c26")).toBeNull();
  });
});

describe("[T-233] term entries: what each designates, from its stored key", () => {
  it("spells the key out, and tells two keys printing one Finnish string apart", () => {
    expect(designation("complete_milk_replacer_feed")).toBe("Complete milk replacer feed");
    expect(designation("complementary_milk_replacer_feed")).toBe("Complementary milk replacer feed");
    // Synthetic strings, not law: two keys print the same string in one language, a third in another language does not count.
    const twins = sameWording([
      { id: "a", termKey: "complete_milk_replacer_feed", language: "fi", term: "TEST sama" },
      { id: "b", termKey: "complementary_milk_replacer_feed", language: "fi", term: "TEST Sama " },
      { id: "c", termKey: "complete_feed", language: "sv", term: "TEST sama" },
    ]);
    expect(twins.get("a")).toEqual(["complementary_milk_replacer_feed"]);
    expect(twins.get("b")).toEqual(["complete_milk_replacer_feed"]);
    expect(twins.has("c")).toBe(false);
  });
});

describe("[T-233] Coverage and release defaults", () => {
  it("defaults the draft ID to the current month (UTC), taking the next free letter", () => {
    const now = new Date("2026-12-18T10:00:00Z");
    expect(defaultDraftId(now, [])).toBe("2026.12-a");
    expect(defaultDraftId(now, ["2026.11-a", "2026.12-a", "2026.12-b"])).toBe("2026.12-c");
    expect(defaultDraftId(new Date("2027-01-01T00:30:00Z"), ["2026.12-a"])).toBe("2027.01-a");
    expect(defaultDraftId(now, [])).toMatch(/^[0-9]{4}\.[0-9]{2}-[a-z0-9]+$/);
  });

  it("names the Open a gap example after the chosen node and domain, as the seed names gaps", () => {
    expect(gapExample("EU-AT", "type_geometry")).toBe("GAP-EU-AT-TYPE_GEOMETRY");
    expect(gapExample("EU-SE", "mandatory_particulars")).toBe("GAP-EU-SE-MANDATORY_PARTICULARS");
  });
});

describe("[T-233] internal codes carry a one-line tooltip", () => {
  it("knows every code the admin screens print, each in one line", () => {
    for (const code of ["K01", "K02", "K03", "K04", "K05", "BE-09", "BE-10", "BE-11", "D-31", "D-45", "D-46", "data_missing", "not_detected", "not_encoded"]) {
      expect(CODES[code], code).toMatch(new RegExp(`^${code} · .+`));
      expect(CODES[code]).not.toContain("\n");
    }
  });

  it("splits text into its plain parts and codes, and leaves the text as it was", () => {
    const text = "Content operations · K01–K02 (D-31, data_missing; BE-100 is not a code)";
    const parts = splitCodes(text);
    expect(parts.map((p) => p.text).join("")).toBe(text);
    expect(parts.filter((p) => p.code).map((p) => p.text)).toEqual(["K01", "K02", "D-31", "data_missing"]);
    // Only the table's own keys: inherited names are plain text.
    expect(splitCodes("constructor toString").every((p) => !p.code)).toBe(true);
  });
});

describe("[T-231] contradictions and stale rows, as the rule queue reads them", () => {
  it("reads a stored value's contradictions and whether the check ran", () => {
    const base = { verified: false, extraction: { found: true, article_ref: "TEST Art. 1", excerpt: "TEST", params: { wordings: ["TEST"] } } };
    const read = extraction({ ...base, contradictions: [{ field: "params.wordings", wording: "TEST w", filed_under: "wordings", reason: "conditional_wording_filed_as_prescribed" }] })!;
    expect(read.checked).toBe(true);
    expect(read.contradictions).toEqual([{ field: "params.wordings", wording: "TEST w", filedUnder: "wordings", reason: "conditional_wording_filed_as_prescribed" }]);
    expect(extraction({ ...base, contradictions: [] })!.checked).toBe(true);
    expect(extraction(base)!).toMatchObject({ checked: false, contradictions: [] });
  });

  it("says each reason in plain words", () => {
    const c = (reason: string, filedUnder = "dog") => contradictionText({ field: "f", wording: "TEST w", filedUnder, reason });
    expect(c("excludes_species")).toBe("Excludes dogs: 'TEST w' is filed under dog");
    expect(c("species_not_named", "cat")).toBe("Does not name cats: 'TEST w' is filed under cat");
    expect(c("species_not_checkable")).toMatch(/^Not checkable: 'TEST w' is filed under dog/);
    expect(c("conditional_wording_filed_as_prescribed", "wordings")).toMatch(/^Conditional wording filed as prescribed: 'TEST w'/);
    expect(c("alternative_replaces_nothing", "alternatives")).toBe("Replaces nothing: the alternative 'TEST w' stands for no designation");
    expect(c("replaces_unknown_designation", "alternatives")).toMatch(/^Replaces an unknown designation: 'TEST w'/);
    expect(c("some_new_reason")).toBe("some_new_reason: 'TEST w' is filed under dog");
  });

  it("knows the shape from the rule, else from the closed params schema", () => {
    expect(checkedShape("threshold", { wordings: [] })).toBe("threshold");
    expect(checkedShape(null, { wordings: [], alternatives: [] })).toBe("prescribed_wording");
    expect(checkedShape(null, { check: "authorised_for_species", species_wordings: {} })).toBe("additive_condition");
    expect(checkedShape(null, { value: 1 })).toBeNull();
    expect(checkedShape(null, null)).toBeNull();
  });

  it("marks a checked shape stored before the check, unless a newer row supersedes it", () => {
    const first = extraction({ verified: true, extraction: { found: true, article_ref: "A", excerpt: "E", params: { wordings: ["TEST"] } } });
    expect(staleUnsuperseded({ first, supersededBy: null, shape: "prescribed_wording" })).toBe(true);
    expect(staleUnsuperseded({ first, supersededBy: "newer", shape: "prescribed_wording" })).toBe(false);
    expect(staleUnsuperseded({ first, supersededBy: null, shape: "threshold" })).toBe(false);
    const checked = extraction({ verified: true, contradictions: [], extraction: { found: true, article_ref: "A", excerpt: "E", params: { wordings: ["TEST"] } } });
    expect(staleUnsuperseded({ first: checked, supersededBy: null, shape: "prescribed_wording" })).toBe(false);
    expect(staleUnsuperseded({ first: null, supersededBy: null, shape: "prescribed_wording" })).toBe(false);
  });
});
