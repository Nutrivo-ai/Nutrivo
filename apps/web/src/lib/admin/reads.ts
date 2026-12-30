// T-205: what the /admin screens read, as the service role after the staff check (./server.ts). Reads only. A failed
// read throws AdminReadError, which the admin error boundary shows and Sentry records with the code only.
import "server-only";
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database, Json } from "@/lib/database.types";
import { AdminReadError } from "./server";
import { checkedShape, everyRow, extraction, supersededBy, textKey, type DraftMember, type Extraction, type FixtureRun } from "./model";
import { DOMAINS } from "./staff";

export { releaseBlockers, type DraftMember, type Extraction, type FixtureRun } from "./model";

type Db = SupabaseClient<Database>;

function must<T>(what: string, result: { data: T | null; error: { code?: string; message?: string } | null }): T {
  if (result.error) throw new AdminReadError(what, result.error);
  return result.data as T;
}

export type SourceFacts = {
  title: string;
  celex: string | null;
  language: string | null;
  kind: string;
  retrievedAt: string | null;
  /** Kind eurlex with a sha256 and a storage path: a stored official text (T-201). */
  storedOfficial: boolean;
};

type SourceRow = {
  title: string;
  celex: string | null;
  language: string | null;
  kind: string;
  retrieved_at: string | null;
  sha256: string | null;
  storage_path: string | null;
};
const SOURCE = "title, celex, language, kind, retrieved_at, sha256, storage_path";

function source(row: SourceRow | SourceRow[] | null): SourceFacts | null {
  const s = Array.isArray(row) ? row[0] : row;
  if (!s) return null;
  return {
    title: s.title,
    celex: s.celex,
    language: s.language,
    kind: s.kind,
    retrievedAt: s.retrieved_at,
    storedOfficial: s.kind === "eurlex" && Boolean(s.sha256) && Boolean(s.storage_path),
  };
}

// ─── K03 · term register ──────────────────────────────────────────────────────────────────────────
export type TermCandidate = {
  id: string;
  termKey: string;
  language: string;
  /** T-1154: the jurisdiction node the entry is extracted and decided for; its source is recorded separately. */
  jurisdiction: string;
  term: string;
  kind: string;
  articleRef: string;
  rulesetVersion: string | null;
  createdAt: string;
  source: SourceFacts | null;
  /** The English entry of the same term key, shown for reference only: it never produces this string (BE-11). */
  englishReference: string | null;
  /** T-317: where its own stored source prints the term (ref.term_evidence); null when it was never located. */
  evidence: TermEvidence | null;
};

/** T-317: the passage of the entry's own stored source that located its term, as printed, with the link words the
 * extraction read (T-232). Review-only: no verdict path reads it. app.decide_term accepts a term only with it (P0058). */
export type TermEvidence = {
  unitLabel: string;
  passage: string;
  locatedBy: "extraction" | "backfill";
  /** The term key this term may replace, from the targets file; null for a term with no link. */
  replaces: string | null;
  conditionRequired: boolean;
  languageRequired: boolean;
  /** The printed words, as read; null when not read (a backfill calls no model). */
  replacedTerm: string | null;
  condition: string | null;
  languageNamed: string | null;
};

const EVIDENCE =
  "unit_label, passage, located_by, replaces, condition_required, language_required, replaced_term, condition, language_named";

type EvidenceRow = {
  unit_label: string;
  passage: string;
  located_by: string;
  replaces: string | null;
  condition_required: boolean;
  language_required: boolean;
  replaced_term: string | null;
  condition: string | null;
  language_named: string | null;
};

function evidence(row: EvidenceRow | EvidenceRow[] | null): TermEvidence | null {
  const e = Array.isArray(row) ? row[0] : row;
  if (!e) return null;
  return {
    unitLabel: e.unit_label,
    passage: e.passage,
    locatedBy: e.located_by === "extraction" ? "extraction" : "backfill",
    replaces: e.replaces,
    conditionRequired: e.condition_required,
    languageRequired: e.language_required,
    replacedTerm: e.replaced_term,
    condition: e.condition,
    languageNamed: e.language_named,
  };
}

