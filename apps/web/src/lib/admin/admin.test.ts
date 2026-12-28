import { describe, expect, it } from "vitest";
import type { Json } from "@/lib/database.types";
import { extraction, fixtureRunLine, fixtureSummary, releaseBlockers, supersededBy, textKey, type CandidateLink, type DraftMember } from "./model";
import { DEFAULT_MIN_CONFIDENCE, currentLinks, detectorBlocked, hasLinks, isStaff, judgementFromForm, linkKind, linksFromForm, refusal, staffMfa } from "./staff";

describe("/admin staff check (T-205)", () => {
  it("is staff only when app_metadata.nutrivo_staff is exactly true", () => {
    expect(isStaff({ app_metadata: { nutrivo_staff: true } })).toBe(true);
    for (const v of [false, "true", 1, null, undefined]) expect(isStaff({ app_metadata: { nutrivo_staff: v } })).toBe(false);
    expect(isStaff({ app_metadata: {} })).toBe(false);
    expect(isStaff(null)).toBe(false);
    // user_metadata is the person's own to edit, so it never counts.
    expect(isStaff({ app_metadata: {}, user_metadata: { nutrivo_staff: true } } as never)).toBe(false);
  });
});

describe("staff work at aal2 only (#35 Q6)", () => {
  it("challenges a staff session at aal1 with a factor, enrols one without, and lets aal2 through", () => {
    expect(staffMfa({ currentLevel: "aal1", nextLevel: "aal2" })).toBe("challenge");
    expect(staffMfa({ currentLevel: "aal1", nextLevel: "aal1" })).toBe("enrol");
    expect(staffMfa({ currentLevel: null, nextLevel: null })).toBe("enrol");
    expect(staffMfa({ currentLevel: "aal2", nextLevel: "aal2" })).toBe("ok");
  });
});

describe("staff RPC refusals", () => {
  it("shows a deliberate refusal with the database's reason", () => {
    expect(refusal({ code: "P0039", message: "K05: no fixture run recorded for draft 2026.11-a" })).toEqual({
      kind: "refused",
      message: "Refused by the release gate (K05): K05: no fixture run recorded for draft 2026.11-a",
    });
    expect(refusal({ code: "P0010", message: "BE-10: EU-SE composition is complete only when …" }).kind).toBe("refused");
    expect(refusal({ code: "22023", message: "BE-11: a pl term is accepted only from the stored official pl text" }).message).toContain("BE-11");
  });
  it("maps 42501 to no-permission and hides anything unexpected", () => {
    expect(refusal({ code: "42501", message: "staff only" }).kind).toBe("no-permission");
    const other = refusal({ code: "XX000", message: "internal detail" });
    expect(other.kind).toBe("error");
    expect(other.message).not.toContain("internal detail");
  });
});

describe("extractions", () => {
  it("is acceptable only as a verified finding with params, article and excerpt", () => {
    const ok = { verified: true, extraction: { found: true, article_ref: "Art. 1(1)", excerpt: "TEST", params: { a: 1 } } };
    expect(extraction(ok)?.acceptable).toBe(true);
    expect(extraction({ ...ok, verified: false })?.acceptable).toBe(false);
    expect(extraction({ verified: true, extraction: { ...ok.extraction, params: [1] } })?.acceptable).toBe(false);
    expect(extraction({ verified: true, extraction: { ...ok.extraction, excerpt: "" } })?.acceptable).toBe(false);
    expect(extraction(null)).toBeNull();
  });
});

describe("release blockers", () => {
  const member = (outcomes: string[]): DraftMember => ({
    ruleKey: "TEST.T205.A", version: 1, title: "t", domain: "composition", nodeId: "EU", fixtureOutcomes: outcomes, fixtures: outcomes.length,
  });
  it("names every reason the release gate will refuse", () => {
    expect(releaseBlockers({ members: [], latestRun: null, fixturesExpected: 0 })).toEqual([
      "The draft has no member rules, so no fixture can pass.",
      "No fixture run is recorded for this draft. The fixture runner records it (T-206).",
    ]);
    expect(releaseBlockers({ members: [member(["passed"])], latestRun: null, fixturesExpected: 1 })[0]).toContain("TEST.T205.A v1");
    const run = { id: "r", passed: true, ruleFixturesRan: 2, runner: "x", ranAt: "2026-10-26T00:00:00Z" };
    expect(releaseBlockers({ members: [member(["failed", "passed", "withheld"])], latestRun: run, fixturesExpected: 3 })).toEqual([
      "The latest fixture run judged 2 of 3 fixtures.",
    ]);
    expect(releaseBlockers({ members: [member(["failed", "passed", "withheld"])], latestRun: { ...run, ruleFixturesRan: 3 }, fixturesExpected: 3 })).toEqual([]);
  });
});

