// T-205: the pure parts of the /admin reads (no database, no environment), so they are unit-tested without a stack.
import type { Json } from "@/lib/database.types";
import { formatUtc } from "@/lib/time/utc";
import { languageName } from "./language";

export type Extraction = {
  verified: boolean;
  found: boolean;
  articleRef: string | null;
  excerpt: string | null;
  params: Json | null;
  /** Can be accepted: a verified finding with params, article and excerpt (what app.accept_candidate checks). */
  acceptable: boolean;
  /** T-231: what the contradiction check found in this key's answer; each one withholds it from acceptance. */
  contradictions: Contradiction[];
  /** T-231: the value was stored after the contradiction check ran (it has a `contradictions` key, empty or not). */
  checked: boolean;
};

/** T-231 (content/contradictions.py): a wording filed under something it excludes, and why. */
export type Contradiction = { field: string; wording: string; filedUnder: string; reason: string };

function contradictionsOf(value: Record<string, Json>): Contradiction[] {
  const list = value.contradictions;
  if (!Array.isArray(list)) return [];
  return list.flatMap((c) => {
    if (!c || typeof c !== "object" || Array.isArray(c)) return [];
    const o = c as Record<string, Json>;
    const str = (k: string) => (typeof o[k] === "string" ? (o[k] as string) : "");
    return [{ field: str("field"), wording: str("wording"), filedUnder: str("filed_under"), reason: str("reason") }];
  });
}

export function extraction(value: Json | null): Extraction | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const x = (value as Record<string, Json>).extraction;
  const e = x && typeof x === "object" && !Array.isArray(x) ? (x as Record<string, Json>) : {};
  const verified = (value as Record<string, Json>).verified === true;
  const found = e.found === true;
  const articleRef = typeof e.article_ref === "string" ? e.article_ref : null;
  const excerpt = typeof e.excerpt === "string" ? e.excerpt : null;
  const params = e.params ?? null;
  const isObject = params !== null && typeof params === "object" && !Array.isArray(params);
  const v = value as Record<string, Json>;
  return {
    verified, found, articleRef, excerpt, params, acceptable: verified && found && !!articleRef && !!excerpt && isObject && Object.keys(params).length > 0,
    contradictions: contradictionsOf(v), checked: "contradictions" in v,
  };
}

/**
 * Every row of a read, a page at a time: PostgREST returns at most max_rows (1,000, supabase/config.toml) and says
 * nothing when it stops there. The read must have a stable order.
 */
export async function everyRow<T>(read: (from: number, to: number) => Promise<T[]>, page = 1000): Promise<T[]> {
  const out: T[] = [];
  for (let from = 0; ; from += page) {
    const rows = await read(from, from + page - 1);
    out.push(...rows);
    if (rows.length < page) return out;
  }
}

/** T-221, issue 736: a rule candidate as supersession reads it: its source and that source's text, its key, and the row its first value supersedes. */
export type CandidateLink = { id: string; sourceId: string; text: string | null; ruleKey: string | null; supersedes: string | null; createdAt: string };

/**
 * Issue 736: what makes two stored sources the same text, as private.same_text_sources decides it: kind, language and the
 * celex (a consolidated version's own id), or the url where the kind has no celex. Null: only its own row is its text.
 */
export function textKey(s: { kind: string; language: string | null; celex: string | null; url: string } | null): string | null {
  return s && s.language ? JSON.stringify([s.kind, s.language, s.celex === null ? "url" : "celex", s.celex ?? s.url]) : null;
}

/**
 * T-221 (issue 419), issue 736: the newest row of the same text and rule key that was written later than each candidate, or
 * names it in first_value.supersedes, as private.candidate_superseded_by decides it. app.accept_candidate refuses a
 * superseded row (P0052); the screen marks it and offers no Accept. Another key's or another text's row never supersedes.
 */
