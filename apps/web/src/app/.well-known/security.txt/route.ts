import { SECURITY_TXT } from "@/lib/security-txt";

// D-40 (RFC 9116): the vulnerability-report contact, from lib/security-txt.ts. The handler reads nothing from the
// request, so Next prerenders it and the CDN serves the same text to everyone.
export function GET(): Response {
  return new Response(SECURITY_TXT, { status: 200, headers: { "content-type": "text/plain; charset=utf-8" } });
}