export async function readTermQueue(db: Db): Promise<TermCandidate[]> {
  const rows = must(
    "term candidates",
    await db
      .schema("ref")
      .from("term_entries")
      .select(
        `id, term_key, language, jurisdiction, term, kind, article_ref, ruleset_version, created_at, source:sources(${SOURCE}), evidence:term_evidence(${EVIDENCE})`,
      )
      .eq("status", "candidate")
      .order("created_at")
      .order("id")
      .limit(500),
  );
  const keys = [...new Set(rows.map((r) => r.term_key))];
  const english = keys.length
    ? must(
        "English reference terms",
        await db
          .schema("ref")
          .from("term_entries")
          .select("term_key, term, status")
          .in("term_key", keys)
          .eq("language", "en")
          .neq("status", "rejected")
          .order("created_at", { ascending: false }),
      )
    : [];
  const reference = new Map<string, string>();
  for (const e of english) if (!reference.has(e.term_key)) reference.set(e.term_key, e.term);
  return rows.map((r) => ({
    id: r.id,
    termKey: r.term_key,
    language: r.language,
    jurisdiction: r.jurisdiction,
    term: r.term,
    kind: r.kind,
    articleRef: r.article_ref,
    rulesetVersion: r.ruleset_version,
    createdAt: r.created_at,
    source: source(r.source as SourceRow | SourceRow[] | null),
    englishReference: r.language === "en" ? null : (reference.get(r.term_key) ?? null),
    evidence: evidence(r.evidence as EvidenceRow | EvidenceRow[] | null),
  }));
}

// ─── K01/K02 → J02 · rule candidates ──────────────────────────────────────────────────────────────
export type RuleCandidate = {
  id: string;
  ruleKey: string | null;
  article: string;
  decision: string;
  agree: boolean | null;
  createdAt: string;
  source: SourceFacts | null;
  first: Extraction | null;
  second: Extraction | null;
  /** The rule already exists: shape, domain and node are kept and not asked for. */
  existingRule: { shape: string; domain: string; nodeId: string; title: string } | null;
  /**
   * T-221, issue 736: the newest later candidate of the same text and rule key, whichever source row it came from, or null.
   * A superseded candidate is kept as it is and is never accepted (P0052).
   */
  supersededBy: string | null;
  /** The rule's shape, or the one the first extraction's params belong to (model.checkedShape); null when unknown. */
  shape: string | null;
};

type TextSource = { kind: string; language: string | null; celex: string | null; url: string };

/**
 * T-221, issue 736: each candidate of these rule keys that a later one of its own text supersedes, and which. Every row
 * of the keys is read, open or decided, newest first and to the end: the oldest rows are the ones a newer row supersedes.
 */
async function supersessions(db: Db, keys: string[]): Promise<Map<string, string>> {
  if (!keys.length) return new Map();
  const all = await everyRow(async (from, to) =>
    must(
      "superseding candidates",
      await db
        .schema("ref")
        .from("rule_candidates")
        .select("id, source_id, proposed_rule_key, created_at, supersedes:first_value->>supersedes, source:sources(kind, language, celex, url)")
        .in("proposed_rule_key", keys)
        .order("created_at", { ascending: false })
        .order("id")
        .range(from, to),
    ),
  );
  return supersededBy(
    all.map((n) => {
      const text = n.source as TextSource | TextSource[] | null;
      return {
        id: n.id, sourceId: n.source_id, text: textKey(Array.isArray(text) ? (text[0] ?? null) : text),
        ruleKey: n.proposed_rule_key, supersedes: n.supersedes as string | null, createdAt: n.created_at,
      };
    }),
  );
}

