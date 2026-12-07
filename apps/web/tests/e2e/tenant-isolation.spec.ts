// Tenant isolation over HTTP with real JWTs (docs/09 §Tenancy, docs/13 §Tenant-isolation sweep): the end-to-end layer
// on top of the pgTAP tenancy tests (supabase/tests/gates/01_tenancy.test.sql, supabase/tests/app/99_security_sweep).
// Two people each create a workspace through app.create_workspace and sign in by magic link; both workspaces are seeded
// with one row in (nearly) every tenant table (support/tenancy.ts). Then B (admin of B) and anon try to read and write A
// through every surface a client can reach:
//   - PostgREST: every table and view exposed to authenticated/anon and every RPC they may execute, GENERATED from the
//     catalogue of the schemas in supabase/config.toml [api], so a new table or RPC is swept without editing this file;
//   - Storage: every bucket, A's objects at the paths its records name;
//   - Realtime: postgres_changes on every table of the supabase_realtime publication;
//   - the Edge Functions verify, share, supplier-upload and stripe-webhook;
//   - every Next.js route handler and every page whose path takes an id, generated from src/app.
// Pass means: zero rows or an error, never a row of A's, never one of A's ids or names in an answer, and afterwards
// nothing of A's changed and nothing outside A refers to A (support/tenancy.ts snapshot, referencesTo).
//
// An exposed object the sweep cannot exercise generically must be named in ALLOW below with its reason; one that is
// neither covered nor allowlisted fails the coverage tests. The service role is used for seeding and for the checks only.
import { randomBytes, randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { expect, request as playwrightRequest, test, type APIRequestContext, type BrowserContext } from "@playwright/test";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { isLocalDatabase, sql } from "./support/sql";
import {
  buckets,
  exposedFunctions,
  exposedRelations,
  idsOf,
  ownership,
  realtimeTables,
  referencesTo,
  rowsOf,
  seed,
  snapshot,
  type Tenant,
} from "./support/tenancy";
import { REPO_ROOT } from "../visual/screens";

/**
 * Exposed objects the generic sweep cannot exercise in full, each with its reason. Keep it short: an entry here is a
 * hole in the sweep. Keys are "schema.name" for tables, views and functions.
 */
const ALLOW: Record<string, string> = {
  // No row of A to aim at: an alert needs a released ref.rule_diffs row, and tests never write ref content (CLAUDE.md 7).
  // The tables are still probed (filtered reads, writes, cross-reference scan); their RLS is proven in pgTAP by
  // supabase/tests/app/98_diff_fanout_alerts.test.sql and 99_alert_sweep_window.test.sql.
  "app.alerts": "no seeded row: needs a released ref.rule_diffs row (pgTAP 98_diff_fanout_alerts)",
  "app.alert_reads": "no seeded row: needs an alert (pgTAP 98_diff_fanout_alerts)",
  "app.mark_alerts_read": "A has no alert id to pass: needs a released ref.rule_diffs row (pgTAP 98_diff_fanout_alerts)",
};

/**
 * Known findings of this sweep that are reported and not yet fixed, as "schema.table" → columns the cross-reference scan
 * skips. Each entry is a defect, not a design decision: remove it with the fix, and the sweep holds the fix.
 */
const KNOWN_FINDINGS: Record<string, string[]> = {
  // app.invite_member(p_ws => B, p_scope_family_ids => [A's family]) succeeds: it never checks that the scoped families
  // belong to p_ws (app.change_member does: 22023 "a scoped family is not in this workspace"). B's invitation then
  // stores A's family id. No data of A's is readable through it (can_see_product joins the product's own workspace), so
  // it is an integrity defect, not a read leak. Reported 6 Dec 2026 by the tenant-isolation sweep; fix pending.
  "app.invitations": ["scope_family_ids"],
};

/** Uuid parameters of RPCs and the table whose row of the tenant they name. "shared": a ref id, the same for everyone. */
const PARAM_TABLE: Record<string, string> = {
  p_ws: "workspaces",
  p_workspace: "workspaces",
  p_product: "products",
  p_family: "families",
  p_scope_family_ids: "families",
  p_report: "reports",
  p_check: "checks",
  p_share: "shares",
  p_membership: "memberships",
  p_invitation: "invitations",
  p_artwork: "artwork_versions",
  p_supplier: "suppliers",
  p_evidence_doc: "supplier_documents",
  p_basis: "classifications",
  p_alerts: "alerts",
  // ref and content-staff ids: not tenant data, any id will do
  p_obligation: "shared",
  p_candidate: "shared",
  p_fixture: "shared",
  p_term_entry: "shared",
  p_rule_diff: "shared",
};

/** Plausible values for the other parameters, so a call gets past validation to the permission check. */
function otherParam(name: string, type: string, a: Tenant, aRows: Rows): unknown {
  const art = aRows.artwork_versions[0];
  const named: Record<string, unknown> = {
    // aimed at A's records by value
    p_storage_path: art.storage_path,
    p_sha256: art.file_sha256,
    p_ref: aRows.reports[0].ref,
    p_customer: `cus_${a.tag}`,
    // valid shapes
    p_name: "Tenant isolation probe",
    p_node: "EU-DE",
    p_nodes: ["EU-DE"],
    p_scope_node_ids: null,
    p_role: "viewer",
    p_email: `probe-${randomUUID().slice(0, 8)}@example.test`,
    p_channel: "link",
    p_recipient: null,
    p_expires_in_days: 7,
    p_request_id: randomUUID(),
    p_stage: "active",
    p_species: "dog",
    p_life_stage: "adult",
    p_format: "dry",
    p_product_class: "complete",
    p_intended_use: null,
    p_parnut_status: null,
    p_language: "de",
    p_claims: ["probe"],
    p_lines: [],
    p_operator: {},
    p_is_external: false,
    p_access_ends_at: null,
    p_file_name: "probe.pdf",
    p_mime: "application/pdf",
    p_doc_type: "specification",
    p_supplier_name: "Probe supplier",
    p_supplier_email: `probe-${randomUUID().slice(0, 8)}@supplier.test`,
    p_title: "Probe",
    p_number: "PROBE-1",
    p_token: randomBytes(32).toString("base64url"),
    query: "{ __typename }",
    operationName: null,
    variables: null,
    extensions: null,
  };
  if (name in named) return named[name];
  if (type === "text[]") return ["probe"];
  if (type === "jsonb" || type === "json") return {};
  if (type === "boolean") return false;
  if (type === "integer" || type === "smallint" || type === "bigint" || type === "numeric") return 1;
  if (type === "date") return new Date().toISOString().slice(0, 10);
  if (type.startsWith("timestamp")) return null;
  return "probe";
}

type Rows = Record<string, Record<string, unknown>[]>;

const url = () => process.env.NEXT_PUBLIC_SUPABASE_URL!.replace(/\/$/, "");
const anonKey = () => process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!;
const asClient = (c: unknown) => c as SupabaseClient;
const anonClient = () => createClient(url(), anonKey(), { auth: { persistSession: false, autoRefreshToken: false } });

test.describe("@local-only tenant isolation sweep", () => {
  test.skip(
    !haveStack() || Boolean(process.env.BASE_URL) || Boolean(process.env.DATABASE_URL && !isLocalDatabase(process.env.DATABASE_URL)),
    "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e); it seeds as postgres, so never against a deployed stack",
  );
  test.describe.configure({ mode: "serial" });

  let alice: Person, bob: Person;
  let A: Tenant, B: Tenant;
  let aRows: Rows, bRows: Rows;
  let aIds: string[];
  let before: Record<string, string>;
  const objects: Record<string, string> = {}; // bucket → A's object path

  /** Fails when `text` carries anything of A's: its tag (every name), or any of its ids. */
  function expectNothingOfA(text: string, where: string) {
    expect(text.includes(A.tag), `${where} returned A's data (tag ${A.tag})`).toBe(false);
    const leaked = aIds.filter((id) => text.includes(id));
    expect(leaked, `${where} returned A's ids`).toEqual([]);
  }

  async function tenantOf(who: Person, label: string): Promise<Tenant> {
    const ws = await workspace(who, `Tenant isolation ${label}`);
    const { data, error } = await admin().schema("app").from("people").select("id").eq("user_id", who.userId).single();
    if (error) throw error;
    return { ws, person: data.id, userId: who.userId, tag: `tiso${randomBytes(4).toString("hex")}${label.toLowerCase()}` };
  }

  test.beforeAll(async () => {
    [alice, bob] = await Promise.all([person("tiso-a"), person("tiso-b")]);
    [A, B] = await Promise.all([tenantOf(alice, "A"), tenantOf(bob, "B")]);
    seed(A);
    seed(B);
    aRows = rowsOf(A);
    bRows = rowsOf(B);
    aIds = idsOf(A, aRows);

    // A's files, at the paths A's records name where a bucket's read policy follows a record (artwork, reports,
    // documents), under A's prefix elsewhere. Uploaded as the service role, as tests/load/support/seed.ts does.
    const recordPath: Record<string, string> = {
      artwork: String(aRows.artwork_versions[0].storage_path),
      reports: String(aRows.reports[0].pdf_path),
      documents: String(aRows.supplier_documents[0].storage_path),
    };
    const pdf = Buffer.from(`%PDF-1.7\n% tenant isolation ${A.tag}\n%%EOF\n`);
    for (const bucket of buckets()) {
      objects[bucket] = recordPath[bucket] ?? `${A.ws}/tenant-isolation/${A.tag}.pdf`;
      const up = await admin().storage.from(bucket).upload(objects[bucket], pdf, { contentType: "application/pdf", upsert: true });
      if (up.error) throw new Error(`upload to ${bucket}: ${up.error.message}`);
    }
    before = snapshot(A);
  });

  test("tenant isolation: every exposed table and view is covered or allowlisted, and A is seeded", async () => {
    const relations = exposedRelations();
    expect(relations.length).toBeGreaterThan(0);
    const uncovered = relations.filter((r) => !ownership(r) && !ALLOW[`${r.schema}.${r.name}`]).map((r) => `${r.schema}.${r.name}`);
    expect(uncovered, "exposed relations the sweep cannot attribute to a tenant: give them a tenant column or an ALLOW entry").toEqual([]);
    // Every tenant table holds a row of A's (so the probes aim at something), unless allowlisted.
    const unseeded = relations
      .filter((r) => { const o = ownership(r); return o && o !== "shared"; })
      .filter((r) => r.schema === "app" && !(aRows[r.name]?.length) && !ALLOW[`${r.schema}.${r.name}`])
      .map((r) => `${r.schema}.${r.name}`);
    expect(unseeded, "tenant tables with no row of A: extend seed() in support/tenancy.ts or add an ALLOW entry").toEqual([]);
    // No stale allowlist entries.
    const fns = exposedFunctions();
    const known = new Set([...relations.map((r) => `${r.schema}.${r.name}`), ...fns.map((f) => `${f.schema}.${f.name}`)]);
    expect(Object.keys(ALLOW).filter((k) => !known.has(k)), "ALLOW entries naming nothing exposed").toEqual([]);
  });

  test("tenant isolation: B and anon read none of A's rows from any exposed table or view", async () => {
    const callers = [
      { label: "B", db: asClient(bob.db), role: "auth" as const },
      { label: "anon", db: anonClient(), role: "anon" as const },
    ];
    let probes = 0;
    for (const rel of exposedRelations()) {
      const own = ownership(rel);
      for (const c of callers) {
        const table = c.db.schema(rel.schema).from(rel.name);
        const where = `${c.label} select ${rel.schema}.${rel.name}`;
        // Everything the caller can see: no row may be A's.
        const all = await table.select("*").limit(1000);
        probes++;
        if (!rel[c.role].select) expect(all.error, `${where}: no select grant, yet no error`).not.toBeNull();
        if (!all.error) {
          expectNothingOfA(JSON.stringify(all.data), where);
          if (own && own !== "shared") {
            expect((all.data ?? []).filter((r) => String((r as Record<string, unknown>)[own.column]) === own.of(A)), where).toEqual([]);
          }
        }
        if (own && own !== "shared") {
          // Filtered to A's tenant column, and to A's primary ids.
          const byTenant = await c.db.schema(rel.schema).from(rel.name).select("*").eq(own.column, own.of(A));
          probes++;
          expect(byTenant.error ? [] : byTenant.data, `${where} where ${own.column} = A`).toEqual([]);
          const ids = (aRows[rel.name] ?? []).map((r) => r.id).filter((v): v is string => typeof v === "string");
          if (rel.columns.includes("id") && ids.length) {
            const byId = await c.db.schema(rel.schema).from(rel.name).select("*").in("id", ids);
            probes++;
            expect(byId.error ? [] : byId.data, `${where} where id in A's ids`).toEqual([]);
          }
        }
      }
    }
    // Control: the same client does see B's own rows, so an empty answer above is RLS, not a broken probe.
    const own = await asClient(bob.db).schema("app").from("products").select("name").eq("workspace_id", B.ws);
    expect(own.data?.map((r) => r.name)).toEqual([`${B.tag} product`]);
    const ownWs = await asClient(bob.db).schema("app").from("workspaces").select("id");
    expect(ownWs.data?.map((r) => r.id)).toEqual([B.ws]);
    test.info().annotations.push({ type: "probes", description: `${probes} PostgREST reads` });
  });

  test("tenant isolation: B and anon write none of A's rows in any exposed table or view", async () => {
    const callers = [
      { label: "B", db: asClient(bob.db) },
      { label: "anon", db: anonClient() },
    ];
    for (const rel of exposedRelations()) {
      const own = ownership(rel);
      const col = own && own !== "shared" ? own.column : rel.columns[0];
      const aValue = own && own !== "shared" ? own.of(A) : "tenant-isolation-probe";
      const bValue = own && own !== "shared" ? own.of(B) : "tenant-isolation-probe";
      for (const c of callers) {
        const t = () => c.db.schema(rel.schema).from(rel.name);
        const where = `${c.label} ${rel.schema}.${rel.name}`;
        const row: Record<string, unknown> = { [col]: aValue };
        const ins = await t().insert(row as never).select();
        expect(ins.error, `${where}: insert with A's ${col} succeeded`).not.toBeNull();
        const patch: Record<string, unknown> = { [col]: bValue };
        const upd = await t().update(patch as never).eq(col, aValue).select();
        expect(upd.error ? [] : upd.data, `${where}: update of A's rows`).toEqual([]);
        const del = await t().delete().eq(col, aValue).select();
        expect(del.error ? [] : del.data, `${where}: delete of A's rows`).toEqual([]);
        if (own === "shared") {
          // Reference data: nobody but the service role writes it.
          expect(upd.error, `${where}: update of shared reference data without an error`).not.toBeNull();
          expect(del.error, `${where}: delete of shared reference data without an error`).not.toBeNull();
        }
      }
    }
  });

  test("tenant isolation: every exposed RPC called by B and anon with A's ids returns nothing of A's", async () => {
    const fns = exposedFunctions();
    const unmapped: string[] = [];
    const untargetable: string[] = [];
    let calls = 0;
    const idOf = (param: string, t: Tenant, rows: Rows, isArray: boolean): unknown => {
      const table = PARAM_TABLE[param];
      if (table === "shared") return isArray ? [randomUUID()] : randomUUID();
      if (table === "workspaces") return isArray ? [t.ws] : t.ws;
      const id = rows[table]?.[0]?.id;
      if (typeof id !== "string") return undefined;
      return isArray ? [id] : id;
    };
    for (const fn of fns) {
      const key = `${fn.schema}.${fn.name}`;
      const idParams = fn.args.filter((a) => a.type === "uuid" || a.type === "uuid[]");
      const missing = idParams.filter((a) => !PARAM_TABLE[a.name]).map((a) => `${key}(${a.name})`);
      if (missing.length) {
        unmapped.push(...missing);
        continue;
      }
      // Variants: every id A's; and with two or more ids, each one A's while the rest are B's own (B aims its own
      // records at one of A's: a product of B's in A's family, a registration of B's citing A's document).
      const tenantParams = idParams.filter((a) => PARAM_TABLE[a.name] !== "shared");
      const variants: (string | null)[] = [null, ...(tenantParams.length > 1 ? tenantParams.map((a) => a.name) : [])];
      const build = (onlyA: string | null) => {
        const args: Record<string, unknown> = {};
        for (const a of fn.args) {
          if (a.type === "uuid" || a.type === "uuid[]") {
            const useA = onlyA === null || onlyA === a.name || PARAM_TABLE[a.name] === "shared";
            args[a.name] = idOf(a.name, useA ? A : B, useA ? aRows : bRows, a.type === "uuid[]");
          } else args[a.name] = otherParam(a.name, a.type, A, aRows);
        }
        return args;
      };
      if (Object.values(build(null)).some((v) => v === undefined)) {
        if (!ALLOW[key]) untargetable.push(key);
        continue;
      }
      for (const v of variants) {
        const args = build(v);
        for (const c of [
          { label: "B", db: asClient(bob.db), may: fn.auth },
          { label: "anon", db: anonClient(), may: fn.anon },
        ]) {
          const res = await c.db.schema(fn.schema).rpc(fn.name, args);
          calls++;
          const where = `${c.label} rpc ${key}${v ? ` (only ${v} A's)` : ""}`;
          if (!c.may) expect(res.error, `${where}: no execute grant, yet no error`).not.toBeNull();
          if (!res.error) expectNothingOfA(JSON.stringify(res.data ?? null), where);
        }
      }
    }
    expect(unmapped, "uuid parameters the sweep cannot aim: add them to PARAM_TABLE").toEqual([]);
    expect(untargetable, "RPCs with no row of A to aim at: seed one or add an ALLOW entry").toEqual([]);
    test.info().annotations.push({ type: "probes", description: `${fns.length} functions, ${calls} calls` });
  });

  test("tenant isolation: B and anon cannot list, read, sign, upload over, move or delete A's Storage objects", async () => {
    const pdf = Buffer.from("%PDF-1.7\n% probe\n%%EOF\n");
    // Control: A reads its own artwork, so the refusals below are policy, not a missing file.
    const mine = await asClient(alice.db).storage.from("artwork").download(objects.artwork);
    expect(mine.error, "A cannot read its own artwork: the control is broken").toBeNull();
    for (const [label, db] of [["B", asClient(bob.db)], ["anon", anonClient()]] as const) {
      for (const [bucket, p] of Object.entries(objects)) {
        const store = db.storage.from(bucket);
        const where = `${label} storage ${bucket}/${p}`;
        const list = await store.list(A.ws, { limit: 100 });
        expect(list.error ? [] : list.data, `${where}: list of A's prefix`).toEqual([]);
        const dir = path.posix.dirname(p);
        const listDir = await store.list(dir, { limit: 100 });
        expect(listDir.error ? [] : listDir.data, `${where}: list of A's folder`).toEqual([]);
        const root = await store.list("", { limit: 1000 });
        expect((root.data ?? []).map((o) => o.name), `${where}: A's prefix in the bucket root`).not.toContain(A.ws);
        const dl = await store.download(p);
        expect(dl.error, `${where}: download`).not.toBeNull();
        const signed = await store.createSignedUrl(p, 60);
        expect(signed.error, `${where}: signed URL`).not.toBeNull();
        const over = await store.upload(p, pdf, { contentType: "application/pdf", upsert: true });
        expect(over.error, `${where}: overwrite`).not.toBeNull();
        const into = await store.upload(`${dir}/probe-${randomUUID()}.pdf`, pdf, { contentType: "application/pdf" });
        expect(into.error, `${where}: upload into A's folder`).not.toBeNull();
        const moved = await store.move(p, `${B.ws}/probe-${randomUUID()}.pdf`);
        expect(moved.error, `${where}: move`).not.toBeNull();
        const copied = await store.copy(p, `${B.ws}/probe-${randomUUID()}.pdf`);
        expect(copied.error, `${where}: copy`).not.toBeNull();
        const removed = await store.remove([p]);
        expect(removed.error ? [] : removed.data, `${where}: remove`).toEqual([]);
        const info = await fetch(`${url()}/storage/v1/object/info/${bucket}/${p}`, {
          headers: { apikey: anonKey(), Authorization: `Bearer ${label === "B" ? bob.session.access_token : anonKey()}` },
        });
        expect(info.status, `${where}: object info`).toBeGreaterThanOrEqual(400);
      }
    }
    // B registering an artwork at A's storage path must not hand B A's file (BE-30: the path's prefix is the workspace).
    const bProduct = String(bRows.products[0].id);
    await asClient(bob.db).schema("app").rpc("register_artwork", {
      p_product: bProduct, p_storage_path: objects.artwork, p_sha256: String(aRows.artwork_versions[0].file_sha256),
      p_file_name: "probe.pdf", p_mime: "application/pdf",
    });
    const after = await asClient(bob.db).storage.from("artwork").download(objects.artwork);
    expect(after.error, "B reads A's artwork after registering its path").not.toBeNull();
    // Still there, untouched.
    for (const [bucket, p] of Object.entries(objects)) {
      const still = await admin().storage.from(bucket).download(p);
      expect(still.error, `${bucket}/${p} is gone`).toBeNull();
    }
  });

  test("tenant isolation: B and anon receive no Realtime change of A's rows", async () => {
    const tables = realtimeTables();
    expect(tables.length).toBeGreaterThan(0);
    const subscribe = async (db: SupabaseClient, token: string | null, name: string, schema: string, table: string, filter?: string) => {
      if (token) await db.realtime.setAuth(token);
      const got: unknown[] = [];
      // Ready when Realtime has answered for postgres_changes ("Subscribed to PostgreSQL", or its refusal): a change
      // made before that would be missed, and the control below would fail for a harness reason.
      let outcome = "";
      const channel = db
        .channel(`tiso-${name}-${randomUUID().slice(0, 8)}`)
        .on("postgres_changes", { event: "*", schema, table, ...(filter ? { filter } : {}) }, (p) => got.push(p))
        .on("system", {}, (p: { extension?: string; status?: string }) => {
          if (p.extension === "postgres_changes") outcome ||= p.status === "ok" ? "subscribed" : "refused";
        });
      channel.subscribe((status) => {
        if (status === "CHANNEL_ERROR" || status === "TIMED_OUT") outcome ||= "refused";
      });
      await expect.poll(() => outcome, { timeout: 15_000, message: `${name}: Realtime never answered the subscription` }).not.toBe("");
      return { got, outcome, close: () => db.removeChannel(channel) };
    };
    for (const t of tables) {
      const own = ownership({ schema: t.schema, name: t.name, columns: Object.keys(aRows[t.name]?.[0] ?? {}) });
      expect(own && own !== "shared", `${t.schema}.${t.name} is published to Realtime with no tenant column`).toBeTruthy();
      if (!own || own === "shared") continue;
      expect(aRows[t.name]?.length, `${t.schema}.${t.name}: no row of A to change`).toBeGreaterThan(0);
      const filter = `${own.column}=eq.${own.of(A)}`;
      const anon = anonClient();
      const subs = [
        await subscribe(asClient(alice.db), alice.session.access_token, "A", t.schema, t.name, filter),
        await subscribe(asClient(bob.db), bob.session.access_token, "B-filtered", t.schema, t.name, filter),
        await subscribe(asClient(bob.db), bob.session.access_token, "B-all", t.schema, t.name),
        await subscribe(anon, null, "anon-filtered", t.schema, t.name, filter),
        await subscribe(anon, null, "anon-all", t.schema, t.name),
      ];
      expect(subs[0].outcome, "A cannot subscribe to its own rows: the control is broken").toBe("subscribed");
      // A change to A's row (no value changes, but Postgres still emits the UPDATE).
      sql(`update ${t.schema}.${t.name} set ${own.column} = ${own.column} where ${own.column}::text = '${own.of(A)}'`);
      await expect.poll(() => subs[0].got.length, { timeout: 15_000, message: "A never received its own change: the control is broken" }).toBeGreaterThan(0);
      await new Promise((r) => setTimeout(r, 3_000));
      for (const [i, label] of ["B-filtered", "B-all", "anon-filtered", "anon-all"].entries()) {
        expectNothingOfA(JSON.stringify(subs[i + 1].got), `Realtime ${label} on ${t.schema}.${t.name}`);
        // Realtime tells a subscriber with no select privilege (anon) that *a* change it may not see happened, as an
        // event with errors ["Error 401: Unauthorized"] and empty new/old: no row, no id, no workspace. Only such
        // contentless notices are tolerated; any event with a row in it fails.
        const withData = subs[i + 1].got.filter((e) => {
          const ev = e as { new?: object; old?: object; errors?: unknown[] | null };
          return Object.keys(ev.new ?? {}).length > 0 || Object.keys(ev.old ?? {}).length > 0 || !ev.errors?.length;
        });
        expect(withData, `Realtime ${label} on ${t.schema}.${t.name} (${subs[i + 1].outcome})`).toEqual([]);
        if (label.startsWith("B")) expect(subs[i + 1].got, `Realtime ${label} on ${t.schema}.${t.name}`).toEqual([]);
      }
      await Promise.all(subs.map((s) => s.close()));
    }
  });

  test("tenant isolation: the Edge Functions answer B's session and anon with A's ids as unknown", async () => {
    test.setTimeout(240_000); // room for two rate-limit windows
    const fn = (name: string) => `${url()}/functions/v1/${name}`;
    // The functions rate-limit per client address per minute, and other specs call them from this address too: a 429
    // waits out its Retry-After and asks again (bounded), so the answer checked is always the real one.
    const call = async (input: string, init?: RequestInit): Promise<Response> => {
      for (let attempt = 0; ; attempt++) {
        const res = await fetch(input, init);
        if (res.status !== 429 || attempt >= 2) return res;
        await new Promise((r) => setTimeout(r, (Number(res.headers.get("retry-after")) || 5) * 1000 + 250));
      }
    };
    const report = aRows.reports[0];
    const targets = [A.ws, String(report.id), String(aRows.shares[0].id), String(aRows.document_requests[0].id), String(aRows.products[0].id)];
    for (const [label, token] of [["B", bob.session.access_token], ["anon", anonKey()]] as const) {
      const headers = { apikey: anonKey(), Authorization: `Bearer ${token}` };
      // verify: A's ids are not references; A's real reference answers its status and nothing of the workspace (I04,
      // public by design and independent of the caller: CLAUDE.md 9).
      for (const id of targets) {
        const res = await call(`${fn("verify")}/${id}`, { headers });
        const body = await res.text();
        expect([200, 404], `${label} verify/${id}: ${res.status} ${body}`).toContain(res.status);
        expect(JSON.parse(body), `${label} verify/${id}`).toEqual({ status: "unknown" });
      }
      const byRef = await call(`${fn("verify")}/${report.ref}`, { headers });
      const refBody = await byRef.text();
      expect(byRef.status, `${label} verify/<A's ref>: ${refBody}`).toBe(200);
      expect(Object.keys(JSON.parse(refBody)).sort()).toEqual(["has_not_assessed", "issued_at", "ruleset_version", "status"]);
      expectNothingOfA(refBody, `${label} verify/<A's ref>`);
      // share: only a live share's token opens anything; A's ids, as token or as any other field, read unknown.
      for (const id of targets) {
        for (const body of [{ token: id, pdf: true }, { share_id: id, report_id: id }]) {
          const res = await call(fn("share"), { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body) });
          const text = await res.text();
          expect(res.status, `${label} share ${JSON.stringify(body)}: ${text}`).toBe(200);
          expect(JSON.parse(text)).toEqual({ status: "unknown" });
        }
      }
      // supplier-upload: describe and upload with A's ids read as the one unavailable answer, and store nothing.
      for (const id of targets) {
        const describe = await call(fn("supplier-upload"), { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify({ token: id }) });
        expect(describe.status, `${label} supplier-upload describe ${id}`).toBe(404);
        expect(await describe.json()).toEqual({ error: "link_unavailable" });
        const form = new FormData();
        form.append("token", id);
        form.append("request_id", id);
        form.append("file", new Blob([Buffer.from("%PDF-1.7\n%%EOF\n")], { type: "application/pdf" }), "probe.pdf");
        const upload = await call(fn("supplier-upload"), { method: "POST", headers, body: form });
        expect(upload.status, `${label} supplier-upload upload ${id}`).toBe(404);
        expectNothingOfA(await upload.text(), `${label} supplier-upload upload`);
      }
      // stripe-webhook: an unsigned event naming A's workspace is refused, and nothing is stored.
      const event = { id: `evt_probe_${randomUUID().slice(0, 8)}`, type: "invoice.paid", data: { object: { id: "in_probe", metadata: { workspace_id: A.ws } } } };
      const hook = await call(fn("stripe-webhook"), { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(event) });
      // 400 unsigned; 500 where the stack has no STRIPE_WEBHOOK_SECRET (local and CI: misconfigured, checked first).
      expect([400, 500], `${label} stripe-webhook unsigned`).toContain(hook.status);
      expectNothingOfA(await hook.text(), `${label} stripe-webhook`);
      expect(sql(`select count(*) from app.payment_events where stripe_event_id = '${event.id}'`), `${label} stripe-webhook stored the event`).toBe("0");
    }
  });

  test("tenant isolation: every Next.js route handler and id-taking page shows B nothing of A's", async ({ baseURL }) => {
    const appDir = path.join(REPO_ROOT, "apps/web/src/app");
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
        if (e.isDirectory()) walk(path.join(dir, e.name));
        else if (e.name === "page.tsx" || e.name === "route.ts") files.push(path.join(dir, e.name));
      }
    };
    walk(appDir);
    // Dynamic segments and A's value for them. A token page gets the id of A's record behind that kind of token.
    const tokenOf: Record<string, string> = {
      share: String(aRows.shares[0].id),
      supplier: String(aRows.document_requests[0].id),
      invite: String(aRows.invitations[0].id),
    };
    const segment = (name: string, first: string): string | null | undefined => {
      const values: Record<string, string | null> = {
        workspace: A.ws,
        product: String(aRows.products[0].id),
        check: String(aRows.checks[0].id),
        artwork: String(aRows.artwork_versions[0].id),
        node: "EU-DE",
        invoice: String(aRows.dunning_steps[0].stripe_invoice_id),
        ref: String(aRows.reports[0].ref),
        // public content pages: their segment is a slug, never a tenant id
        doc: null,
        segment: null,
      };
      if (name === "token") return tokenOf[first];
      return name in values ? values[name] : undefined;
    };
    // B's session cookies exactly as the app sets them (support/people.ts signIn), in a browserless request context.
    const jar: { name: string; value: string }[] = [];
    const cookieSink = {
      clearCookies: async () => void jar.splice(0),
      addCookies: async (cs: { name: string; value: string }[]) => void jar.push(...cs),
    };
    await signIn(cookieSink as unknown as BrowserContext, bob, baseURL!);
    const host = new URL(baseURL!).hostname;
    const request: APIRequestContext = await playwrightRequest.newContext({
      baseURL,
      storageState: {
        cookies: jar.map((c) => ({ name: c.name, value: c.value, domain: host, path: "/", expires: -1, httpOnly: false, secure: false, sameSite: "Lax" as const })),
        origins: [],
      },
    });
    const unmapped: string[] = [];
    let visited = 0;
    for (const file of files) {
      const rel = path.relative(appDir, path.dirname(file)).split(path.sep).filter(Boolean);
      const parts = rel.filter((p) => !/^\(.*\)$/.test(p) && !p.startsWith("@"));
      const dynamic = parts.filter((p) => /^\[.*\]$/.test(p));
      const isRoute = file.endsWith("route.ts");
      if (!isRoute && !dynamic.length) continue; // a page that takes no id has nothing of A's to aim at
      let skip = false;
      const urlPath = "/" + parts.map((p) => {
        const m = p.match(/^\[(.*)\]$/);
        if (!m) return p;
        const v = segment(m[1], parts[0]);
        if (v === undefined) unmapped.push(`${path.relative(appDir, file)} [${m[1]}]`);
        if (v == null) skip = true;
        return encodeURIComponent(v ?? "");
      }).join("/");
      if (skip) continue;
      const methods = isRoute
        ? [...fs.readFileSync(file, "utf8").matchAll(/export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b/g)].map((m) => m[1])
        : ["GET"];
      // Route handlers take their ids from the query string: offer A's everywhere one could go.
      const query = isRoute ? `?next=${encodeURIComponent(`/w/${A.ws}`)}&workspace=${A.ws}&code=${A.ws}&token_hash=${A.ws}&type=magiclink&id=${A.ws}` : "";
      for (const method of methods) {
        const res = await request.fetch(urlPath + query, { method, maxRedirects: 10, failOnStatusCode: false });
        visited++;
        const body = await res.text();
        const where = `B ${method} ${urlPath}${query ? " ?…A" : ""} → ${res.status()}`;
        expect(res.status(), where).toBeLessThan(500);
        // Names only: the URL itself carries A's ids, and pages may echo their own path.
        expect(body.includes(A.tag), `${where} shows A's data`).toBe(false);
        expect(body.includes(`${A.tag} workspace`), where).toBe(false);
      }
    }
    expect(unmapped, "dynamic segments the sweep cannot fill: map them in segment()").toEqual([]);
    expect(visited).toBeGreaterThan(10);
    // Control: B's own workspace page does show B's workspace, so the absence above is a refusal, not an empty page.
    const mine = await request.get(`/w/${B.ws}/products/${String(bRows.products[0].id)}`, { failOnStatusCode: false });
    expect(await mine.text()).toContain(`${B.tag} product`);
    await request.dispose();
    test.info().annotations.push({ type: "probes", description: `${visited} route and page requests` });
  });

  // KNOWN_FINDINGS app.invitations, pinned: marked as failing until invite_member checks the families' workspace. When
  // the fix lands this test passes, Playwright reports it as an unexpected pass, and the KNOWN_FINDINGS entry goes.
  test("tenant isolation: invite_member refuses a scope family of another workspace (known finding)", async () => {
    test.fail(true, "known finding: app.invite_member does not check p_scope_family_ids belong to p_ws");
    const res = await asClient(bob.db).schema("app").rpc("invite_member", {
      p_ws: B.ws, p_email: `probe-${randomUUID().slice(0, 8)}@example.test`, p_role: "viewer",
      p_scope_family_ids: [String(aRows.families[0].id)],
    });
    expect(res.error, "B's invitation was stored with A's family in its scope").not.toBeNull();
  });

  test("tenant isolation: nothing of A changed and nothing outside A refers to A", async () => {
    expect(snapshot(A), "A's rows or files changed during the sweep").toEqual(before);
    expect(referencesTo(A, aIds, KNOWN_FINDINGS), "rows, queue messages or objects outside A carry A's ids").toEqual([]);
  });
});
