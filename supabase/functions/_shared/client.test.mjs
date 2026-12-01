// The public functions' rate-limit key (client.js) under node:test (worker/tests/test_function_client_key.py runs it).
import assert from "node:assert/strict";
import test from "node:test";

import { MAX_SKEW_S, VISITOR_HEADER, VISITOR_SIG_HEADER, VISITOR_TS_HEADER, addressOf, clientKey, hmacHex, proofMessage,
         refusedProof } from "./client.js";

const SECRET = "test-secret-not-real";
const NOW_S = 1_800_000_000;
const NOW_MS = NOW_S * 1000;
/** The same vector apps/web/src/lib/public/visitor-proof.test.ts signs: the two sides agree on the message. */
const VECTOR = "a534685f4c01e1ec5a41df5836d97cbb450631a8e0c0bc955e2327ce0810a8e4";

const req = (headers) => new Request("http://fn.local/functions/v1/verify/x", { headers });
async function proved(visitor, { fn = "verify", ts = NOW_S, secret = SECRET, extra = {} } = {}) {
  const sig = await hmacHex(secret, proofMessage(fn, String(ts), visitor));
  return req({ [VISITOR_HEADER]: visitor, [VISITOR_TS_HEADER]: String(ts), [VISITOR_SIG_HEADER]: sig, ...extra });
}
const key = (r, opts = {}) => clientKey(r, { fn: "verify", secret: SECRET, nowMs: NOW_MS, ...opts });

test("[visitor-key] the proof is HMAC-SHA256 over the versioned message, hex, as the web server signs it", async () => {
  assert.equal(proofMessage("verify", "1800000000", "192.0.2.7"), "nutrivo-visitor/v1\nverify\n1800000000\n192.0.2.7");
  assert.equal(await hmacHex(SECRET, proofMessage("verify", "1800000000", "192.0.2.7")), VECTOR);
});

test("[visitor-key] a valid proof keys the request on the visitor it names, whatever address the gateway reports", async () => {
  const a = await key(await proved("192.0.2.7", { extra: { "x-forwarded-for": "203.0.113.9" } }));
  const b = await key(await proved("192.0.2.8", { extra: { "x-forwarded-for": "203.0.113.9" } }));
  assert.deepEqual(a, { key: "visitor:192.0.2.7", proof: "valid" });
  assert.deepEqual(b, { key: "visitor:192.0.2.8", proof: "valid" });
  assert.equal(refusedProof(a), false);
});

test("[visitor-key] no proof: the address the gateway reports, as before", async () => {
  assert.deepEqual(await key(req({ "x-forwarded-for": "198.51.100.4, 10.0.0.1" })),
                   { key: "address:198.51.100.4", proof: "absent" });
  assert.deepEqual(await key(req({ "x-real-ip": "198.51.100.5" })), { key: "address:198.51.100.5", proof: "absent" });
  assert.deepEqual(await key(req({})), { key: "address:unknown", proof: "absent" });
  assert.equal(addressOf(req({ "x-forwarded-for": " 198.51.100.6 " })), "198.51.100.6");
});

test("[visitor-key] a caller cannot name another identity: forged, stale, foreign or partial proofs fall back to the address", async () => {
  const addr = { "x-forwarded-for": "203.0.113.9" };
  const cases = [
    [await proved("192.0.2.7", { secret: "another-secret", extra: addr }), "invalid"],
    [await proved("192.0.2.7", { fn: "share", extra: addr }), "invalid"], // a proof for one function is not one for another
    [await proved("192.0.2.7", { ts: NOW_S - MAX_SKEW_S - 1, extra: addr }), "stale"],
    [await proved("192.0.2.7", { ts: NOW_S + MAX_SKEW_S + 1, extra: addr }), "stale"],
    [req({ ...addr, [VISITOR_HEADER]: "192.0.2.7" }), "malformed"],
    [req({ ...addr, [VISITOR_HEADER]: "192.0.2.7", [VISITOR_TS_HEADER]: String(NOW_S), [VISITOR_SIG_HEADER]: "zz" }), "malformed"],
    [await proved("x".repeat(129), { extra: addr }), "malformed"],
  ];
  for (const [r, proof] of cases) {
    const got = await key(r);
    assert.deepEqual(got, { key: "address:203.0.113.9", proof });
    assert.equal(refusedProof(got), true);
  }
  // A visitor named with a valid proof for itself never lands on another visitor's key.
  const tampered = await proved("192.0.2.7", { extra: addr });
  const headers = new Headers(tampered.headers);
  headers.set(VISITOR_HEADER, "192.0.2.99");
  assert.deepEqual(await key(new Request(tampered.url, { headers })), { key: "address:203.0.113.9", proof: "invalid" });
});

test("[visitor-key] without the secret the function trusts no visitor header, and still limits by address", async () => {
  const r = await proved("192.0.2.7", { extra: { "x-forwarded-for": "203.0.113.9" } });
  assert.deepEqual(await key(r, { secret: "" }), { key: "address:203.0.113.9", proof: "unconfigured" });
  assert.deepEqual(await key(r, { secret: undefined }), { key: "address:203.0.113.9", proof: "unconfigured" });
});

test("[visitor-key] a visitor key and an address key never share a budget, even for the same string", async () => {
  const visitor = await key(await proved("198.51.100.4"));
  const direct = await key(req({ "x-forwarded-for": "198.51.100.4" }));
  assert.notEqual(visitor.key, direct.key);
});
