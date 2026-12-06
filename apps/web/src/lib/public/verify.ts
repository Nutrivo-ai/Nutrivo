// Public verification (I04, S-WEB-003 to 009, contract 8). The page asks the `verify` Edge Function, which calls
// public.verify_reference and nothing else, and shows only what that answers: current, superseded or unknown, with the
// issue date, the ruleset version and whether Not assessed items existed. Never the workspace, the product, the label
// or the findings. The answer does not depend on the workspace's subscription or closure (BE-36).
import * as Sentry from "@sentry/nextjs";
import { FUNCTION_REGION } from "./region";
import { visitorHeaders, reportMissingVisitorSecret } from "./visitor-proof";

/** The same shape the function accepts (supabase/functions/verify/verify.js); anything else is unknown at once. */
export const REF_PATTERN = /^[A-Za-z0-9-]{20,64}$/;

export type Verification =
  | { status: "current" | "superseded"; issued_at: string; ruleset_version: string; has_not_assessed: boolean }
  | { status: "unknown" };

export type VerifyOutcome =
  | { kind: "answer"; verification: Verification }
  | { kind: "rate_limited"; retryAfter: number }
  | { kind: "unavailable" };

/** The design prints the issue date in full ("25 August 2026"), in UTC so every reader sees the same day. */
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

const UNKNOWN: Verification = { status: "unknown" };
const TIMEOUT_MS = 5_000;

/** A reference as typed or pasted: surrounding whitespace dropped, nothing else changed (exact match, I04.fail.1). */
export function normaliseRef(raw: string | string[] | undefined | null): string {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value) return "";
  try {
    return decodeURIComponent(value).trim();
  } catch {
    return value.trim();
  }
}

/** Accepts the function's answer only in the shape BE-28 allows; anything else is not trusted as an answer. */
export function parseVerification(body: unknown): Verification | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (b.status === "unknown") return UNKNOWN;
  if ((b.status === "current" || b.status === "superseded") && typeof b.issued_at === "string"
      && typeof b.ruleset_version === "string" && typeof b.has_not_assessed === "boolean") {
    return { status: b.status, issued_at: b.issued_at, ruleset_version: b.ruleset_version,
             has_not_assessed: b.has_not_assessed };
  }
  return null;
}

/**
 * The fields of the result card, in the design's order (S-WEB-004, 005): reference, issue date and ruleset. Whether
 * items were left not assessed is the card's "Lists items not assessed" chip. An unknown reference has no fields.
 */
export function verificationFacts(ref: string, v: Verification): { k: string; v: string }[] {
  if (v.status === "unknown") return [];
  return [
    { k: "Reference", v: ref },
    { k: "Issued", v: DAY.format(new Date(v.issued_at)) },
    { k: "Ruleset", v: v.ruleset_version },
  ];
}

export type ResultKind = Verification["status"] | "rate_limited" | "unavailable" | "loading";

/**
 * The words of each result (S-WEB-004 to 009) with the build notes' copy (spec/screens.yaml): Superseded means a rule
 * the report relied on changed after it was issued, so it never reads "A newer result exists"; Unavailable does not
 * point at a status page, which 1.0 does not have (decision 6 on issue 370). Never a guess: an unknown reference reads
 * the same whatever was typed (I04.fail.1).
 */
export const RESULT_COPY: Record<ResultKind, { eyebrow: string; title: string; sub?: string; role: "status" | "alert" }> = {
  current: { eyebrow: "Verified", title: "This report is current", role: "status" },
  superseded: {
    eyebrow: "Superseded",
    title: "The rules behind this report have changed since it was issued.",
    sub: "It was current when issued.",
    role: "status",
  },
  unknown: { eyebrow: "No verified report", title: "We can’t find a report with this reference", sub: "Check the code and try again.", role: "alert" },
  rate_limited: { eyebrow: "Too many attempts", title: "Try again in a minute", role: "alert" },
  unavailable: { eyebrow: "Service unavailable", title: "Verification is unavailable right now", sub: "Try again shortly.", role: "alert" },
  loading: { eyebrow: "Checking", title: "Checking the reference…", role: "status" },
};

export function resultKind(outcome: VerifyOutcome): ResultKind {
  return outcome.kind === "answer" ? outcome.verification.status : outcome.kind;
}

