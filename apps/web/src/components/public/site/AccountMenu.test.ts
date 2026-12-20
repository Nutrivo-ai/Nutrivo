import * as Sentry from "@sentry/nextjs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { readSignedInEmail } from "./AccountMenu";

vi.mock("@sentry/nextjs", () => ({ captureException: vi.fn() }));
vi.mock("@/lib/auth/actions", () => ({ signOut: vi.fn() }));
vi.mock("@/lib/supabase/client", () => ({ createClient: vi.fn() }));

const EMAIL = "person@example.com";
const reader = (getSession: () => Promise<unknown>) => ({ auth: { getSession } }) as Parameters<typeof readSignedInEmail>[0];

describe("readSignedInEmail", () => {
  beforeEach(() => vi.mocked(Sentry.captureException).mockClear());

  it("[T-316] a readable session gives the email, with nothing reported", async () => {
    const db = reader(async () => ({ data: { session: { user: { email: EMAIL } } }, error: null }));
    expect(await readSignedInEmail(db)).toBe(EMAIL);
    expect(await readSignedInEmail(reader(async () => ({ data: { session: null }, error: null })))).toBeNull();
    expect(Sentry.captureException).not.toHaveBeenCalled();
  });

  it("[T-316] a rejected session read leaves the header signed out and is reported to Sentry without personal data", async () => {
    const db = reader(async () => {
      throw new TypeError(`cookie for ${EMAIL} unreadable`);
    });
    expect(await readSignedInEmail(db)).toBeNull();
    expect(Sentry.captureException).toHaveBeenCalledTimes(1);
    const [err, ctx] = vi.mocked(Sentry.captureException).mock.calls[0];
    expect(String(err)).toContain("session read failed (TypeError)");
    expect(JSON.stringify([String(err), ctx])).not.toContain(EMAIL);
  });

  it("[T-316] a session read answered with an error is reported too", async () => {
    const db = reader(async () => ({ data: { session: null }, error: Object.assign(new Error("x"), { name: "AuthApiError", code: "session_not_found" }) }));
    expect(await readSignedInEmail(db)).toBeNull();
    expect(String(vi.mocked(Sentry.captureException).mock.calls[0][0])).toContain("AuthApiError session_not_found");
  });
});
