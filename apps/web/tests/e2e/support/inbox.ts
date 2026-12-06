// The staging test inbox (docs/23 §6): Amazon SES receives every message for an address at TEST_MAIL_DOMAIN and stores
// it, raw MIME, in the S3 bucket TEST_MAIL_BUCKET under inbox/ (objects expire after a day). The nightly acceptance
// run reads it back here, the way the local stack's tests read Mailpit (support/mail.ts). Nothing in this file imports
// Playwright, so its unit tests (inbox.test.ts) run under Vitest with a stubbed S3 client.
import { DeleteObjectCommand, GetObjectCommand, ListObjectsV2Command, S3Client } from "@aws-sdk/client-s3";

export type InboxSettings = { bucket: string; region: string; domain: string; accessKeyId: string; secretAccessKey: string };

/**
 * The S3 inbox's settings, or null when any is missing. TEST_MAIL_BUCKET, TEST_MAIL_REGION and TEST_MAIL_DOMAIN are
 * plain settings (nightly.yml); the two keys come from the staging Infisical project (config/secrets.yaml).
 */
export function inboxSettings(env: Record<string, string | undefined> = process.env): InboxSettings | null {
  const s = {
    bucket: env.TEST_MAIL_BUCKET ?? "",
    region: env.TEST_MAIL_REGION ?? "",
    domain: (env.TEST_MAIL_DOMAIN ?? "").toLowerCase(),
    accessKeyId: env.TEST_MAIL_AWS_ACCESS_KEY_ID ?? "",
    secretAccessKey: env.TEST_MAIL_AWS_SECRET_ACCESS_KEY ?? "",
  };
  return Object.values(s).every(Boolean) ? s : null;
}

// ── MIME ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

export type Headers = Map<string, string[]>;
export type ParsedMail = { headers: Headers; subject: string; date: Date | null; recipients: string[]; text: string; html: string };

function decodeBytes(bytes: Uint8Array, charset = "utf-8"): string {
  try {
    return new TextDecoder(charset.trim().toLowerCase() || "utf-8").decode(bytes);
  } catch {
    return new TextDecoder("utf-8").decode(bytes); // an unknown charset label: UTF-8 is what the senders here use
  }
}

/** Quoted-printable (RFC 2045 §6.7) to bytes: soft line breaks removed, =XX decoded, everything else kept. */
export function decodeQuotedPrintable(input: string): Uint8Array {
  const text = input.replace(/=\r?\n/g, "");
  const out: number[] = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    const hex = c === "=" ? text.slice(i + 1, i + 3) : "";
    if (/^[0-9A-Fa-f]{2}$/.test(hex)) {
      out.push(parseInt(hex, 16));
      i += 2;
    } else {
      const code = c.charCodeAt(0);
      out.push(...(code < 256 ? [code] : Buffer.from(c, "utf8"))); // a byte read as latin1, or a JS string's own text
    }
  }
  return Uint8Array.from(out);
}

/** RFC 2047 encoded words (=?charset?B|Q?...?=) in a header value, decoded; adjacent words join without the space. */
export function decodeEncodedWords(value: string): string {
  return value
    .replace(/(=\?[^?]+\?[BbQq]\?[^?]*\?=)\s+(?==\?)/g, "$1")
    .replace(/=\?([^?]+)\?([BbQq])\?([^?]*)\?=/g, (_, charset: string, enc: string, data: string) =>
      enc.toUpperCase() === "B"
        ? decodeBytes(Buffer.from(data, "base64"), charset)
        : decodeBytes(decodeQuotedPrintable(data.replace(/_/g, " ")), charset),
    );
}

/** Header block to a map of lower-case names to values, folded lines unfolded (RFC 5322 §2.2.3). */
export function parseHeaders(block: string): Headers {
  const headers: Headers = new Map();
  for (const line of block.replace(/\r?\n[ \t]+/g, " ").split(/\r?\n/)) {
    const i = line.indexOf(":");
    if (i <= 0) continue;
    const name = line.slice(0, i).trim().toLowerCase();
    headers.set(name, [...(headers.get(name) ?? []), line.slice(i + 1).trim()]);
  }
  return headers;
}

const first = (h: Headers, name: string) => h.get(name)?.[0] ?? "";

/** A parameter of a structured header (`boundary`, `charset`), quoted or not. */
function param(value: string, name: string): string {
  const m = new RegExp(`;\\s*${name}\\s*=\\s*(?:"([^"]*)"|([^;\\s]*))`, "i").exec(value);
  return m ? (m[1] ?? m[2] ?? "") : "";
}

function splitHeadBody(raw: string): [string, string] {
  const m = /\r?\n\r?\n/.exec(raw);
  return m ? [raw.slice(0, m.index), raw.slice(m.index + m[0].length)] : [raw, ""];
}