/**
 * Best-effort fixed window per visitor, in this server instance's memory (plan on #48, Q2). The function limits again
 * per client (this visitor, named with a signed proof: visitor-proof.ts) and per instance; a shared limiter is T-1103's.
 */
export function makeLimiter(perMinute: number, maxClients = 10_000) {
  let windowStart = -Infinity;
  const used = new Map<string, number>();
  return (client: string, nowMs: number): { ok: boolean; retryAfter: number } => {
    if (nowMs - windowStart >= 60_000) {
      windowStart = nowMs;
      used.clear();
    }
    const retryAfter = Math.max(1, Math.ceil((windowStart + 60_000 - nowMs) / 1000));
    const n = used.get(client) ?? 0;
    if (n >= perMinute || (n === 0 && used.size >= maxClients)) return { ok: false, retryAfter };
    used.set(client, n + 1);
    return { ok: true, retryAfter: 0 };
  };
}

export const PER_VISITOR_PER_MINUTE = 30;
const visitorLimit = makeLimiter(PER_VISITOR_PER_MINUTE);

/**
 * The visitor as the nearest proxy reports it (on Vercel, the client's real address: Vercel overwrites
 * X-Forwarded-For and X-Real-IP). Named to the function with a signed proof so its own limit is per visitor too.
 */
export function visitorOf(headers: Headers): string {
  const forwarded = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return forwarded || headers.get("x-real-ip") || "unknown";
}

type Deps = {
  url?: string;
  anonKey?: string;
  fetchFn?: typeof fetch;
  now?: () => number;
  limit?: ReturnType<typeof makeLimiter>;
  /** VISITOR_KEY_SECRET: signs the visitor for the function's per-client limit (visitor-proof.ts). */
  visitorSecret?: string;
};

export async function verifyReference(
  ref: string,
  { requestId, visitor }: { requestId: string | null; visitor: string },
  deps: Deps = {},
): Promise<VerifyOutcome> {
  const {
    url = process.env.NEXT_PUBLIC_SUPABASE_URL,
    anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY,
    fetchFn = fetch,
    now = Date.now,
    limit = visitorLimit,
    visitorSecret = process.env.VISITOR_KEY_SECRET,
  } = deps;
  const gate = limit(visitor, now());
  if (!gate.ok) return { kind: "rate_limited", retryAfter: gate.retryAfter };
  if (!REF_PATTERN.test(ref)) return { kind: "answer", verification: UNKNOWN };
  if (!url || !anonKey) {
    Sentry.captureMessage("verify: Supabase URL or anon key missing", { level: "error", tags: { request_id: requestId ?? "" } });
    return { kind: "unavailable" };
  }
  reportMissingVisitorSecret(visitorSecret, () =>
    Sentry.captureMessage("VISITOR_KEY_SECRET is missing: every visitor shares one rate limit at the functions", { level: "error" }),
  );
  let res: Response;
  try {
    res = await fetchFn(`${url.replace(/\/$/, "")}/functions/v1/verify/${encodeURIComponent(ref)}`, {
      method: "GET",
      headers: {
        apikey: anonKey,
        Authorization: `Bearer ${anonKey}`,
        // The visitor, signed, so the function's per-client limit is this visitor's own (visitor-proof.ts).
        ...(await visitorHeaders("verify", visitor, { secret: visitorSecret, now })),
        // Run the function in Frankfurt, next to the database, whoever calls (D-02, non-negotiable 10): without it the
        // platform picks the region nearest the caller, and each database read crosses to eu-central-1 (issue 311).
        "x-region": FUNCTION_REGION,
        ...(requestId ? { "x-request-id": requestId } : {}),
      },
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    Sentry.captureException(err, { tags: { request_id: requestId ?? "", fn: "verify" } });
    return { kind: "unavailable" };
  }
  if (res.status === 429) {
    return { kind: "rate_limited", retryAfter: Math.max(1, Number(res.headers.get("retry-after")) || 60) };
  }
  const verification = res.ok ? parseVerification(await res.json().catch(() => null)) : null;
  if (!verification) {
    Sentry.captureMessage(`verify: unexpected answer from the function (${res.status})`, {
      level: "error",
      tags: { request_id: requestId ?? "", fn: "verify" },
    });
    return { kind: "unavailable" };
  }
  return { kind: "answer", verification };
}
