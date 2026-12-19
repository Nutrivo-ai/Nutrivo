import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";
import { REQUEST_ID_HEADER } from "@/lib/observability/request-id";
import { asRpcError, isRateLimited, rateLimitMessage, type RpcErrorLike } from "@/lib/rate-limit";
import { nextPlanFromHint } from "@/lib/products/rules";

// D01 + C02 (T-303): an artwork reaches the product as
//   1. a type and size check in the browser, before any byte leaves it (C02.fail.1);
//   2. its SHA-256, computed in the browser;
//   3. a signed upload to artwork/<workspace>/<product>/<sha256>.<ext> under the person's own session, so the Storage
//      insert policy (editor and above in that workspace) decides;
//   4. app.register_artwork through the RPC only: idempotent per file hash, allowance and dunning checked there, and
//      the 'extract' job enqueued in the same transaction. The upload's request_id goes with it as x-request-id
//      (docs/17); private.enqueue does not copy it into the job payload yet (a db follow-up on #41).

/** supabase/config.toml [storage] file_size_limit: the bucket refuses anything larger, so the browser does first. */
export const MAX_ARTWORK_BYTES = 50 * 1024 * 1024;

export type ArtworkKind = "pdf" | "png" | "jpeg" | "heic" | "tiff";

/**
 * What each kind is stored as (`mime`, `ext`), the names the picker offers (`names`) and the other MIME types a browser
 * may declare for it (`also`). A PDF-compatible Illustrator file (.ai) is a PDF: its bytes start %PDF-, so it is
 * stored and extracted as one. HEIC/HEIF and TIFF are photos or flat images, stored as they are and, like PNG and
 * JPEG, one not-assessable 'rasterised' panel in the worker (docs/06 "Raster uploads"; no OCR at launch, D-15).
 */
export const ACCEPTED: Record<ArtworkKind, { mime: string; ext: string; label: string; names: string[]; also: string[] }> = {
  pdf: {
    mime: "application/pdf",
    ext: "pdf",
    label: "PDF",
    names: [".pdf", ".ai"],
    also: ["application/postscript", "application/illustrator", "application/vnd.adobe.illustrator"],
  },
  png: { mime: "image/png", ext: "png", label: "PNG", names: [".png"], also: [] },
  jpeg: { mime: "image/jpeg", ext: "jpg", label: "JPEG", names: [".jpg", ".jpeg"], also: [] },
  heic: {
    mime: "image/heic",
    ext: "heic",
    label: "HEIC",
    names: [".heic", ".heif"],
    also: ["image/heif", "image/heic-sequence", "image/heif-sequence"],
  },
  tiff: { mime: "image/tiff", ext: "tif", label: "TIFF", names: [".tif", ".tiff"], also: [] },
};

/**
 * T-313 (staging QA 17 Dec 2026, item 5): what an image upload gets, said in the drop zone before a file is chosen.
 * Images are accepted and stored, then read as one not-assessable 'rasterised' result (docs/06 "Raster uploads"):
 * there is no OCR at launch (D-15), so nothing on a photo is read, measured or checked.
 */
export const RASTER_NOTICE =
  "Photos and other images (PNG, JPEG, HEIC, TIFF) are not read at launch: they upload, but no text, panel or height on them is read or checked. For a check, upload the print PDF with live text.";

/** The file input's accept attribute: a hint only; checkFile decides. */
export const ACCEPT_ATTR = [
  ...Object.values(ACCEPTED).map((a) => a.mime),
  ...Object.values(ACCEPTED).flatMap((a) => a.names),
].join(",");

export type FileRejection =
  | { reason: "empty" }
  | { reason: "too_large"; bytes: number }
  | { reason: "unsupported_type"; declared: string }
  | { reason: "postscript_illustrator" };

export type FileCheck = { ok: true; kind: ArtworkKind } | ({ ok: false } & FileRejection);