export function supersededBy(rows: CandidateLink[]): Map<string, string> {
  const byKey = new Map<string, CandidateLink[]>();
  for (const r of rows) if (r.ruleKey) byKey.set(r.ruleKey, [...(byKey.get(r.ruleKey) ?? []), r]);
  const out = new Map<string, string>();
  for (const same of byKey.values()) {
    // Newest first, as the database orders them, so the first row that supersedes is the one to name.
    const newest = [...same].sort((a, b) => (a.createdAt === b.createdAt ? (a.id < b.id ? -1 : 1) : a.createdAt > b.createdAt ? -1 : 1));
    for (const old of same) {
      const by = newest.find((n) => n.id !== old.id
        && (n.sourceId === old.sourceId || (n.text !== null && n.text === old.text))
        && (n.createdAt > old.createdAt || n.supersedes === old.id));
      if (by) out.set(old.id, by.id);
    }
  }
  return out;
}

export type DraftMember = {
  ruleKey: string;
  version: number;
  title: string | null;
  domain: string | null;
  nodeId: string | null;
  /** The outcomes the version's fixtures cover; tested means passed, failed and withheld (docs/12). */
  fixtureOutcomes: string[];
  fixtures: number;
};

export type FixtureRun = { id: string; passed: boolean; ruleFixturesRan: number; runner: string; ranAt: string };

/** The console's run line; the run's time in UTC and labelled (T-316, docs/10 "Time"). */
export function fixtureRunLine(run: FixtureRun, fixturesExpected: number): string {
  return `Latest fixture run: ${run.passed ? "passed" : "failed"}, ${run.ruleFixturesRan} of ${fixturesExpected} fixtures judged, by ${run.runner}, ${formatUtc(run.ranAt, "iso")}.`;
}

/** What blocks a release, as far as the screen can tell before asking app.release_ruleset (which decides). */
export function releaseBlockers(detail: { members: DraftMember[]; latestRun: FixtureRun | null; fixturesExpected: number }): string[] {
  const out: string[] = [];
  if (detail.members.length === 0) out.push("The draft has no member rules, so no fixture can pass.");
  const untested = detail.members.filter((m) => !["failed", "passed", "withheld"].every((o) => m.fixtureOutcomes.includes(o)));
  if (untested.length) {
    out.push(`Fixtures for passed, failed and withheld are missing for ${untested.map((m) => `${m.ruleKey} v${m.version}`).join(", ")}.`);
  }
  if (!detail.latestRun) out.push("No fixture run is recorded for this draft. The fixture runner records it (T-206).");
  else if (!detail.latestRun.passed) out.push("The latest fixture run did not pass.");
  else if (detail.latestRun.ruleFixturesRan !== detail.fixturesExpected) {
    out.push(`The latest fixture run judged ${detail.latestRun.ruleFixturesRan} of ${detail.fixturesExpected} fixtures.`);
  }
  return out;
}

// ─── incident 360 · a proposed fixture, as the accepting person reads it ──────────────────────────────────
export type FixtureSummary = {
  /** The panel's language, or that the extraction could not tell it ('und'). */
  language: string;
  /** What the panel prints, verbatim, or that nothing is printed. Measured heights are given beside the text. */
  printed: string;
  node: string;
  /** Classification facts and product values the fixture sets, or null when it sets none. */
  facts: string | null;
  /** The reason a withheld fixture expects, or the rule keys a failed one expects findings for. */
  expected: string | null;
};

const obj = (v: unknown): Record<string, unknown> => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {});
const show = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));

export function fixtureSummary(input: Json, expected: Json | null): FixtureSummary {
  const data = obj(input);
  const panel = obj(data.panel);
  const lang = typeof panel.language === "string" ? panel.language : null;
  const lines = Array.isArray(panel.text_objects) ? panel.text_objects.map(obj) : [];
  const printed = lines.length
    ? lines
        .map((t) => {
          const heights = [["x-height", t.x_height_mm], ["cap height", t.cap_height_mm]]
            .filter(([, mm]) => typeof mm === "number")
            .map(([what, mm]) => `${what} ${mm} mm`);
          return `“${show(t.text ?? "")}”${heights.length ? ` (${heights.join(", ")})` : ""}`;
        })
        .join(" · ")
    : "Nothing printed";
  const node = obj(data.node);
  const languages = Array.isArray(node.languages) ? node.languages.join(", ") : "";
  const product = obj(data.product);
  const facts = [
    ...Object.entries(obj(data.classification)).map(([k, v]) => `${k.replace(/_/g, " ")} ${show(v)}`),
    ...Object.entries(product)
      .filter(([, v]) => v !== null && v !== undefined)
      .map(([k, v]) => `${k} ${show(v)}`),
  ];
  const e = obj(expected);
  const findings = Array.isArray(e.findings) ? e.findings.map((f) => show(obj(f).rule_key ?? "")).filter(Boolean) : [];
  const expects = typeof e.reason === "string" ? `withheld as ${e.reason}` : findings.length ? `a finding under ${findings.join(", ")}` : null;
  return {
    language: !lang || lang === "und" ? "Language undetermined (und)" : `${languageName(lang)} (${lang})`,
    printed,
    node: `${typeof node.id === "string" ? node.id : "No node"}${languages ? ` (${languages})` : ""}`,
    facts: facts.length ? facts.join(" · ") : null,
    expected: expects,
  };
}