export async function readRuleQueue(db: Db): Promise<RuleCandidate[]> {
  const rows = must(
    "rule candidates",
    await db
      .schema("ref")
      .from("rule_candidates")
      .select(`id, source_id, article, proposed_rule_key, first_value, second_value, agree, decision, created_at, source:sources(${SOURCE})`)
      .in("decision", ["pending", "needs_review"])
      .order("created_at")
      .order("id")
      .limit(500),
  );
  const keys = [...new Set(rows.map((r) => r.proposed_rule_key).filter((k): k is string => Boolean(k)))];
  const rules = keys.length
    ? must("rules", await db.schema("ref").from("rules").select("rule_key, shape, domain, node_id, title").in("rule_key", keys))
    : [];
  const byKey = new Map(rules.map((r) => [r.rule_key, r]));
  const superseded = await supersessions(db, keys);
  return rows.map((r) => {
    const rule = r.proposed_rule_key ? byKey.get(r.proposed_rule_key) : undefined;
    const first = extraction(r.first_value);
    return {
      id: r.id,
      ruleKey: r.proposed_rule_key,
      article: r.article,
      decision: r.decision,
      agree: r.agree,
      createdAt: r.created_at,
      source: source(r.source as SourceRow | SourceRow[] | null),
      first,
      second: extraction(r.second_value),
      existingRule: rule ? { shape: rule.shape, domain: rule.domain, nodeId: rule.node_id, title: rule.title } : null,
      supersededBy: superseded.get(r.id) ?? null,
      shape: checkedShape(rule?.shape ?? null, first?.params ?? null),
    };
  });
}

/** A rule key whose newest extraction a person rejected as wrong. `again`: the next run extracts it again; else its retries are spent. */
export type WrongExtraction = { id: string; again: boolean; ruleKey: string | null; article: string; source: SourceFacts | null; note: string | null; decidedAt: string | null };

export async function readWrongExtractions(db: Db): Promise<WrongExtraction[]> {
  const rows = await everyRow(async (from, to) =>
    must(
      "wrong extractions",
      await db
        .schema("ref")
        .from("rule_candidates")
        .select(`id, article, proposed_rule_key, reject_note, extract_again, decided_at, source:sources(${SOURCE})`)
        .eq("reject_reason", "wrong_extraction")
        .order("decided_at", { ascending: false })
        .order("id")
        .range(from, to),
    ),
  );
  // Once a newer candidate of the same text exists, that one is what counts.
  const superseded = await supersessions(db, [...new Set(rows.map((r) => r.proposed_rule_key).filter((k): k is string => Boolean(k)))]);
  return rows
    .filter((r) => !superseded.has(r.id))
    .map((r) => ({
      id: r.id, again: r.extract_again, ruleKey: r.proposed_rule_key, article: r.article, note: r.reject_note, decidedAt: r.decided_at,
      source: source(r.source as SourceRow | SourceRow[] | null),
    }));
}

// ─── D-31 · term links (T-211) ────────────────────────────────────────────────────────────────────
/** An accepted register term a rule can link to, with the languages it has an accepted entry in. */
export type LinkableTerm = { termKey: string; kind: string; entries: { language: string; jurisdiction: string; term: string }[] };

/** The accepted register pinned to no ruleset: what app.accept_candidate and app.relink_rule accept as links. */
export async function readLinkableTerms(db: Db): Promise<LinkableTerm[]> {
  const rows = must(
    "accepted terms",
    await db
      .schema("ref")
      .from("term_entries")
      .select("term_key, kind, language, jurisdiction, term")
      .eq("status", "accepted")
      .is("ruleset_version", null)
      .order("term_key")
      .order("language")
      .limit(5000),
  );
  const byKey = new Map<string, LinkableTerm>();
  for (const r of rows) {
    const t = byKey.get(r.term_key) ?? { termKey: r.term_key, kind: r.kind, entries: [] };
    t.entries.push({ language: r.language, jurisdiction: r.jurisdiction, term: r.term });
    byKey.set(r.term_key, t);
  }
  return [...byKey.values()];
}

// ─── D-46 · structured detectors (T-218 rows, decided here by T-219) ───────────────────────────────
/** One key's read of a detector, as K01 or K02 recorded it (worker content/detectors.py). */
export type DetectorRead = {
  kind: string | null;
  params: Json | null;
  articleRef: string | null;
  excerpt: string | null;
  verified: boolean;
  promptVersion: string | null;
};

export type DetectorCandidate = {
  id: string;
  detectorKey: string;
  kind: string;
  params: Json;
  /** Null: language-neutral. */
  language: string | null;
  /** T-1154: the jurisdiction node the detector is extracted and decided for (authoritative); its source is separate. */
  jurisdiction: string;
  articleRef: string;
  excerpt: string;
  createdAt: string;
  source: SourceFacts | null;
  first: DetectorRead | null;
  second: DetectorRead | null;
  /** Another detector of the same key, language and node is accepted already, so app.decide_detector refuses this one. */
  acceptedAlready: boolean;
};

