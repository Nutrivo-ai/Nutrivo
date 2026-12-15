// T-1108 · S-TDY-001 to S-TDY-007 Today (D-33; design/product/Nutrivo Today*.dc.html, the notes in spec/screens.yaml):
// the workspace's start page as its open items, ranked, each with its reason, market and one primary action, beside
// the label state of every market the products target. Pure, so its must-holds are tested without a database:
// - the model never computes a verdict. A blocked item is app.product_nodes.display_state = 'blocked' (BE-14, set by an
//   expired or missing registration); a label finding is an 'action' finding of the market's latest check job, with
//   the rule it cites and its real provenance (CLAUDE.md 5, 6); anything else is not an item;
// - registration is separate from label state (CLAUDE.md 8): a market card counts registration per product ("5 of 6
//   registered", "1 expired", "Unknown for 2"), never one word for a whole market, and its label counts read "Label
//   clear", never a bare "Clear". A label counts as clear only when its latest check job's checks are all clear;
//   anything less is Not assessed, and Not assessed links to the market's coverage;
// - document, registration and rule-change rows are not findings and carry no provenance tag;
// - a finding in a market whose region the plan does not hold is not shown (J04.must.1);
// - no briefing text and no time estimates before release 1.5 (D-33); no allowance numbers on Today: the free recipe is counted on Upload & scope and Plan and allowance (D-34).
// Founder, 26 Nov 2026 (issue 350): show only what the data holds and drop what it cannot back.
import { PROVENANCES, type Provenance, type VerdictState } from "@/components/kit/states";
import { cardSentence, type AlertCard } from "@/lib/alerts/model";
import { expiryOf, typeLabel } from "@/lib/documents/library";
import { inPlan, type Plan } from "@/lib/plan/regions";
import { nodeCode } from "@/lib/report/model";

export type TodayProductRow = { id: string; name: string; stage: string; species: string | null; life_stage: string | null; format: string | null };
export type TodayNodeRow = {
  product_id: string;
  node_id: string;
  label_state: string;
  registration_state: string;
  display_state: string | null;
  open_actions: number;
  last_check_job_id: string | null;
};
export type TodayJurisdictionRow = { id: string; name: string; parent_id: string | null; node_type: string };
/** The checks of each market's latest check job: one per market × printed language panel. */
export type TodayCheckRow = { job_id: string | null; product_id: string; node_id: string; language: string | null; label_state: string };
/** An open ('action') finding with the job of the check it sits under. */
export type TodayFindingRow = {
  id: string;
  product_id: string;
  node_id: string;
  rule_key: string | null;
  state: string;
  provenance: string;
  citation: string | null;
  message: string;
  recommended_action: string | null;
  language: string | null;
  checks: { job_id: string | null; language: string | null } | null;
};
export type TodayDocumentRow = {
  id: string;
  product_id: string | null;
  doc_type: string;
  valid_to: string | null;
  scan_status: string;
  supplier_id: string | null;
  created_at: string;
};
export type TodaySupplierRow = { id: string; name: string };
export type TodayWorkspaceRow = { id: string; name: string; plan: string };

export type TodayRows = {
  workspace: TodayWorkspaceRow;
  /** YYYY-MM-DD, UTC. */
  today: string;
  products: TodayProductRow[];
  nodes: TodayNodeRow[];
  jurisdictions: TodayJurisdictionRow[];
  checks: TodayCheckRow[];
  findings: TodayFindingRow[];
  documents: TodayDocumentRow[];
  suppliers: TodaySupplierRow[];
  alerts: AlertCard[];
  plan: Plan;
};

export const ITEM_KINDS = ["blocked", "finding", "document", "rule"] as const;
export type ItemKind = (typeof ITEM_KINDS)[number];