// ─── T-233 · review queues at scale ──────────────────────────────────────────────────────────────
/** The rule queue shows this many cards a page (staging QA 17 Dec 2026: ~100 cards at once was ~18.5k nodes). */
export const QUEUE_PAGE_SIZE = 25;

export type QueueStatus = "all" | "pending" | "needs_review" | "superseded";
export type QueueAgreement = "all" | "agree" | "disagree" | "second_pending";
export type QueueFilter = { key: string; status: QueueStatus; agreement: QueueAgreement };
export const NO_FILTER: QueueFilter = { key: "", status: "all", agreement: "all" };

/** What the filters read of a rule candidate. */
export type Queued = { id: string; ruleKey: string | null; decision: string; agree: boolean | null; supersededBy: string | null };

export function matchesFilter(c: Queued, f: QueueFilter): boolean {
  const key = f.key.trim().toLowerCase();
  if (key && !(c.ruleKey ?? "").toLowerCase().includes(key)) return false;
  if (f.status === "superseded" && !c.supersededBy) return false;
  if ((f.status === "pending" || f.status === "needs_review") && (c.decision !== f.status || c.supersededBy)) return false;
  if (f.agreement === "agree" && c.agree !== true) return false;
  if (f.agreement === "disagree" && c.agree !== false) return false;
  if (f.agreement === "second_pending" && c.agree !== null) return false;
  return true;
}

export type QueuePage<T> = { items: T[]; page: number; pages: number; from: number; to: number; total: number };

/** One page (1-based, clamped) of the candidates the filter keeps, in queue order. */
export function queuePage<T extends Queued>(all: T[], f: QueueFilter, page: number, size = QUEUE_PAGE_SIZE): QueuePage<T> {
  const kept = all.filter((c) => matchesFilter(c, f));
  const pages = Math.max(1, Math.ceil(kept.length / size));
  const p = Math.min(Math.max(1, Math.floor(page) || 1), pages);
  const items = kept.slice((p - 1) * size, p * size);
  return { items, page: p, pages, from: items.length ? (p - 1) * size + 1 : 0, to: (p - 1) * size + items.length, total: kept.length };
}

/** The page a candidate is on under a filter, or null when the filter hides it (a #c-<id> link opens that page). */
export function pageOfCandidate(all: Queued[], f: QueueFilter, id: string, size = QUEUE_PAGE_SIZE): number | null {
  const i = all.filter((c) => matchesFilter(c, f)).findIndex((c) => c.id === id);
  return i < 0 ? null : Math.floor(i / size) + 1;
}

/**
 * What a term entry designates, in the register's own words: its stored term key, spelled out
 * ('complete_milk_replacer_feed' → 'Complete milk replacer feed'). Two keys can print the same string in one language
 * (the Finnish 767/2009 prints 'juottorehu' for both milk replacer designations, docs/12); the key tells them apart.
 * Nothing is translated or written here: the key is what the register stores.
 */
