// The demo pack's types and words (S-WEB-001, 002), with no imports, so the hero's client carousel can use them
// without pulling the server's readers into the browser. lib/public/demo.ts reads the snapshot itself.

export type DemoFinding = {
  state: "action" | "not_assessed";
  provenance: string;
  rule_key: string | null;
  gap_id: string | null;
  domain: string | null;
  description: string | null;
  reason_code: string | null;
  citation: string | null;
  message: string;
};

export type DemoPanel = {
  code: string;
  language: string;
  language_name: string;
  node_id: string;
  heading: string;
  label_state: "clear" | "action" | "not_assessed";
  open_actions: number;
  findings: DemoFinding[];
  /** Where a Not assessed panel's chip links: its market's open gaps on the public coverage page (lib/public/demo.ts). */
  gap_href?: string | null;
};

/** The chip the design draws on a panel: "Label clear" (D-33, never a bare "Clear"), "Action needed · n open". */
export function chipLabel(p: Pick<DemoPanel, "label_state" | "open_actions">): string {
  if (p.label_state === "clear") return "Label clear";
  if (p.label_state === "action") return `Action needed · ${p.open_actions} open`;
  return "Not assessed";
}

/** The panel's name for assistive technology, as the design's aria-label reads ("German panel: Not assessed"). */
export function panelLabel(p: DemoPanel): string {
  return `${p.language_name} panel: ${chipLabel(p)}`;
}
