// What an extraction says, in the words the S-NV2-002 and S-NV2-025 designs use. Pure, so it is unit-tested.
import type { ArtworkSummary, PanelCheck, PanelRow, RunSummary } from "./queries";

/** docs/06 failure taxonomy, as the per-panel source column of S-NV2-025 reads it. */
export const FAILURE_LABEL: Record<string, string> = {
  outlined_text: "Outlined · no live text",
  rasterised: "Raster image · no live text",
  missing_font: "Fonts not embedded",
  colour_space: "Unsupported colour space",
  no_true_scale: "No physical scale",
  unreadable: "Could not be read",
};

/** What a person can do about each failure: the design's "How to get the geometry check". */
export const FAILURE_REMEDY: Record<string, string> = {
  outlined_text: "Ask the artwork studio for the print PDF with live text, or the packaged file with its fonts.",
  rasterised: "Photos and flat images are not read yet at launch: they have no live text or scale to measure. Upload the print PDF with live text.",
  missing_font: "Export the PDF with every font embedded (PDF/X does this), then upload it again.",
  colour_space: "Export the PDF in CMYK or RGB, then upload it again.",
  no_true_scale: "Upload the print PDF, which carries the physical page size.",
  unreadable: "Upload an unencrypted PDF that opens in a PDF reader.",
};

const names = new Intl.DisplayNames(["en"], { type: "language" });

/** A panel's language by name, its region as the design writes it ("English (GB)"); 'und' or none is "Language not
 * detected", never a guess. */
export function languageName(code: string | null): string {
  if (!code || code === "und") return "Language not detected";
  const [lang, region] = code.split(/[-_]/);
  try {
    const name = names.of(lang) ?? lang;
    return region ? `${name} (${region.toUpperCase()})` : name;
  } catch {
    return code;
  }
}

export type CardStatus = { label: string; tone: "clear" | "action" | "blocked" | "neutral" };

/** The Artwork card's status (S-NV2-002 "1 · What you have"): Complete only when every panel was read. */
export function cardStatus(run: RunSummary | null): CardStatus {
  switch (run?.status) {
    case "succeeded":
      return { label: "Complete", tone: "clear" };
    case "partial":
      return { label: "Partial", tone: "action" };
    case "failed":
      return { label: "Not readable", tone: "blocked" };
    default:
      return { label: "Reading", tone: "neutral" };
  }
}

/** What an upload read: its artwork version, the run its extract job wrote, and its version number once read. */
export type UploadedResult = { id: string; runId: string | null; version: number | null };

/**
 * incident 655: whether the server's `latest` may be drawn as the card once an upload's extraction is done. It may when it is
 * the version just read with the run its job wrote (not an earlier run of the same version, after a retry), or when it
 * is a newer version than the upload: re-registering an earlier version's file returns that version (D01.must.4), and
 * another editor may have uploaded since, so the product's newest artwork is then the true answer. Anything else is the
 * previous artwork, or a stale read, and never stands in for this upload's result.
 */
export function showsUploadResult(latest: ArtworkSummary | null, uploaded: UploadedResult): boolean {
  if (!latest?.run) return false;
  if (latest.id === uploaded.id) return uploaded.runId === null || latest.run.id === uploaded.runId;
  return uploaded.version !== null && latest.version > uploaded.version;
}

/** The card's mono line: "<file> · vector text extracted" and its kin. */
export function fileLine(art: ArtworkSummary): string {
  const name = art.fileName ?? `artwork v${art.version}`;
  switch (art.run?.status) {
    case "succeeded":
      return `${name} · vector text extracted`;
    case "partial":
      return `${name} · ${art.run.failureCodes.map((c) => FAILURE_LABEL[c]?.toLowerCase() ?? c).join(", ")} on some panels`;
    case "failed":
      return `${name} · ${art.run.failureCodes.map((c) => FAILURE_LABEL[c]?.toLowerCase() ?? c).join(", ") || "no live text"}`;
    default:
      return `${name} · extraction in progress`;
  }
}

export function unlocks(art: ArtworkSummary): string {
  switch (art.run?.status) {
    case "succeeded":
      return "Geometry, character heights, panel placement, mandatory particulars in position.";
    case "partial":
      return "Geometry and character heights on the panels we read. The others are not assessed, never passed.";
    case "failed":
      return "Nothing on this file can be measured, so the geometry check is not assessed rather than passed.";
    default:
      return "Panels, languages, and both heights on every line of text, read from the file itself.";
  }
}

/**
 * T-313: an image upload (PNG, JPEG, HEIC, TIFF; stored with an image/* MIME type) is one not-assessable 'rasterised'
 * panel with no geometry (docs/06 "Raster uploads"). That row stands for the whole image, not for a printed panel found
 * on it: nothing split the image into panels, so a raster file is never shown with a count of panels.
 */
