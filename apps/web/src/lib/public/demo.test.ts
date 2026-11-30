import { describe, expect, it, vi } from "vitest";

vi.mock("@sentry/nextjs", () => ({ captureException: vi.fn(), captureMessage: vi.fn() }));

import raw from "@/content/demo-snapshot.json";
import { checkedIn, chipLabel, DEMO, notAssessedExample, parseSnapshot } from "./demo";
import { resetSampleMemo, SAMPLE_TTL_MS, sampleFrom, sampleReport } from "./sample-report";

describe("the public home's demo pack (S-WEB-001, D-33)", () => {
  it("[P01.must.1] shows only what the engine answered: three panels, none greener than their findings allow", () => {
    expect(DEMO.panels.map((p) => p.code)).toEqual(["DE", "SV", "FI"]);
    for (const p of DEMO.panels) {
      if (p.findings.some((f) => f.state === "not_assessed")) expect(p.label_state).not.toBe("clear");
      for (const f of p.findings) expect(f.rule_key || f.gap_id).toBeTruthy();
    }
    // With only the baseline ruleset released, every panel is Not assessed (docs/demo.md): no rule, no verdict.
    if (DEMO.ruleset_version === "0000.00-empty") expect(DEMO.panels.map(chipLabel)).toEqual(["Not assessed", "Not assessed", "Not assessed"]);
  });

  it("[P01.must.1] a snapshot that reads clear over a gap, or a finding with neither rule nor gap, is refused", () => {
    const clone = () => JSON.parse(JSON.stringify(raw));
    const clear = clone();
    clear.panels[0].label_state = "clear";
    expect(() => parseSnapshot(clear)).toThrow(/clear with items not assessed/);
    const orphan = clone();
    orphan.panels[0].findings[0].gap_id = null;
    expect(() => parseSnapshot(orphan)).toThrow(/neither rule_key nor gap_id/);
    expect(() => parseSnapshot({ schema: 2 })).toThrow();
  });

  it("words: 'Label clear', never a bare 'Clear'; 'Action needed · n open'; no timing means no 'Checked in'", () => {
    expect(chipLabel({ label_state: "clear", open_actions: 0 })).toBe("Label clear");
    expect(chipLabel({ label_state: "action", open_actions: 2 })).toBe("Action needed · 2 open");
    expect(checkedIn(DEMO)).toBeNull();
    expect(checkedIn({ ...DEMO, seconds: 4.4 })).toBe("Checked in 4 seconds");
  });

  it("'What Not assessed means' is the snapshot's own item, with its gap and the public coverage page", () => {
    const ex = notAssessedExample(DEMO)!;
    const gaps = DEMO.panels.flatMap((p) => p.findings.map((f) => f.gap_id));
    expect(gaps).toContain(ex.gapId);
    expect(ex.href).toMatch(/^\/coverage\?region=EU&node=EU-[A-Z]{2}#node$/);
    if (DEMO.ruleset_version === "0000.00-empty") expect(ex.gapId).toBe("GAP-EU-DE-CLAIMS_WORDING");
  });

  it("the sample report shows fields only for a report that verifies (decision 4)", () => {
    const ref = "N7QK42P9MXR31ABCDEFGHJKLMQ";
    const current = { status: "current", issued_at: "2026-11-02T10:00:00Z", ruleset_version: "0000.00-empty", has_not_assessed: true } as const;
    expect(sampleFrom(ref, { kind: "answer", verification: current })).toEqual({ reference: ref, issued: "2 November 2026", ruleset: "0000.00-empty" });
    expect(sampleFrom(ref, { kind: "answer", verification: { status: "unknown" } })).toBeNull();
    expect(sampleFrom(ref, { kind: "unavailable" })).toBeNull();
    expect(sampleFrom(ref, { kind: "rate_limited", retryAfter: 5 })).toBeNull();
    // A superseded report is not shown as the sample: its fields would read as current.
    expect(sampleFrom(ref, { kind: "answer", verification: { ...current, status: "superseded" } })).toBeNull();
  });

  it("home renders share one verify call a minute per server, so home traffic never spends /verify's budget", async () => {
    resetSampleMemo();
    const ref = "N7QK42P9MXR31ABCDEFGHJKLMQ";
    const current = { status: "current", issued_at: "2026-11-02T10:00:00Z", ruleset_version: "0000.00-empty", has_not_assessed: true } as const;
    let calls = 0;
    const verify = async () => ((calls += 1), { kind: "answer" as const, verification: current });
    let t = 1_000_000;
    const now = () => t;
    const first = await Promise.all([1, 2, 3].map(() => sampleReport(null, ref, { verify, now })));
    expect(first.every((s) => s?.reference === ref)).toBe(true);
    t += SAMPLE_TTL_MS - 1;
    await sampleReport(null, ref, { verify, now });
    expect(calls).toBe(1);
    t += 1;
    await sampleReport(null, ref, { verify, now });
    expect(calls).toBe(2);
    expect(await sampleReport(null, " ", { verify, now })).toBeNull();
    expect(calls).toBe(2);
  });
});
