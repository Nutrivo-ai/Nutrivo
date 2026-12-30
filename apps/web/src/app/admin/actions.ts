"use server";

// T-205: every /admin change is one of the T-204 staff RPCs, called under the person's own session, so the database
// checks staff (private.require_staff), stamps the person as the decider and audits it. Nothing here uses the service
// role or writes a table directly, and nothing sets 'accepted' except the person's click on app.accept_candidate or
// app.decide_term or app.decide_detector. A refusal comes back with the database's reason; anything else goes to Sentry with its code only.
import * as Sentry from "@sentry/nextjs";
import { revalidatePath } from "next/cache";
import { headers } from "next/headers";
import type { Database, Json } from "@/lib/database.types";
import { REQUEST_ID_HEADER, resolveRequestId } from "@/lib/observability/request-id";
import { createClient } from "@/lib/supabase/server";
import { staffGate } from "@/lib/admin/server";
import { judgementFromForm, linksFromForm, refusal, type ActionResult, type RejectReason, type RpcFailure } from "@/lib/admin/staff";

type Call = (db: Awaited<ReturnType<typeof createClient>>) => PromiseLike<{ data: unknown; error: RpcFailure | null }>;

async function run<T>(name: string, call: Call, paths: string[]): Promise<ActionResult<T>> {
  const requestId = resolveRequestId((await headers()).get(REQUEST_ID_HEADER));
  return Sentry.withScope(async (scope) => {
    scope.setTag("request_id", requestId);
    scope.setTag("rpc", name);
    // Staff and aal2 again here: an action can be called without the layout rendering again (#35 Q6).
    const gate = await staffGate();
    if (gate.kind === "step-up") {
      return { ok: false, kind: "no-permission", message: "Two-step sign-in is needed first. Prove your code on the two-step page, then try again." } as const;
    }
    if (gate.kind !== "staff") return { ok: false, kind: "no-permission", message: "Only Nutrivo staff can do this." } as const;
    const db = await createClient();
    const { data, error } = await call(db);
    if (error) {
      const r = refusal(error);
      if (r.kind === "error") Sentry.captureException(new Error(`${name} failed: ${error.code ?? "error"}`));
      return { ok: false, ...r };
    }
    for (const p of paths) revalidatePath(p);
    return { ok: true, value: data as T };
  });
}

type Fns = Database["app"]["Functions"];
type AcceptArgs = Fns["accept_candidate"]["Args"];
// A null version removes the rule from the draft.
type MemberArgs = Fns["set_draft_member"]["Args"];

const text = (v: FormDataEntryValue | null) => (typeof v === "string" && v.trim() !== "" ? v.trim() : null);

// ─── K03 ──────────────────────────────────────────────────────────────────────────────────────────
// T-1154: the person decides the entry for the node it was extracted for; the database refuses any other node.
export async function decideTerm(entryId: string, node: string, decision: "accept" | "reject", note: string | null) {
  return run<string>(
    "decide_term",
    (db) =>
      db.schema("app").rpc("decide_term", { p_term_entry: entryId, p_decision: decision, p_node: node, p_note: note ?? undefined }),
    ["/admin/terms"],
  );
}

// ─── D-46 · structured detectors (K02 → a person, T-219) ──────────────────────────────────────────
// The only way a detector becomes accepted: the person's click, through app.decide_detector (staff at aal2).
// T-1154: decided for the node it was extracted for (the detector row's node is authoritative).
export async function decideDetector(detectorId: string, node: string, decision: "accept" | "reject", note: string | null) {
  return run<string>(
    "decide_detector",
    (db) =>
      db.schema("app").rpc("decide_detector", { p_detector: detectorId, p_decision: decision, p_node: node, p_note: note ?? undefined }),
    ["/admin/detectors", "/admin/rules"],
  );
}

// ─── Rule candidates (K01/K02 → J02) ──────────────────────────────────────────────────────────────
// `shape` is the rule's: its stored shape for an existing rule key, the chosen one for a new key. It only picks which
// link fields the form offers; the database checks the links against the shape it stores (T-209).
export async function acceptCandidate(candidateId: string, shape: string | null, form: FormData): Promise<ActionResult<Json>> {
  let applicability: Json;
  try {
    applicability = JSON.parse(text(form.get("applicability")) ?? "") as Json;
  } catch {
    return { ok: false, kind: "refused", message: "Refused: applicability is not JSON (docs/05 predicate)." };
  }
  const use = text(form.get("use"));
  if (use !== "first" && use !== "second") return { ok: false, kind: "refused", message: "Refused: choose the extraction you checked against the text." };
  const links = linksFromForm(shape ?? text(form.get("shape")), form);
  if (!links.ok) return { ok: false, kind: "refused", message: links.message };
  // T-217: a claim rule's labelled examples and min_confidence, entered by the person (never a model).
  const judgement = judgementFromForm(shape ?? text(form.get("shape")), form);
  if (!judgement.ok) return { ok: false, kind: "refused", message: judgement.message };
  return run<Json>(
    "accept_candidate",
    (db) =>
      db.schema("app").rpc("accept_candidate", {
        p_candidate: candidateId,
        p_use: use,
        p_title: text(form.get("title")) ?? undefined,
        p_shape: text(form.get("shape")) ?? undefined,
        p_domain: text(form.get("domain")) ?? undefined,
        p_node: text(form.get("node")) ?? undefined,
        p_applicability: applicability,
        p_effect_type: text(form.get("effect_type")) ?? undefined,
        p_effective_from: text(form.get("effective_from")) ?? undefined,
        p_sell_through_until: text(form.get("sell_through_until")) ?? undefined,
        // D-31: the person's term links; none leaves the rule withheld until it is re-linked.
        p_links: (links.links as Json) ?? undefined,
        p_judgement: (judgement.judgement as Json) ?? undefined,
        // Null for a rule that already exists: it keeps its shape, domain and node (the generated types say string).
      } as unknown as AcceptArgs),
    ["/admin/rules", "/admin/coverage"],
  );
}