export function isRasterFile(mimeType: string | null | undefined): boolean {
  return typeof mimeType === "string" && mimeType.startsWith("image/");
}

/** The words used where a panel count would stand, for a raster file (T-313). */
export const RASTER_NO_PANELS = "No panels read · image file";

/** The "Text layers" fact of S-NV2-025: "<read> of <panels> panels", or no count for a raster file (T-313). */
export function textLayers(panels: PanelRow[], rasterFile = false): string {
  if (rasterFile) return RASTER_NO_PANELS;
  const read = panels.filter((p) => p.status === "extracted").length;
  return `${read} of ${panels.length} panels`;
}

export type RunHeadline = { tag: string; title: string; body: string; tone: "clear" | "action" | "blocked" };

/** T-309 (Q6 on issue 585): the design's "Content rules ran against the copy you provided separately" is not said, because
 * copy-deck text is never judged (non-negotiable 4); this is said instead, once a copy deck is confirmed. */
export const COPY_DECK_HEADLINE =
  "The copy deck's text is compared with what is printed as a quality note; it is not judged, because only printed text is.";

export function runHeadline(run: RunSummary, panels: PanelRow[], copyDeckConfirmed = false, rasterFile = false): RunHeadline {
  const read = panels.filter((p) => p.status === "extracted").length;
  const failures = [...new Set(panels.flatMap((p) => (p.failureCode ? [p.failureCode] : [])))];
  const what = failures.map((c) => FAILURE_LABEL[c]?.toLowerCase() ?? c).join(", ");
  if (run.status === "succeeded") {
    return {
      tag: `Extraction complete · ${panels.length} of ${panels.length} panels`,
      title: "Every panel was read: its language, its text, and both heights on every line.",
      body: "Character height, position and legibility can be measured on every panel when a check runs.",
      tone: "clear",
    };
  }
  if (run.status === "partial") {
    return {
      tag: `Partial extraction · ${read} of ${panels.length} panels`,
      title: "We read the text we could and stopped where we could not.",
      body: `${panels.length - read} of ${panels.length} panels could not be read (${what}). Character height, position and legibility cannot be measured on them, so the geometry check is not assessed there rather than passed.${copyDeckConfirmed ? ` ${COPY_DECK_HEADLINE}` : ""}`,
      tone: "action",
    };
  }
  if (rasterFile) {
    // T-313: no "0 of 1 panels": the one row is the whole image, not a panel that was found and then not read.
    return {
      tag: "Not readable · image file · no panels read",
      title: "This is an image, so nothing on it was read or measured.",
      body: "Photos and other images are not read at launch, so the image was not split into panels and no text or height on it was read. The geometry check is not assessed rather than passed, and no market reads clear on the strength of this file.",
      tone: "blocked",
    };
  }
  return {
    tag: `Not readable · 0 of ${panels.length} panels`,
    title: "We could not read this artwork, so nothing on it is measured.",
    body: `No panel has live text we can measure (${what || "no live text"}). The geometry check is not assessed rather than passed, and no market reads clear on the strength of this file.`,
    tone: "blocked",
  };
}

export function formatPageSize(size: number[] | null): string {
  if (!size || size.length !== 2) return "—";
  return `${Number(size[0]).toFixed(0)} × ${Number(size[1]).toFixed(0)} mm`;
}

export type PanelVerdict = {
  /** The design's fifth column: a verdict state, or "not_checked" (grey, no verdict colour) before any check. */
  state: "clear" | "action" | "not_assessed" | "not_checked";
  label: string;
  /** Why it is Not assessed: the panel's failure code first, then the checks' reason codes. A not_assessable
   * panel always has one: the database requires its failure_code. */
  reasonCodes: string[];
};

const VERDICT_LABEL: Record<PanelVerdict["state"], string> = {
  clear: "Clear",
  action: "Action needed",
  not_assessed: "Not assessed",
  not_checked: "Not checked",
};

/**
 * D02: a panel's state over its markets' latest checks, worst first as the engine rolls up (action, then
 * not_assessed, then clear). A panel that cannot be assessed is Not assessed with its reason code whether or not a check
 * has run (D02.must.1): never blank, and never Clear on the strength of other panels.
 */
