import { describe, expect, it, vi } from "vitest";

vi.mock("@sentry/nextjs", () => ({ captureException: vi.fn(), captureMessage: vi.fn() }));

import { describeRequest } from "./supplier";
import { openSharedReport } from "./share";
import { sampleReport, resetSampleMemo, SAMPLE_VISITOR } from "./sample-report";
import { makeLimiter, verifyReference } from "./verify";
import { hmacHex, proofMessage, reportMissingVisitorSecret, resetMissingVisitorSecretReport, visitorHeaders } from "./visitor-proof";

const SECRET = "test-secret-not-real";
/** The vector supabase/functions/_shared/client.test.mjs checks too: both sides sign the same message. */
const VECTOR = "a534685f4c01e1ec5a41df5836d97cbb450631a8e0c0bc955e2327ce0810a8e4";
const NOW = 1_800_000_000_000;
const REF = "N7QK42P9MXR31ABCDEFGHJKLMQ";
const TOKEN = "Abcdefghijklmnopqrstuvwxyz0123456789_-ABCDE";

function recorder(body: unknown) {
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const fetchFn = (async (url: string, init: RequestInit) => {
    calls.push({ url, headers: init.headers as Record<string, string> });
    return new Response(JSON.stringify(body), { status: 200 });
  }) as unknown as typeof fetch;
  return { calls, fetchFn };
}

describe("visitor proof for the public Edge Functions' rate limits", () => {
  it("[visitor-key] signs the versioned message with HMAC-SHA256, as the function checks it", async () => {
    expect(proofMessage("verify", "1800000000", "192.0.2.7")).toBe("nutrivo-visitor/v1\nverify\n1800000000\n192.0.2.7");
    expect(await hmacHex(SECRET, proofMessage("verify", "1800000000", "192.0.2.7"))).toBe(VECTOR);
    expect(await visitorHeaders("verify", "192.0.2.7", { secret: SECRET, now: () => NOW })).toEqual({
      "x-forwarded-for": "192.0.2.7",
      "x-nutrivo-visitor": "192.0.2.7",
      "x-nutrivo-visitor-ts": "1800000000",
      "x-nutrivo-visitor-sig": VECTOR,
    });
  });

  it("[visitor-key] without the secret, or for a visitor the function would not accept, sends no proof", async () => {
    expect(await visitorHeaders("verify", "192.0.2.7", { secret: "" })).toEqual({ "x-forwarded-for": "192.0.2.7" });
    expect(await visitorHeaders("share", "a b", { secret: SECRET })).toEqual({ "x-forwarded-for": "a b" });
    expect(await visitorHeaders("share", "x".repeat(129), { secret: SECRET })).toEqual({ "x-forwarded-for": "x".repeat(129) });
  });

  it("[visitor-key] [I04.main] /verify names its visitor to the verify function with a proof for verify", async () => {
    const { calls, fetchFn } = recorder({ status: "unknown" });
    await verifyReference(REF, { requestId: "r", visitor: "192.0.2.7" },
                          { url: "http://api.local", anonKey: "anon", fetchFn, now: () => NOW, limit: makeLimiter(10), visitorSecret: SECRET });
    expect(calls[0].headers["x-nutrivo-visitor"]).toBe("192.0.2.7");
    expect(calls[0].headers["x-nutrivo-visitor-sig"]).toBe(VECTOR);
  });

  it("[visitor-key] [I02.main] /share and the supplier portal sign for their own function", async () => {
    const share = recorder({ status: "unknown" });
    await openSharedReport(TOKEN, { requestId: "r", visitor: "192.0.2.7" },
                           { url: "http://api.local", anonKey: "anon", fetchFn: share.fetchFn, now: () => NOW, limit: makeLimiter(10), visitorSecret: SECRET });
    expect(share.calls[0].headers["x-nutrivo-visitor-sig"]).toBe(await hmacHex(SECRET, proofMessage("share", "1800000000", "192.0.2.7")));

    const supplier = recorder({ status: "unknown" });
    await describeRequest(TOKEN, { requestId: "r", visitor: "192.0.2.7" },
                          { url: "http://api.local/functions/v1/supplier-upload", anonKey: "anon", fetchFn: supplier.fetchFn, visitorSecret: SECRET });
    const h = supplier.calls[0].headers;
    expect(h["x-nutrivo-visitor"]).toBe("192.0.2.7");
    expect(h["x-nutrivo-visitor-sig"]).toBe(await hmacHex(SECRET, proofMessage("supplier-upload", h["x-nutrivo-visitor-ts"], "192.0.2.7")));
  });

  it("[visitor-key] the home page's sample report is its own signed caller, never a visitor's", async () => {
    resetSampleMemo();
    const seen: string[] = [];
    await sampleReport("r", REF, {
      now: () => NOW,
      verify: async (_ref, who) => {
        seen.push(who.visitor);
        return { kind: "answer", verification: { status: "unknown" } };
      },
    });
    expect(seen).toEqual([SAMPLE_VISITOR]);
    expect(SAMPLE_VISITOR).not.toMatch(/^[0-9a-f.:]+$/i);
    const { calls, fetchFn } = recorder({ status: "unknown" });
    await verifyReference(REF, { requestId: "r", visitor: SAMPLE_VISITOR },
                          { url: "http://api.local", anonKey: "anon", fetchFn, now: () => NOW, limit: makeLimiter(10), visitorSecret: SECRET });
    expect(calls[0].headers["x-nutrivo-visitor"]).toBe(SAMPLE_VISITOR);
    resetSampleMemo();
  });
});

describe("missing VISITOR_KEY_SECRET", () => {
  it("[visitor-key] is reported once per process in staging and prod, never locally or when set", () => {
    resetMissingVisitorSecretReport();
    const report = vi.fn();
    expect(reportMissingVisitorSecret("set", report, "prod")).toBe(false);
    expect(reportMissingVisitorSecret(undefined, report, "local")).toBe(false);
    expect(reportMissingVisitorSecret(undefined, report, undefined)).toBe(false);
    expect(reportMissingVisitorSecret(undefined, report, "staging")).toBe(true);
    expect(reportMissingVisitorSecret(undefined, report, "prod")).toBe(false);
    expect(report).toHaveBeenCalledTimes(1);
    resetMissingVisitorSecretReport();
  });
});
