// Reads for the upload (S-NV2-002) and artwork (S-NV2-025) screens, under the person's own session (RLS): a product,
// artwork or run in another workspace reads exactly like one that does not exist.
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/lib/database.types";
import { ShellReadError } from "@/lib/workspace/memberships";
import { inPlan, readPlan } from "@/lib/plan/regions";

type Db = SupabaseClient<Database>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (v: string) => UUID.test(v);

export type ProductSummary = { id: string; name: string; workspaceId: string };

export type RunSummary = {
  id: string;
  status: "queued" | "running" | "succeeded" | "partial" | "failed";
  failureCodes: string[];
  engineVersion: string;
  finishedAt: string | null;
};

export type ArtworkSummary = {
  id: string;
  version: number;
  fileName: string | null;
  mimeType: string | null;
  sha256: string;
  pageCount: number | null;
  pageSizeMm: number[] | null;
  createdAt: string;
  run: RunSummary | null;
};

export type PanelRow = {
  id: string;
  page: number;
  index: number;
  language: string | null;
  status: "extracted" | "not_assessable";
  failureCode: string | null;
  textObjects: number;
};

/** One market's latest check of a panel (app.checks), with the reason codes of its Not assessed findings. */
export type PanelCheck = {
  panelId: string;
  nodeId: string;
  labelState: "clear" | "action" | "not_assessed";
  at: string;
  reasonCodes: string[];
};

export async function readProduct(db: Db, workspaceId: string, productId: string): Promise<ProductSummary | null> {
  if (!isUuid(productId)) return null;
  const { data, error } = await db
    .schema("app")
    .from("products")
    .select("id, name, workspace_id")
    .eq("id", productId)
    .eq("workspace_id", workspaceId)
    .maybeSingle();
  if (error) throw new ShellReadError("product", error);
  return data ? { id: data.id, name: data.name, workspaceId: data.workspace_id } : null;
}

const ARTWORK_COLUMNS =
  "id, version, file_name, mime_type, file_sha256, page_count, page_size_mm, created_at, " +
  "extraction_runs(id, status, failure_codes, engine_version, finished_at, created_at)";

type ArtworkRow = {
  id: string;
  version: number;
  file_name: string | null;
  mime_type: string | null;
  file_sha256: string;
  page_count: number | null;
  page_size_mm: number[] | null;
  created_at: string;
  extraction_runs: {
    id: string;
    status: RunSummary["status"];
    failure_codes: string[];
    engine_version: string;
    finished_at: string | null;
    created_at: string;
  }[];
};

function toSummary(row: ArtworkRow): ArtworkSummary {
  const run = [...row.extraction_runs].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  return {
    id: row.id,
    version: row.version,
    fileName: row.file_name,
    mimeType: row.mime_type,
    sha256: row.file_sha256,
    pageCount: row.page_count,
    pageSizeMm: row.page_size_mm,
    createdAt: row.created_at,
    run: run
      ? {
          id: run.id,
          status: run.status,
          failureCodes: run.failure_codes,
          engineVersion: run.engine_version,
          finishedAt: run.finished_at,
        }
      : null,
  };
}

/** The product's latest artwork version and its latest extraction run, or null before the first upload. */
export async function readLatestArtwork(db: Db, productId: string): Promise<ArtworkSummary | null> {
  const { data, error } = await db
    .schema("app")
    .from("artwork_versions")
    .select(ARTWORK_COLUMNS)
    .eq("product_id", productId)
    .order("version", { ascending: false })
    .limit(1)
    .maybeSingle();
  if (error) throw new ShellReadError("artwork", error);
  return data ? toSummary(data as unknown as ArtworkRow) : null;
}

export async function readArtwork(db: Db, productId: string, artworkId: string): Promise<ArtworkSummary | null> {
  if (!isUuid(artworkId)) return null;
  const { data, error } = await db
    .schema("app")
    .from("artwork_versions")
    .select(ARTWORK_COLUMNS)
    .eq("id", artworkId)
    .eq("product_id", productId)
    .maybeSingle();
  if (error) throw new ShellReadError("artwork", error);
  return data ? toSummary(data as unknown as ArtworkRow) : null;
}

/** An artwork version's number, or null when it cannot be read: S-NV2-002 compares it with the latest (incident 655). */
export async function readArtworkVersionNumber(db: Db, productId: string, artworkId: string): Promise<number | null> {
  if (!isUuid(artworkId)) return null;
  const { data, error } = await db
    .schema("app")
    .from("artwork_versions")
    .select("version")
    .eq("id", artworkId)
    .eq("product_id", productId)
    .maybeSingle();
  if (error) throw new ShellReadError("artwork", error);
  return data?.version ?? null;
}

