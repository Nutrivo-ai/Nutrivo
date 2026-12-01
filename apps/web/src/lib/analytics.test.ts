import posthog from "posthog-js";
import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetMember, identifyMember, initAnalytics, posthogOptions, track } from "./analytics";

vi.mock("posthog-js", () => ({
  default: {
    init: vi.fn(),
    capture: vi.fn(),
    identify: vi.fn(),
    register: vi.fn(),
    unregister: vi.fn(),
    reset: vi.fn(),
    get_distinct_id: vi.fn(() => "anon-1"),
    __loaded: false,
  },
}));

const HOST = "https://eu.i.posthog.com";

describe("PostHog options (D-25)", () => {
  it("turns every automatic capture off", () => {
    expect(posthogOptions(HOST)).toMatchObject({
      api_host: HOST,
      autocapture: false,
      capture_pageview: false,
      capture_pageleave: false,
      capture_heatmaps: false,
      capture_dead_clicks: false,
      capture_exceptions: false,
      capture_performance: false,
      rageclick: false,
      disable_session_recording: true,
      disable_surveys: true,
    });
  });

  it("stores nothing on the device: memory persistence and no persistence writes (D-39)", () => {
    expect(posthogOptions(HOST)).toMatchObject({
      persistence: "memory",
      disable_persistence: true,
      person_profiles: "identified_only",
      reuseAnonymousId: true,
      save_referrer: false,
      save_campaign_params: false,
      disable_product_tours: true,
      disable_conversations: true,
      disable_web_experiments: true,
      disable_external_dependency_loading: true,
    });
  });

  it("never records sessions or captures automatically (D-25, D-39)", () => {
    const options = posthogOptions(HOST);
    expect(options.autocapture).toBe(false);
    expect(options.capture_pageview).toBe(false);
    expect(options.disable_session_recording).toBe(true);
    expect(options).not.toHaveProperty("cookieless_mode");
    expect(options).not.toHaveProperty("bootstrap");
  });
});

describe("initAnalytics", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.mocked(posthog.init).mockClear();
  });

  it("starts PostHog in the browser with the D-25 options", () => {
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_KEY", "phc_test");
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_HOST", HOST);
    vi.stubGlobal("window", {});
    expect(initAnalytics()).toBe(true);
    expect(posthog.init).toHaveBeenCalledWith("phc_test", posthogOptions(HOST));
  });

  it("stays off without a key or host", () => {
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_KEY", "");
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_HOST", HOST);
    vi.stubGlobal("window", {});
    expect(initAnalytics()).toBe(false);
    expect(posthog.init).not.toHaveBeenCalled();
  });

  it("never starts on the server", () => {
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_KEY", "phc_test");
    vi.stubEnv("NEXT_PUBLIC_POSTHOG_HOST", HOST);
    expect(initAnalytics()).toBe(false);
    expect(posthog.init).not.toHaveBeenCalled();
  });
});

describe("track", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.mocked(posthog.capture).mockClear();
    (posthog as unknown as { __loaded: boolean }).__loaded = false;
  });

  it("sends nothing when PostHog was not started", () => {
    vi.stubGlobal("window", {});
    expect(track("workspace_created", { workspace_id: "w1" })).toBe(false);
    expect(posthog.capture).not.toHaveBeenCalled();
  });

  it("sends a docs/17 event with its ids once PostHog is started", () => {
    vi.stubGlobal("window", {});
    (posthog as unknown as { __loaded: boolean }).__loaded = true;
    expect(track("workspace_created", { workspace_id: "w1", plan: "free" })).toBe(true);
    expect(posthog.capture).toHaveBeenCalledWith("workspace_created", { workspace_id: "w1", plan: "free" });
  });
});

describe("identifyMember and forgetMember (D-39)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
    (posthog as unknown as { __loaded: boolean }).__loaded = false;
  });

  it("does nothing when PostHog was not started", () => {
    vi.stubGlobal("window", {});
    expect(identifyMember("u1", "w1")).toBe(false);
    expect(forgetMember()).toBe(false);
    expect(posthog.identify).not.toHaveBeenCalled();
    expect(posthog.reset).not.toHaveBeenCalled();
  });

  it("identifies by the user id alone, with no person properties, and attaches the workspace id", () => {
    vi.stubGlobal("window", {});
    (posthog as unknown as { __loaded: boolean }).__loaded = true;
    expect(identifyMember("u1", "w1")).toBe(true);
    expect(posthog.identify).toHaveBeenCalledWith("u1");
    expect(posthog.register).toHaveBeenCalledWith({ workspace_id: "w1" });
  });

  it("does not identify again when already identified, and drops the workspace id outside a workspace", () => {
    vi.stubGlobal("window", {});
    (posthog as unknown as { __loaded: boolean }).__loaded = true;
    vi.mocked(posthog.get_distinct_id).mockReturnValueOnce("u1");
    identifyMember("u1");
    expect(posthog.identify).not.toHaveBeenCalled();
    expect(posthog.unregister).toHaveBeenCalledWith("workspace_id");
  });

  it("forgets the person with a reset", () => {
    vi.stubGlobal("window", {});
    (posthog as unknown as { __loaded: boolean }).__loaded = true;
    expect(forgetMember()).toBe(true);
    expect(posthog.reset).toHaveBeenCalledOnce();
  });
});
