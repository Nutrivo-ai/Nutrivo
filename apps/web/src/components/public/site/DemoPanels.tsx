"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { StateGlyph } from "@/components/kit";
import { chipLabel, panelLabel, type DemoPanel } from "@/lib/public/demo-labels";

// The hero's demo pack (S-WEB-001 desktop, S-WEB-002 phone): one panel per printed language, each with the state the
// engine gave it (lib/public/demo.ts). The chips use Cobalt's state glyphs (docs/10: a state always shows its glyph)
// where the files draw their own icons; the printed lines stay the design's grey bars.

const GLYPH_STATE = { clear: "clear", action: "action", not_assessed: "not_assessed" } as const;
const CHIP = {
  clear: "bg-clear-bg text-clear",
  action: "bg-action-bg text-action",
  not_assessed: "bg-na-bg text-na",
} as const;

const BARS = { desktop: [92, 78, 86, 64, 88, 72], phone: [92, 78, 86, 64, 80] };

function Chip({ panel, phone }: { panel: DemoPanel; phone?: boolean }) {
  const className = `self-start inline-flex items-center gap-[5px] py-[2px] rounded-control font-semibold leading-[normal] ${phone ? "px-[8px] text-[13px]" : "px-[7px] text-[12px]"} ${CHIP[panel.label_state]}`;
  const body = (
    <>
      <StateGlyph state={GLYPH_STATE[panel.label_state]} size="sm" />
      {chipLabel(panel)}
    </>
  );
  // A Not assessed chip links to the coverage gaps behind it (.claude/rules/web.md).
  if (panel.label_state === "not_assessed" && panel.gap_href) {
    return (
      <Link
        href={panel.gap_href}
        data-testid="demo-chip"
        data-state={panel.label_state}
        aria-label={`${panelLabel(panel)}. See the coverage gaps for ${panel.node_id}`}
        className={`${className} underline underline-offset-2 hover:opacity-80 focus-visible:outline-2 focus-visible:outline-accent focus-visible:outline-offset-2`}
      >
        {body}
      </Link>
    );
  }
  return (
    <span data-testid="demo-chip" data-state={panel.label_state} className={className}>
      {body}
    </span>
  );
}

function Face({ panel, phone }: { panel: DemoPanel; phone?: boolean }) {
  const border = panel.label_state === "action" ? "border-2 border-dashed border-action" : "border border-rule";
  return (
    <div
      data-testid="demo-panel"
      data-language={panel.language}
      data-node={panel.node_id}
      className={`bg-paper ${border} rounded-control flex flex-col ${phone ? "p-[12px] gap-[8px] min-h-[240px]" : "p-[10px] gap-[7px] min-h-[280px]"}`}
    >
      <span className="font-mono text-[11px] leading-[normal]">{panel.code} · {panel.language_name}</span>
      <Chip panel={panel} phone={phone} />
      <span lang={panel.language} className={`font-bold leading-[normal] ${phone ? "text-[15px]" : "text-[14px]"}`}>{panel.heading}</span>
      {(phone ? BARS.phone : BARS.desktop).map((w, i) => (
        <div key={i} aria-hidden="true" className="h-[6px] bg-rule rounded-[2px]" style={{ width: `${w}%` }} />
      ))}
    </div>
  );
}

/** Desktop: the back label with its panels side by side, as a labelled group, so each Not assessed chip's link to its
 * coverage gaps can be reached (it was one image described by its alt text, which cannot hold links). */
export function DemoLabel({ panels }: { panels: DemoPanel[] }) {
  return (
    <div className="bg-panel border border-rule rounded-control p-[28px]">
      <div
        role="group"
        aria-label={`Demo pack, back label with ${panels.length} language panels`}
        className="bg-paper border border-rule rounded-control p-[14px] grid gap-[10px]"
        style={{ gridTemplateColumns: `repeat(${panels.length}, minmax(0, 1fr))` }}
      >
        {panels.map((p) => <Face key={p.code} panel={p} />)}
      </div>
    </div>
  );
}

const SLIDE = 312; // a 300 px slide and its 12 px gap, as the phone file scrolls

/** Phone: a scroll-snap carousel whose dots are buttons; reduced motion jumps instead of scrolling (S-WEB-002). */
export function DemoCarousel({ panels }: { panels: DemoPanel[] }) {
  const [index, setIndex] = useState(0);
  const track = useRef<HTMLDivElement>(null);
  const reduce = useRef(false);
  useEffect(() => {
    reduce.current = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  }, []);
  // While a dot's smooth scroll is under way, the slides it passes are not the current choice: the scroll events report
  // them, so they are ignored until the track reaches the dot's slide (or the scroll has had time to end).
  const target = useRef<number | null>(null);
  const settle = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(settle.current), []);
  const go = (i: number) => {
    target.current = i;
    clearTimeout(settle.current);
    settle.current = setTimeout(() => (target.current = null), 1_000);
    setIndex(i);
    track.current?.scrollTo({ left: i * SLIDE, behavior: reduce.current ? "auto" : "smooth" });
  };
  return (
    <>
      <div
        ref={track}
        role="region"
        aria-roledescription="carousel"
        aria-label={`Demo pack, ${panels.length} language panels`}
        // A scrolling region takes keyboard focus, so arrow keys scroll it (axe scrollable-region-focusable).
        tabIndex={0}
        onScroll={(e) => {
          const i = Math.round(e.currentTarget.scrollLeft / SLIDE);
          if (target.current !== null) {
            if (i === target.current) target.current = null;
            return;
          }
          if (i !== index && i >= 0 && i < panels.length) setIndex(i);
        }}
        className="flex gap-[12px] overflow-x-auto snap-x snap-mandatory -mx-[16px] py-[4px] px-[16px] [scrollbar-width:none] focus-visible:outline-2 focus-visible:outline-accent focus-visible:-outline-offset-2"
      >
        {panels.map((p, i) => (
          <div
            key={p.code}
            role="group"
            aria-roledescription="slide"
            aria-label={`${i + 1} of ${panels.length}: ${panelLabel(p)}`}
            className="flex-[0_0_300px] snap-center bg-panel border border-rule rounded-control p-[14px]"
          >
            <Face panel={p} phone />
          </div>
        ))}
      </div>
      <div role="group" aria-label="Choose panel" className="flex justify-center gap-[4px]">
        {panels.map((p, i) => (
          <button
            key={p.code}
            type="button"
            aria-label={`Show panel ${i + 1} of ${panels.length}`}
            // aria-pressed where the file has aria-current: one pressed button of a group, as the term toggles are,
            // so the no-dead-controls crawl presses the current dot once another one is current (docs/20 §7).
            aria-pressed={i === index}
            onClick={() => go(i)}
            className="w-[32px] h-[32px] border-0 bg-transparent flex items-center justify-center cursor-pointer focus-visible:outline-2 focus-visible:outline-accent"
          >
            <span aria-hidden="true" className={`w-[8px] h-[8px] ${i === index ? "bg-ink" : "bg-rule"}`} style={{ borderRadius: "50%" }} />
          </button>
        ))}
      </div>
    </>
  );
}
