import { describe, expect, it } from "vitest";
import { GET } from "@/app/.well-known/security.txt/route";
import { SECURITY_TXT_EXPIRES } from "./security-txt";

describe("GET /.well-known/security.txt (D-40, RFC 9116)", () => {
  it("answers 200 text/plain with the security contact", async () => {
    const response = GET();
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("text/plain; charset=utf-8");
    const body = await response.text();
    expect(body.split("\n")).toEqual(
      expect.arrayContaining([
        "Contact: mailto:security@nutrivo.ai",
        `Expires: ${SECURITY_TXT_EXPIRES}`,
        "Preferred-Languages: en, sv",
        "Canonical: https://nutrivo.ai/.well-known/security.txt",
        "Policy: https://nutrivo.ai/legal/privacy",
      ]),
    );
    expect(body).not.toContain("privacy@");
  });

  it("has an Expires at most a year ahead and not within 30 days (RFC 9116 §2.5.5)", () => {
    const expires = Date.parse(SECURITY_TXT_EXPIRES);
    const day = 24 * 60 * 60 * 1000;
    expect(expires - Date.now()).toBeGreaterThan(30 * day);
    expect(expires - Date.now()).toBeLessThan(366 * day);
  });
});
