// The visitor the web server calls a public Edge Function for (verify, share, supplier-upload), with a proof the function
// checks (supabase/functions/_shared/client.js, docs/09 Rate limits). The server calls from Vercel's few egress
// addresses, and the gateway in front of the functions does not pass on the X-Forwarded-For this server sets (nightly load
// run of 30 Nov 2026: 941 of 1,000 calls with 250 distinct values refused as one client). So the server names the visitor
// in x-nutrivo-visitor and signs it with VISITOR_KEY_SECRET; the function keys its per-client limit on that visitor only
// with a valid signature, and on the caller's address otherwise. The visitor comes from visitorOf (Vercel overwrites
// X-Forwarded-For with the client's real address, so a visitor cannot choose it).
//
// Web Crypto only, no Node module, so a client component importing a sibling module still builds; the secret is a
// server-only variable (no NEXT_PUBLIC_ prefix) and never reaches the browser.

export const VISITOR_HEADER = "x-nutrivo-visitor";
export const VISITOR_TS_HEADER = "x-nutrivo-visitor-ts";
export const VISITOR_SIG_HEADER = "x-nutrivo-visitor-sig";
/** As the function accepts: printable ASCII without spaces, at most 128 characters. */
const VISITOR_PATTERN = /^[\x21-\x7e]{1,128}$/;

export type ProofFunction = "verify" | "share" | "supplier-upload";

export function proofMessage(fn: ProofFunction, ts: string, visitor: string): string {
  return `nutrivo-visitor/v1\n${fn}\n${ts}\n${visitor}`;
}

export async function hmacHex(secret: string, message: string): Promise<string> {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(message)));
  return Array.from(mac, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * The headers that name the visitor to the function: always x-forwarded-for (what the local stack's gateway passes on),
 * and with VISITOR_KEY_SECRET set, the signed visitor. Without the secret the function keys on this server's address.
 */
export async function visitorHeaders(
  fn: ProofFunction,
  visitor: string,
  { secret = process.env.VISITOR_KEY_SECRET, now = Date.now }: { secret?: string; now?: () => number } = {},
): Promise<Record<string, string>> {
  const headers: Record<string, string> = { "x-forwarded-for": visitor };
  if (!secret || !VISITOR_PATTERN.test(visitor)) return headers;
  const ts = String(Math.floor(now() / 1000));
  headers[VISITOR_HEADER] = visitor;
  headers[VISITOR_TS_HEADER] = ts;
  headers[VISITOR_SIG_HEADER] = await hmacHex(secret, proofMessage(fn, ts, visitor));
  return headers;
}

let missingReported = false;

/**
 * In staging or prod, a missing VISITOR_KEY_SECRET silently brings back one shared limit for every visitor (the 30 Nov
 * 2026 failure this proof fixes), so it is reported once per server process. Locally and in CI it is unset on purpose.
 */
export function reportMissingVisitorSecret(
  secret: string | undefined,
  report: () => void,
  env: string | undefined = process.env.NUTRIVO_ENV,
): boolean {
  if (secret || missingReported || (env !== "staging" && env !== "prod")) return false;
  missingReported = true;
  report();
  return true;
}

/** Tests only: forget that the missing secret was reported. */
export function resetMissingVisitorSecretReport(): void {
  missingReported = false;
}
