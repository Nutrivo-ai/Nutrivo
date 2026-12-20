// T-316 (staging QA 17 Dec 2026 item 4; founder decision 19 Dec 2026): one time zone on every check. Every timestamp a
// check, report, run or export shows is rendered in UTC and labelled "UTC", never in the browser's or the server's
// local zone, so the same check reads the same on every screen, in every PDF (the worker's report templates print the
// same "29 Oct 2026, 10:44 UTC") and on /verify. A date with no time of day is the UTC day and carries no label.
// docs/10-design-system.md "Time" records the rule. Built from the UTC fields directly, never from Intl or toLocale*:
// ICU's en-GB writes "Sept", and the result must not depend on the runtime's locale data or zone.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;
const LONG_MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
] as const;

const pad = (n: number) => String(n).padStart(2, "0");

function parse(value: string | number | Date): Date | null {
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export type UtcStyle =
  /** "18 Dec 2026, 14:05 UTC": the default for a check, report, run or export. */
  | "datetime"
  /** "2026-12-18 14:05 UTC": where a design prints the mono ISO form (share panel, brief envelope). */
  | "iso"
  /** "14:05:09 UTC": a clock with seconds, for a check in progress. */
  | "clock"
  /** "18 Dec 2026": the UTC day, no time and so no label. */
  | "date"
  /** "18 December 2026": the UTC day, month written out. */
  | "longDate";

/** The one formatter for timestamps on screen. An unreadable value is returned as `fallback`. */
export function formatUtc(value: string | number | Date, style: UtcStyle = "datetime", fallback = "an unknown time"): string {
  const d = parse(value);
  if (!d) return fallback;
  const day = d.getUTCDate();
  const month = d.getUTCMonth();
  const year = d.getUTCFullYear();
  const hm = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  switch (style) {
    case "datetime":
      return `${day} ${MONTHS[month]} ${year}, ${hm} UTC`;
    case "iso":
      return `${year}-${pad(month + 1)}-${pad(day)} ${hm} UTC`;
    case "clock":
      return `${hm}:${pad(d.getUTCSeconds())} UTC`;
    case "date":
      return `${day} ${MONTHS[month]} ${year}`;
    case "longDate":
      return `${day} ${LONG_MONTHS[month]} ${year}`;
  }
}