/** An accepted detector a mandatory_particular can link (detect.detector_keys), with the languages it serves. */
export type LinkableDetector = { detectorKey: string; kind: string; languages: (string | null)[] };

function detectorRead(v: Json | null): DetectorRead | null {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const o = v as Record<string, Json | undefined>;
  const str = (x: Json | undefined) => (typeof x === "string" && x !== "" ? x : null);
  return {
    kind: str(o.kind),
    params: o.params ?? null,
    articleRef: str(o.article_ref),
    excerpt: str(o.excerpt),
    verified: o.verified === true,
    promptVersion: str(o.prompt_version),
  };
}

type DetectorRow = {
  id: string;
  detector_key: string;
  kind: string;
  params: Json;
  language: string | null;
  jurisdiction: string;
  article_ref: string;
  excerpt: string;
  extraction_a: Json;
  extraction_b: Json;
  created_at: string;
  source: SourceRow | SourceRow[] | null;
  decision: { decision: string } | { decision: string }[] | null;
};

const decisionOf = (r: Pick<DetectorRow, "decision">) => (Array.isArray(r.decision) ? r.decision[0] : r.decision)?.decision ?? null;

/**
 * Every detector, split into the candidates a person has still to decide and the accepted ones. A detector's status
 * is its decision (private.detector_status): none is a candidate, 'accept' accepted, 'reject' rejected.
 */
export async function readDetectors(db: Db): Promise<{ candidates: DetectorCandidate[]; accepted: LinkableDetector[] }> {
  const rows = must(
    "detectors",
    await db
      .schema("ref")
      .from("particular_detectors")
      .select(
        `id, detector_key, kind, params, language, jurisdiction, article_ref, excerpt, extraction_a, extraction_b, created_at, source:sources(${SOURCE}), decision:particular_detector_decisions(decision)`,
      )
      .order("created_at")
      .order("id")
      .limit(2000),
  ) as unknown as DetectorRow[];
  const acceptedRows = rows.filter((r) => decisionOf(r) === "accept");
  const taken = new Set(acceptedRows.map((r) => `${r.detector_key}|${r.language ?? ""}|${r.jurisdiction}`));
  const byKey = new Map<string, LinkableDetector>();
  for (const r of acceptedRows) {
    const d = byKey.get(r.detector_key) ?? { detectorKey: r.detector_key, kind: r.kind, languages: [] };
    d.languages.push(r.language);
    byKey.set(r.detector_key, d);
  }
  return {
    candidates: rows
      .filter((r) => decisionOf(r) === null)
      .map((r) => ({
        id: r.id,
        detectorKey: r.detector_key,
        kind: r.kind,
        params: r.params,
        language: r.language,
        jurisdiction: r.jurisdiction,
        articleRef: r.article_ref,
        excerpt: r.excerpt,
        createdAt: r.created_at,
        source: source(r.source),
        first: detectorRead(r.extraction_a),
        second: detectorRead(r.extraction_b),
        acceptedAlready: taken.has(`${r.detector_key}|${r.language ?? ""}|${r.jurisdiction}`),
      })),
    accepted: [...byKey.values()].sort((a, b) => a.detectorKey.localeCompare(b.detectorKey)),
  };
}

/** A rule's latest accepted version, which a re-link supersedes. */
export type AcceptedRule = { ruleKey: string; version: number; title: string; shape: string; nodeId: string; params: Json };

export async function readAcceptedRules(db: Db): Promise<AcceptedRule[]> {
  const rows = must(
    "accepted rule versions",
    await db
      .schema("ref")
      .from("rule_versions")
      .select("rule_key, version, params, rules(title, shape, node_id)")
      .eq("status", "accepted")
      .order("rule_key")
      .order("version", { ascending: false })
      .limit(2000),
  );
  const latest = new Map<string, AcceptedRule>();
  for (const r of rows) {
    if (latest.has(r.rule_key)) continue;
    const rule = (Array.isArray(r.rules) ? r.rules[0] : r.rules) as { title: string; shape: string; node_id: string } | null;
    if (!rule) continue;
    latest.set(r.rule_key, { ruleKey: r.rule_key, version: r.version, title: rule.title, shape: rule.shape, nodeId: rule.node_id, params: r.params });
  }
  return [...latest.values()];
}