/** ISO-BMFF major brands of HEIC/HEIF stills and sequences (an iPhone photo is 'heic'). */
const HEIF_BRANDS = new Set(["heic", "heix", "mif1", "msf1", "hevc"]);

const ascii = (head: Uint8Array, from: number, to: number) => String.fromCharCode(...head.subarray(from, to));

/**
 * What the bytes are, by their magic numbers: %PDF- (a PDF-compatible .ai too), the PNG signature, a JPEG SOI marker,
 * an ISO-BMFF 'ftyp' box with a HEIF brand, or a TIFF byte-order header (II*\0 or MM\0*).
 */
export function sniff(head: Uint8Array): ArtworkKind | null {
  const starts = (sig: number[]) => sig.every((b, i) => head[i] === b);
  if (starts([0x25, 0x50, 0x44, 0x46, 0x2d])) return "pdf";
  if (starts([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return "png";
  if (starts([0xff, 0xd8, 0xff])) return "jpeg";
  if (starts([0x49, 0x49, 0x2a, 0x00]) || starts([0x4d, 0x4d, 0x00, 0x2a])) return "tiff";
  if (head.length >= 12 && ascii(head, 4, 8) === "ftyp" && HEIF_BRANDS.has(ascii(head, 8, 12))) return "heic";
  return null;
}

/** %!PS: a PostScript file, which is what an Illustrator file saved without "Create PDF Compatible File" is. */
function isPostScript(head: Uint8Array): boolean {
  return ascii(head, 0, 4) === "%!PS";
}

/**
 * C02.fail.1: an unsupported file is rejected before upload. The declared MIME type is a claim the browser makes from
 * the name; the bytes decide, and the two must agree where a type is declared.
 */
export async function checkFile(file: Pick<File, "size" | "type" | "slice">): Promise<FileCheck> {
  if (file.size === 0) return { ok: false, reason: "empty" };
  if (file.size > MAX_ARTWORK_BYTES) return { ok: false, reason: "too_large", bytes: file.size };
  const head = new Uint8Array(await file.slice(0, 16).arrayBuffer());
  const kind = sniff(head);
  const declared = file.type || "";
  if (!kind && isPostScript(head)) return { ok: false, reason: "postscript_illustrator" };
  if (!kind || (declared && declared !== ACCEPTED[kind].mime && !ACCEPTED[kind].also.includes(declared))) {
    return { ok: false, reason: "unsupported_type", declared };
  }
  return { ok: true, kind };
}

export function toRejection(check: Extract<FileCheck, { ok: false }>): FileRejection {
  if (check.reason === "too_large") return { reason: "too_large", bytes: check.bytes };
  if (check.reason === "unsupported_type") return { reason: "unsupported_type", declared: check.declared };
  if (check.reason === "postscript_illustrator") return { reason: "postscript_illustrator" };
  return { reason: "empty" };
}

export function rejectionMessage(r: FileRejection): string {
  switch (r.reason) {
    case "empty":
      return "This file is empty. Choose the print PDF of the label.";
    case "too_large":
      return `This file is ${(r.bytes / 1024 / 1024).toFixed(1)} MB. Artwork files can be up to ${MAX_ARTWORK_BYTES / 1024 / 1024} MB.`;
    case "unsupported_type":
      return "This is not a PDF, Illustrator, PNG, JPEG, HEIC or TIFF file. Upload the print PDF of the label, or an image of it.";
    case "postscript_illustrator":
      return "This Illustrator file has no PDF inside it. Save the Illustrator file with 'Create PDF Compatible File' on, or export a PDF.";
  }
}

export async function sha256Hex(data: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** docs/04: artwork/<workspace_id>/<product_id>/<sha256>.pdf (an .ai is stored as the PDF it is; the image types keep
 * their own extension: .png, .jpg, .heic, .tif). */
export function storagePath(workspaceId: string, productId: string, sha256: string, kind: ArtworkKind): string {
  return `${workspaceId}/${productId}/${sha256}.${ACCEPTED[kind].ext}`;
}

export type RegisterFailure = { code: string; title: string; body: string };

/** The database's P-codes for register_artwork (docs/03) as what the person sees. */
export function registerFailure(input: string | RpcErrorLike | null | undefined): RegisterFailure {
  const error = asRpcError(input);
  const code = error?.code ?? undefined;
  if (isRateLimited(error)) {
    return { code: "P0049", ...rateLimitMessage(error, "The file did not reach the product, and nothing was counted against your allowance.") };
  }
  switch (code) {
    case "P0032":
      return {
        code,
        title: "Your free recipe is in use",
        body: `The free plan covers one recipe, and this product is another one. More pack sizes of your free recipe, everything already checked and every re-check stay free. A second recipe needs ${nextPlanFromHint(error?.hint, "Starter")}.`,
      };
    case "P0036":
      return {
        code,
        title: "New artworks are paused until payment is resolved",
        body: "Everything else keeps working: reports, re-checks and verification. An admin can resolve the payment in billing.",
      };
    case "42501":
      return {
        code,
        title: "Your role cannot add artwork to this product",
        body: "Adding artwork needs an editor or a role above it. An admin of this workspace can change your role.",
      };
    default:
      return {
        code: code ?? "unknown",
        title: "The artwork was not registered",
        body: "The file did not reach the product. Nothing was counted against your allowance. Try the upload again.",
      };
  }
}

export type UploadStage = "checking" | "hashing" | "uploading" | "registering";

export type UploadResult =
  | { ok: true; artworkVersionId: string; sha256: string; kind: ArtworkKind }
  | { ok: false; stage: "checking"; rejection: FileRejection }
  | { ok: false; stage: "uploading" | "registering"; failure: RegisterFailure };

type Db = SupabaseClient<Database>;

/** Storage answers 409/"Duplicate" when the same content-addressed object is already there: the same bytes. */
function alreadyStored(error: { message?: string; statusCode?: string | number } | null) {
  if (!error) return false;
  return String(error.statusCode ?? "") === "409" || /already exists|duplicate/i.test(error.message ?? "");
}

export async function uploadArtwork(
  db: Db,
  args: { workspaceId: string; productId: string; file: File; requestId?: string },
  onStage: (stage: UploadStage) => void = () => {},
): Promise<UploadResult> {
  onStage("checking");
  const check = await checkFile(args.file);
  if (!check.ok) return { ok: false, stage: "checking", rejection: toRejection(check) };
  onStage("hashing");
  const bytes = await args.file.arrayBuffer();
  const sha256 = await sha256Hex(bytes);
  const path = storagePath(args.workspaceId, args.productId, sha256, check.kind);
  const mime = ACCEPTED[check.kind].mime;

  onStage("uploading");
  const bucket = db.storage.from("artwork");
  const signed = await bucket.createSignedUploadUrl(path);
  if (signed.error && !alreadyStored(signed.error as never)) {
    const denied = /row-level security|unauthori[sz]ed|403/i.test(signed.error.message);
    return { ok: false, stage: "uploading", failure: registerFailure(denied ? "42501" : undefined) };
  }
  if (signed.data) {
    const put = await bucket.uploadToSignedUrl(path, signed.data.token, new Blob([bytes], { type: mime }), {
      contentType: mime,
    });
    if (put.error && !alreadyStored(put.error as never)) {
      return { ok: false, stage: "uploading", failure: registerFailure(undefined) };
    }
  }

  onStage("registering");
  const register = db.schema("app").rpc("register_artwork", {
    p_product: args.productId,
    p_storage_path: path,
    p_sha256: sha256,
    p_file_name: args.file.name,
    p_mime: mime,
  });
  const { data, error } = await (args.requestId ? register.setHeader(REQUEST_ID_HEADER, args.requestId) : register);
  if (error || !data) return { ok: false, stage: "registering", failure: registerFailure(error) };
  return { ok: true, artworkVersionId: data, sha256, kind: check.kind };
}
