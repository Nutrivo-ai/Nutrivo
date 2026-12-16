// The tenant-isolation sweep's catalogue, seed and scans (tests/e2e/tenant-isolation.spec.ts, docs/09 §Tenancy).
// Everything here runs as postgres through sql() on the local stack only: it reads the catalogue, seeds two workspaces
// with one row in (nearly) every tenant table, and afterwards proves nothing of workspace A changed and nothing outside
// A refers to A. The probes themselves run over HTTP with real JWTs, in the spec.
import fs from "node:fs";
import path from "node:path";
import { REPO_ROOT } from "../../visual/screens";
import { sql } from "./sql";

/** The schemas PostgREST serves, read from supabase/config.toml [api] schemas: a schema added there is swept too. */
export function apiSchemas(): string[] {
  const config = fs.readFileSync(path.join(REPO_ROOT, "supabase/config.toml"), "utf8");
  const api = config.split(/^\[/m).find((s) => s.startsWith("api]"));
  const line = api?.match(/^schemas\s*=\s*\[(.*)\]/m);
  if (!line) throw new Error("no [api] schemas in supabase/config.toml");
  return [...line[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
}

const lit = (s: string) => `'${s.replace(/'/g, "''")}'`;
const arr = (xs: string[]) => `array[${xs.map(lit).join(",")}]::text[]`;

function json<T>(query: string): T {
  return JSON.parse(sql(query) || "null") as T;
}

export type Relation = {
  schema: string;
  name: string;
  kind: string;
  columns: string[];
  auth: { select: boolean; insert: boolean; update: boolean; delete: boolean };
  anon: { select: boolean; insert: boolean; update: boolean; delete: boolean };
};

/** Every table, view and materialised view in an API schema that `authenticated` or `anon` holds any privilege on. */
export function exposedRelations(schemas = apiSchemas()): Relation[] {
  const priv = (role: string) =>
    `json_build_object('select', has_table_privilege('${role}', c.oid, 'select'), 'insert', has_table_privilege('${role}', c.oid, 'insert'),
                       'update', has_table_privilege('${role}', c.oid, 'update'), 'delete', has_table_privilege('${role}', c.oid, 'delete'))`;
  return json<Relation[]>(`
    select coalesce(json_agg(r order by r.schema, r.name), '[]') from (
      select n.nspname as schema, c.relname as name, c.relkind::text as kind,
             (select json_agg(a.attname order by a.attnum) from pg_attribute a
               where a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped) as columns,
             ${priv("authenticated")} as auth, ${priv("anon")} as anon
      from pg_class c join pg_namespace n on n.oid = c.relnamespace
      where n.nspname = any(${arr(schemas)}) and c.relkind in ('r', 'v', 'm', 'f', 'p')
        and (has_table_privilege('authenticated', c.oid, 'select, insert, update, delete')
             or has_table_privilege('anon', c.oid, 'select, insert, update, delete'))) r`);
}

export type Fn = { schema: string; name: string; signature: string; auth: boolean; anon: boolean; args: { name: string; type: string }[] };

/** Every function in an API schema that `authenticated` or `anon` may execute, with its input arguments in order. */
export function exposedFunctions(schemas = apiSchemas()): Fn[] {
  return json<Fn[]>(`
    select coalesce(json_agg(f order by f.schema, f.name, f.signature), '[]') from (
      select n.nspname as schema, p.proname as name, p.oid::regprocedure::text as signature,
             has_function_privilege('authenticated', p.oid, 'execute') as auth,
             has_function_privilege('anon', p.oid, 'execute') as anon,
             coalesce((select json_agg(json_build_object('name', a.name, 'type', format_type(a.type, null)) order by a.ord)
                         from unnest(coalesce(p.proallargtypes, p.proargtypes::oid[]), p.proargnames,
                                     coalesce(p.proargmodes, array_fill('i'::"char", array[cardinality(coalesce(p.proallargtypes, p.proargtypes::oid[]))])))
                              with ordinality as a(type, name, mode, ord)
                        where a.mode in ('i', 'b', 'v')), '[]') as args
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
      where n.nspname = any(${arr(schemas)})
        and (has_function_privilege('authenticated', p.oid, 'execute') or has_function_privilege('anon', p.oid, 'execute'))) f`);
}

/** The tables of the supabase_realtime publication: postgres_changes on them is the only Realtime that carries data. */
export function realtimeTables(): { schema: string; name: string }[] {
  return json(`select coalesce(json_agg(json_build_object('schema', schemaname, 'name', tablename)), '[]')
               from pg_publication_tables where pubname = 'supabase_realtime'`);
}

export function buckets(): string[] {
  return json(`select coalesce(json_agg(id order by id), '[]') from storage.buckets`);
}

export type Tenant = { ws: string; person: string; userId: string; tag: string };

/**
 * How a row of `rel` belongs to a tenant, as a column and the tenant's value in it, or "shared" for reference data with
 * no tenant column, or null when the sweep cannot tell (the spec fails unless the relation is allowlisted).
 */
export function ownership(rel: Pick<Relation, "schema" | "name" | "columns">): { column: string; of: (t: Tenant) => string } | "shared" | null {
  const has = (c: string) => rel.columns.includes(c);
  if (has("workspace_id")) return { column: "workspace_id", of: (t) => t.ws };
  if (rel.schema === "app" && rel.name === "workspaces") return { column: "id", of: (t) => t.ws };
  if (rel.schema === "app" && rel.name === "people") return { column: "id", of: (t) => t.person };
  if (has("person_id")) return { column: "person_id", of: (t) => t.person };
  if (has("user_id")) return { column: "user_id", of: (t) => t.userId };
  // Shared reference data (CLAUDE.md: `ref` is shared, read by every member): no column names a tenant.
  if (rel.schema === "ref" && !rel.columns.some((c) => /^(workspace|person|user|product|family)_id$/.test(c))) return "shared";
  return null;
}

/** Every table of `app` (exposed or not), for the before/after snapshot and the cross-reference scan. */
export function appTables(): Relation[] {
  return json<Relation[]>(`
    select coalesce(json_agg(r order by r.name), '[]') from (
      select n.nspname as schema, c.relname as name, 'r' as kind,
             (select json_agg(a.attname order by a.attnum) from pg_attribute a
               where a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped) as columns
      from pg_class c join pg_namespace n on n.oid = c.relnamespace
      where n.nspname = 'app' and c.relkind in ('r', 'p')) r`);
}

function ownedBy(rel: Relation, t: Tenant): string | null {
  const own = ownership(rel);
  if (!own || own === "shared") return null;
  return `t.${own.column}::text = ${lit(own.of(t))}`;
}

/**
 * One JSON object of name, value pairs. Postgres takes at most 100 arguments to a function, and app has more than 50
 * tables since T-309, so the pairs are built 50 at a time and merged (jsonb; callers read by key, never by order).
 */
function objectOf(parts: string[]): string {
  const chunks: string[] = [];
  for (let i = 0; i < parts.length; i += 50) chunks.push(`jsonb_build_object(${parts.slice(i, i + 50).join(", ")})`);
  return chunks.length ? chunks.join(" || ") : "'{}'::jsonb";
}

/** A's rows of every app table, as JSON, keyed by table. */
export function rowsOf(t: Tenant): Record<string, Record<string, unknown>[]> {
  const parts = appTables()
    .map((rel) => ({ rel, where: ownedBy(rel, t) }))
    .filter((x) => x.where)
    .map(({ rel, where }) => `'${rel.name}', (select coalesce(json_agg(to_jsonb(t)), '[]') from app.${rel.name} t where ${where})`);
  return json(`select ${objectOf(parts)}`);
}

/**
 * A digest of everything workspace A owns: every app table's rows of A, and A's Storage objects. Equal before and
 * after the sweep means B and anon changed nothing of A's.
 */
export function snapshot(t: Tenant): Record<string, string> {
  const parts = appTables()
    .map((rel) => ({ rel, where: ownedBy(rel, t) }))
    .filter((x) => x.where)
    .map(({ rel, where }) => `'${rel.name}', (select md5(coalesce(string_agg(to_jsonb(t)::text, ',' order by to_jsonb(t)::text), '')) from app.${rel.name} t where ${where})`);
  parts.push(`'storage.objects', (select md5(coalesce(string_agg(o.bucket_id || '/' || o.name || coalesce(o.metadata::text, ''), ',' order by o.bucket_id, o.name), ''))
                                   from storage.objects o where o.name like ${lit(`${t.ws}/%`)})`);
  return json(`select ${objectOf(parts)}`);
}

/**
 * Rows outside A that mention any of A's ids: a row B made pointing at A's product, supplier or file, a queue message
 * naming A, an object stored under B's prefix carrying A's id. Returns "table: count" for each hit. `ignore` drops
 * named columns of a table from the scan (only for a known, reported finding).
 */
export function referencesTo(t: Tenant, ids: string[], ignore: Record<string, string[]> = {}): string[] {
  const pattern = lit(ids.map((s) => s.replace(/[^0-9a-zA-Z_-]/g, "")).join("|"));
  const hits: string[] = [];
  for (const rel of appTables()) {
    const where = ownedBy(rel, t);
    const outside = where ? `not (${where})` : "true";
    const drop = (ignore[`app.${rel.name}`] ?? []).map((c) => ` - ${lit(c)}`).join("");
    const n = Number(sql(`select count(*) from app.${rel.name} t where ${outside} and (to_jsonb(t)${drop})::text ~ ${pattern}`));
    if (n) hits.push(`app.${rel.name}: ${n}`);
  }
  const queues: string[] = json(`select coalesce(json_agg(c.relname), '[]') from pg_class c join pg_namespace n on n.oid = c.relnamespace
                                 where n.nspname = 'pgmq' and c.relkind = 'r' and (c.relname like 'q\\_%' or c.relname like 'a\\_%')`);
  for (const q of queues) {
    const n = Number(sql(`select count(*) from pgmq.${q} m where m.message::text ~ ${pattern}`));
    if (n) hits.push(`pgmq.${q}: ${n}`);
  }
  const objects = Number(sql(`select count(*) from storage.objects o where o.name not like ${lit(`${t.ws}/%`)} and o.name ~ ${pattern}`));
  if (objects) hits.push(`storage.objects: ${objects}`);
  return hits;
}

/** The uuids of A's rows (every id-like column), A's workspace, person and user: what must never reach B. */
export function idsOf(t: Tenant, rows: Record<string, Record<string, unknown>[]>): string[] {
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  const ids = new Set([t.ws, t.person, t.userId]);
  for (const list of Object.values(rows)) {
    for (const row of list) {
      for (const [k, v] of Object.entries(row)) if ((k === "id" || k.endsWith("_id")) && typeof v === "string" && uuid.test(v)) ids.add(v);
    }
  }
  return [...ids];
}

/**
 * One row in (nearly) every tenant table of `t`'s workspace, written as postgres the way the demo seed writes them
 * (supabase/tests/app/fixtures/demo_halden.psql), every name carrying `t.tag` so a leak is visible as text. Synthetic:
 * findings are withheld against the empty baseline ruleset, and nothing is written to `ref` (CLAUDE.md 3, 7).
 */
export function seed(t: Tenant) {
  sql(`
do $seed$
declare
  ws constant uuid := ${lit(t.ws)};
  me constant uuid := ${lit(t.person)};
  tag constant text := ${lit(t.tag)};
  baseline constant text := '0000.00-empty';
  fam uuid := gen_random_uuid();
  prod uuid := gen_random_uuid();
  av uuid := gen_random_uuid();
  run uuid := gen_random_uuid();
  panel uuid := gen_random_uuid();
  job uuid := gen_random_uuid();
  chk uuid := gen_random_uuid();
  rep uuid := gen_random_uuid();
  env uuid := gen_random_uuid();
  sup uuid := gen_random_uuid();
  shr uuid := gen_random_uuid();
  grant_id uuid := gen_random_uuid();
  deck uuid := gen_random_uuid();
  deck_read uuid := gen_random_uuid();
  deck_text uuid := gen_random_uuid();
  deck_conf uuid := gen_random_uuid();
  deck_cmp uuid := gen_random_uuid();
  sha text := encode(extensions.digest(tag || ':artwork', 'sha256'), 'hex');
begin
  update app.workspaces set name = tag || ' workspace' where id = ws;
  insert into app.families (id, workspace_id, name) values (fam, ws, tag || ' family');
  insert into app.products (id, workspace_id, family_id, name, stage, species, life_stage, format)
    values (prod, ws, fam, tag || ' product', 'active', 'dog', 'adult', 'dry');
  insert into app.product_nodes (product_id, node_id, workspace_id) values (prod, 'EU-DE', ws);
  insert into app.formula_lines (workspace_id, product_id, position, ingredient, percent, applied_by)
    values (ws, prod, 1, tag || ' chicken', 40, me);
  insert into app.intended_claims (workspace_id, product_id, language, claim_text) values (ws, prod, 'de', tag || ' claim');
  insert into app.model_calls (workspace_id, purpose, provider, model_id, prompt_version, input_hash, output)
    values (ws, 'classification', 'replay', 'tenant-isolation', 'v0', sha, jsonb_build_object('note', tag));
  insert into app.classifications (workspace_id, product_id, species, life_stage, product_class, citation, provenance, confirmed_by, confirmed_at)
    values (ws, prod, 'dog', 'adult', 'complete', tag || ' citation', 'person', me, now());
  insert into app.artwork_versions (id, workspace_id, product_id, version, file_sha256, storage_path, file_name, mime_type,
                                    page_count, page_size_mm, is_new_artwork, uploaded_by)
    values (av, ws, prod, 1, sha, ws::text || '/' || prod::text || '/' || sha || '.pdf', tag || '.pdf', 'application/pdf', 1, '{420,297}', true, me);
  insert into app.allowance_consumptions (artwork_version_id, workspace_id) values (av, ws);
  insert into app.extraction_runs (id, workspace_id, product_id, artwork_version_id, engine, engine_version, status, idempotency_key, started_at, finished_at)
    values (run, ws, prod, av, 'tenant_isolation', 'e2e', 'succeeded', 'extract:' || av::text, now(), now());
  insert into app.artwork_panels (id, workspace_id, product_id, artwork_version_id, extraction_run_id, page, panel_index, bbox_mm, language, language_confidence, status)
    values (panel, ws, prod, av, run, 1, 0, '{0,0,105,297}', 'de', 0.99, 'extracted');
  insert into app.text_objects (workspace_id, product_id, panel_id, text, bbox_mm, font_name, font_size_pt, x_height_mm, cap_height_mm, is_ocr, confidence, reading_order)
    values (ws, prod, panel, tag || ' Alleinfuttermittel', '{8,14,97,22}', 'Inter', 12, 2.2, 3.0, false, 1, 1);
  -- T-308: a copy deck of the artwork, read (one text placed in German) and confirmed by a person.
  insert into app.copy_decks (id, workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_name, file_format, uploaded_by)
    values (deck, ws, prod, av, sha, ws::text || '/' || prod::text || '/' || av::text || '/' || sha || '.pdf', tag || ' deck.pdf', 'pdf', me);
  insert into app.copy_deck_reads (id, workspace_id, product_id, copy_deck_id, status, text_count, languages, reader_version)
    values (deck_read, ws, prod, deck, 'read', 1, '{de}', 'tenant-isolation');
  insert into app.copy_deck_texts (id, workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
    values (deck_text, ws, prod, deck, deck_read, 0, tag || ' Zusammensetzung', jsonb_build_object('kind', 'pdf_line', 'page', 1, 'line', 0),
            'de', 'composition', 0.95);
  insert into app.copy_deck_confirmations (id, workspace_id, product_id, copy_deck_id, read_id, languages, corrected, confirmed_by)
    values (deck_conf, ws, prod, deck, deck_read, '{de}', 0, me);
  insert into app.copy_deck_mappings (workspace_id, product_id, copy_deck_id, confirmation_id, text_id, language, section, corrected)
    values (ws, prod, deck, deck_conf, deck_text, 'de', 'composition', false);
  -- T-309: that deck compared with the run: its German text is not on the artwork (a quality note, never a verdict).
  insert into app.copy_deck_comparisons (id, workspace_id, product_id, artwork_version_id, copy_deck_id, confirmation_id,
                                         extraction_run_id, comparator_version, threshold, languages, missing_on_artwork)
    values (deck_cmp, ws, prod, av, deck, deck_conf, run, 'copy_deck_compare.v1', 0.8, '{de}', 1);
  insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id, ordinal, kind, language,
                                              section, deck_text_id, deck_text)
    values (ws, prod, deck, deck_cmp, 0, 'missing_on_artwork', 'de', 'composition', deck_text, tag || ' Zusammensetzung');
  insert into app.jobs (id, workspace_id, kind, idempotency_key, status, payload, progress, attempts, requested_by, product_id, node_ids)
    values (job, ws, 'check', 'tenant-isolation:' || tag, 'succeeded',
            jsonb_build_object('product_id', prod, 'artwork_version_id', av, 'ruleset_version', baseline, 'node_ids', jsonb_build_array('EU-DE')),
            jsonb_build_object('note', tag), 1, me, prod, array['EU-DE']);
  insert into app.checks (id, workspace_id, job_id, product_id, node_id, artwork_version_id, panel_id, language, artwork_sha, ruleset_version,
                          label_state, actor_id, actor_is_external, trigger)
    values (chk, ws, job, prod, 'EU-DE', av, panel, 'de', sha, baseline, 'not_assessed', me, false, 'user');
  insert into app.check_findings (workspace_id, check_id, product_id, node_id, gap_id, state, kind, provenance, message, panel_id, language, reason_code)
  select ws, chk, prod, 'EU-DE', g.gap_id, 'not_assessed', 'label', 'not_assessed', tag || ' finding', panel, 'de', g.reason_code
  from ref.coverage_nodes cn join ref.coverage_gaps g on g.gap_id = cn.gap_id
  where cn.ruleset_version = baseline and cn.node_id = 'EU-DE' limit 1;
  insert into app.reports (id, workspace_id, product_id, node_id, ref, job_id, check_ids, ruleset_version, artwork_sha, has_not_assessed, pdf_path, created_by)
    values (rep, ws, prod, 'EU-DE', upper(replace(tag, '-', '')) || 'REFERENCE0000', job, array[chk], baseline, sha, true,
            ws::text || '/' || rep::text || '.pdf', me);
  insert into app.shares (id, workspace_id, report_id, token_hash, channel, created_by, product_id, node_id, expires_at)
    values (shr, ws, rep, extensions.digest(tag || ':share', 'sha256'), 'link', me, prod, 'EU-DE', now() + interval '7 days');
  insert into app.share_access_log (workspace_id, share_id, user_agent) values (ws, shr, tag || ' agent');
  insert into app.signing_grants (id, workspace_id, person_id, node_id, granted_by, granted_at) values (grant_id, ws, me, 'EU-DE', me, now());
  insert into app.certificates (workspace_id, report_id, product_id, node_id, signer_id, grant_id, hash)
    values (ws, rep, prod, 'EU-DE', me, grant_id, encode(extensions.digest(tag || ':certificate', 'sha256'), 'hex'));
  insert into app.supersessions (workspace_id, artefact_type, artefact_id, rule_key, ruleset_version, product_id, node_id)
    values (ws, 'report', rep, tag || '.rule', baseline, prod, 'EU-DE');
  insert into app.envelopes (id, workspace_id, product_id, ruleset_version, inputs_hash, node_ids, out_of_scope)
    values (env, ws, prod, baseline, sha, array['EU-DE'], array['nutrient_adequacy']);
  insert into app.envelope_items (workspace_id, product_id, envelope_id, kind, gap_id, provenance, payload, node_id, reason_code)
  select ws, prod, env, 'not_assessed', g.gap_id, 'not_assessed', jsonb_build_object('note', tag), 'EU-DE', g.reason_code
  from ref.coverage_nodes cn join ref.coverage_gaps g on g.gap_id = cn.gap_id
  where cn.ruleset_version = baseline and cn.node_id = 'EU-DE' limit 1;
  insert into app.envelope_nodes (workspace_id, product_id, envelope_id, node_id, state, withheld)
    values (ws, prod, env, 'EU-DE', 'not_assessed', 1);
  insert into app.registration_packs (workspace_id, product_id, node_id, evidence_state) values (ws, prod, 'EU-DE', jsonb_build_object('note', tag));
  insert into app.registrations (workspace_id, product_id, node_id, number, recorded_by) values (ws, prod, 'EU-DE', tag || '-REG', me);
  insert into app.suppliers (id, workspace_id, name) values (sup, ws, tag || ' supplier');
  insert into app.supplier_documents (workspace_id, supplier_id, product_id, doc_type, storage_path, file_sha256, uploaded_via, scan_status)
    values (ws, sup, prod, 'specification', ws::text || '/documents/' || tag || '.pdf', sha, 'member', 'clean');
  insert into app.document_requests (workspace_id, supplier_id, product_id, doc_type, expires_at, created_by)
    values (ws, sup, prod, 'specification', now() + interval '14 days', me);
  insert into app.invitations (workspace_id, email, role, invited_by) values (ws, tag || '@invitee.example.test', 'viewer', me);
  insert into app.saved_views (workspace_id, name, filters, columns, created_by) values (ws, tag || ' view', '{}', '[]', me);
  insert into app.notifications (workspace_id, person_id, kind, severity, object_ref) values (ws, me, 'tenant_isolation', 'info', jsonb_build_object('note', tag));
  insert into app.notification_prefs (person_id, kind, channel, enabled) values (me, 'tenant_isolation', 'email', true);
  insert into app.subscriptions (workspace_id, plan, term, status, regions, editor_seats, recipes_included, current_period_end)
    values (ws, 'standard', 'annual', 'active', '{EU}', 5, 30, now() + interval '1 year') on conflict do nothing;
  insert into app.billing_details (workspace_id, legal_name) values (ws, tag || ' GmbH')
    on conflict (workspace_id) do update set legal_name = excluded.legal_name;
  -- An invoice.paid event as the stripe-webhook function stores it, so /billing/invoices/<its id> has something to leak (the
  -- id itself carries no tag, so a page echoing its own path is not mistaken for a leak).
  insert into app.payment_events (stripe_event_id, workspace_id, type, payload)
    values ('evt_' || replace(tag, '-', '_'), ws, 'invoice.paid',
            jsonb_build_object('created', extract(epoch from now())::bigint, 'data', jsonb_build_object('object', jsonb_build_object(
              'id', 'in_' || substr(md5(tag), 1, 16), 'object', 'invoice', 'number', tag, 'customer_name', tag || ' GmbH',
              'currency', 'eur', 'total', 100, 'subtotal', 100, 'created', extract(epoch from now())::bigint, 'status', 'paid',
              'lines', jsonb_build_object('data', '[]'::jsonb)))));
  insert into app.dunning_steps (workspace_id, stripe_invoice_id, day, failed_at, outcome) values (ws, 'in_' || substr(md5(tag), 1, 16), 0, now(), 'notified');
  insert into app.audit_events (workspace_id, actor_id, actor_is_external, kind, object_type, object_id, after)
    values (ws, me, false, 'tenant_isolation.seeded', 'workspace', ws::text, jsonb_build_object('note', tag));
end
$seed$;`);
}