// ─── incident 360 · proposed fixtures, confirmed or rejected by the accepting person ───────────────────────
export type ProposedFixture = {
  id: string;
  name: string;
  expectedOutcome: string;
  expected: Json | null;
  input: Json;
  proposedBy: string | null;
  proposedAt: string | null;
};
/** One accepted rule version and its fixtures waiting for a decision, with what is already confirmed. */
export type FixtureReview = { ruleKey: string; version: number; title: string | null; confirmed: string[]; proposed: ProposedFixture[] };

/** Every proposed fixture (from `nutrivo fixtures draft`), grouped per rule version in rule key and version order. */
export async function readProposedFixtures(db: Db): Promise<FixtureReview[]> {
  const ref = db.schema("ref");
  const rows = must(
    "proposed fixtures",
    await ref
      .from("rule_fixtures")
      .select("id, rule_key, version, name, input, expected_outcome, expected, proposed_by, proposed_at")
      .eq("status", "proposed")
      .order("rule_key")
      .order("version")
      .order("expected_outcome")
      .order("id")
      .limit(1000),
  );
  const keys = [...new Set(rows.map((r) => r.rule_key))];
  const [rules, confirmed] = keys.length
    ? await Promise.all([
        ref.from("rules").select("rule_key, title").in("rule_key", keys),
        ref.from("rule_fixtures").select("rule_key, version, expected_outcome").in("rule_key", keys).eq("status", "confirmed"),
      ])
    : [{ data: [], error: null }, { data: [], error: null }];
  const title = new Map(must("rules", rules).map((r) => [r.rule_key, r.title]));
  const done = must("confirmed fixtures", confirmed);
  const out: FixtureReview[] = [];
  for (const r of rows) {
    let group = out.find((g) => g.ruleKey === r.rule_key && g.version === r.version);
    if (!group) {
      const outcomes = done.filter((c) => c.rule_key === r.rule_key && c.version === r.version).map((c) => c.expected_outcome);
      group = { ruleKey: r.rule_key, version: r.version, title: title.get(r.rule_key) ?? null, confirmed: [...new Set(outcomes)].sort(), proposed: [] };
      out.push(group);
    }
    group.proposed.push({
      id: r.id,
      name: r.name,
      expectedOutcome: r.expected_outcome,
      expected: r.expected,
      input: r.input,
      proposedBy: r.proposed_by,
      proposedAt: r.proposed_at,
    });
  }
  return out;
}

export type Jurisdiction = { id: string; name: string; nodeType: string; parentId: string | null };

export async function readJurisdictions(db: Db): Promise<Jurisdiction[]> {
  const rows = must(
    "jurisdictions",
    await db.schema("ref").from("jurisdictions").select("id, name, node_type, parent_id").order("id"),
  );
  return rows.map((j) => ({ id: j.id, name: j.name, nodeType: j.node_type, parentId: j.parent_id }));
}

// ─── K04/K05 · drafts, coverage, gaps and the release gate ────────────────────────────────────────
export type Draft = { id: string; basedOn: string | null; notes: string; createdAt: string; released: boolean };

export async function readDrafts(db: Db): Promise<{ drafts: Draft[]; latestRelease: string | null }> {
  const [drafts, releases] = await Promise.all([
    db.schema("ref").from("ruleset_drafts").select("id, based_on, notes, created_at").order("created_at", { ascending: false }),
    db.schema("ref").from("ruleset_versions").select("id, released_at").order("released_at", { ascending: false }).order("id", { ascending: false }),
  ]);
  const released = new Set(must("ruleset versions", releases).map((r) => r.id));
  return {
    drafts: must("ruleset drafts", drafts).map((d) => ({
      id: d.id,
      basedOn: d.based_on,
      notes: d.notes,
      createdAt: d.created_at,
      released: released.has(d.id),
    })),
    latestRelease: must("ruleset versions", releases)[0]?.id ?? null,
  };
}

export type CoverageRow = {
  nodeId: string;
  domain: string;
  state: string;
  method: string;
  lastCheckedAt: string | null;
  gapId: string | null;
};

export type Gap = { gapId: string; nodeId: string; domain: string; reasonCode: string; description: string; openedIn: string | null };

