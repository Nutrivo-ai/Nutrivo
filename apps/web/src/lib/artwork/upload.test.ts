import { describe, expect, it, vi } from "vitest";
import {
  ACCEPT_ATTR,
  MAX_ARTWORK_BYTES,
  checkFile,
  registerFailure,
  rejectionMessage,
  sha256Hex,
  sniff,
  storagePath,
  uploadArtwork,
} from "./upload";

const PDF = new TextEncoder().encode("%PDF-1.7\n%\xe2\xe3\n1 0 obj\n");
const PNG = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13]);
const JPEG = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 16]);
const ascii = (text: string) => Uint8Array.from(text, (c) => c.charCodeAt(0));
/** A PDF-compatible Illustrator file: a PDF with Illustrator's private data inside. */
const AI_PDF = ascii("%PDF-1.6\n%\xe2\xe3\n%AI9_PrivateDataBegin\n");
/** An Illustrator file saved without "Create PDF Compatible File": PostScript. */
const AI_PS = ascii("%!PS-Adobe-3.0\n%%Creator: Adobe Illustrator(R) 24.0\n");
const TIFF_LE = new Uint8Array([0x49, 0x49, 0x2a, 0x00, 0x08, 0, 0, 0, 0, 0, 0, 0]);
const TIFF_BE = new Uint8Array([0x4d, 0x4d, 0x00, 0x2a, 0, 0, 0, 0x08, 0, 0, 0, 0]);
const heif = (brand: string) => ascii(`\x00\x00\x00\x18ftyp${brand}\x00\x00\x00\x00mif1heic`);
const WS = "11111111-1111-4111-8111-111111111111";
const PRODUCT = "22222222-2222-4222-8222-222222222222";

const file = (bytes: Uint8Array, name: string, type: string) => new File([bytes as Uint8Array<ArrayBuffer>], name, { type });

/** A Supabase client stand-in that records every call; nothing in a rejected upload may reach it. */
function fakeDb(rpc: { data: string | null; error: { code: string; message: string } | null } = { data: "av-1", error: null }) {
  const calls: string[] = [];
  const bucket = {
    createSignedUploadUrl: vi.fn(async (path: string) => (calls.push(`sign ${path}`), { data: { token: "t", path }, error: null })),
    uploadToSignedUrl: vi.fn(async (path: string) => (calls.push(`put ${path}`), { data: { path }, error: null })),
  };
  const db = {
    storage: { from: (b: string) => (calls.push(`bucket ${b}`), bucket) },
    schema: () => ({
      rpc: vi.fn((fn: string, args: Record<string, unknown>) => {
        calls.push(`rpc ${fn} ${JSON.stringify(args)}`);
        const call = Object.assign(Promise.resolve(rpc), {
          setHeader: (name: string, value: string) => (calls.push(`header ${name}: ${value}`), call),
        });
        return call;
      }),
    }),
  };
  return { db: db as never, calls };
}

