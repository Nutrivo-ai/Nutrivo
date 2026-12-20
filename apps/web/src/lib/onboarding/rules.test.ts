import { describe, expect, it } from "vitest";
import {
  AUTH_BUSY_PROBLEM,
  EMAIL_REFUSED_PROBLEM,
  ISO_COUNTRIES,
  STEPS,
  backTarget,
  canGoBackFrom,
  regionChosenLine,
  checkAccount, countryLabel, countryOf,
  isAuthBusy,
  readOperator,
  regionCards,
  signInPathAnswer,
  workspaceNameFromEmail,
  type JurisdictionRow,
} from "./rules";

const long = (n: number) => "w".repeat(n);

describe("workspaceNameFromEmail (S-ONB-001)", () => {
  it("names the workspace from the email domain, and says so", () => {
    expect(workspaceNameFromEmail("j.holm@haldenpet.com")).toEqual({ name: "Haldenpet", fromDomain: true });
    expect(workspaceNameFromEmail("a@north-feed.co.uk")).toEqual({ name: "North Feed", fromDomain: true });
  });

  it("uses the person's name for a personal mail provider, and does not claim it came from the domain", () => {
    expect(workspaceNameFromEmail("johanna@gmail.com", "Johanna Holm")).toEqual({ name: "Johanna Holm's workspace", fromDomain: false });
    expect(workspaceNameFromEmail("johanna@outlook.com")).toEqual({ name: "My workspace", fromDomain: false });
  });

  it("falls back the same way when the domain's first label is only separators", () => {
    expect(workspaceNameFromEmail("a@-.com", "Johanna Holm")).toEqual({ name: "Johanna Holm's workspace", fromDomain: false });
  });
});

describe("checkAccount (S-ONB-001)", () => {
  const ok = { email: "j@haldenpet.com", fullName: "Johanna Holm", password: long(12), workspaceName: "Haldenpet" };

  it("accepts three fields and a workspace name", () => expect(checkAccount(ok)).toBeNull());
  it("refuses an address that is not one", () => expect(checkAccount({ ...ok, email: "j@" })).toBe("email"));
  it("needs a name", () => expect(checkAccount({ ...ok, fullName: "  " })).toBe("name"));
  it("needs twelve characters, and reads no more than 72", () => {
    expect(checkAccount({ ...ok, password: long(11) })).toBe("password_short");
    expect(checkAccount({ ...ok, password: long(73) })).toBe("password_long");
  });
  it("keeps the workspace name within app.workspaces' 1 to 200 characters", () => {
    expect(checkAccount({ ...ok, workspaceName: "" })).toBe("workspace");
    expect(checkAccount({ ...ok, workspaceName: long(201) })).toBe("workspace");
  });
});

describe("readOperator (S-ONB-003, B01)", () => {
  it("reads the operator as printed, the country from the address, the approval number when there is one", () => {
    expect(readOperator({ name: " Halden Pet Nutrition AB ", address: "Industrivägen 4, 412 63 Göteborg, SE", approval: "SE 14 2231 α" })).toEqual({
      ok: true,
      operator: { name: "Halden Pet Nutrition AB", address: "Industrivägen 4, 412 63 Göteborg, SE", country: "SE", approval_number: "SE 14 2231 α" },
    });
    expect(readOperator({ name: "Halden", address: "Hauptstraße 1, 10115 Berlin DE", approval: " " })).toEqual({
      ok: true,
      operator: { name: "Halden", address: "Hauptstraße 1, 10115 Berlin DE", country: "DE" },
    });
  });

  it("refuses an address that does not end with an ISO 3166-1 code, and converts nothing", () => {
    for (const address of ["10 Downing Street, London, UK", "Ermou 1, 105 63 Athens, EL", "Keizersgracht 1, 1012 AB", "Industrivägen 4, Göteborg, Sweden", "Industrivägen 4, Göteborg, se"]) {
      expect(readOperator({ name: "Halden", address, approval: "" })).toEqual({ ok: false, problem: "country" });
    }
  });

  it("reads GB, and DE even where the address may mean Delaware: the screen shows which country is saved", () => {
    expect(readOperator({ name: "Halden UK Ltd", address: "1 Mill Lane, Leeds LS1 4AB, GB", approval: "" })).toEqual({
      ok: true,
      operator: { name: "Halden UK Ltd", address: "1 Mill Lane, Leeds LS1 4AB, GB", country: "GB" },
    });
    expect(countryOf("1 Main Street, Wilmington, DE")).toBe("DE");
    expect(countryLabel("DE")).toBe("DE · Germany");
    expect(countryLabel("SE")).toBe("SE · Sweden");
  });

  it("knows every assigned ISO 3166-1 alpha-2 code and nothing else", () => {
    expect(ISO_COUNTRIES.size).toBe(249);
    for (const notACode of ["UK", "EL", "EU", "AB", "XK"]) expect(ISO_COUNTRIES.has(notACode)).toBe(false);
  });

  it("needs a name and an address, and keeps set_default_operator's limits", () => {
    expect(readOperator({ name: "", address: "x, SE", approval: "" })).toEqual({ ok: false, problem: "name" });
    expect(readOperator({ name: "Halden", address: "", approval: "" })).toEqual({ ok: false, problem: "address" });
    expect(readOperator({ name: "Halden", address: "x, SE", approval: long(101) })).toEqual({ ok: false, problem: "approval" });
  });
});