function decodeBody(body: string, headers: Headers): string {
  const encoding = first(headers, "content-transfer-encoding").toLowerCase();
  const charset = param(first(headers, "content-type"), "charset") || "utf-8";
  if (encoding === "base64") return decodeBytes(Buffer.from(body.replace(/\s+/g, ""), "base64"), charset);
  if (encoding === "quoted-printable") return decodeBytes(decodeQuotedPrintable(body), charset);
  return decodeBytes(Buffer.from(body, "latin1"), charset); // 7bit, 8bit, binary: the raw bytes, read as latin1
}

/** The text/plain and text/html bodies of a part, walking multipart/* containers; attachments are skipped. */
function bodies(raw: string, out: { text: string; html: string }) {
  const [head, body] = splitHeadBody(raw);
  const headers = parseHeaders(head);
  const type = first(headers, "content-type") || "text/plain";
  const mediaType = type.split(";")[0].trim().toLowerCase();
  if (mediaType.startsWith("multipart/")) {
    const boundary = param(type, "boundary");
    if (!boundary) return;
    const escaped = boundary.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const close = body.search(new RegExp(`--${escaped}--`));
    const parts = (close >= 0 ? body.slice(0, close) : body).split(new RegExp(`\\r?\\n?--${escaped}(?:--)?[ \\t]*(?:\\r?\\n|$)`));
    for (const part of parts.slice(1)) if (part.trim()) bodies(part, out);
    return;
  }
  if (/^attachment/i.test(first(headers, "content-disposition"))) return;
  if (mediaType === "text/plain" && !out.text) out.text = decodeBody(body, headers);
  if (mediaType === "text/html" && !out.html) out.html = decodeBody(body, headers);
}

/** SES's own scan verdicts on received mail (the receipt rule scans for spam and viruses): both must be PASS. */
// The first value is SES's own: SES prepends its headers above any a sender wrote. This filters spam and malware, not
// forgery (docs/23 §6 records that the receipt rule scans).
export function sesPassed(headers: Headers): boolean {
  const verdict = (name: string) => (headers.get(name)?.[0] ?? "").trim().toUpperCase();
  return verdict("x-ses-spam-verdict") === "PASS" && verdict("x-ses-virus-verdict") === "PASS";
}

const ADDRESS = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

/**
 * Every address the message was delivered to, lower-cased: To, Cc, Delivered-To and X-Original-To, and the
 * `for <address>` clause SES writes in its Received header (the envelope recipient, even for Bcc).
 */
export function recipientsOf(headers: Headers): string[] {
  const found = new Set<string>();
  for (const name of ["to", "cc", "delivered-to", "x-original-to"]) {
    for (const v of headers.get(name) ?? []) for (const a of decodeEncodedWords(v).match(ADDRESS) ?? []) found.add(a.toLowerCase());
  }
  for (const v of headers.get("received") ?? []) {
    const m = /\bfor\s+<?([^\s>;]+@[^\s>;]+)>?/i.exec(v);
    if (m) found.add(m[1].toLowerCase());
  }
  return [...found];
}

/** A raw RFC 5322 message (what SES stores) to its headers, recipients, subject, date and text and HTML bodies. */
export function parseMime(raw: string | Uint8Array): ParsedMail {
  // One char per byte (latin1), so each part's own charset decodes it later.
  const source = Buffer.from(typeof raw === "string" ? Buffer.from(raw, "utf8") : raw).toString("latin1");
  const [head] = splitHeadBody(source);
  const headers = parseHeaders(head);
  const out = { text: "", html: "" };
  bodies(source, out);
  const dateHeader = first(headers, "date");
  const date = dateHeader ? new Date(dateHeader) : null;
  return {
    headers,
    subject: decodeEncodedWords(first(headers, "subject")),
    date: date && !Number.isNaN(date.getTime()) ? date : null,
    recipients: recipientsOf(headers),
    text: out.text,
    html: out.html,
  };
}

// ── Links (the same patterns the Mailpit helpers use) ───────────────────────────────────────────────────────────────

export type MailBody = { HTML: string; Text: string };

/** The first link in the HTML (an href) or else the text that matches `path`, with &amp; undone; null if none. */
export function linkIn(message: MailBody, path: "verify" | "invite" | "share" | "supplier"): string | null {
  const pattern = {
    verify: [/href="([^"]*\/auth\/v1\/verify[^"]*)"/, /(\S*\/auth\/v1\/verify\S*)/],
    invite: [/href="([^"]*\/invite\/[A-Za-z0-9_-]+)"/, /(\S*\/invite\/[A-Za-z0-9_-]+)/],
    share: [/href="([^"]*\/share\/[A-Za-z0-9_-]+)"/, /(\S*\/share\/[A-Za-z0-9_-]+)/],
    supplier: [/href="([^"]*\/supplier\/[A-Za-z0-9_-]+)"/, /(\S*\/supplier\/[A-Za-z0-9_-]+)/],
  }[path];
  const href = pattern[0].exec(message.HTML)?.[1] ?? pattern[1].exec(message.Text)?.[1];
  return href ? href.replace(/&amp;/g, "&") : null;
}