describe("checking a file before upload", () => {
  it("[C02.fail.1] An unsupported file type is rejected before upload.", async () => {
    for (const bad of [
      file(new TextEncoder().encode("GIF89a"), "label.gif", "image/gif"),
      file(new TextEncoder().encode("PK\x03\x04"), "label.ai.zip", "application/zip"),
      file(new TextEncoder().encode("hello"), "label.pdf", "application/pdf"), // named .pdf, but not a PDF
      file(PNG, "label.pdf", "application/pdf"), // a PNG claiming to be a PDF
    ]) {
      const { db, calls } = fakeDb();
      const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: bad });
      expect(result).toMatchObject({ ok: false, stage: "checking", rejection: { reason: "unsupported_type" } });
      expect(calls).toEqual([]); // no signed URL, no upload, no RPC
    }
  });

  it("accepts PDF, PNG and JPEG by their bytes", async () => {
    expect(await checkFile(file(PDF, "a.pdf", "application/pdf"))).toEqual({ ok: true, kind: "pdf" });
    expect(await checkFile(file(PNG, "a.png", "image/png"))).toEqual({ ok: true, kind: "png" });
    expect(await checkFile(file(JPEG, "a.jpg", "image/jpeg"))).toEqual({ ok: true, kind: "jpeg" });
    expect(await checkFile(file(PDF, "a", ""))).toEqual({ ok: true, kind: "pdf" }); // no declared type: the bytes decide
    expect(sniff(new Uint8Array([1, 2, 3]))).toBeNull();
  });

  it("accepts a PDF-compatible Illustrator file as the PDF it is, under any type a browser declares for .ai", async () => {
    expect(sniff(AI_PDF)).toBe("pdf");
    for (const declared of ["", "application/pdf", "application/postscript", "application/illustrator", "application/vnd.adobe.illustrator"]) {
      expect(await checkFile(file(AI_PDF, "label.ai", declared))).toEqual({ ok: true, kind: "pdf" });
    }
    expect(storagePath(WS, PRODUCT, "ab", "pdf")).toBe(`${WS}/${PRODUCT}/ab.pdf`);
    expect(ACCEPT_ATTR.split(",")).toContain(".ai");
  });

  it("refuses a PostScript Illustrator file with what to do about it", async () => {
    expect(sniff(AI_PS)).toBeNull();
    for (const declared of ["", "application/postscript", "application/illustrator"]) {
      expect(await checkFile(file(AI_PS, "label.ai", declared))).toEqual({ ok: false, reason: "postscript_illustrator" });
    }
    expect(rejectionMessage({ reason: "postscript_illustrator" })).toContain(
      "Save the Illustrator file with 'Create PDF Compatible File' on, or export a PDF",
    );
    const { db, calls } = fakeDb();
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(AI_PS, "label.ai", "application/postscript") });
    expect(result).toMatchObject({ ok: false, stage: "checking", rejection: { reason: "postscript_illustrator" } });
    expect(calls).toEqual([]);
  });

  it("accepts HEIC/HEIF photos by their ftyp brand", async () => {
    for (const brand of ["heic", "heix", "mif1", "msf1", "hevc"]) expect(sniff(heif(brand))).toBe("heic");
    for (const declared of ["", "image/heic", "image/heif", "image/heic-sequence", "image/heif-sequence"]) {
      expect(await checkFile(file(heif("heic"), "IMG_0042.HEIC", declared))).toEqual({ ok: true, kind: "heic" });
    }
    // Another ISO-BMFF file is not a HEIF photo: an MP4, an AVIF.
    expect(sniff(heif("isom"))).toBeNull();
    expect(sniff(heif("avif"))).toBeNull();
    expect(await checkFile(file(heif("heic"), "a.jpg", "image/jpeg"))).toMatchObject({ ok: false, reason: "unsupported_type" });
    expect(ACCEPT_ATTR.split(",")).toEqual(expect.arrayContaining(["image/heic", ".heic", ".heif"]));
  });

  it("accepts TIFF in either byte order", async () => {
    expect(sniff(TIFF_LE)).toBe("tiff");
    expect(sniff(TIFF_BE)).toBe("tiff");
    expect(await checkFile(file(TIFF_LE, "label.tif", "image/tiff"))).toEqual({ ok: true, kind: "tiff" });
    expect(await checkFile(file(TIFF_BE, "label.tiff", ""))).toEqual({ ok: true, kind: "tiff" });
    expect(await checkFile(file(TIFF_LE, "label.png", "image/png"))).toMatchObject({ ok: false, reason: "unsupported_type" });
    expect(ACCEPT_ATTR.split(",")).toEqual(expect.arrayContaining(["image/tiff", ".tif", ".tiff"]));
  });

  it("rejects empty and oversized files before reading them", async () => {
    expect(await checkFile(file(new Uint8Array(), "a.pdf", "application/pdf"))).toEqual({ ok: false, reason: "empty" });
    const big = { size: MAX_ARTWORK_BYTES + 1, type: "application/pdf", slice: () => new Blob([PDF as Uint8Array<ArrayBuffer>]) };
    expect(await checkFile(big)).toEqual({ ok: false, reason: "too_large", bytes: MAX_ARTWORK_BYTES + 1 });
    expect(rejectionMessage({ reason: "too_large", bytes: 60 * 1024 * 1024 })).toContain("60.0 MB");
  });
});

