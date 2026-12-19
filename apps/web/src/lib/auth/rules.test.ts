import { describe, expect, it } from "vitest";
import {
  CONTINUE,
  EXPIRED_LINK,
  callbackFailure,
  enrolCopy,
  enrolReason,
  checkPassword,
  linkType,
  mfaGate,
  minutesLeft,
  needsStepUp,
  RESET_AFTER_MFA,
  safeNext,
  signInHref,
  isBusinessEmailRefusal,
  oauthFailure,
  PROVIDERS,
  providerChoice,
  SIGN_IN_PROBLEM,
  signInProblem,
} from "./rules";

describe("safeNext: where sign-in returns to", () => {
  it("keeps a page of ours, with its query", () => {
    expect(safeNext("/w/abc/board?x=1")).toBe("/w/abc/board?x=1");
  });

  it.each(["//evil.test/w", "/\\evil.test", "https://evil.test/", "javascript:alert(1)", "w/abc", "/w/\u0000x", ""])(
    "never sends anybody off-site: %j falls back",
    (next) => {
      expect(safeNext(next)).toBe(CONTINUE);
    },
  );

  it("falls back when nothing was asked for", () => {
    expect(safeNext(null)).toBe(CONTINUE);
    expect(safeNext(undefined, "/x")).toBe("/x");
  });

  it("carries a page into /sign-in, and leaves the default out", () => {
    expect(signInHref("/w/abc/board")).toBe("/sign-in?next=%2Fw%2Fabc%2Fboard");
    expect(signInHref(CONTINUE)).toBe("/sign-in");
    expect(signInHref("//evil.test")).toBe("/sign-in");
  });
});

describe("checkPassword: S-REC-002", () => {
  it("[A07.main] accepts twelve characters or more, typed twice", () => {
    expect(checkPassword("twelve chars", "twelve chars")).toEqual({ ok: true, strength: "fair" });
  });

  it("reads a passphrase of four words as strong, with no symbol demanded", () => {
    expect(checkPassword("copper kettle river lamp", "copper kettle river lamp")).toEqual({ ok: true, strength: "strong" });
  });

  it("refuses a short password, a mismatch and one bcrypt would cut", () => {
    expect(checkPassword("short", "short")).toEqual({ ok: false, problem: "short" });
    expect(checkPassword("twelve chars", "twelve charz")).toEqual({ ok: false, problem: "mismatch" });
    expect(checkPassword("x".repeat(73), "x".repeat(73))).toEqual({ ok: false, problem: "long" });
  });
});

describe("mfaGate: two-step at sign-in", () => {
  it("[A02.fail.2] a signer without TOTP enrols before entering a workspace", () => {
    expect(mfaGate({ currentLevel: "aal1", nextLevel: "aal1" }, true)).toBe("enrol");
  });

  it("[A02.must.2] a person with a verified factor proves it before anything else (aal2)", () => {
    expect(mfaGate({ currentLevel: "aal1", nextLevel: "aal2" }, true)).toBe("challenge");
    expect(mfaGate({ currentLevel: "aal1", nextLevel: "aal2" }, false)).toBe("challenge");
  });

  it("[A02.must.2] a signer at aal2 goes on", () => {
    expect(mfaGate({ currentLevel: "aal2", nextLevel: "aal2" }, true)).toBe("ok");
  });

  it("a person without signing authority or a factor is not forced to enrol", () => {
    expect(mfaGate({ currentLevel: "aal1", nextLevel: "aal1" }, false)).toBe("ok");
  });
});

describe("enrolReason: the two-step setup copy states the real reason (T-314 item 6)", () => {
  it("[T-314] a signer is told signing authority requires it, whatever else they are", () => {
    expect(enrolReason({ signer: true, staff: true, admin: true })).toBe("signing");
    expect(enrolCopy("signing")).toMatch(/holds signing authority, so .* is required/);
  });

  it("[T-314] staff without a grant are told the console requires it, never that they hold signing authority", () => {
    expect(enrolReason({ signer: false, staff: true, admin: true })).toBe("staff");
    expect(enrolCopy("staff")).toMatch(/Nutrivo staff .* is required/);
    expect(enrolCopy("staff")).not.toMatch(/signing authority/);
  });

  it("[T-314] an admin is told it is recommended, not required", () => {
    expect(enrolReason({ signer: false, staff: false, admin: true })).toBe("admin");
    expect(enrolCopy("admin")).toMatch(/recommended for every admin/);
    expect(enrolCopy("admin")).not.toMatch(/required|signing authority/);
  });

  it("[T-314] anybody else chose it, and the copy claims no requirement", () => {
    expect(enrolReason({ signer: false, staff: false, admin: false })).toBe("chosen");
    expect(enrolCopy("chosen")).not.toMatch(/required|signing authority|recommended/);
  });
});

