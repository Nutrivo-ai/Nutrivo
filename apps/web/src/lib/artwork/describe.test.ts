import { describe, expect, it } from "vitest";
import {
  COPY_DECK_HEADLINE,
  FAILURE_REMEDY,
  cardStatus,
  fileLine,
  fromCopyDeck,
  isRasterFile,
  languageName,
  missingLanguages,
  panelVerdict,
  reasonLabel,
  runHeadline,
  showsUploadResult,
  textLayers,
} from "./describe";
import { RASTER_NOTICE } from "./upload";
import type { ArtworkSummary, PanelCheck, PanelRow, RunSummary } from "./queries";

const run = (status: RunSummary["status"], failureCodes: string[] = []): RunSummary => ({
  id: "r", status, failureCodes, engineVersion: "1", finishedAt: null,
});
const art = (r: RunSummary | null): ArtworkSummary => ({
  id: "a", version: 1, fileName: "label.pdf", mimeType: "application/pdf", sha256: "f".repeat(64), pageCount: 1,
  pageSizeMm: [234, 120], createdAt: "2026-10-24T10:00:00Z", run: r,
});
const panel = (index: number, failureCode: string | null): PanelRow => ({
  id: String(index), page: 0, index, language: failureCode ? "und" : "de",
  status: failureCode ? "not_assessable" : "extracted", failureCode, textObjects: failureCode ? 0 : 12,
});

describe("what an extraction says", () => {
  it("[incident 655] the previous version's card never stands in for the version just read", () => {
    // latest is version 1 ("a", run "r"); version 2 ("b") was just read by run "r2".
    const v2 = { id: "b", runId: "r2", version: 2 };
    // Before the server read catches up, latest is still version 1, Complete: not this upload's result.
    expect(showsUploadResult(art(run("succeeded")), v2)).toBe(false);
    expect(showsUploadResult(art(run("succeeded")), { ...v2, version: null })).toBe(false);
    expect(showsUploadResult(null, v2)).toBe(false);
    // Version 2 read back, but its run not yet: not a result either.
    expect(showsUploadResult({ ...art(null), id: "b", version: 2 }, v2)).toBe(false);
    // Version 2 with the run its job wrote, whatever that run says (D01.must.3: a failed run is a result too).
    expect(showsUploadResult({ ...art({ ...run("succeeded"), id: "r2" }), id: "b", version: 2 }, v2)).toBe(true);
    expect(showsUploadResult({ ...art({ ...run("failed", ["rasterised"]), id: "r2" }), id: "b", version: 2 }, v2)).toBe(true);
    // A job with no run id in its progress: any run of the version just read.
    expect(showsUploadResult({ ...art(run("partial")), id: "b", version: 2 }, { ...v2, runId: null })).toBe(true);
  });

  it("[incident 655] after a retry, the earlier run of the same version is not the retry's result", () => {
    const failedEarlier = { ...art({ ...run("failed", ["unreadable"]), id: "r1" }), id: "b", version: 2 };
    expect(showsUploadResult(failedEarlier, { id: "b", runId: "r2", version: 2 })).toBe(false);
  });

  it("[incident 655] D01.must.4: an earlier version's file again, or a newer upload since, shows the product's newest artwork", () => {
    // Version 1's bytes again return version 1 ("a"); latest is version 3 ("c"): its card is shown, never a wait.
    const v3 = { ...art({ ...run("succeeded"), id: "r3" }), id: "c", version: 3 };
    expect(showsUploadResult(v3, { id: "a", runId: "r", version: 1 })).toBe(true);
    // Until the version number of what was uploaded is read, a different latest is not assumed to be newer.
    expect(showsUploadResult(v3, { id: "a", runId: "r", version: null })).toBe(false);
  });

  it("the card is Complete only when every panel was read", () => {
    expect(cardStatus(run("succeeded"))).toEqual({ label: "Complete", tone: "clear" });
    expect(cardStatus(run("partial")).label).toBe("Partial");
    expect(cardStatus(run("failed")).label).toBe("Not readable");
    expect(cardStatus(null).label).toBe("Reading");
    expect(fileLine(art(run("succeeded")))).toBe("label.pdf · vector text extracted");
    expect(fileLine(art(run("failed", ["rasterised"])))).toBe("label.pdf · raster image · no live text");
  });

  it("names every failure and counts panels, never a file-level error", () => {
    const h = runHeadline(run("partial", ["outlined_text"]), [panel(0, null), panel(1, "outlined_text"), panel(2, null)]);
    expect(h.tag).toBe("Partial extraction · 2 of 3 panels");
    expect(h.body).toContain("outlined · no live text");
    expect(h.body).toContain("not assessed there rather than passed");
  });

  it("an undetected language is said so, never guessed", () => {
    expect(languageName("und")).toBe("Language not detected");
    expect(languageName(null)).toBe("Language not detected");
    expect(languageName("de")).toBe("German");
    expect(languageName("en-GB")).toBe("English (GB)");
  });
});