describe("uploading and registering", () => {
  it("uploads a HEIC photo as it is, to <sha256>.heic, and registers it as image/heic", async () => {
    const { db, calls } = fakeDb();
    const bytes = heif("heic");
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(bytes, "IMG_0042.HEIC", "image/heic") });
    const sha = await sha256Hex(bytes.buffer as ArrayBuffer);
    expect(result).toEqual({ ok: true, artworkVersionId: "av-1", sha256: sha, kind: "heic" });
    expect(calls.at(-1)).toBe(
      `rpc register_artwork ${JSON.stringify({ p_product: PRODUCT, p_storage_path: `${WS}/${PRODUCT}/${sha}.heic`, p_sha256: sha, p_file_name: "IMG_0042.HEIC", p_mime: "image/heic" })}`,
    );
  });

  it("uploads a PDF-compatible .ai as <sha256>.pdf, registered as application/pdf under its own name", async () => {
    const { db, calls } = fakeDb();
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(AI_PDF, "Label v7.ai", "application/postscript") });
    const sha = await sha256Hex(AI_PDF.buffer as ArrayBuffer);
    expect(result).toEqual({ ok: true, artworkVersionId: "av-1", sha256: sha, kind: "pdf" });
    expect(calls.at(-1)).toBe(
      `rpc register_artwork ${JSON.stringify({ p_product: PRODUCT, p_storage_path: `${WS}/${PRODUCT}/${sha}.pdf`, p_sha256: sha, p_file_name: "Label v7.ai", p_mime: "application/pdf" })}`,
    );
  });

  it("hashes in the browser, uploads to artwork/<ws>/<product>/<sha256>.pdf, then registers through the RPC", async () => {
    const { db, calls } = fakeDb();
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(PDF, "Label v7.pdf", "application/pdf") });
    const sha = await sha256Hex(PDF.buffer as ArrayBuffer);
    expect(result).toEqual({ ok: true, artworkVersionId: "av-1", sha256: sha, kind: "pdf" });
    const path = `${WS}/${PRODUCT}/${sha}.pdf`;
    expect(calls).toEqual([
      "bucket artwork",
      `sign ${path}`,
      `put ${path}`,
      `rpc register_artwork ${JSON.stringify({ p_product: PRODUCT, p_storage_path: path, p_sha256: sha, p_file_name: "Label v7.pdf", p_mime: "application/pdf" })}`,
    ]);
  });

  it("sends the upload's request_id to register_artwork as x-request-id (docs/17)", async () => {
    const { db, calls } = fakeDb();
    const result = await uploadArtwork(db, {
      workspaceId: WS,
      productId: PRODUCT,
      file: file(PDF, "a.pdf", "application/pdf"),
      requestId: "req-12345678",
    });
    expect(result.ok).toBe(true);
    expect(calls.at(-1)).toBe("header x-request-id: req-12345678");
  });

  it("an image keeps its own extension", () => {
    expect(storagePath(WS, PRODUCT, "ab", "jpeg")).toBe(`${WS}/${PRODUCT}/ab.jpg`);
    expect(storagePath(WS, PRODUCT, "ab", "heic")).toBe(`${WS}/${PRODUCT}/ab.heic`);
    expect(storagePath(WS, PRODUCT, "ab", "tiff")).toBe(`${WS}/${PRODUCT}/ab.tif`);
    expect(storagePath(WS, PRODUCT, "ab", "pdf")).toBe(`${WS}/${PRODUCT}/ab.pdf`);
  });

  it("the same bytes already in storage are not an error: the path is content-addressed", async () => {
    const { db } = fakeDb();
    const bucket = (db as unknown as { storage: { from: (b: string) => Record<string, ReturnType<typeof vi.fn>> } }).storage.from("artwork");
    bucket.createSignedUploadUrl.mockResolvedValueOnce({ data: null, error: { message: "The resource already exists", statusCode: "409" } });
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(PDF, "a.pdf", "application/pdf") });
    expect(result.ok).toBe(true);
    expect(bucket.uploadToSignedUrl).not.toHaveBeenCalled();
  });

  it.each([
    ["P0032", "All free label artworks are used"],
    ["P0036", "New artworks are paused until payment is resolved"],
    ["42501", "Your role cannot add artwork to this product"],
  ])("a refusal %s from register_artwork is shown as itself", async (code, title) => {
    const { db } = fakeDb({ data: null, error: { code, message: "refused" } });
    const result = await uploadArtwork(db, { workspaceId: WS, productId: PRODUCT, file: file(PDF, "a.pdf", "application/pdf") });
    expect(result).toMatchObject({ ok: false, stage: "registering", failure: { code, title } });
    expect(registerFailure(code).body).not.toMatch(/P00|42501/);
  });
});