// T-211 · D-31: term links, as the /admin/rules forms build them for app.accept_candidate and app.relink_rule.
function form(entries: [string, string][]) {
  const f = new FormData();
  for (const [k, v] of entries) f.append(k, v);
  return f;
}

describe("[T-211] term links per rule shape (D-31)", () => {
  it("offers detection terms, wording terms or nothing, by shape", () => {
    expect(["mandatory_particular", "threshold", "character_height"].map(linkKind)).toEqual(["detect", "detect", "detect"]);
    expect(linkKind("prescribed_wording")).toBe("wording");
    expect([linkKind("additive_condition"), linkKind("claim_judgement"), linkKind(null)]).toEqual(["none", "none", "none"]);
  });

  it("builds detect links, with a scope only when it is not the default", () => {
    expect(linksFromForm("mandatory_particular", form([["link_detect", "a"], ["link_detect", "b"], ["link_scope", "each_panel_in_node_language"]])))
      .toEqual({ ok: true, links: { detect: { term_keys: ["a", "b"] } } });
    expect(linksFromForm("mandatory_particular", form([["link_detect", "a"], ["link_scope", "any_panel"]])))
      .toEqual({ ok: true, links: { detect: { term_keys: ["a"] }, scope: "any_panel" } });
    // threshold and character_height take no scope.
    expect(linksFromForm("threshold", form([["link_detect", "a"], ["link_scope", "any_panel"]])))
      .toEqual({ ok: true, links: { detect: { term_keys: ["a"] } } });
  });

  it("builds wording links; the prescribed term is never also an alternative", () => {
    expect(linksFromForm("prescribed_wording", form([["link_term_key", "p"], ["link_alternatives", "q"], ["link_alternatives", "p"], ["link_match", "exact"]])))
      .toEqual({ ok: true, links: { term_key: "p", alternative_term_keys: ["q"], match: "exact" } });
    expect(linksFromForm("prescribed_wording", form([["link_term_key", "p"], ["link_match", "case_folded"]])))
      .toEqual({ ok: true, links: { term_key: "p" } });
  });

  it("sends no links when no term is chosen (the rule stays withheld), and refuses alternatives without the term", () => {
    expect(linksFromForm("mandatory_particular", form([["link_scope", "any_panel"]]))).toEqual({ ok: true, links: null });
    expect(linksFromForm("prescribed_wording", form([["link_match", "exact"]]))).toEqual({ ok: true, links: null });
    expect(linksFromForm("additive_condition", form([["link_detect", "a"]]))).toEqual({ ok: true, links: null });
    const refused = linksFromForm("prescribed_wording", form([["link_alternatives", "q"]]));
    expect(refused.ok).toBe(false);
  });

  it("reads a stored version's links back, ignoring the extraction's own params", () => {
    const params = { particular: "x", conditions: [], wordings: ["w"], alternatives: ["source text"], detect: { term_keys: ["a"] }, scope: "any_panel" };
    expect(currentLinks(params)).toEqual({ detect: ["a"], detectors: [], scope: "any_panel", termKey: null, alternatives: [], match: null });
    expect(hasLinks(params)).toBe(true);
    expect(hasLinks({ wordings: ["w"], alternatives: ["source text"] })).toBe(false);
    expect(currentLinks(null)).toEqual({ detect: [], detectors: [], scope: null, termKey: null, alternatives: [], match: null });
  });

  it("shows P0048 as a refusal with the database's reason", () => {
    expect(refusal({ code: "P0048", message: "D-31: EU-FI mandatory_particulars is complete only when ..." }).kind).toBe("refused");
    expect(refusal({ code: "P0048", message: "x" }).message).toBe("Refused: a linked term lacks one of the node's languages (D-31): x");
  });
});