const check = (panelId: string, nodeId: string, labelState: PanelCheck["labelState"], reasonCodes: string[] = []): PanelCheck => ({
  panelId, nodeId, labelState, at: "2026-11-02T10:00:00Z", reasonCodes,
});

describe("a panel's state over its markets' checks (D02)", () => {
  it("[D02.must.1] a panel that cannot be assessed is Not assessed with its reason code, before and after a check", () => {
    const outlined = panel(1, "outlined_text");
    expect(panelVerdict(outlined, [])).toEqual({ state: "not_assessed", label: "Not assessed", reasonCodes: ["outlined_text"] });
    const after = panelVerdict(outlined, [check("1", "EU-DE", "not_assessed", ["outlined_text", "not_encoded"])]);
    expect(after.state).toBe("not_assessed");
    expect(after.reasonCodes).toEqual(["outlined_text", "not_encoded"]);
    // Never Clear, even if a check row claimed it.
    expect(panelVerdict(outlined, [check("1", "EU-DE", "clear")]).state).toBe("not_assessed");
  });

  it("an extracted panel reads Not checked before any check, with no verdict and no reason", () => {
    expect(panelVerdict(panel(0, null), [])).toEqual({ state: "not_checked", label: "Not checked", reasonCodes: [] });
    // Another panel's checks are not this one's.
    expect(panelVerdict(panel(0, null), [check("9", "EU-DE", "clear")]).state).toBe("not_checked");
  });

  it("rolls up worst first across markets: action, then not assessed, then clear", () => {
    const p = panel(0, null);
    expect(panelVerdict(p, [check("0", "EU-DE", "clear"), check("0", "EU-AT", "clear")])).toEqual({
      state: "clear", label: "Clear", reasonCodes: [],
    });
    const na = panelVerdict(p, [check("0", "EU-DE", "clear"), check("0", "EU-AT", "not_assessed", ["not_encoded"])]);
    expect(na).toEqual({ state: "not_assessed", label: "Not assessed", reasonCodes: ["not_encoded"] });
    const action = panelVerdict(p, [check("0", "EU-DE", "action"), check("0", "EU-AT", "not_assessed", ["not_encoded"])]);
    expect(action.state).toBe("action");
    expect(action.label).toBe("Action needed");
  });

  it("names reason codes in the failure taxonomy's words, otherwise as the code", () => {
    expect(reasonLabel("outlined_text")).toBe("Outlined · no live text");
    expect(reasonLabel("not_encoded")).toBe("not encoded");
  });
});

describe("what a person can do about a photo", () => {
  it("says photos and flat images are not read yet, and asks for the print PDF with live text", () => {
    expect(FAILURE_REMEDY.rasterised).toContain("Photos and flat images are not read yet at launch");
    expect(FAILURE_REMEDY.rasterised).toContain("Upload the print PDF with live text.");
  });
});

describe("T-307 Missing from file (option 1 on #194)", () => {
  const on = (...langs: (string | null)[]): PanelRow[] =>
    langs.map((language, i) => ({ id: String(i), page: 0, index: i, language, status: "extracted", failureCode: null, textObjects: 3 }));
  const m = (...languages: string[]) => ({ languages });

  it("[T-307] lists a market's language when none of the market's languages is on the file", () => {
    expect(missingLanguages([m("de"), m("hu")], on("de", "fr"))).toEqual(["hu"]);
  });
  it("[T-307] lists nothing for a market with one of its official languages on the file", () => {
    expect(missingLanguages([m("nl", "fr", "de")], on("nl", "fr"))).toEqual([]);
    expect(missingLanguages([m("fi", "sv")], on("sv"))).toEqual([]);
  });
  it("[T-307] lists every language of a market the file cannot serve at all, once across markets", () => {
    expect(missingLanguages([m("fr", "de"), m("de"), m("nl", "fr", "de")], on("pl"))).toEqual(["fr", "de", "nl"]);
  });
  it("[T-307] reads a regional panel language by its primary subtag", () => {
    expect(missingLanguages([m("en")], on("en-GB"))).toEqual([]);
  });
  it("[T-307] lists nothing while any panel's language is undetected: an outlined, rasterised or unread panel may be it", () => {
    const outlined: PanelRow = { id: "o", page: 0, index: 1, language: "und", status: "not_assessable", failureCode: "outlined_text", textObjects: 0 };
    const photo: PanelRow = { id: "r", page: 0, index: 0, language: "und", status: "not_assessable", failureCode: "rasterised", textObjects: 0 };
    expect(missingLanguages([m("de"), m("pl")], [...on("de"), outlined])).toEqual([]);
    expect(missingLanguages([m("de"), m("fr"), m("pl")], [photo])).toEqual([]);
    expect(missingLanguages([m("cs")], on("und", null))).toEqual([]);
    expect(missingLanguages([m("cs")], [])).toEqual([]);
  });
  it("[T-307] lists nothing for a market with no languages on record", () => {
    expect(missingLanguages([m()], on("de"))).toEqual([]);
  });
  it("[T-307] never lists a market with a language the detector cannot name (Maltese): it may be on the file", () => {
    expect(missingLanguages([m("mt", "en"), m("hu")], on("pl"))).toEqual(["hu"]);
    expect(missingLanguages([m("mt", "en")], on("it"))).toEqual([]);
  });
});

