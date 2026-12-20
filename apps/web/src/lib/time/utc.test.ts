import { afterEach, describe, expect, it, vi } from "vitest";
import { formatUtc } from "./utc";

// 23:30 UTC on 31 Dec is already 1 Jan in Berlin and still 31 Dec in New York: the zone shows if it leaks.
const EDGE = "2026-12-31T23:30:05Z";

describe("formatUtc", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("[T-316] renders a check timestamp in UTC and labels it UTC", () => {
    expect(formatUtc("2026-12-18T14:05:00Z")).toBe("18 Dec 2026, 14:05 UTC");
    expect(formatUtc("2026-12-18T15:05:00+01:00")).toBe("18 Dec 2026, 14:05 UTC");
    expect(formatUtc("2026-09-04T09:41:00Z")).toBe("4 Sep 2026, 09:41 UTC"); // "Sep", never ICU's "Sept"
  });

  it("[T-316] every style reads the UTC fields, whatever the runtime's zone", () => {
    for (const tz of ["Europe/Berlin", "America/New_York", "Asia/Tokyo", "UTC"]) {
      vi.stubEnv("TZ", tz);
      expect(formatUtc(EDGE)).toBe("31 Dec 2026, 23:30 UTC");
      expect(formatUtc(EDGE, "iso")).toBe("2026-12-31 23:30 UTC");
      expect(formatUtc(EDGE, "clock")).toBe("23:30:05 UTC");
      expect(formatUtc(EDGE, "date")).toBe("31 Dec 2026");
      expect(formatUtc(EDGE, "longDate")).toBe("31 December 2026");
    }
  });

  it("[T-316] takes an ISO string, epoch milliseconds or a Date", () => {
    const ms = Date.parse("2026-12-18T14:05:00Z");
    expect(formatUtc(ms)).toBe("18 Dec 2026, 14:05 UTC");
    expect(formatUtc(new Date(ms), "iso")).toBe("2026-12-18 14:05 UTC");
  });

  it("[T-316] an unreadable value is the fallback, never 'Invalid Date'", () => {
    expect(formatUtc("not a date")).toBe("an unknown time");
    expect(formatUtc("", "date", "—")).toBe("—");
  });
});