describe("regionCards (S-ONB-002)", () => {
  const rows: JurisdictionRow[] = [
    { id: "EU", parent_id: null, node_type: "region", languages: [] },
    ...["DE", "FR", "NL", "IT", "SE", "FI"].map((c) => ({ id: `EU-${c}`, parent_id: "EU", node_type: "country", languages: [c.toLowerCase()] })),
    { id: "EU-BE", parent_id: "EU", node_type: "country", languages: ["nl", "fr", "de"] },
    { id: "UK", parent_id: null, node_type: "region", languages: ["en"] },
    { id: "UK-GB", parent_id: "UK", node_type: "country", languages: ["en"] },
    { id: "UK-NI", parent_id: "UK", node_type: "country", languages: ["en"] },
    { id: "US", parent_id: null, node_type: "region", languages: ["en"] },
    { id: "US-FED", parent_id: "US", node_type: "federal", languages: ["en"] },
    ...["TX", "CA", "NY"].map((s) => ({ id: `US-${s}`, parent_id: "US", node_type: "state", languages: ["en"] })),
  ];

  it("counts what ref.jurisdictions holds, with the design's featured nodes first", () => {
    expect(regionCards(rows).map(({ id, meta, nodes }) => ({ id, meta, nodes }))).toEqual([
      { id: "EU", meta: "7 MEMBER STATES · 6 LANGUAGES", nodes: ["EU · DE", "EU · FR", "EU · NL", "EU · IT", "+ 3 more"] },
      { id: "UK", meta: "2 NODES · ENGLISH", nodes: ["UK · GB", "UK · NI"] },
      { id: "US", meta: "FEDERAL + 3 STATES", nodes: ["US · Federal", "US · TX", "US · CA", "+ 1 more"] },
    ]);
  });

  it("leaves out a region that is not in the reference data", () => {
    expect(regionCards(rows.filter((r) => !r.id.startsWith("US"))).map((r) => r.id)).toEqual(["EU", "UK"]);
  });
});

describe("signInPathAnswer (S-ONB-001, A01.fail.1, issue 266)", () => {
  it("[A01.fail.1] a sign-in link that was sent reads as sent", () => {
    expect(signInPathAnswer(null, "owner@acme.example")).toEqual({ status: "sent", email: "owner@acme.example" });
  });

  it("[A01.fail.1] issue 266: a failed send is a problem, never sent", () => {
    const answer = signInPathAnswer({ status: 400, code: "email_address_invalid" }, "owner@acme.example");
    expect(answer.status).toBe("problem");
    expect(answer).toEqual({ status: "problem", problem: EMAIL_REFUSED_PROBLEM });
  });

  it("[A01.fail.1] issue 266: any non-busy refusal gets the new-account path's generic refusal", () => {
    for (const code of ["email_address_invalid", "email_address_not_authorized", "validation_failed", "unexpected"]) {
      expect(signInPathAnswer({ status: 422, code }, "a@acme.example")).toEqual({ status: "problem", problem: EMAIL_REFUSED_PROBLEM });
    }
  });

  it("[A01.fail.1] a busy Supabase Auth gets AUTH_BUSY, as on the new-account path", () => {
    for (const error of [{ status: 429 }, { status: 503 }, { status: 400, code: "over_email_send_rate_limit" }, {}]) {
      expect(isAuthBusy(error)).toBe(true);
      expect(signInPathAnswer(error, "a@acme.example")).toEqual({ status: "problem", problem: AUTH_BUSY_PROBLEM });
    }
  });

  it("the refusal never names the account or the address", () => {
    expect(EMAIL_REFUSED_PROBLEM).not.toMatch(/already|exists|registered|account/i);
    expect(EMAIL_REFUSED_PROBLEM).not.toContain("@");
  });
});

describe("Back on the onboarding step shown (T-314)", () => {
  it("[T-314] Back works on the check-email screen and on step 03, and the rail follows the step shown", () => {
    expect(canGoBackFrom(1, { sent: false, reviewing: false })).toBe(false); // the first screen
    expect(canGoBackFrom(1, { sent: true, reviewing: false })).toBe(true); // to correct the address
    expect(canGoBackFrom(2, { sent: false, reviewing: false })).toBe(false); // the account exists
    expect(canGoBackFrom(3, { sent: false, reviewing: false })).toBe(true);
    expect(canGoBackFrom(3, { sent: false, reviewing: true })).toBe(false);
    expect(backTarget(3, { sent: false, reviewing: true })).toBe(2);
    expect(backTarget(3, { sent: false, reviewing: false })).toBe(3);
    expect(STEPS[2]).toBe("Your first recipe"); // step 03's heading and its rail label, as the design
  });
});

describe("regionChosenLine", () => {
  it("[T-316] step 02 as chosen names the workspace's entitled regions and plan, not a fixed EU on Free", () => {
    expect(regionChosenLine("Back Rail", ["EU"], "free")).toBe("Back Rail covers the EU on Free.");
    expect(regionChosenLine("Back Rail", ["UK"], "starter")).toBe("Back Rail covers the UK on Starter.");
    expect(regionChosenLine("Back Rail", ["EU", "UK"], "standard")).toBe("Back Rail covers the EU and the UK on Standard.");
    expect(regionChosenLine("Back Rail", ["EU", "UK", "US"], "advanced")).toBe(
      "Back Rail covers the EU, the UK and the US on Advanced.",
    );
  });

  it("[T-316] no region reads as none, and an unknown region or plan is shown as it is", () => {
    expect(regionChosenLine("Back Rail", [], "free")).toBe("Back Rail has no region in its plan yet.");
    expect(regionChosenLine("Back Rail", ["APAC"], "pilot")).toBe("Back Rail covers APAC on pilot.");
  });
});