// D-31: a new accepted version with effect 'editorial' carrying the new links; fixtures are written anew (T-209).
export async function relinkRule(ruleKey: string, shape: string, form: FormData): Promise<ActionResult<Json>> {
  const links = linksFromForm(shape, form);
  if (!links.ok) return { ok: false, kind: "refused", message: links.message };
  if (!links.links) return { ok: false, kind: "refused", message: "Refused: choose at least one term to link." };
  return run<Json>(
    "relink_rule",
    (db) => db.schema("app").rpc("relink_rule", { p_rule_key: ruleKey, p_links: links.links as Json, p_note: text(form.get("note")) ?? undefined }),
    ["/admin/rules", "/admin/coverage"],
  );
}

// incident 360: the accepting person confirms or rejects a fixture `nutrivo fixtures draft` proposed. Only confirmed fixtures
// count for BE-10 and the release gate, so the coverage page is revalidated too.
export async function decideFixture(fixtureId: string, decision: "confirm" | "reject", note: string | null) {
  return run<Json>(
    "decide_rule_fixture",
    (db) => db.schema("app").rpc("decide_rule_fixture", { p_fixture: fixtureId, p_decision: decision, p_note: note ?? undefined }),
    ["/admin/rules", "/admin/coverage"],
  );
}

// `extract_again` is the database's answer: whether the next run extracts the target again, told what the note says.
export async function rejectCandidate(candidateId: string, reason: RejectReason, note: string | null) {
  return run<Json>(
    "reject_candidate",
    (db) => db.schema("app").rpc("reject_candidate", { p_candidate: candidateId, p_note: note ?? undefined, p_reason: reason }),
    ["/admin/rules"],
  );
}

// ─── K04 / K05 ────────────────────────────────────────────────────────────────────────────────────
export async function openGap(form: FormData) {
  return run<string>(
    "open_coverage_gap",
    (db) =>
      db.schema("app").rpc("open_coverage_gap", {
        p_gap_id: text(form.get("gap_id")) ?? "",
        p_node: text(form.get("node")) ?? "",
        p_domain: text(form.get("domain")) ?? "",
        p_reason_code: text(form.get("reason_code")) ?? "",
        p_description: text(form.get("description")) ?? "",
      }),
    ["/admin/coverage"],
  );
}

export async function createDraft(form: FormData) {
  return run<string>(
    "create_ruleset_draft",
    (db) => db.schema("app").rpc("create_ruleset_draft", { p_id: text(form.get("id")) ?? "", p_notes: text(form.get("notes")) ?? "" }),
    ["/admin/coverage"],
  );
}

export async function setDraftMember(draftId: string, ruleKey: string, version: number | null) {
  return run<null>(
    "set_draft_member",
    (db) => db.schema("app").rpc("set_draft_member", { p_draft: draftId, p_rule_key: ruleKey, p_version: version } as unknown as MemberArgs),
    ["/admin/coverage"],
  );
}

export async function setDraftCoverage(draftId: string, nodeId: string, domain: string, form: FormData) {
  return run<null>(
    "set_draft_coverage",
    (db) =>
      db.schema("app").rpc("set_draft_coverage", {
        p_draft: draftId,
        p_node: nodeId,
        p_domain: domain,
        p_state: text(form.get("state")) ?? "",
        p_method: text(form.get("method")) ?? undefined,
        p_last_checked_at: text(form.get("last_checked_at")) ?? undefined,
        p_gap_id: text(form.get("gap_id")) ?? undefined,
      }),
    ["/admin/coverage"],
  );
}

export async function releaseRuleset(draftId: string) {
  return run<Json>(
    "release_ruleset",
    (db) => db.schema("app").rpc("release_ruleset", { p_draft: draftId }),
    ["/admin/coverage", "/admin/glossary"],
  );
}
