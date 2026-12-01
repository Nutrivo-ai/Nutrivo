// D-40: where to report a vulnerability (RFC 9116). security@ is for security reports only; privacy@ stays for privacy
// and legal requests. Expires is about a year ahead and must be moved forward before it passes (RFC 9116 §2.5.5);
// lib/security-txt.test.ts fails once it is less than 30 days away.
export const SECURITY_TXT_EXPIRES = "2027-12-01T00:00:00.000Z";

export const SECURITY_TXT = [
  "Contact: mailto:security@nutrivo.ai",
  `Expires: ${SECURITY_TXT_EXPIRES}`,
  "Preferred-Languages: en, sv",
  "Canonical: https://nutrivo.ai/.well-known/security.txt",
  "Policy: https://nutrivo.ai/legal/privacy",
  "",
].join("\n");