// ── The bucket ───────────────────────────────────────────────────────────────────────────────────────────────────────

/** The part of S3Client the inbox uses, so a test can stub it. */
export type S3Like = { send(command: ListObjectsV2Command | GetObjectCommand | DeleteObjectCommand): Promise<unknown> };

export type InboxMessage = { key: string; received: Date; mail: ParsedMail };

type Listed = { Contents?: { Key?: string; LastModified?: Date }[]; IsTruncated?: boolean; NextContinuationToken?: string };
type Got = { Body?: { transformToByteArray(): Promise<Uint8Array> } };

export function s3Client(settings: InboxSettings): S3Client {
  // The keys are passed explicitly: the job also holds the platform's AWS_* keys (Bedrock, SES), which never read mail.
  return new S3Client({ region: settings.region, credentials: { accessKeyId: settings.accessKeyId, secretAccessKey: settings.secretAccessKey } });
}

/**
 * The inbox/ prefix of the bucket, read the way the Mailpit helpers search: messages to one address, newest first.
 * Objects are immutable, so each is fetched and parsed once per process. Objects older than `since` (a few minutes
 * before the run started) are never fetched: they cannot be to an address this run made up.
 */
export class S3Inbox {
  private parsed = new Map<string, InboxMessage>();
  // Per process: a Playwright worker restart forgets it. In serial groups a retry reruns the whole group with new
  // people, so a forgotten count never meets an address it counted.
  private consumed = new Map<string, number>();

  constructor(
    private client: S3Like,
    private bucket: string,
    private since: Date,
    private prefix = "inbox/",
  ) {}

  private async list(): Promise<{ key: string; received: Date }[]> {
    const found: { key: string; received: Date }[] = [];
    let token: string | undefined;
    do {
      const page = (await this.client.send(
        new ListObjectsV2Command({ Bucket: this.bucket, Prefix: this.prefix, ContinuationToken: token }),
      )) as Listed;
      for (const o of page.Contents ?? []) {
        if (!o.Key || o.Key.endsWith("/") || !o.LastModified) continue; // SES writes AMAZON_SES_SETUP_NOTIFICATION too
        if (o.LastModified >= this.since) found.push({ key: o.Key, received: o.LastModified });
      }
      token = page.IsTruncated ? page.NextContinuationToken : undefined;
    } while (token);
    return found;
  }

  private async read(key: string, received: Date): Promise<InboxMessage | null> {
    const cached = this.parsed.get(key);
    if (cached) return cached;
    let got: Got;
    try {
      got = (await this.client.send(new GetObjectCommand({ Bucket: this.bucket, Key: key }))) as Got;
    } catch (e) {
      // Another worker consumed (deleted) it between the listing and the read: it was not ours.
      if ((e as { name?: string }).name === "NoSuchKey") return null;
      throw e;
    }
    if (!got.Body) return null;
    const message = { key, received, mail: parseMime(await got.Body.transformToByteArray()) };
    this.parsed.set(key, message);
    return message;
  }

  /**
   * The messages to `email` still in the bucket, newest first. Only mail SES scanned and passed: the domain accepts
   * mail from anyone, and a forged message to a test address must never hand a test a link to follow.
   */
  async messagesTo(email: string): Promise<InboxMessage[]> {
    const to = email.toLowerCase();
    const out: InboxMessage[] = [];
    for (const { key, received } of await this.list()) {
      const m = await this.read(key, received);
      if (m && m.mail.recipients.includes(to) && sesPassed(m.mail.headers)) out.push(m);
    }
    return out.sort((a, b) => b.received.getTime() - a.received.getTime());
  }

  /** How many messages `email` has received this run: those consumed (deleted) already, and those still there. */
  async countTo(email: string): Promise<number> {
    return (this.consumed.get(email.toLowerCase()) ?? 0) + (await this.messagesTo(email)).length;
  }

  /**
   * The newest message to `email`. Every message to it that is in the bucket is then deleted: a test has read the
   * newest, the older ones are superseded, and countTo still counts them, as Mailpit's search would.
   */
  async consumeNewest(email: string): Promise<InboxMessage | null> {
    const found = await this.messagesTo(email);
    if (!found.length) return null;
    for (const m of found) {
      await this.client.send(new DeleteObjectCommand({ Bucket: this.bucket, Key: m.key }));
      this.parsed.delete(m.key);
    }
    const to = email.toLowerCase();
    this.consumed.set(to, (this.consumed.get(to) ?? 0) + found.length);
    return found[0];
  }
}