export type TodayItem = {
  kind: ItemKind;
  key: string;
  title: string;
  reason: string;
  cite: string;
  /** A finding's own provenance; null for registration, document and rule-change rows, which are not findings. */
  provenance: Provenance | null;
  product: string;
  /** "Dog · complete feed": what is stored about the product. */
  productKind: string;
  /** "DE · German panel", "FI", "SE DK FI DE". */
  market: string;
  /** The item's one primary action. `needs` names the least role that can take it; below it, `read` is offered instead. */
  action: { label: string; href: string; needs?: "editor"; read?: { label: string; href: string } };
};

export type MarketCard = {
  nodeId: string;
  name: string;
  /** "German panel", "German, English panels", or "No check yet". */
  panel: string;
  /** Products whose label counts as clear (backed by an all-clear latest check), as action and not assessed. */
  label: { clear: number; action: number; open: number; notAssessed: number };
  coverageHref: string;
  /** Registration counted per product, never one word for the whole market. */
  registration: string;
  /** An expired or missing registration blocks sale of at least one product here. */
  registrationBlocked: boolean;
  products: number;
  /** The plan holds this market's region (J04.must.1). If not, the card shows "Not in your plan" and no label counts. */
  inPlan: boolean;
  /** A market with no check yet has no coverage gap to point to: its Not assessed reads "No check yet". */
  checked: boolean;
};

export type TodayModel = {
  workspaceId: string;
  name: string;
  /** "Mon 30 Nov", UTC. */
  day: string;
  free: boolean;
  productCount: number;
  marketCount: number;
  languageCount: number;
  /** "6 products · 4 markets · 5 panel languages". */
  summary: string;
  items: TodayItem[];
  /** Items of each kind, before the list is capped. */
  counts: Record<ItemKind, number>;
  markets: MarketCard[];
  /** For the nothing-open state (S-TDY-003): what the markets say, in a sentence. */
  calm: string;
  links: { addProduct: string; plans: string; board: string; suppliers: string; alerts: string };
  /** Action findings left out because they carry no rule (CLAUDE.md 6): the page reports their ids, never shows them. */
  withheld: string[];
  /**
   * Open findings that markets in the plan count but that are not rows here (withheld, or past the read cap): Today
   * never reads "Nothing open" while this is above zero, and points to the board instead.
   */
  unlisted: number;
};

/** At most this many items are listed; the heading counts all of them, and the board holds the rest. */
export const ITEMS_SHOWN = 50;
export const RANK: Record<ItemKind, number> = { blocked: 0, finding: 1, document: 2, rule: 3 };

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "Mon 30 Nov" for a YYYY-MM-DD date. */
export function dayLabel(today: string): string {
  const d = new Date(`${today.slice(0, 10)}T00:00:00Z`);
  return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

function longDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${d} ${LONG_MONTHS[m - 1]} ${y}`;
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

let names: Intl.DisplayNames | null = null;
/** "German" for "de"; the code itself, upper-cased, when the runtime does not know it. */
export function languageName(code: string): string {
  try {
    names ??= new Intl.DisplayNames(["en"], { type: "language" });
    const name = names.of(code.toLowerCase());
    return name && name.toLowerCase() !== code.toLowerCase() ? name : code.toUpperCase();
  } catch {
    return code.toUpperCase();
  }
}

/** "Dog · complete feed": species and format as stored; the stage when neither is. */
export function productKind(p: TodayProductRow): string {
  const species = p.species && p.species !== "other" ? p.species.charAt(0).toUpperCase() + p.species.slice(1) : null;
  const kind = [species, p.format].filter(Boolean).join(" · ");
  return kind || p.stage.charAt(0).toUpperCase() + p.stage.slice(1).replace(/_/g, " ");
}

function isProvenance(p: string): p is Provenance {
  return (PROVENANCES as readonly string[]).includes(p);
}

/** Registration counted per product: "Registered", "5 of 6 registered · 1 expired", "Unknown for 2". */
export function registrationLine(states: string[]): { text: string; blocked: boolean } {
  const total = states.length;
  const n = (s: string) => states.filter((x) => x === s).length;
  const registered = n("registered");
  const expired = n("expired");
  const notRegistered = n("not_registered");
  const notRequired = n("not_required");
  const unknown = total - registered - expired - notRegistered - notRequired; // anything the vocabulary does not know is unknown
  const blocked = expired + notRegistered > 0;
  if (!total) return { text: "Unknown", blocked: false };
  if (registered === total) return { text: "Registered", blocked };
  if (notRequired === total) return { text: "Not required", blocked };
  if (unknown === total) return { text: "Unknown", blocked };
  const parts = [
    registered ? `${registered} of ${total} registered` : "",
    expired ? `${expired} expired` : "",
    notRegistered ? `${notRegistered} not registered` : "",
    notRequired ? `Not required for ${notRequired}` : "",
    unknown ? `Unknown for ${unknown}` : "",
  ].filter(Boolean);
  return { text: (blocked ? ["Blocked", ...parts] : parts).join(" · "), blocked };
}

function panelLine(languages: string[]): string {
  if (!languages.length) return "No check yet";
  const words = languages.map(languageName);
  return `${words.join(", ")} ${languages.length === 1 ? "panel" : "panels"}`;
}

function listNames(xs: string[]): string {
  if (xs.length <= 1) return xs.join("");
  return `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
}

