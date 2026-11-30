// The public home's demo pack (S-WEB-001, 002; D-33; founder decisions of 30 Nov 2026 on issue 370). The hero shows
// what the engine answered on the synthetic demo pack, read at build time from the snapshot the worker writes
// (`nutrivo demo-snapshot`, worker/src/nutrivo_worker/demo_snapshot.py), never a state written here. With no
// released ruleset beyond the baseline, every panel is Not assessed (no rule, no verdict). The snapshot holds no
// timing, so the design's "Checked in [n] seconds" is left out rather than guessed.
import raw from "@/content/demo-snapshot.json";
import { publicHref } from "@/lib/coverage/model";
import { DOMAIN_LABEL, type Domain } from "./coverage";
import type { DemoPanel } from "./demo-labels";

export { chipLabel, panelLabel, type DemoFinding, type DemoPanel } from "./demo-labels";

export type DemoSnapshot = {
  schema: number;
  source: string;
  pack: string;
  ruleset_version: string;
  panels: DemoPanel[];
  /** Seconds the check took, if a future snapshot records it; this one does not. */
  seconds?: number;
};

const STATES = new Set(["clear", "action", "not_assessed"]);

/** The snapshot as written, or an error: a malformed file must fail the build, never show a guessed state. */
export function parseSnapshot(value: unknown): DemoSnapshot {
  const s = value as DemoSnapshot;
  if (!s || s.schema !== 1 || typeof s.ruleset_version !== "string" || !Array.isArray(s.panels) || s.panels.length === 0) {
    throw new Error("demo-snapshot.json: not a demo snapshot (schema 1)");
  }
  for (const p of s.panels) {
    if (!STATES.has(p.label_state) || !Array.isArray(p.findings)) throw new Error(`demo-snapshot.json: panel ${p.code} is malformed`);
    // verdict_guard's rule, read back: a panel with anything withheld or a coverage gap is never clear.
    if (p.label_state === "clear" && p.findings.some((f) => f.state === "not_assessed")) {
      throw new Error(`demo-snapshot.json: panel ${p.code} reads clear with items not assessed`);
    }
    for (const f of p.findings) {
      if (!f.rule_key && !f.gap_id) throw new Error(`demo-snapshot.json: a finding of ${p.code} has neither rule_key nor gap_id`);
    }
  }
  return s;
}

/** The snapshot with each Not assessed panel's link to its gaps (.claude/rules/web.md: every Not assessed links to its
 * coverage gap): the panel's market on the public coverage page, which lists that market's open gaps. */
export function withGapLinks(s: DemoSnapshot): DemoSnapshot {
  return { ...s, panels: s.panels.map((p) => ({ ...p, gap_href: p.label_state === "not_assessed" ? publicHref(p.node_id) : null })) };
}

export const DEMO = withGapLinks(parseSnapshot(raw));

/** "Checked in n seconds", only when the snapshot timed the check; otherwise nothing (decision 2). */
export function checkedIn(s: DemoSnapshot): string | null {
  return typeof s.seconds === "number" && Number.isFinite(s.seconds) ? `Checked in ${Math.max(1, Math.round(s.seconds))} seconds` : null;
}

/**
 * The item "What Not assessed means" shows (decision 3): the snapshot's own Not assessed item, a claims one first, on
 * an English panel if there is one, with its real gap_id and the public coverage page the app links gaps to.
 */
export function notAssessedExample(s: DemoSnapshot) {
  const items = s.panels.flatMap((p) => p.findings.filter((f) => f.state === "not_assessed" && f.gap_id).map((f) => ({ p, f })));
  const rank = ({ p, f }: (typeof items)[number]) => (p.language === "en" ? 0 : 2) + (f.domain === "claims_wording" ? 0 : 1);
  const pick = [...items].sort((a, b) => rank(a) - rank(b))[0];
  if (!pick) return null;
  return {
    panel: `${pick.p.code} · ${pick.p.language_name} panel · demo data`,
    language: pick.p.language,
    domain: pick.f.domain ? DOMAIN_LABEL[pick.f.domain as Domain] ?? pick.f.domain : null,
    description: pick.f.description,
    gapId: pick.f.gap_id!,
    href: publicHref(pick.p.node_id),
  };
}