export type DraftDetail = {
  members: DraftMember[];
  /** Accepted rule versions a person can put in the draft. */
  accepted: { ruleKey: string; version: number; title: string }[];
  coverage: CoverageRow[];
  gaps: Gap[];
  latestRun: FixtureRun | null;
  /** Fixtures the run must judge: every fixture of every member (private.ruleset_draft_fixture_count). */
  fixturesExpected: number;
};

export async function readDraft(db: Db, draftId: string): Promise<DraftDetail> {
  const ref = db.schema("ref");
  const [members, coverage, runs, accepted] = await Promise.all([
    ref.from("ruleset_draft_members").select("rule_key, version").eq("draft_id", draftId).order("rule_key"),
    ref
      .from("ruleset_draft_coverage")
      .select("node_id, domain, state, method, last_checked_at, gap_id")
      .eq("draft_id", draftId)
      .order("node_id")
      .limit(2000),
    ref
      .from("fixture_runs")
      .select("id, passed, rule_fixtures_ran, runner, ran_at")
      .eq("draft_id", draftId)
      .order("seq", { ascending: false })
      .limit(1),
    ref.from("rule_versions").select("rule_key, version, rules(title)").eq("status", "accepted").order("rule_key").order("version").limit(1000),
  ]);
  const memberRows = must("draft members", members);
  const keys = memberRows.map((m) => m.rule_key);
  const [rules, fixtures, gaps] = await Promise.all([
    keys.length ? ref.from("rules").select("rule_key, title, domain, node_id").in("rule_key", keys) : Promise.resolve({ data: [], error: null }),
    // Confirmed fixtures only (incident 360): a proposed fixture counts for nothing until a person confirms it.
    keys.length
      ? ref.from("rule_fixtures").select("rule_key, version, expected_outcome").in("rule_key", keys).eq("status", "confirmed")
      : Promise.resolve({ data: [], error: null }),
    ref.from("coverage_gaps").select("gap_id, node_id, domain, reason_code, description, opened_in").is("closed_in", null).order("gap_id").limit(2000),
  ]);
  const ruleBy = new Map(must("rules", rules).map((r) => [r.rule_key, r]));
  const fixtureRows = must("rule fixtures", fixtures);
  const run = must("fixture runs", runs)[0];
  const memberList = memberRows.map((m) => {
    const own = fixtureRows.filter((f) => f.rule_key === m.rule_key && f.version === m.version);
    const rule = ruleBy.get(m.rule_key);
    return {
      ruleKey: m.rule_key,
      version: m.version,
      title: rule?.title ?? null,
      domain: rule?.domain ?? null,
      nodeId: rule?.node_id ?? null,
      fixtureOutcomes: [...new Set(own.map((f) => f.expected_outcome))].sort(),
      fixtures: own.length,
    };
  });
  return {
    members: memberList,
    accepted: must("accepted rule versions", accepted).map((v) => {
      const rule = Array.isArray(v.rules) ? v.rules[0] : v.rules;
      return { ruleKey: v.rule_key, version: v.version, title: (rule as { title?: string } | null)?.title ?? v.rule_key };
    }),
    coverage: must("draft coverage", coverage).map((c) => ({
      nodeId: c.node_id,
      domain: c.domain,
      state: c.state,
      method: c.method,
      lastCheckedAt: c.last_checked_at,
      gapId: c.gap_id,
    })),
    gaps: must("coverage gaps", gaps).map((g) => ({
      gapId: g.gap_id,
      nodeId: g.node_id,
      domain: g.domain,
      reasonCode: g.reason_code,
      description: g.description,
      openedIn: g.opened_in,
    })),
    latestRun: run ? { id: run.id, passed: run.passed, ruleFixturesRan: run.rule_fixtures_ran, runner: run.runner, ranAt: run.ran_at } : null,
    fixturesExpected: memberList.reduce((n, m) => n + m.fixtures, 0),
  };
}

export const domainOrder = (d: string) => (DOMAINS as readonly string[]).indexOf(d);

// ─── Glossary (BE-11: authored definitions, per release, returned verbatim) ───────────────────────
export async function readGlossary(db: Db, rulesetVersion: string) {
  return must(
    "glossary",
    await db.schema("ref").from("glossary_entries").select("key, definition").eq("ruleset_version", rulesetVersion).order("key"),
  );
}
