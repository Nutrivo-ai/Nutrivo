import { describe, expect, it } from "vitest";
import { envelopeItemTypes, isTelemetry, posthogHost } from "./telemetry";

const SENTRY = "https://o1.ingest.de.sentry.io/api/42/envelope/?sentry_version=7&sentry_key=k&sentry_client=sentry.javascript.nextjs%2F11.17.0";
const envelope = (...types: string[]) =>
  [JSON.stringify({ sent_at: "2026-11-30T10:53:16Z" }), ...types.flatMap((type) => [JSON.stringify({ type }), JSON.stringify({ x: 1 })])].join("\n");

describe("telemetry, not writes (N02.must.1)", () => {
  it("reads the item types of a Sentry envelope", () => {
    expect(envelopeItemTypes(envelope("transaction", "client_report"))).toEqual(["transaction", "client_report"]);
    expect(envelopeItemTypes(null)).toEqual([]);
    expect(envelopeItemTypes("not json")).toEqual([]);
  });

  it("leaves out a Sentry envelope that carries only a transaction, a session or a client report", () => {
    expect(isTelemetry(SENTRY, envelope("transaction"), {})).toBe(true);
    expect(isTelemetry(SENTRY, envelope("session", "client_report"), {})).toBe(true);
  });

  it("never leaves out an error sent to Sentry, nor an envelope it cannot read", () => {
    expect(isTelemetry(SENTRY, envelope("transaction", "event"), {})).toBe(false);
    expect(isTelemetry(SENTRY, envelope("event"), {})).toBe(false);
    expect(isTelemetry(SENTRY, null, {})).toBe(false);
  });

  it("only Sentry's ingest is Sentry: the same path on another host is a write", () => {
    expect(isTelemetry("https://staging.example/api/42/envelope/", envelope("transaction"), {})).toBe(false);
    expect(isTelemetry("https://sentry.io.example.com/api/42/envelope/", envelope("transaction"), {})).toBe(false);
  });

  it("PostHog's host from the build's name or Infisical's canonical one, and nothing else", () => {
    expect(posthogHost({ NEXT_PUBLIC_POSTHOG_HOST: "http://127.0.0.1:12112" })).toBe("http://127.0.0.1:12112");
    expect(posthogHost({ POSTHOG_HOST: "https://eu.i.posthog.com/" })).toBe("https://eu.i.posthog.com");
    expect(isTelemetry("https://eu.i.posthog.com/flags/?v=2", null, { POSTHOG_HOST: "https://eu.i.posthog.com" })).toBe(true);
    expect(isTelemetry("https://eu.i.posthog.com.evil.test/e/", null, { POSTHOG_HOST: "https://eu.i.posthog.com" })).toBe(false);
    expect(isTelemetry("https://eu.i.posthog.com/e/", null, {})).toBe(false);
    expect(isTelemetry("https://staging.example/rest/v1/rpc/x", null, { POSTHOG_HOST: "https://eu.i.posthog.com" })).toBe(false);
  });
});