/** One row per printed panel of a run, in panel order, with how many text objects each carries. */
export async function readPanels(db: Db, runId: string): Promise<PanelRow[]> {
  const { data, error } = await db
    .schema("app")
    .from("artwork_panels")
    .select("id, page, panel_index, language, status, failure_code, text_objects(count)")
    .eq("extraction_run_id", runId)
    .order("panel_index");
  if (error) throw new ShellReadError("panels", error);
  return (data ?? []).map((p) => ({
    id: p.id,
    page: p.page,
    index: p.panel_index,
    language: p.language,
    status: p.status as PanelRow["status"],
    failureCode: p.failure_code,
    textObjects: (p.text_objects as unknown as { count: number }[])[0]?.count ?? 0,
  }));
}

/**
 * D02: the latest check of each market × panel for these panels, newest first per market, with the reason codes of
 * that check's Not assessed findings. Reads app.checks and app.check_findings under RLS; none before a check runs.
 * J04.must.1 (T-902): a market whose region the workspace's plan does not hold is left out before anything of its
 * checks is used, so its state and reason codes never reach the page.
 */
export async function readPanelChecks(db: Db, workspaceId: string, panelIds: string[]): Promise<PanelCheck[]> {
  if (!panelIds.length) return [];
  const plan = await readPlan(db, workspaceId);
  if (!plan) return [];
  const { data: checks, error } = await db
    .schema("app")
    .from("checks")
    .select("id, panel_id, node_id, label_state, at")
    .in("panel_id", panelIds)
    .order("at", { ascending: false });
  if (error) throw new ShellReadError("panel checks", error);
  const latest = new Map<string, NonNullable<typeof checks>[number]>();
  for (const c of checks ?? []) {
    if (!inPlan(plan, c.node_id)) continue;
    const key = `${c.panel_id}|${c.node_id}`;
    if (!latest.has(key)) latest.set(key, c);
  }
  const ids = [...latest.values()].map((c) => c.id);
  const reasons = new Map<string, string[]>();
  if (ids.length) {
    const { data: findings, error: fe } = await db
      .schema("app")
      .from("check_findings")
      .select("check_id, reason_code")
      .in("check_id", ids)
      .eq("state", "not_assessed");
    if (fe) throw new ShellReadError("panel findings", fe);
    for (const f of findings ?? []) {
      if (!f.reason_code) continue;
      const list = reasons.get(f.check_id) ?? [];
      if (!list.includes(f.reason_code)) list.push(f.reason_code);
      reasons.set(f.check_id, list);
    }
  }
  return [...latest.values()].map((c) => ({
    panelId: c.panel_id as string,
    nodeId: c.node_id,
    labelState: c.label_state as PanelCheck["labelState"],
    at: c.at,
    reasonCodes: reasons.get(c.id) ?? [],
  }));
}

export type MarketLanguages = { nodeId: string; languages: string[] };

/**
 * T-307 (issue 194): the product's markets and each market's official labelling languages (ref.jurisdictions.languages),
 * read under RLS, so a person scoped to some markets sees only those. As readPanelChecks, a market whose region the
 * workspace's plan does not hold is left out (J04.must.1).
 */
export async function readMarketLanguages(db: Db, workspaceId: string, productId: string): Promise<MarketLanguages[]> {
  const plan = await readPlan(db, workspaceId);
  if (!plan) return [];
  const { data: nodes, error } = await db.schema("app").from("product_nodes").select("node_id").eq("product_id", productId);
  if (error) throw new ShellReadError("product markets", error);
  const ids = (nodes ?? []).map((n) => n.node_id).filter((id) => inPlan(plan, id));
  if (!ids.length) return [];
  const { data: rows, error: je } = await db.schema("ref").from("jurisdictions").select("id, languages").in("id", ids).order("id");
  if (je) throw new ShellReadError("market languages", je);
  return (rows ?? []).map((r) => ({ nodeId: r.id, languages: r.languages ?? [] }));
}

/**
 * T-309 (Q3 on issue 585): the languages of the artwork version's current copy deck as a person confirmed them, or null
 * when its current deck (the one no newer upload supersedes) is not confirmed, or there is none. Read under RLS.
 * Only a confirmed mapping is ever used (T-308); an older deck's confirmation stays history.
 */
export async function readConfirmedDeckLanguages(db: Db, artworkVersionId: string): Promise<string[] | null> {
  const { data: decks, error } = await db
    .schema("app")
    .from("copy_decks")
    .select("id, supersedes")
    .eq("artwork_version_id", artworkVersionId);
  if (error) throw new ShellReadError("copy deck", error);
  const replaced = new Set((decks ?? []).map((d) => d.supersedes).filter(Boolean));
  const current = (decks ?? []).find((d) => !replaced.has(d.id));
  if (!current) return null;
  // Two reads: a confirmation's key is its read's, not the deck's, so PostgREST cannot embed it under copy_decks.
  const { data: confirmation, error: ce } = await db
    .schema("app")
    .from("copy_deck_confirmations")
    .select("languages")
    .eq("copy_deck_id", current.id)
    .maybeSingle();
  if (ce) throw new ShellReadError("copy deck confirmation", ce);
  return confirmation ? confirmation.languages : null;
}
