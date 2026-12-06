// The emails a test follows, read back the way a person would open them, from one of two inboxes:
// - Mailpit, on the local stack and in CI (scripts/ci/e2e.sh exports MAILPIT_URL from `supabase status`): the emails
//   Supabase Auth and the worker send there.
// - On staging (nightly.yml's staging-acceptance), when Mailpit is not there and the TEST_MAIL_* settings and keys are:
//   the SES test inbox, raw messages in S3 (support/inbox.ts, docs/19). Test addresses are then at TEST_MAIL_DOMAIN
//   (support/people.ts, mailDomain).
import { expect, test } from "@playwright/test";
import { inboxSettings, linkIn, s3Client, S3Inbox, type MailBody } from "./inbox";
import { linkMintedAt } from "./people";
import { assertLocalDatabase, sql } from "./sql";

type Summary = { ID: string; Subject: string; Created: string };

function mailpit() {
  const url = process.env.MAILPIT_URL ?? process.env.INBUCKET_URL;
  if (!url) throw new Error("MAILPIT_URL is not set: scripts/ci/e2e.sh exports it from the local Supabase stack");
  return url.replace(/\/$/, "");
}

/** Where mail is read: Mailpit whenever it is configured, else the S3 test inbox when it is, else nowhere. */
export function mailMode(): "mailpit" | "s3" | null {
  if (process.env.MAILPIT_URL ?? process.env.INBUCKET_URL) return "mailpit";
  return inboxSettings() ? "s3" : null;
}

export function haveMail() {
  return mailMode() !== null;
}

// Hosted Supabase Auth's max_frequency (docs/13): one email per address per 60 s, counted from Auth's own stamp.
const HOSTED_EMAIL_WINDOW_MS = 62_000;
// SES receipt and the S3 write take seconds, the worker's queue and Auth's SMTP a few more: a hosted email gets longer.
const S3_MIN_TIMEOUT_MS = 180_000;

/** Gives the running test `ms` more time (a wait the local stack does not have); outside a test, nothing. */
function extendTest(ms: number) {
  try {
    const info = test.info();
    if (info.timeout > 0) info.setTimeout(info.timeout + ms);
  } catch {
    // not inside a test (a hook or a unit test): the caller's own timeout applies
  }
}

/**
 * Issue 291: person() signs in through generateLink(magiclink), which stamps recovery_sent_at, and Supabase Auth refuses
 * another email to that address within max_frequency (1 s locally, 60 s hosted). A test that asks the app to email a
 * person() address calls this first. On the local stack it clears the stamp (Mailpit only, never staging's database);
 * on staging, where nothing writes to the database as postgres, it waits until the window has passed.
 */
export async function readyForEmail(email: string): Promise<void> {
  const mode = mailMode();
  if (mode === "s3") {
    const minted = linkMintedAt(email);
    const wait = minted === undefined ? 0 : minted + HOSTED_EMAIL_WINDOW_MS - Date.now();
    if (wait > 0) {
      extendTest(wait);
      await new Promise((resolve) => setTimeout(resolve, wait));
    }
    return;
  }
  if (mode !== "mailpit") throw new Error("readyForEmail needs a mail inbox: Mailpit (local) or the S3 test inbox (staging)");
  assertLocalDatabase("readyForEmail");
  if (!/^[a-z0-9-]+@example\.test$/.test(email)) throw new Error(`not a test address: ${email}`);
  if (!sql(`update auth.users set recovery_sent_at = null where email = '${email}' returning id`)) {
    throw new Error(`no auth user for ${email}`);
  }
}

async function messagesTo(email: string): Promise<Summary[]> {
  const response = await fetch(`${mailpit()}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}`);
  if (!response.ok) throw new Error(`Mailpit search failed: ${response.status}`);
  return ((await response.json()) as { messages: Summary[] }).messages;
}

let s3: S3Inbox | null = null;
function inbox(): S3Inbox {
  const settings = inboxSettings();
  if (!settings) throw new Error("the S3 test inbox needs TEST_MAIL_BUCKET, TEST_MAIL_REGION, TEST_MAIL_DOMAIN and its two keys");
  // Five minutes before this process started: older messages cannot be to an address it made up.
  s3 ??= new S3Inbox(s3Client(settings), settings.bucket, new Date(Date.now() - 5 * 60_000));
  return s3;
}

/** Waits for the `count`-th email to `email` and returns the newest one's HTML and text. */
async function newest(email: string, count: number, timeout: number, message: string): Promise<MailBody> {
  if (mailMode() === "s3") {
    const limit = Math.max(timeout, S3_MIN_TIMEOUT_MS);
    extendTest(limit);
    // The count is reached AND an unread message is there: a duplicate delivery consumed with an earlier read can lift
    // the count without a new message, and then this waits for the resend instead of failing at once.
    await expect
      .poll(async () => (await inbox().countTo(email)) >= count && (await inbox().messagesTo(email)).length > 0,
            { timeout: limit, intervals: [2_000, 5_000], message })
      .toBe(true);
    // Read, then deleted from the bucket with the older ones (support/inbox.ts, consumeNewest).
    const found = await inbox().consumeNewest(email);
    if (!found) throw new Error(`${message}: counted, then gone from the inbox`);
    return { HTML: found.mail.html, Text: found.mail.text };
  }
  let found: Summary[] = [];
  await expect
    .poll(async () => (found = await messagesTo(email)).length, { timeout, message })
    .toBeGreaterThanOrEqual(count);
  const latest = found.sort((a, b) => b.Created.localeCompare(a.Created))[0];
  return (await (await fetch(`${mailpit()}/api/v1/message/${latest.ID}`)).json()) as MailBody;
}

/** Waits for the `count`-th email to `email` and returns the Supabase Auth link in it (the verify URL). */
export async function linkFromEmail(email: string, count = 1): Promise<string> {
  const message = await newest(email, count, 20_000, `email ${count} to the test address`);
  const href = linkIn(message, "verify");
  if (!href) throw new Error("no sign-in link in the email");
  return href;
}

/** Waits for the `count`-th email to `email` and returns the invitation link in it (Template 02, /invite/<token>). */
export async function inviteLinkFromEmail(email: string, count = 1): Promise<string> {
  const message = await newest(email, count, 60_000, `invitation email ${count} to the test address`);
  const href = linkIn(message, "invite");
  if (!href) throw new Error("no invitation link in the email");
  return new URL(href).pathname;
}

/** Waits for the `count`-th email to `email` and returns the shared-report link in it (Template 01, /share/<token>). */
export async function shareLinkFromEmail(email: string, count = 1): Promise<string> {
  const message = await newest(email, count, 90_000, `report email ${count} to the test address`);
  const href = linkIn(message, "share");
  if (!href) throw new Error("no share link in the email");
  return new URL(href).pathname;
}

/** Waits for the `count`-th email to `email` and returns the supplier link in it (H02, /supplier/<token>). */
export async function supplierLinkFromEmail(email: string, count = 1): Promise<string> {
  const message = await newest(email, count, 90_000, `supplier request email ${count} to the test address`);
  const href = linkIn(message, "supplier");
  if (!href) throw new Error("no supplier link in the email");
  return new URL(href).pathname;
}