// T-219 · D-46: structured detectors, decided in /admin/detectors and linked by the person in /admin/rules.
describe("[T-219] detector links and decisions (D-46)", () => {
  it("[K02.must.1] links detectors only on a mandatory_particular, and only those the person chose", () => {
    expect(linksFromForm("mandatory_particular", form([["link_detector", "net_quantity"], ["link_detector", "net_quantity"]])))
      .toEqual({ ok: true, links: { detect: { detector_keys: ["net_quantity"] } } });
    expect(linksFromForm("mandatory_particular", form([["link_detect", "a"], ["link_detector", "d"], ["link_scope", "any_panel"]])))
      .toEqual({ ok: true, links: { detect: { term_keys: ["a"], detector_keys: ["d"] }, scope: "any_panel" } });
    // A threshold or character_height never links a detector (private.check_term_links refuses it too).
    expect(linksFromForm("threshold", form([["link_detector", "d"]]))).toEqual({ ok: true, links: null });
    expect(linksFromForm("threshold", form([["link_detect", "a"], ["link_detector", "d"]])))
      .toEqual({ ok: true, links: { detect: { term_keys: ["a"] } } });
    // Nothing chosen: no links, and the rule stays withheld.
    expect(linksFromForm("mandatory_particular", form([]))).toEqual({ ok: true, links: null });
  });

  it("reads a stored version's detector links back", () => {
    const c = currentLinks({ particular: "x", detect: { detector_keys: ["lot_code"] } });
    expect(c.detectors).toEqual(["lot_code"]);
    expect(c.detect).toEqual([]);
    expect(hasLinks({ detect: { detector_keys: ["lot_code"] } })).toBe(true);
  });

  it("[K02.must.1] offers Accept only for a detector from a stored official text in its own language, once per key and language", () => {
    const stored = (language: string | null) => ({ storedOfficial: true, language });
    expect(detectorBlocked({ language: "sv", source: stored("sv"), acceptedAlready: false })).toBeNull();
    expect(detectorBlocked({ language: null, source: stored("en"), acceptedAlready: false })).toBeNull();
    expect(detectorBlocked({ language: "sv", source: stored("en"), acceptedAlready: false })).toContain("BE-11");
    expect(detectorBlocked({ language: null, source: { storedOfficial: false, language: "en" }, acceptedAlready: false })).toContain("not a stored official text");
    expect(detectorBlocked({ language: "sv", source: null, acceptedAlready: false })).toContain("not a stored official text");
    expect(detectorBlocked({ language: "sv", source: stored("sv"), acceptedAlready: true })).toContain("already accepted");
  });

  it("shows P0054 as a refusal with the database's reason", () => {
    expect(refusal({ code: "P0054", message: "x" })).toEqual({ kind: "refused", message: "Refused: a linked detector lacks one of the node's languages (D-46): x" });
  });
});

describe("a proposed fixture, as the accepting person reads it (incident 360)", () => {
  const node = { id: "EU-SE", languages: ["sv"], region: "EU" };
  it("gives the panel's language, the printed text verbatim and the market", () => {
    const s = fixtureSummary(
      { panel: { index: 0, language: "sv", status: "extracted", text_objects: [{ text: "Testparti", x_height_mm: 1.2 }] }, node, classification: { species: "dog" }, product: { format: null } },
      null,
    );
    expect(s).toEqual({ language: "Swedish (sv)", printed: "“Testparti” (x-height 1.2 mm)", node: "EU-SE (sv)", facts: "species dog", expected: null });
  });
  it("says when nothing is printed and what a failed fixture expects", () => {
    const s = fixtureSummary({ panel: { language: "sv", text_objects: [] }, node, product: { quantities: { fat: { value: 4, unit: "%" } } } }, { findings: [{ rule_key: "TEST.A" }] });
    expect(s.printed).toBe("Nothing printed");
    expect(s.facts).toBe('quantities {"fat":{"value":4,"unit":"%"}}');
    expect(s.expected).toBe("a finding under TEST.A");
  });
  it("names an undetermined language and the reason a withheld fixture expects", () => {
    const s = fixtureSummary({ panel: { language: "und", text_objects: [{ text: "Testparti" }] }, node }, { reason: "data_missing" });
    expect(s.language).toBe("Language undetermined (und)");
    expect(s.expected).toBe("withheld as data_missing");
  });
});