export function panelVerdict(panel: PanelRow, checks: PanelCheck[]): PanelVerdict {
  const mine = checks.filter((c) => c.panelId === panel.id);
  const reasons: string[] = [];
  const add = (code: string | null | undefined) => {
    if (code && !reasons.includes(code)) reasons.push(code);
  };
  add(panel.failureCode);
  let state: PanelVerdict["state"];
  if (panel.status === "not_assessable") {
    state = mine.some((c) => c.labelState === "action") ? "action" : "not_assessed";
  } else if (!mine.length) {
    state = "not_checked";
  } else if (mine.some((c) => c.labelState === "action")) {
    state = "action";
  } else if (mine.some((c) => c.labelState === "not_assessed")) {
    state = "not_assessed";
  } else {
    state = "clear";
  }
  for (const c of mine) if (c.labelState !== "clear") c.reasonCodes.forEach(add);
  return { state, label: VERDICT_LABEL[state], reasonCodes: state === "clear" || state === "not_checked" ? [] : reasons };
}

/** A reason code as a person reads it: the failure taxonomy's words, else the code itself. */
export function reasonLabel(code: string): string {
  return FAILURE_LABEL[code] ?? code.replace(/_/g, " ");
}

/** The reason code a missing language panel is Not assessed with (T-307). */
export const MISSING_LANGUAGE_REASON = "language_not_in_file";

/**
 * The languages the worker's detector can name (worker/src/nutrivo_worker/extraction/language.py, CANDIDATES, as ISO
 * 639-1). Keep the two lists together. A market language outside it (Maltese: lingua has no model for it) could be on
 * the file under another label, so such a market is never listed as missing (withhold rather than guess).
 */
export const DETECTABLE_LANGUAGES: ReadonlySet<string> = new Set([
  "bg", "hr", "cs", "da", "nl", "en", "et", "fi", "fr", "de", "el", "hu", "ga", "it", "lv", "lt", "pl", "pt", "ro",
  "sk", "sl", "es", "sv", "nb", "nn", "is",
]);

/**
 * T-307 "Missing from file" (founder, option 1 on issue 194): a market is listed only when none of its official labelling
 * languages is on the file, and then each of its languages is missing, once, in the order the markets come. A market
 * with one of its languages on the file lists nothing: whether it needs more is the language domain's rules to decide
 * (no rule, no verdict). A market with no languages on record (a region) lists nothing. Panel languages compare by
 * their primary subtag ("en-GB" carries "en"). "Not present in the file" is known only when every panel's language
 * was detected: the worker gives an outlined, rasterised or unreadable panel 'und', and such a panel may well be the
 * missing language, so while any panel is undetected nothing is listed (withhold rather than guess). That panel is
 * already named under Not assessed because of this file. A market with a language the detector cannot name is withheld
 * the same way (DETECTABLE_LANGUAGES).
 */
export function missingLanguages(markets: readonly { languages: readonly string[] }[], panels: readonly PanelRow[]): string[] {
  if (!panels.length || panels.some((p) => !p.language || p.language === "und")) return [];
  const onFile = new Set(panels.map((p) => (p.language as string).split(/[-_]/)[0].toLowerCase()));
  const out: string[] = [];
  for (const m of markets) {
    if (!m.languages.length || m.languages.some((l) => onFile.has(l.toLowerCase()))) continue;
    if (m.languages.some((l) => !DETECTABLE_LANGUAGES.has(l.toLowerCase()))) continue;
    for (const l of m.languages) if (!out.includes(l)) out.push(l);
  }
  return out;
}

/** The panel failures whose panel can show the copy deck's text in its place (Q3 on issue 585): no live text to read. */
const NO_LIVE_TEXT: ReadonlySet<string> = new Set(["outlined_text", "rasterised"]);

const primary = (code: string | null): string | null =>
  !code || code === "und" ? null : code.split(/[-_]/)[0].toLowerCase();

/**
 * T-309 (Q3 on issue 585): an outlined or rasterised panel's Text cell reads "From copy deck" when the confirmed copy deck
 * (deckLanguages; null when there is none) has a language that no read panel carries. A panel whose language was not
 * detected stays "Language not detected": no deck language is ever put on it (no 1:1 guess). A panel whose language was
 * detected shows it only for that language. Only the cell's label: the panel's Geometry and its Not assessed state do
 * not change, because only printed text is judged (non-negotiable 4).
 */
export function fromCopyDeck(panel: PanelRow, panels: readonly PanelRow[], deckLanguages: readonly string[] | null): boolean {
  if (!deckLanguages?.length || panel.status !== "not_assessable" || !NO_LIVE_TEXT.has(panel.failureCode ?? "")) return false;
  const printed = new Set(panels.filter((p) => p.status === "extracted").map((p) => primary(p.language)));
  const deckOnly = deckLanguages.map((l) => l.toLowerCase()).filter((l) => !printed.has(l));
  const own = primary(panel.language);
  return own ? deckOnly.includes(own) : deckOnly.length > 0;
}
