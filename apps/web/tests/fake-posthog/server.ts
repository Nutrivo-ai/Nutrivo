// A fake PostHog for the local e2e run (D-39). scripts/ci/e2e.sh builds the web app with NEXT_PUBLIC_POSTHOG_KEY and
// NEXT_PUBLIC_POSTHOG_HOST pointing here, so posthog-js really starts in every test (with the options the product
// ships) and nothing reaches PostHog. It answers every ingestion and flags request with a 200 and records the path:
//   GET /__fake/requests   every request so far, as { path, body } with the body decoded (gzip-js or base64) to text,
//                          for tests that check PostHog ran and what it was sent
import http from "node:http";
import { gunzipSync } from "node:zlib";

export type SeenRequest = { path: string; body: string };

function decodeBody(raw: Buffer, compression: string | null): string {
  try {
    if (compression === "gzip-js" || (raw[0] === 0x1f && raw[1] === 0x8b)) return gunzipSync(raw).toString("utf8");
    const text = raw.toString("utf8");
    if (compression === "base64") {
      const data = new URLSearchParams(text).get("data") ?? text;
      return Buffer.from(data, "base64").toString("utf8");
    }
    return text;
  } catch {
    return raw.toString("utf8");
  }
}

export async function startFakePostHog(port: number): Promise<{ close: () => Promise<void> }> {
  const seen: SeenRequest[] = [];
  const server = http.createServer((req, res) => {
    // posthog-js sends XHRs with credentials, so the origin is echoed rather than "*".
    const origin = String(req.headers.origin ?? "");
    const cors: Record<string, string> = origin
      ? {
          "access-control-allow-origin": origin,
          "access-control-allow-credentials": "true",
          "access-control-allow-methods": "GET, POST, OPTIONS",
          "access-control-allow-headers": String(req.headers["access-control-request-headers"] ?? "content-type"),
          vary: "origin",
        }
      : {};
    const chunks: Buffer[] = [];
    req.on("data", (c: Buffer) => chunks.push(c));
    req.on("end", () => {
      const url = new URL(req.url ?? "/", "http://127.0.0.1");
      const path = url.pathname;
      if (req.method === "OPTIONS") {
        res.writeHead(204, cors);
        return res.end();
      }
      const json = (payload: unknown) => {
        res.writeHead(200, { ...cors, "content-type": "application/json" });
        res.end(JSON.stringify(payload));
      };
      if (path === "/__fake/requests") return json(seen);
      seen.push({ path, body: decodeBody(Buffer.concat(chunks), url.searchParams.get("compression")) });
      if (path.startsWith("/flags")) return json({ featureFlags: {}, featureFlagPayloads: {}, errorsWhileComputingFlags: false });
      return json({ status: 1 });
    });
  });
  await new Promise<void>((resolve) => server.listen(port, "127.0.0.1", resolve));
  return { close: () => new Promise<void>((resolve) => server.close(() => resolve())) };
}