// T-221 (#419): a candidate a newer row of the same source and rule key supersedes is marked and offered no Accept.
describe("[T-221] superseded rule candidates", () => {
  const row = (id: string, supersedes: string | null, createdAt: string, over: Partial<CandidateLink> = {}): CandidateLink => ({
    id, sourceId: "s1", text: "t1", ruleKey: "TEST.T221.TIER", supersedes, createdAt, ...over,
  });

  it("[K02.must.1] marks every older row of a text and key with the newest one, along a chain, and never the newest", () => {
    const map = supersededBy([
      row("a1", null, "2026-12-01T00:00:00Z"),
      row("a2", "a1", "2026-12-02T00:00:00Z"),
      row("a3", "a2", "2026-12-03T00:00:00Z"),
    ]);
    expect(Object.fromEntries(map)).toEqual({ a1: "a3", a2: "a3" });
    expect(map.has("a3")).toBe(false);
  });

  it("[K02.main] a row named only by another key's or another text's row is not superseded", () => {
    const map = supersededBy([
      row("b1", null, "2026-12-01T00:00:00Z"),
      row("b2", "b1", "2026-12-02T00:00:00Z", { ruleKey: "TEST.T221.ELSE" }),
      row("c2", "b1", "2026-12-02T00:00:00Z", { sourceId: "s2", text: "t2" }),
      row("d1", null, "2026-12-01T00:00:00Z", { ruleKey: null }),
      row("d2", "d1", "2026-12-02T00:00:00Z", { ruleKey: null }),
    ]);
    expect(map.size).toBe(0);
  });

  it("[K02.must.1] #736: a later row from another stored copy of the same text supersedes, without naming it", () => {
    const map = supersededBy([
      row("e2", null, "2026-12-26T00:00:00Z", { sourceId: "s9" }),
      row("e1", null, "2026-11-16T00:00:00Z"),
      row("f2", null, "2026-12-26T00:00:00Z", { sourceId: "s3", text: null, ruleKey: "TEST.T736.NULL" }),
      row("f1", null, "2026-11-16T00:00:00Z", { sourceId: "s4", text: null, ruleKey: "TEST.T736.NULL" }),
    ]);
    expect(Object.fromEntries(map)).toEqual({ e1: "e2" });
  });

  it("[K02.main] #736: two rows written at the same moment do not supersede each other", () => {
    expect(supersededBy([row("a1", null, "2026-12-01T00:00:00Z"), row("a2", null, "2026-12-01T00:00:00Z")]).size).toBe(0);
  });

  it("[K02.main] #736: a text is its kind, language and celex, or its url where there is no celex", () => {
    const eu = { kind: "eurlex", language: "sv", celex: "TEST-20200101", url: "https://example.test/a" };
    expect(textKey({ ...eu, url: "https://example.test/b" })).toBe(textKey(eu));
    expect(textKey({ ...eu, celex: "TEST-20210101" })).not.toBe(textKey(eu));
    expect(textKey({ ...eu, language: "fi" })).not.toBe(textKey(eu));
    const national = { kind: "national_gazette", language: "en", celex: null, url: "https://example.test/uk" };
    expect(textKey({ ...national })).toBe(textKey(national));
    expect(textKey({ ...national, url: "https://example.test/uk2" })).not.toBe(textKey(national));
    expect(textKey({ ...eu, language: null })).toBeNull();
    expect(textKey(null)).toBeNull();
  });

  it("names the newest of several superseding rows, as the database does", () => {
    const map = supersededBy([
      row("a1", null, "2026-12-01T00:00:00Z"),
      row("n2", "a1", "2026-12-02T00:00:00Z"),
      row("n3", "a1", "2026-12-03T00:00:00Z"),
    ]);
    expect(map.get("a1")).toBe("n3");
  });

  it("shows P0052 as a refusal with the database's reason", () => {
    expect(refusal({ code: "P0052", message: "T-221: candidate x is superseded by candidate y" })).toEqual({
      kind: "refused",
      message: "Refused: a newer extraction supersedes this candidate (T-221): T-221: candidate x is superseded by candidate y",
    });
  });
});