export function designation(termKey: string): string {
  const words = termKey.replace(/[_\s]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : termKey;
}

/** For each entry, the other term keys whose entries print the same string in the same language. */
export function sameWording(entries: { id: string; termKey: string; language: string; term: string }[]): Map<string, string[]> {
  const groups = new Map<string, Set<string>>();
  const norm = (e: { language: string; term: string }) => `${e.language.toLowerCase()}\u0000${e.term.trim().toLocaleLowerCase(e.language)}`;
  for (const e of entries) groups.set(norm(e), (groups.get(norm(e)) ?? new Set()).add(e.termKey));
  const out = new Map<string, string[]>();
  for (const e of entries) {
    const others = [...(groups.get(norm(e)) ?? [])].filter((k) => k !== e.termKey).sort();
    if (others.length) out.set(e.id, others);
  }
  return out;
}

/**
 * The draft ID Coverage and release offers: the current month (UTC, as the other day-keyed jobs, docs/04) and the
 * first letter no draft of that month has taken, in the YYYY.MM-x form app.create_ruleset_draft takes.
 */
export function defaultDraftId(now: Date, taken: string[]): string {
  const month = `${now.getUTCFullYear()}.${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
  const used = new Set(taken);
  for (const letter of "abcdefghijklmnopqrstuvwxyz") if (!used.has(`${month}-${letter}`)) return `${month}-${letter}`;
  let n = 27;
  while (used.has(`${month}-${n}`)) n++;
  return `${month}-${n}`;
}

/** The Open a gap example for a node and domain, named as the seed names gaps: 'GAP-' || node || '-' || upper(domain). */
export function gapExample(node: string | null, domain: string): string {
  return `GAP-${node || "EU"}-${domain.toUpperCase()}`;
}

// ─── T-231 follow-up on T-233 · contradictions and stale rows in the rule queue ──────────────────
const ANIMALS: Record<string, string> = { dog: "dogs", cat: "cats" };
const many = (filed: string) => ANIMALS[filed] ?? filed;

/**
 * A stored contradiction in plain words, for the reviewer (the reasons of docs/12 §Contradictions):
 * "Excludes dogs: 'All species … except dogs' is filed under dog". An unknown reason is shown as its code.
 */
export function contradictionText(c: Contradiction): string {
  const w = `'${c.wording}'`;
  switch (c.reason) {
    case "excludes_species":
      return `Excludes ${many(c.filedUnder)}: ${w} is filed under ${c.filedUnder}`;
    case "species_not_named":
      return `Does not name ${many(c.filedUnder)}: ${w} is filed under ${c.filedUnder}`;
    case "species_not_checkable":
      return `Not checkable: ${w} is filed under ${c.filedUnder}, and only English register strings can be checked`;
    case "conditional_wording_filed_as_prescribed":
      return `Conditional wording filed as prescribed: ${w} is printed with a species or feed-type limit, or stands for another designation, yet is filed under ${c.filedUnder}`;
    case "alternative_replaces_nothing":
      return `Replaces nothing: the alternative ${w} stands for no designation`;
    case "replaces_unknown_designation":
      return `Replaces an unknown designation: ${w} stands for a designation this answer does not prescribe`;
    default:
      return `${c.reason || "contradiction"}: ${w} is filed under ${c.filedUnder}`;
  }
}

/** The shapes the contradiction check reads (CHECKED_SHAPES in content/contradictions.py). */
export const CHECKED_SHAPES = ["additive_condition", "prescribed_wording"] as const;

/**
 * A candidate's shape as far as the queue can tell: its rule's, when the rule exists, else the one its params belong to
 * (the closed schemas of content/schemas.py: `wordings` only in prescribed_wording, `species_wordings` only in
 * additive_condition). Used only to warn; never to accept.
 */
export function checkedShape(existing: string | null, params: Json | null): string | null {
  if (existing) return existing;
  if (!params || typeof params !== "object" || Array.isArray(params)) return null;
  if ("wordings" in params) return "prescribed_wording";
  if ("species_wordings" in params) return "additive_condition";
  return null;
}

/**
 * T-231 handover: a candidate of a checked shape whose first extraction predates the contradiction check is stale
 * (extract.stale), and the next run supersedes it with a new row. When that re-extraction was withheld (or has not
 * run), no newer row supersedes it, so app.accept_candidate would still take it: the queue marks it instead.
 */
export function staleUnsuperseded(c: { first: Extraction | null; supersededBy: string | null; shape: string | null }): boolean {
  if (c.supersededBy || !c.first?.found) return false;
  const p = c.first.params;
  if (!p || typeof p !== "object" || Array.isArray(p)) return false;
  return (CHECKED_SHAPES as readonly string[]).includes(c.shape ?? "") && !c.first.checked;
}
