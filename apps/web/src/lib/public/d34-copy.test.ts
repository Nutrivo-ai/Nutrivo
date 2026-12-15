import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// T-1117 (D-34): the free plan is one recipe. No screen of the app may still promise three free labels. The kit's
// "Empty and error states" page is left out: it reproduces the design file's own sample copy and makes no claim.
const SRC = path.resolve(__dirname, "../..");
const CLAIM = /\b3 labels\b|three (free )?labels|third (free )?label|fourth label|free labels/i;

function sources(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((d) => {
    const p = path.join(dir, d.name);
    if (d.isDirectory()) return p.endsWith(path.join("app", "kit")) ? [] : sources(p);
    return /\.(ts|tsx)$/.test(d.name) && !/\.test\.tsx?$/.test(d.name) ? [p] : [];
  });
}

describe("D-34 copy", () => {
  it("[T-1117] no screen promises three free labels, the onboarding free box included", () => {
    const offenders = sources(SRC).filter((f) => CLAIM.test(fs.readFileSync(f, "utf8"))).map((f) => path.relative(SRC, f));
    expect(offenders).toEqual([]);
    expect(fs.readFileSync(path.join(SRC, "components/onboarding/Onboarding.tsx"), "utf8")).toContain("FREE · 1 RECIPE · NO CARD");
  });
});