describe("[T-217] a claim rule's examples and min_confidence come from the accepting person (#427)", () => {
  // A real FormData, as the browser submits it: a select left on its placeholder sends nothing at all.
  const rows = (entries: [string, string][]) => {
    const form = new FormData();
    for (const [k, v] of entries) form.append(k, v);
    return form;
  };
  let row = 0;
  const example = (lang: string, text: string, lbl: string): [string, string][] => {
    row += 1;
    return ([["example_lang", lang], ["example_text", text], ["example_label", lbl]] as [string, string][])
      .filter(([, v]) => v !== "").map(([k, v]) => [`${k}.${row}`, v]);
  };

  it("[D04.must.1] the prefilled default is 0.80", () => {
    expect(DEFAULT_MIN_CONFIDENCE).toBe(0.8);
  });

  it("[K02.main] reads min_confidence and the labelled examples per printed language", () => {
    const form = rows([["min_confidence", "0.85"], ...example("sv", " Syntetiskt påstående ", "permitted"),
      ...example("sv", "", ""), ...example("de", "Synthetische Angabe", "needs_evidence")]);
    expect(judgementFromForm("claim_judgement", form)).toEqual({
      ok: true,
      judgement: { min_confidence: 0.85, examples: [
        { lang: "sv", text: "Syntetiskt påstående", label: "permitted" },
        { lang: "de", text: "Synthetische Angabe", label: "needs_evidence" },
      ] },
    });
  });

  it("[D04.must.1] refuses without examples, an incomplete example or a min_confidence outside (0, 1]", () => {
    expect(judgementFromForm("claim_judgement", rows([["min_confidence", "0.8"]])).ok).toBe(false);
    expect(judgementFromForm("claim_judgement", rows([["min_confidence", "0.8"], ...example("", "x", "permitted")])).ok).toBe(false);
    expect(judgementFromForm("claim_judgement", rows([["min_confidence", "0.8"], ...example("sv", "x", "allowed")])).ok).toBe(false);
    for (const mc of ["", "0", "1.2", "abc"]) {
      expect(judgementFromForm("claim_judgement", rows([["min_confidence", mc], ...example("sv", "x", "permitted")])).ok).toBe(false);
    }
  });

  it("[D04.must.1] a label left on its placeholder never borrows the next row's label", () => {
    // Row 1's label select submits nothing; row 2 is complete. Parallel lists would pair row 1 with "prohibited".
    const form = rows([["min_confidence", "0.8"], ...example("sv", "Påstående ett", ""), ...example("sv", "Påstående två", "prohibited")]);
    expect(judgementFromForm("claim_judgement", form)).toEqual({
      ok: false, message: "Refused: example 1 needs its printed language, the text as printed and a label.",
    });
  });

  it("[K02.must.1] sends nothing for any other shape", () => {
    expect(judgementFromForm("mandatory_particular", rows([["min_confidence", "0.8"], ...example("sv", "x", "permitted")])))
      .toEqual({ ok: true, judgement: null });
  });
});

describe("fixtureRunLine", () => {
  it("[T-316] a fixture run's time is in UTC and labelled UTC", () => {
    const run = { id: "r1", passed: true, ruleFixturesRan: 12, runner: "ci", ranAt: "2026-12-18T15:05:09+01:00" };
    expect(fixtureRunLine(run, 14)).toBe("Latest fixture run: passed, 12 of 14 fixtures judged, by ci, 2026-12-18 14:05 UTC.");
    expect(fixtureRunLine({ ...run, passed: false }, 14)).toContain("failed, 12 of 14");
  });
});

describe("[J02.main] an extraction with empty params is never offered for acceptance", () => {
  const value = (params: object) => ({ verified: true, extraction: { found: true, article_ref: "TEST Art. 1", excerpt: "TEST excerpt", params } }) as Json;
  it("is not acceptable without a param, and is with one", () => {
    expect(extraction(value({}))?.acceptable).toBe(false);
    expect(extraction(value({ particular: "TEST", conditions: [] }))?.acceptable).toBe(true);
  });
});