export function buildToday(rows: TodayRows): TodayModel {
  const ws = rows.workspace.id;
  const base = `/w/${ws}`;
  const products = new Map(rows.products.filter((p) => p.stage !== "discontinued").map((p) => [p.id, p]));
  const byId = new Map(rows.jurisdictions.map((j) => [j.id, j]));
  const isMarket = (id: string) => {
    const j = byId.get(id);
    return !!j && j.node_type !== "region" && !!j.parent_id;
  };
  const nodes = rows.nodes.filter((n) => products.has(n.product_id) && isMarket(n.node_id));
  const nodeOf = new Map(nodes.map((n) => [`${n.product_id}|${n.node_id}`, n]));
  const marketName = (id: string) => byId.get(id)?.name ?? id;

  // The checks of each market's latest check job only: an older job's result is never mixed in.
  const latest = new Map<string, TodayCheckRow[]>();
  for (const c of rows.checks) {
    const n = nodeOf.get(`${c.product_id}|${c.node_id}`);
    if (!n || !n.last_check_job_id || c.job_id !== n.last_check_job_id) continue;
    const k = `${c.product_id}|${c.node_id}`;
    if (!latest.has(k)) latest.set(k, []);
    latest.get(k)!.push(c);
  }
  const labelOf = (n: TodayNodeRow): VerdictState => {
    const cs = latest.get(`${n.product_id}|${n.node_id}`) ?? [];
    if (n.label_state === "action") return "action";
    if (n.label_state === "clear" && cs.length > 0 && cs.every((c) => c.label_state === "clear")) return "clear";
    return "not_assessed"; // no rule, no verdict: anything not backed reads Not assessed
  };

  const items: TodayItem[] = [];
  const withheld: string[] = [];

  // 1. Blocked registrations (BE-14: display_state, as the database derives it).
  for (const n of nodes) {
    if (n.display_state !== "blocked") continue;
    const p = products.get(n.product_id)!;
    const where = marketName(n.node_id);
    const expired = n.registration_state === "expired";
    items.push({
      kind: "blocked",
      key: `blocked:${n.product_id}:${n.node_id}`,
      title: expired ? `Registration expired in ${where}` : `Not registered in ${where}`,
      reason: expired
        ? `Sale in ${where} is blocked until the registration is renewed.`
        : `Sale in ${where} is blocked until a registration is recorded.`,
      cite: `Registration · ${expired ? "Expired" : "Not registered"}`,
      provenance: null,
      product: p.name,
      productKind: productKind(p),
      market: nodeCode(n.node_id),
      action: { label: "Open registration", href: `${base}/products/${p.id}/nodes/${encodeURIComponent(n.node_id)}/registration` },
    });
  }

  // 2. Label findings: 'action' findings of each market's latest check job, in a market the plan holds.
  for (const f of rows.findings) {
    if (f.state !== "action") continue;
    const p = products.get(f.product_id);
    const n = nodeOf.get(`${f.product_id}|${f.node_id}`);
    if (!p || !n || !n.last_check_job_id || f.checks?.job_id !== n.last_check_job_id) continue;
    if (!inPlan(rows.plan, f.node_id)) continue;
    // A verdict without a rule is never shown as one (CLAUDE.md 6). The database allows an authored_definition action
    // with a gap_id and no rule_key, so such a row is withheld (left out, and reported by the page), not a page error.
    if (!f.rule_key || !isProvenance(f.provenance) || f.provenance === "not_assessed") {
      withheld.push(f.id);
      continue;
    }
    const language = f.language ?? f.checks?.language ?? null;
    items.push({
      kind: "finding",
      key: `finding:${f.id}`,
      title: f.message,
      reason: f.recommended_action ?? "Follow the rule cited below.",
      cite: f.citation ?? f.rule_key,
      provenance: f.provenance,
      product: p.name,
      productKind: productKind(p),
      market: language ? `${nodeCode(f.node_id)} · ${languageName(language)} panel` : nodeCode(f.node_id),
      action: { label: "Open fix", href: `${base}/products/${p.id}/report` },
    });
  }

  // 3. Supplier documents of a product, expired or expiring within 60 days, that no later document of the same type
  //    replaces (a clean one valid for longer).
  const supplier = new Map(rows.suppliers.map((s) => [s.id, s.name]));
  const clean = rows.documents.filter((d) => d.scan_status === "clean" && d.product_id && products.has(d.product_id));
  for (const d of clean) {
    const expiry = expiryOf(d.valid_to, rows.today);
    if (expiry.kind !== "expired" && expiry.kind !== "expiring") continue;
    const replaced = clean.some(
      // Replaced as H04's reminders decide it (docs/04, app.queue_expiry_reminders): same product, type and supplier.
      (o) =>
        o.id !== d.id &&
        o.product_id === d.product_id &&
        o.doc_type === d.doc_type &&
        o.supplier_id === d.supplier_id &&
        (!o.valid_to || o.valid_to > d.valid_to!),
    );
    if (replaced) continue;
    const p = products.get(d.product_id!)!;
    const type = typeLabel(d.doc_type);
    const from = d.supplier_id && supplier.get(d.supplier_id) ? ` from ${supplier.get(d.supplier_id)}` : "";
    const markets = nodes.filter((n) => n.product_id === p.id).map((n) => nodeCode(n.node_id));
    items.push({
      kind: "document",
      key: `document:${d.id}`,
      title: expiry.kind === "expired" ? "Supplier document expired" : "Supplier document expiring",
      reason: `${type}${from} ${expiry.kind === "expired" ? "expired on" : "expires on"} ${longDate(d.valid_to!)}.`,
      cite: `Supplier document · ${type}`,
      provenance: null,
      product: p.name,
      productKind: productKind(p),
      market: markets.join(" ") || "No market",
      action: {
        label: "Request document",
        href: `${base}/library/suppliers`,
        needs: "editor",
        read: { label: "Open suppliers", href: `${base}/library/suppliers` },
      },
    });
  }

  // 4. Rule changes the person has not read: one row per recipe the change touches.
  for (const card of rows.alerts) {
    if (!card.unread) continue;
    const markets = card.markets.map((m) => nodeCode(m.nodeId));
    for (const r of card.recipes) {
      const p = products.get(r.productId);
      if (!p) continue;
      items.push({
        kind: "rule",
        key: `rule:${card.diffId}:${p.id}`,
        title: card.title,
        reason: cardSentence(card, rows.today),
        cite: card.citation ?? card.ruleKey,
        provenance: null,
        product: p.name,
        productKind: productKind(p),
        market: markets.join(" ") || "No market",
        // Re-check opens Upload & scope, an editor's screen (routes.ts); a viewer reads the alert instead.
        action: { label: "Re-check", href: `${base}/products/${p.id}/check`, needs: "editor", read: { label: "Open alert", href: `${base}/alerts` } },
      });
    }
  }

  items.sort((a, b) => RANK[a.kind] - RANK[b.kind] || a.product.localeCompare(b.product) || a.market.localeCompare(b.market) || a.key.localeCompare(b.key));
  const counts = Object.fromEntries(ITEM_KINDS.map((k) => [k, items.filter((i) => i.kind === k).length])) as Record<ItemKind, number>;

  // Market cards: every market the products target, in order of how many products are sold there, then by name.
  const marketIds = [...new Set(nodes.map((n) => n.node_id))];
  const markets: MarketCard[] = marketIds
    .map((id) => {
      const own = nodes.filter((n) => n.node_id === id);
      const held = inPlan(rows.plan, id);
      // J04.must.1: a market outside the plan shows no label state at all, as on the board and the report.
      const states = held ? own.map(labelOf) : [];
      const languages = [
        ...new Set(own.flatMap((n) => (latest.get(`${n.product_id}|${n.node_id}`) ?? []).map((c) => c.language).filter((l): l is string => !!l))),
      ].sort();
      const reg = registrationLine(own.map((n) => n.registration_state));
      return {
        nodeId: id,
        name: marketName(id),
        panel: panelLine(languages),
        label: {
          clear: states.filter((s) => s === "clear").length,
          action: states.filter((s) => s === "action").length,
          open: own.filter((n, i) => states[i] === "action").reduce((s, n) => s + n.open_actions, 0),
          notAssessed: states.filter((s) => s === "not_assessed").length,
        },
        coverageHref: `${base}/library/coverage/${encodeURIComponent(id)}`,
        registration: reg.text,
        registrationBlocked: reg.blocked,
        products: own.length,
        inPlan: held,
        checked: own.some((n) => !!n.last_check_job_id),
      };
    })
    .sort((a, b) => b.products - a.products || a.name.localeCompare(b.name));

  const languages = new Set([...latest.values()].flat().map((c) => c.language).filter((l): l is string => !!l));
  const productCount = products.size;
  const summary = [
    plural(productCount, "product"),
    plural(markets.length, "market"),
    languages.size ? plural(languages.size, "panel language") : "",
  ]
    .filter(Boolean)
    .join(" · ");

  const planned = markets.filter((m) => m.inPlan);
  const allClear = planned.filter((m) => m.label.clear === m.products);
  const unassessed = planned.filter((m) => m.label.notAssessed > 0).map((m) => m.name);
  const outside = markets.filter((m) => !m.inPlan).map((m) => m.name);
  const calm = [
    planned.length ? `${plural(allClear.length, "market")} of ${planned.length} ${allClear.length === 1 ? "has" : "have"} every product label clear.` : "",
    unassessed.length ? `${listNames(unassessed)} ${unassessed.length === 1 ? "is" : "are"} not assessed yet for at least one product.` : "",
    outside.length ? `${listNames(outside)} ${outside.length === 1 ? "is" : "are"} not in your plan.` : "",
  ]
    .filter(Boolean)
    .join(" ");

  return {
    workspaceId: ws,
    name: rows.workspace.name,
    day: dayLabel(rows.today),
    free: rows.workspace.plan === "free",
    productCount,
    marketCount: markets.length,
    languageCount: languages.size,
    summary,
    items: items.slice(0, ITEMS_SHOWN),
    counts,
    markets,
    calm,
    links: {
      addProduct: `${base}/products/new`,
      plans: `${base}/billing/plans`,
      board: `${base}/board?view=findings`,
      suppliers: `${base}/library/suppliers`,
      alerts: `${base}/alerts`,
    },
    withheld,
    unlisted: Math.max(0, planned.reduce((sum, m) => sum + m.label.open, 0) - counts.finding),
  };
}
