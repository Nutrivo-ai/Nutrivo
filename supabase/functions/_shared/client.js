// Who a public Edge Function's rate limit counts a request against (verify, share, supplier-upload; docs/09 Rate limits).
//
// Two kinds of caller reach these functions. A browser or script calling directly is keyed on its address as the
// gateway reports it ("address:…"): the first X-Forwarded-For entry, else X-Real-IP. The web server calls on behalf of
// its visitors, so its own address is the same for all of them (Vercel's egress): the nightly load run of 30 Nov 2026
// had 941 of 1,000 calls with 250 distinct X-Forwarded-For values refused, which is one shared 60-a-minute budget. So the
// web server names the visitor in x-nutrivo-visitor and proves it with x-nutrivo-visitor-ts and x-nutrivo-visitor-sig:
// hex HMAC-SHA256 under VISITOR_KEY_SECRET (config/secrets.yaml) of "nutrivo-visitor/v1\n<function>\n<ts>\n<visitor>".
// Only a valid proof, made for this function and at most MAX_SKEW_S old, makes the key "visitor:<visitor>". Anything
// else (no secret here, no proof, a malformed, stale or wrong one) falls back to the address key, so a caller cannot
// name someone else's identity to escape the limit, and gains nothing over sending no proof at all.
//
// Plain JavaScript with Web Crypto only, so it runs in Supabase's Deno runtime and under node:test (client.test.mjs).

export const VISITOR_HEADER = "x-nutrivo-visitor";
export const VISITOR_TS_HEADER = "x-nutrivo-visitor-ts";
export const VISITOR_SIG_HEADER = "x-nutrivo-visitor-sig";
/** How old (or how far ahead) a proof's timestamp may be, in seconds. */
export const MAX_SKEW_S = 300;
/** A visitor is printable ASCII without spaces, at most 128 characters: an address, "unknown" or a fixed caller name. */
export const VISITOR_PATTERN = /^[\x21-\x7e]{1,128}$/;
const TS_PATTERN = /^[0-9]{1,12}$/;
const SIG_PATTERN = /^[0-9a-f]{64}$/;

export function proofMessage(fn, ts, visitor) {
  return `nutrivo-visitor/v1\n${fn}\n${ts}\n${visitor}`;
}

export async function hmacHex(secret, message) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, enc.encode(message)));
  return Array.from(mac, (b) => b.toString(16).padStart(2, "0")).join("");
}

function sameString(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/** The caller as the nearest proxy reports it: the key for anyone without a valid visitor proof. */
export function addressOf(req) {
  const forwarded = req.headers.get("x-forwarded-for");
  const first = forwarded ? forwarded.split(",")[0].trim() : "";
  return first || req.headers.get("x-real-ip") || "unknown";
}

/**
 * The rate-limit key for this request and how it was reached. proof is "absent" (no visitor headers), "valid",
 * "unconfigured" (visitor headers but no secret in this function), "malformed", "stale" or "invalid".
 */
export async function clientKey(req, { fn, secret, nowMs }) {
  const visitor = req.headers.get(VISITOR_HEADER);
  const ts = req.headers.get(VISITOR_TS_HEADER);
  const sig = req.headers.get(VISITOR_SIG_HEADER);
  const address = { key: `address:${addressOf(req)}` };
  if (visitor === null && ts === null && sig === null) return { ...address, proof: "absent" };
  if (!secret) return { ...address, proof: "unconfigured" };
  if (visitor === null || ts === null || sig === null || !VISITOR_PATTERN.test(visitor) || !TS_PATTERN.test(ts)
      || !SIG_PATTERN.test(sig)) return { ...address, proof: "malformed" };
  if (Math.abs(nowMs / 1000 - Number(ts)) > MAX_SKEW_S) return { ...address, proof: "stale" };
  const expected = await hmacHex(secret, proofMessage(fn, ts, visitor));
  if (!sameString(expected, sig)) return { ...address, proof: "invalid" };
  return { key: `visitor:${visitor}`, proof: "valid" };
}

/** A proof that was sent and not accepted: logged by the function (the reason only, never the values). */
export function refusedProof(client) {
  return client.proof !== "absent" && client.proof !== "valid";
}