describe("T-309 From copy deck (Q3 and Q6 on #585)", () => {
  const read = (id: string, language: string): PanelRow =>
    ({ id, page: 0, index: Number(id.length), language, status: "extracted", failureCode: null, textObjects: 3 });
  const unread = (id: string, failureCode: string, language = "und"): PanelRow =>
    ({ id, page: 0, index: 9, language, status: "not_assessable", failureCode, textObjects: 0 });
  const outlined = unread("o", "outlined_text");
  const file = [read("d", "de"), read("f", "fr-FR"), outlined];

  it("[T-309] an outlined panel reads From copy deck when the confirmed deck has a language no read panel carries", () => {
    expect(fromCopyDeck(outlined, file, ["de", "fr", "pl"])).toBe(true);
    expect(fromCopyDeck(unread("p", "rasterised"), [...file, unread("p", "rasterised")], ["pl"])).toBe(true);
  });
  it("[T-309] not when every deck language is already printed on a read panel, or with no confirmed deck", () => {
    expect(fromCopyDeck(outlined, file, ["de", "fr"])).toBe(false);
    expect(fromCopyDeck(outlined, file, [])).toBe(false);
    expect(fromCopyDeck(outlined, file, null)).toBe(false);
  });
  it("[T-309] a panel whose language was detected shows it only for that language: no deck language is put on it", () => {
    expect(fromCopyDeck(unread("c", "outlined_text", "cs"), file, ["pl"])).toBe(false);
    expect(fromCopyDeck(unread("c", "outlined_text", "cs"), file, ["cs", "pl"])).toBe(true);
  });
  it("[T-309] only a panel with no live text: never a read panel, nor one whose fonts or colours failed", () => {
    expect(fromCopyDeck(file[0], file, ["pl"])).toBe(false);
    expect(fromCopyDeck(unread("m", "missing_font"), file, ["pl"])).toBe(false);
    expect(fromCopyDeck(unread("u", "unreadable"), file, ["pl"])).toBe(false);
  });
  it("[T-309] the panel's name and Not assessed state are unchanged: the copy deck's text is never judged", () => {
    expect(languageName(outlined.language)).toBe("Language not detected");
    const v = panelVerdict(outlined, []);
    expect(v.state).toBe("not_assessed");
    expect(v.reasonCodes).toEqual(["outlined_text"]);
  });
  it("[T-309] the partial headline says the copy deck is a quality note, never that content rules ran on it", () => {
    const with_ = runHeadline(run("partial", ["outlined_text"]), file, true);
    const without = runHeadline(run("partial", ["outlined_text"]), file);
    expect(with_.body.endsWith(COPY_DECK_HEADLINE)).toBe(true);
    expect(without.body).not.toContain("copy deck");
    expect(with_.body).not.toMatch(/content rules ran/i);
    expect(with_.title).toBe(without.title);
  });
});

describe("T-313: a raster upload says what it gets", () => {
  const photo: PanelRow = { id: "r", page: 0, index: 0, language: "und", status: "not_assessable", failureCode: "rasterised", textObjects: 0 };

  it("[D01.fail.1][T-313] the drop zone's notice names the four image types and asks for the print PDF with live text", () => {
    for (const t of ["PNG", "JPEG", "HEIC", "TIFF"]) expect(RASTER_NOTICE).toContain(t);
    expect(RASTER_NOTICE).toContain("not read at launch");
    expect(RASTER_NOTICE).toContain("print PDF with live text");
  });

  it("[D01.fail.1][T-313] an image file is Not readable with the remedy, and never shown as a count of panels found", () => {
    expect(isRasterFile("image/png")).toBe(true);
    expect(isRasterFile("image/heic")).toBe(true);
    expect(isRasterFile("application/pdf")).toBe(false);
    expect(isRasterFile(null)).toBe(false);
    const h = runHeadline(run("failed", ["rasterised"]), [photo], false, true);
    expect(h.tone).toBe("blocked");
    expect(h.tag).toBe("Not readable · image file · no panels read");
    expect(h.tag).not.toMatch(/\d+ of \d+ panels?/);
    expect(h.body).toContain("not read at launch");
    expect(h.body).toContain("not assessed rather than passed");
    expect(textLayers([photo], true)).toBe("No panels read · image file");
  });

  it("[T-313] a PDF keeps its panel counts", () => {
    expect(runHeadline(run("failed", ["outlined_text"]), [panel(0, "outlined_text"), panel(1, "outlined_text")]).tag).toBe(
      "Not readable · 0 of 2 panels",
    );
    expect(textLayers([panel(0, null), panel(1, "outlined_text")])).toBe("1 of 2 panels");
  });
});