describe("needsStepUp: a reset for an account with two-step", () => {
  it("[A07.main] a reset link's aal1 session proves the second factor before setting a password", () => {
    expect(needsStepUp({ currentLevel: "aal1", nextLevel: "aal2" })).toBe(true);
    expect(RESET_AFTER_MFA).toBe("/auth/mfa?next=%2Fauth%2Freset");
    expect(safeNext("/auth/reset")).toBe("/auth/reset");
  });

  it("goes straight to the new password without a factor, or once at aal2", () => {
    expect(needsStepUp({ currentLevel: "aal1", nextLevel: "aal1" })).toBe(false);
    expect(needsStepUp({ currentLevel: "aal2", nextLevel: "aal2" })).toBe(false);
  });
});

describe("callbackFailure: email links", () => {
  it("[A07.fail.1] an expired or used link lands on the Account Recovery page", () => {
    const expired = new URLSearchParams("error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid");
    expect(callbackFailure(expired)).toBe(EXPIRED_LINK);
  });

  it("[A07.fail.1] a link carrying nothing to verify is treated as expired", () => {
    expect(callbackFailure(new URLSearchParams(""))).toBe(EXPIRED_LINK);
  });

  it("lets a code or a token hash through to be verified", () => {
    expect(callbackFailure(new URLSearchParams("code=abc"))).toBeNull();
    expect(callbackFailure(new URLSearchParams("token_hash=abc&type=recovery"))).toBeNull();
  });

  it("verifies only the email-link types it knows", () => {
    expect(linkType("recovery")).toBe("recovery");
    expect(linkType("magiclink")).toBe("magiclink");
    expect(linkType("sms")).toBeNull();
    expect(linkType(null)).toBeNull();
  });
});

describe("minutesLeft: the reset link's hour", () => {
  const sent = "2026-10-23T10:00:00Z";
  it("counts down from an hour after the reset was asked for", () => {
    expect(minutesLeft(sent, Date.parse("2026-10-23T10:13:30Z"))).toBe(47);
  });

  it("never reads below zero, and says nothing without a time", () => {
    expect(minutesLeft(sent, Date.parse("2026-10-23T12:00:00Z"))).toBe(0);
    expect(minutesLeft(null, 0)).toBeNull();
    expect(minutesLeft("not a date", 0)).toBeNull();
  });
});

describe("T-109 business sign-in (D-27)", () => {
  it("[T-109] knows the two providers by the value their button posts, and nothing else", () => {
    expect(providerChoice("google")).toBe("google");
    expect(providerChoice("microsoft")).toBe("microsoft");
    expect(PROVIDERS.microsoft).toBe("azure");
    for (const v of ["azure", "github", "", null, undefined]) expect(providerChoice(v)).toBeNull();
  });

  it("[T-109] recognises the hook's refusal by its marker, whatever the wording after it", () => {
    expect(isBusinessEmailRefusal({ message: "business_email_required: Nutrivo accounts use a work email address." })).toBe(true);
    expect(isBusinessEmailRefusal({ message: "Email rate limit exceeded" })).toBe(false);
    expect(isBusinessEmailRefusal(null)).toBe(false);
  });

  it("[T-109] a refused Google or Microsoft sign-in returns to /sign-in with the business-email problem and the page asked for", () => {
    const params = new URLSearchParams({
      via: "oauth",
      next: "/w/abc/board",
      error: "server_error",
      error_description: "business_email_required: Nutrivo accounts use a work email address.",
    });
    expect(oauthFailure(params)).toBe(`/sign-in?problem=business_email&next=${encodeURIComponent("/w/abc/board")}`);
  });

  it("[T-109] any other provider error is the generic problem, and never carries an off-site next", () => {
    const params = new URLSearchParams({ via: "oauth", next: "//evil.test", error: "access_denied", error_description: "<b>x</b>" });
    expect(oauthFailure(params)).toBe("/sign-in?problem=provider");
  });

  it("[T-109] email links keep their own failure path, and an OAuth code goes on to the exchange", () => {
    expect(oauthFailure(new URLSearchParams({ error: "access_denied" }))).toBeNull();
    expect(oauthFailure(new URLSearchParams({ via: "oauth", code: "abc" }))).toBeNull();
    expect(callbackFailure(new URLSearchParams({ via: "oauth", code: "abc" }))).toBeNull();
  });

  it("[T-109] /sign-in shows only the fixed problems", () => {
    expect(signInProblem("business_email")).toBe("business_email");
    expect(signInProblem("provider")).toBe("provider");
    expect(signInProblem("<script>")).toBeNull();
    expect(SIGN_IN_PROBLEM.business_email).toMatch(/work email/);
  });
});
