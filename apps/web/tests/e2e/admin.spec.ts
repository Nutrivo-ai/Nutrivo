// T-205 · the /admin content console: K03 term register and K04 coverage management, staff only.
// Every row these tests write is synthetic (TEST.T205.* rule keys, TEST-T205 sources and terms that are not
// regulatory text), written as the service role in setup only; every decision is a person's click in the browser,
// through the T-204 staff RPCs. They write to the shared `ref` tables, including insert-only accepted rule versions,
// so they run on the local stack only (@local-only, #35 question 7), never against staging.
import fs from "node:fs";
import path from "node:path";
import { randomBytes } from "node:crypto";
import AxeBuilder from "@axe-core/playwright";
import { settled } from "./support/settled";
import { expect, test, type Page } from "@playwright/test";
import { parse } from "yaml";
import { REPO_ROOT } from "../visual/screens";
import { expectLikeBaseline } from "./support/baseline";
import { createClient } from "@supabase/supabase-js";
import type { Database, Json } from "../../src/lib/database.types";
import { admin, haveStack, person, signIn, workspace, type Person } from "./support/people";
import { totp } from "./support/totp";

const nfr = parse(fs.readFileSync(path.join(REPO_ROOT, "spec/nfr.yaml"), "utf8")) as { quality: { visual_max_diff_pixel_ratio: number } };

function watch(page: Page) {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  return errors;
}

async function axe(page: Page) {
  await settled(page);
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

const run = randomBytes(4).toString("hex");
const RUN = run.toUpperCase();

type Staff = Person & { secret: string | null; enrolledAt: number };

/**
 * A staff person: app_metadata.nutrivo_staff set through the admin API (the only way it can be set) and a person
 * row. Staff work at aal2 (#35 Q6), so by default they enrol TOTP and the session proves it, as auth.spec.ts does.
 */
async function staffPerson(label: string, { totp: enrol = true } = {}): Promise<Staff> {
  const who = await person(label);
  await workspace(who, `${label} home`); // the person row a staff RPC needs (private.require_staff)
  let secret: string | null = null;
  if (enrol) {
    const enrolled = await who.db.auth.mfa.enroll({ factorType: "totp" });
    if (enrolled.error) throw enrolled.error;
    secret = enrolled.data.totp.secret;
    const verified = await who.db.auth.mfa.challengeAndVerify({ factorId: enrolled.data.id, code: totp(secret) });
    if (verified.error) throw verified.error;
  }
  const enrolledAt = Date.now();
  const set = await admin().auth.admin.updateUserById(who.userId, { app_metadata: { nutrivo_staff: true } });
  if (set.error) throw set.error;
  const refreshed = await who.db.auth.refreshSession(); // carries the new app_metadata, and keeps aal2
  if (refreshed.error || !refreshed.data.session) throw refreshed.error ?? new Error("no refreshed session");
  return { ...who, session: refreshed.data.session, secret, enrolledAt };
}

/** A new sign-in for the same account by a magic link: aal1 until the second factor is proved. */
async function freshSession(who: Person): Promise<Person> {
  const link = await admin().auth.admin.generateLink({ type: "magiclink", email: who.email });
  if (link.error) throw link.error;
  const db = createClient<Database>(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const verified = await db.auth.verifyOtp({ type: "email", token_hash: link.data.properties.hashed_token });
  if (verified.error || !verified.data.session) throw verified.error ?? new Error("no session from the magic link");
  return { ...who, session: verified.data.session, db };
}

async function personId(userId: string) {
  const { data, error } = await admin().schema("app").from("people").select("id").eq("user_id", userId).single();
  if (error) throw error;
  return data.id;
}

/** A synthetic stored source: kind eurlex with a sha256 and a storage path, as T-201 stores one. Not a real act. */
async function source(language: string) {
  const { data, error } = await admin()
    .schema("ref")
    .from("sources")
    .insert({
      kind: "eurlex",
      celex: `TEST-T205-${RUN}`,
      title: `TEST T-205 synthetic act ${RUN}`,
      url: `https://example.test/t205/${run}/${language}`,
      language,
      licence: "eu_reuse",
      retrieved_at: new Date().toISOString(),
      sha256: randomBytes(32).toString("hex"),
      storage_path: `test/t205/${run}/${language}.xhtml`,
    })
    .select("id")
    .single();
  if (error) throw error;
  return data.id;
}

async function term(termKey: string, language: string, text: string, sourceId: string) {
  const { data, error } = await admin()
    .schema("ref")
    .from("term_entries")
    .insert({ term_key: termKey, language, term: text, kind: "prescribed_designation", article_ref: "TEST Art. 1(1)", source_id: sourceId, jurisdiction: "EU" })
    .select("id")
    .single();
  if (error) throw error;
  return data.id;
}

/**
 * T-317: the evidence a term's extraction stores with it (ref.term_evidence): a synthetic passage of its own source
 * printing the term. app.decide_term accepts a term only with it (P0058).
 */
async function evidence(termEntryId: string, sourceId: string, passage: string) {
  const { error } = await admin()
    .schema("ref")
    .from("term_evidence")
    .insert({ term_entry_id: termEntryId, source_id: sourceId, unit_label: "Art. 1", passage, located_by: "extraction" });
  if (error) throw error;
}

/**
 * T-219: a synthetic detector candidate as K01/K02 store one (T-218): both extractions agree on kind and params, from
 * a stored source. Units and prefixes here are TEST strings, never taken from an act.
 */
async function detector(key: string, kind: "quantity_with_unit" | "presence_of_code", params: { [key: string]: Json }, language: string | null, sourceId: string) {
  const read = (purpose: string) => ({ kind, params, article_ref: "TEST Art. 9(1)", excerpt: `TEST detector excerpt ${run}`, found: true, verified: true, prompt_version: `${purpose}.v1` });
  const { data, error } = await admin()
    .schema("ref")
    .from("particular_detectors")
    .insert({
      detector_key: key, kind, params, language, jurisdiction: "EU", source_id: sourceId, article_ref: "TEST Art. 9(1)", excerpt: `TEST detector excerpt ${run}`,
      extraction_a: read("detector_extraction"), extraction_b: read("detector_extraction_secondary"),
    })
    .select("id")
    .single();
  if (error) throw error;
  return data.id;
}

async function detectorDecision(id: string) {
  const { data, error } = await admin().schema("ref").from("particular_detector_decisions").select("decision, decided_by").eq("detector_id", id);
  if (error) throw error;
  return data;
}

/**
 * T-233: the rule queue shows 25 cards a page, so a test opens it filtered to its own rule key (contains). Filled until
 * the count line says the filter took, as the page may still be hydrating when it is first typed into.
 */
async function openRules(page: Page, key: string) {
  await page.goto("/admin/rules");
  await expect(page.getByRole("heading", { level: 1, name: "Rule review queue" })).toBeVisible();
  const filter = page.getByLabel("Rule key contains", { exact: true });
  await expect(async () => {
    await filter.fill(key);
    await expect(page.locator('[data-said="queue-count"]')).toContainText("matching", { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
}

async function termRow(id: string) {
  const { data, error } = await admin().schema("ref").from("term_entries").select("status").eq("id", id).single();
  if (error) throw error;
  return data.status;
}

test.describe("@local-only /admin content console", () => {
  test.skip(!haveStack(), "needs the local Supabase stack: run through scripts/ci/e2e.sh (make e2e)");
  test.describe.configure({ mode: "serial" });

  let staff: Staff, ann: Person;
  let plSource: string, enSource: string;
  let plTerm: string, plReject: string, derived: string, held: string, gated: string;
  let candidate: string;
  let detAccept: string, detReject: string, detHeld: string, detDuplicate: string;
  const DET = `test_t219_${run}`;
  const RULE = `TEST.T205.${RUN}`;
  const DRAFT = `2026.11-t205${run}`;
  const GAP = `GAP-TEST-T205-${RUN}`;
  const PL_TEXT = `TEST pełna karma ${run}`;
  const EN_TEXT = `TEST complete feed ${run}`;

  test.beforeAll(async () => {
    [staff, ann] = await Promise.all([staffPerson("t205-staff"), person("t205-ann")]);
    await workspace(ann, "Ann's own");
    [plSource, enSource] = await Promise.all([source("pl"), source("en")]);
    plTerm = await term(`TEST_T205_${RUN}_A`, "pl", PL_TEXT, plSource);
    await term(`TEST_T205_${RUN}_A`, "en", EN_TEXT, enSource);
    plReject = await term(`TEST_T205_${RUN}_B`, "pl", `TEST odrzucony ${run}`, plSource);
    gated = await term(`TEST_T205_${RUN}_E`, "pl", `TEST dwuetapowy ${run}`, plSource);
    held = await term(`TEST_T205_${RUN}_D`, "pl", `TEST wstrzymany ${run}`, plSource);
    // K03.must.1: a Polish string whose source is the English text, i.e. derived or translated.
    derived = await term(`TEST_T205_${RUN}_C`, "pl", `TEST przetłumaczony ${run}`, enSource);
    // T-317: the terms these tests accept are located in their own source; plReject is rejected without evidence.
    await Promise.all([
      evidence(plTerm, plSource, `TEST rodzaj paszy: ${PL_TEXT}; ${run}`),
      evidence(gated, plSource, `TEST rodzaj paszy: TEST dwuetapowy ${run}`),
      evidence(held, plSource, `TEST punkt 1: TEST wstrzymany ${run} albo TEST inny`),
    ]);
    const value = { verified: true, extraction: { found: true, article_ref: "TEST Art. 1(1)", excerpt: `TEST synthetic excerpt ${run}`, params: { particular: "TEST particular", conditions: [] } } };
    const inserted = await admin()
      .schema("ref")
      .from("rule_candidates")
      .insert({ source_id: plSource, article: "TEST Art. 1", proposed_rule_key: RULE, first_value: value, second_value: value, agree: true, decision: "needs_review" })
      .select("id")
      .single();
    if (inserted.error) throw inserted.error;
    candidate = inserted.data.id;
    // T-219: detector candidates, synthetic. A Polish detector from the English text is refused on insert (T-218 guard);
    // the duplicate is a second candidate of the key and language the K02.main test accepts.
    detAccept = await detector(`${DET}_net`, "quantity_with_unit", { units: ["TESTg", "TESTkg"] }, "pl", plSource);
    detReject = await detector(`${DET}_other`, "quantity_with_unit", { units: ["TESTl"] }, "pl", plSource);
    detHeld = await detector(`${DET}_lot`, "presence_of_code", { prefixes: ["TEST-L"] }, null, enSource);
    detDuplicate = await detector(`${DET}_net`, "quantity_with_unit", { units: ["TESTg", "TESTkg"] }, "pl", plSource);
  });

  test("a signed-out visitor goes to sign-in, and a person who is not staff reads nothing", async ({ page, context, baseURL }) => {
    await context.clearCookies();
    await page.goto("/admin/terms");
    await expect(page).toHaveURL(/\/sign-in\?next=%2Fadmin%2Fterms$/);

    await signIn(context, ann, baseURL!);
    const errors = watch(page);
    for (const route of ["/admin/terms", "/admin/detectors", "/admin/rules", "/admin/coverage", "/admin/glossary"]) {
      await page.goto(route);
      await expect(page.getByText("This console is for Nutrivo staff")).toBeVisible();
      await expect(page.getByText(PL_TEXT)).toHaveCount(0);
      await expect(page.locator("[data-term-detail], [data-detector-detail], [data-candidate], [data-release-gate]")).toHaveCount(0);
    }
    await axe(page);
    // Under her own session every staff RPC refuses (42501), and the staff tables give her nothing.
    const refused = await ann.db.schema("app").rpc("decide_term", { p_term_entry: plTerm, p_decision: "accept", p_node: "EU" });
    expect(refused.error?.code).toBe("42501");
    const detectorRefused = await ann.db.schema("app").rpc("decide_detector", { p_detector: detHeld, p_decision: "accept", p_node: "EU" });
    expect(detectorRefused.error?.code).toBe("42501");
    expect(await detectorDecision(detHeld)).toEqual([]);
    const read = await ann.db.schema("ref").from("rule_candidates").select("id").eq("id", candidate);
    expect(read.data ?? []).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("[T-205] staff need aal2: an aal1 session is sent to two-step, its actions are refused, and aal2 gets through", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000); // may wait once for the next 30-second TOTP window
    const errors = watch(page);
    const aal1 = await freshSession(staff);

    // A page opened at aal2, whose cookies then turn into an aal1 session: the layout is not rendered again, so the
    // action itself refuses, and nothing is written.
    await signIn(context, staff, baseURL!);
    await page.goto(`/admin/terms?entry=${gated}`);
    await expect(page.locator(`[data-term-detail="${gated}"]`)).toBeVisible();
    await signIn(context, aal1, baseURL!);
    await page.locator(`[data-term-detail="${gated}"]`).getByRole("button", { name: "ACCEPT" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Two-step sign-in is needed first" })).toBeVisible();
    expect(await termRow(gated)).toBe("candidate");

    // Every /admin route sends the aal1 session to the challenge, and shows no content first.
    for (const route of ["/admin/terms", "/admin/detectors", "/admin/rules", "/admin/coverage", "/admin/glossary"]) {
      await page.goto(route);
      await expect(page).toHaveURL(/\/auth\/mfa\?next=%2Fadmin$/);
      await expect(page.getByRole("heading", { name: "Type your two-step code" })).toBeVisible();
      await expect(page.getByText(PL_TEXT)).toHaveCount(0);
    }
    // Codes are single-use per 30-second window: wait for the next one if enrolment used this one.
    if (Math.floor(staff.enrolledAt / 30_000) === Math.floor(Date.now() / 30_000)) await page.waitForTimeout(31_000 - (Date.now() % 30_000));
    await page.getByLabel("Six-digit code").fill(totp(staff.secret!));
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page).toHaveURL(/\/admin\/terms$/);
    await expect(page.getByRole("heading", { level: 1, name: "Acceptance queue" })).toBeVisible();

    // Staff without a factor enrol before anything of the console is shown.
    const newcomer = await staffPerson("t205-newcomer", { totp: false });
    await signIn(context, newcomer, baseURL!);
    await page.goto("/admin/coverage");
    await expect(page).toHaveURL(/\/auth\/mfa\?next=%2Fadmin$/);
    await expect(page.getByRole("heading", { name: "Set up two-step sign-in" })).toBeVisible();
    await expect(page.locator("[data-release-gate], [data-coverage]")).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test("the service-role key never reaches the browser", async ({ page, context, baseURL }) => {
    const key = process.env.SUPABASE_SERVICE_ROLE_KEY!;
    await signIn(context, staff, baseURL!);
    const bodies: Promise<string>[] = [];
    page.on("response", (r) => {
      if (/javascript|html|x-component|json/.test(r.headers()["content-type"] ?? "")) bodies.push(r.text().catch(() => ""));
    });
    for (const route of ["/admin/terms", "/admin/detectors", "/admin/rules", "/admin/coverage", "/admin/glossary"]) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
    }
    const texts = await Promise.all(bodies);
    expect(texts.length).toBeGreaterThan(4);
    expect(texts.filter((t) => t.includes(key))).toEqual([]);
  });

  test("[K03.main] Term register: the main path works end to end", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto(`/admin/terms?entry=${plTerm}`);
    await expect(page.getByRole("heading", { level: 1, name: "Acceptance queue" })).toBeVisible();
    const detail = page.locator(`[data-term-detail="${plTerm}"]`);
    await expect(detail.getByRole("heading", { level: 2, name: PL_TEXT })).toBeVisible();
    await expect(detail.locator('[data-fact="Instrument language"]')).toHaveText("Polish — extracted, not translated");
    await expect(detail.locator('[data-fact="English reference only"]')).toHaveText(EN_TEXT);
    await axe(page);

    // Accept: the person's click, through app.decide_term; the entry leaves the queue.
    await detail.getByRole("button", { name: "ACCEPT" }).click();
    await expect(page.getByRole("status").filter({ hasText: `Accepted: ${PL_TEXT} (PL)` })).toBeVisible();
    await expect(page.locator(`[data-term-id="${plTerm}"]`)).toHaveCount(0);
    expect(await termRow(plTerm)).toBe("accepted");
    const decisions = await admin().schema("ref").from("term_decisions").select("decision, decided_by").eq("term_entry_id", plTerm);
    expect(decisions.data).toEqual([{ decision: "accept", decided_by: await personId(staff.userId) }]);

    // Reject records a decision too, and the entry never becomes accepted.
    await page.goto(`/admin/terms?entry=${plReject}`);
    await page.locator(`[data-term-detail="${plReject}"]`).getByRole("button", { name: "REJECT" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Rejected:" })).toBeVisible();
    expect(await termRow(plReject)).toBe("rejected");

    // Hold for review writes nothing and moves on (#35 question 3).
    await page.goto(`/admin/terms?entry=${derived}`);
    await page.getByRole("link", { name: "HOLD FOR REVIEW" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Held for review" })).toBeVisible();
    expect(await termRow(derived)).toBe("candidate");
    expect(errors).toEqual([]);
  });

  test("[K03.must.1] Never derived from an English row or translated (BE-11).", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto(`/admin/terms?entry=${derived}`);
    const detail = page.locator(`[data-term-detail="${derived}"]`);
    // The screen says why, and offers no acceptance of a string that is not from the Polish text.
    await expect(detail.locator('[data-be11="refused"]')).toContainText("never derived from another language or translated (BE-11)");
    await expect(detail.locator('[data-fact="Instrument language"]')).toHaveText("English — not this term's language");
    await expect(detail.getByRole("button", { name: "ACCEPT" })).toBeDisabled();
    // The English row is reference only: it is never what the queue offers as the Polish term.
    await page.goto(`/admin/terms?entry=${derived}`);
    await expect(detail.getByRole("heading", { level: 2 })).not.toHaveText(EN_TEXT);
    // The database refuses it too, under the staff person's own session.
    const refused = await staff.db.schema("app").rpc("decide_term", { p_term_entry: derived, p_decision: "accept", p_node: "EU" });
    expect(refused.error?.code).toBe("22023");
    expect(refused.error?.message).toContain("BE-11");
    expect(await termRow(derived)).toBe("candidate");
    expect(errors).toEqual([]);
  });

  test("[K03.main] T-233: two entries printing one wording are told apart by what each designates", async ({ page, context, baseURL }) => {
    // Synthetic: two keys whose Polish entries print the same string, as the Finnish 767/2009 prints 'juottorehu' for
    // both milk replacer designations (docs/12). Neither is law.
    const SAME = `TEST jednakowy ${run}`;
    const complete = await term(`test_t233_${run}_complete_thing`, "pl", SAME, plSource);
    const complementary = await term(`test_t233_${run}_complementary_thing`, "pl", SAME, plSource);
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto(`/admin/terms?entry=${complete}`);
    // Each list item says what it designates, so the two identical strings differ in the list too.
    await expect(page.locator(`[data-term-id="${complete}"] [data-designates]`)).toHaveText(`Test t233 ${run} complete thing`);
    await expect(page.locator(`[data-term-id="${complementary}"] [data-designates]`)).toHaveText(`Test t233 ${run} complementary thing`);
    const detail = page.locator(`[data-term-detail="${complete}"]`);
    await expect(detail.locator("[data-designates]")).toHaveText(`Designates: Test t233 ${run} complete thing (test_t233_${run}_complete_thing)`);
    await expect(detail.locator("[data-same-wording]")).toContainText(`The Polish text prints the same wording for test_t233_${run}_complementary_thing`);
    await axe(page);

    // Choosing the other entry shows its own designation and names the first.
    await page.locator(`a[data-term-id="${complementary}"]`).click();
    const other = page.locator(`[data-term-detail="${complementary}"]`);
    await expect(other.locator("[data-designates]")).toContainText(`Test t233 ${run} complementary thing`);
    await expect(other.locator("[data-same-wording]")).toContainText(`test_t233_${run}_complete_thing`);
    expect(errors).toEqual([]);
  });

  test("[K03.main] [T-317] the queue is navigated by links that write nothing, Hold included, and each card shows its evidence", async ({ page, context, baseURL }) => {
    // Two more synthetic Polish entries: one located in its own source, one never located.
    const located = await term(`TEST_T317_${RUN}_L`, "pl", `TEST zlokalizowany ${run}`, plSource);
    await evidence(located, plSource, `TEST punkt 2: TEST zlokalizowany ${run}.`);
    const unlocated = await term(`TEST_T317_${RUN}_U`, "pl", `TEST niezlokalizowany ${run}`, plSource);
    const ids = [held, located, unlocated];
    const decisions = async () =>
      (await admin().schema("ref").from("term_decisions").select("id").in("term_entry_id", ids)).data?.length ?? -1;
    const audits = async () => (await admin().schema("app").from("audit_events").select("id").in("object_id", ids)).data?.length ?? -1;
    const before = [await decisions(), await audits()];
    expect(before).toEqual([0, 0]);

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    // A decision request is a server action: a POST carrying the next-action header. Navigation sends none.
    const writes: string[] = [];
    page.on("request", (r) => {
      if (r.method() !== "GET" && r.url().startsWith(baseURL!)) writes.push(`${r.method()} ${r.url()} ${r.headers()["next-action"] ?? ""}`);
    });

    await page.goto(`/admin/terms?entry=${held}`);
    const card = page.locator(`[data-term-detail="${held}"]`);
    // The excerpt is in the term's language, with the printed term marked, and says the match is exact.
    const excerpt = card.locator("blockquote[data-excerpt]");
    await expect(excerpt).toHaveAttribute("lang", "pl");
    await expect(excerpt).toHaveText(`TEST punkt 1: TEST wstrzymany ${run} albo TEST inny`);
    await expect(excerpt.locator("mark")).toHaveText(`TEST wstrzymany ${run}`);
    await expect(card.locator('[data-fact="Exact match in excerpt"]')).toHaveText("Yes");
    await expect(card.getByRole("button", { name: "ACCEPT" })).toBeEnabled();
    await axe(page);

    // List entries are plain links to ?entry=<id>; choosing one writes nothing.
    const link = page.locator(`a[data-term-id="${unlocated}"]`);
    await expect(link).toHaveAttribute("href", `/admin/terms?entry=${unlocated}`);
    await link.click();
    await expect(page).toHaveURL(new RegExp(`entry=${unlocated}$`));
    const bare = page.locator(`[data-term-detail="${unlocated}"]`);
    // Never located: no excerpt, the reason, and Accept disabled; it can still be rejected.
    await expect(bare.locator('[data-evidence="missing"]')).toContainText("cannot be accepted (P0058)");
    await expect(bare.getByRole("button", { name: "ACCEPT" })).toBeDisabled();
    await expect(bare.getByRole("button", { name: "REJECT" })).toBeEnabled();

    // Hold moves on by a link, twice, and the browser's back goes to the entry before.
    const hold = page.getByRole("link", { name: "HOLD FOR REVIEW" });
    await hold.click();
    await expect(page.getByRole("status").filter({ hasText: "Held for review: TEST niezlokalizowany" })).toBeVisible();
    await expect(page).not.toHaveURL(new RegExp(`entry=${unlocated}$`));
    await hold.click();
    await page.goBack();
    await page.locator(`a[data-term-id="${located}"]`).click();
    await expect(page.locator(`[data-term-detail="${located}"] mark`)).toHaveText(`TEST zlokalizowany ${run}`);
    await settled(page);

    expect(writes).toEqual([]);
    expect([await decisions(), await audits()]).toEqual(before);
    for (const id of ids) expect(await termRow(id)).toBe("candidate");
    // The database refuses the unlocated term's acceptance too, under the staff person's own session.
    const refused = await staff.db.schema("app").rpc("decide_term", { p_term_entry: unlocated, p_decision: "accept", p_node: "EU" });
    expect(refused.error?.code).toBe("P0058");
    expect(await termRow(unlocated)).toBe("candidate");
    expect(errors).toEqual([]);
  });

  test("[T-233] internal codes carry a one-line tooltip on hover and keyboard focus", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    const tip = (code: string) => page.locator(`main abbr[data-code="${code}"]`).first();
    const shown = (code: string) => tip(code).evaluate((el) => {
      const after = getComputedStyle(el, "::after");
      return after.display === "none" ? null : after.content.replace(/^"|"$/g, "");
    });
    await page.goto(`/admin/terms?entry=${derived}`);
    await expect(tip("BE-11")).toHaveAttribute("aria-description", /^BE-11 · /);
    expect(await shown("BE-11")).toBeNull();
    // Keyboard focus shows it (focused again until hydration has finished moving focus about).
    await expect
      .poll(async () => {
        await tip("BE-11").focus();
        return shown("BE-11");
      })
      .toMatch(/^BE-11 · A term is never derived from an English row or translated/);
    await page.goto("/admin/rules");
    await expect(page.getByRole("heading", { level: 1, name: "Rule review queue" })).toBeVisible();
    await expect
      .poll(async () => {
        await tip("K01").hover();
        return shown("K01");
      })
      .toMatch(/^K01 · Extract rule candidates/);
    for (const code of ["K02", "BE-09", "D-31"]) await expect(tip(code)).toHaveAttribute("data-tip", new RegExp(`^${code} · `));
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[T-233] the rule queue shows 25 cards a page and filters by rule key, status and agreement", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000);
    // 30 synthetic candidates of one key prefix: 24 agreed and needing review, 2 disagreeing, 4 pending the second key.
    const PREFIX = `TEST.T233.${RUN}`;
    const value: Json = { verified: true, extraction: { found: true, article_ref: "TEST Art. 4(1)", excerpt: `TEST synthetic excerpt four ${run}`, params: { value: 4 } } };
    const rows = Array.from({ length: 30 }, (_, i) => ({
      source_id: plSource, article: "TEST Art. 4", proposed_rule_key: `${PREFIX}.${String(i).padStart(2, "0")}`, first_value: value,
      second_value: i >= 26 ? null : value, agree: i >= 26 ? null : i >= 24 ? false : true, decision: i >= 26 ? "pending" : "needs_review",
      created_at: new Date(Date.now() - (30 - i) * 1_000).toISOString(),
    }));
    const inserted = await admin().schema("ref").from("rule_candidates").insert(rows).select("id, proposed_rule_key").order("proposed_rule_key");
    if (inserted.error) throw inserted.error;
    const ids = inserted.data.map((r) => r.id);

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, PREFIX);
    const cards = page.locator("[data-candidate]");
    const count = page.locator('[data-said="queue-count"]');
    await expect(count).toHaveText(new RegExp(`^Showing 1–25 of 30 matching \\(\\d+ in the queue\\)\\.$`));
    await expect(cards).toHaveCount(25);
    // Never every card at once: the page holds one page of them, whatever the queue's size.
    expect(await page.evaluate(() => document.querySelectorAll("[data-candidate]").length)).toBeLessThanOrEqual(25);
    const pages = page.getByRole("navigation", { name: "Rule queue pages" });
    await expect(pages).toContainText("Page 1 of 2");
    await expect(pages.getByRole("button", { name: "Previous page" })).toBeDisabled();
    await pages.getByRole("button", { name: "Next page" }).click();
    await expect(pages).toContainText("Page 2 of 2");
    await expect(cards).toHaveCount(5);
    await expect(count).toContainText("Showing 26–30 of 30 matching");
    await expect(pages.getByRole("button", { name: "Next page" })).toBeDisabled();
    await axe(page);

    // Status and agreement narrow it further, and the pager leaves when one page is enough.
    await page.getByRole("combobox", { name: /^Status/ }).selectOption("pending");
    await expect(cards).toHaveCount(4);
    await expect(pages).toHaveCount(0);
    for (const id of ids.slice(26)) await expect(page.locator(`[data-candidate="${id}"]`)).toBeVisible();
    await page.getByRole("combobox", { name: /^Status/ }).selectOption("all");
    await page.getByRole("combobox", { name: /^Agreement/ }).selectOption("disagree");
    await expect(cards).toHaveCount(2);
    for (const card of await cards.all()) await expect(card).toContainText("keys disagree, to a person");
    await page.getByRole("combobox", { name: /^Agreement/ }).selectOption("agree");
    await expect(count).toContainText("Showing 1–24 of 24 matching");

    // Nothing matches: said plainly, with the way back.
    await page.getByLabel("Rule key contains", { exact: true }).fill(`${PREFIX}.NONE`);
    await expect(count).toContainText("No candidate matches these filters");
    await page.getByRole("button", { name: "Clear the filters" }).click();
    await expect(page.getByLabel("Rule key contains", { exact: true })).toHaveValue("");
    await expect(count).toContainText(/^Showing 1–\d+ of \d+ candidates\.$/);
    expect(await cards.count()).toBeLessThanOrEqual(25);

    // A #c-<id> link opens the page that holds its card.
    await page.goto(`/admin/rules#c-${ids[29]}`);
    await expect(page.locator(`[data-candidate="${ids[29]}"]`)).toBeVisible();
    expect(await cards.count()).toBeLessThanOrEqual(25);
    expect(errors).toEqual([]);
  });

  test("[T-231] the rule card shows stored contradictions, and marks a stale row whose re-extraction was withheld", async ({ page, context, baseURL }) => {
    // Synthetic rows as the K01/K02 run stores them (T-231): one whose first key filed a wording under an animal it
    // excludes, and one stored before the contradiction check (no `contradictions` key) that no newer row supersedes.
    const KEY = `TEST.T231.${RUN}`;
    const extractionOf = (params: { [key: string]: Json }) => ({ found: true, article_ref: "TEST Art. 5(1)", excerpt: `TEST synthetic excerpt five ${run}`, params });
    const additive = { check: "authorised_for_species", species_wordings: { dog: [`TEST all species except dogs ${run}`], cat: [] } };
    const contradicted: Json = {
      verified: false, unverified_fields: ["params.species_wordings.dog"], extraction: extractionOf(additive),
      contradictions: [{ field: "params.species_wordings.dog", wording: `TEST all species except dogs ${run}`, filed_under: "dog", reason: "excludes_species" }],
    };
    const clean: Json = { verified: true, unverified_fields: [], extraction: extractionOf({ ...additive, species_wordings: { dog: [], cat: [] } }), contradictions: [] };
    const wording = extractionOf({ wordings: [`TEST wording ${run}`], alternatives: [] });
    const rows = await admin().schema("ref").from("rule_candidates").insert([
      { source_id: enSource, article: "TEST Art. 5", proposed_rule_key: `${KEY}.CONTRADICTED`, first_value: contradicted, second_value: clean, agree: false, decision: "needs_review" },
      { source_id: enSource, article: "TEST Art. 5", proposed_rule_key: `${KEY}.STALE`, first_value: { verified: true, extraction: wording }, second_value: { verified: true, extraction: wording }, agree: true, decision: "needs_review" },
    ]).select("id, proposed_rule_key").order("proposed_rule_key");
    if (rows.error) throw rows.error;
    const [bad, stale] = rows.data.map((r) => r.id);

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, KEY);
    const card = page.locator(`[data-candidate="${bad}"]`);
    await expect(card.locator('[data-contradiction="excludes_species"]')).toHaveText(`Excludes dogs: 'TEST all species except dogs ${run}' is filed under dog`);
    await expect(card.getByLabel("First key")).toBeDisabled();
    await expect(card.getByLabel("Second key")).toBeEnabled();
    await expect(card.locator("[data-stale]")).toHaveCount(0);

    const old = page.locator(`[data-candidate="${stale}"]`);
    await expect(old.locator('[data-stale="re-extraction-withheld"]')).toContainText("Stale: re-extraction withheld, review before accepting");
    await expect(old).toContainText("Stale · ");
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[T-233] Coverage and release: the draft ID defaults to this month, and the gap example follows the node", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto("/admin/coverage");
    await expect(page.getByRole("heading", { level: 1, name: "Coverage and release" })).toBeVisible();
    const now = new Date();
    const month = `${now.getUTCFullYear()}.${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
    const id = page.getByRole("form", { name: "Start a draft" }).getByLabel("New draft id");
    await expect(id).toHaveValue(new RegExp(`^${month.replace(".", "\\.")}-[a-z0-9]+$`));
    // The value offered is not a draft that exists already.
    const taken = await admin().schema("ref").from("ruleset_drafts").select("id").eq("id", await id.inputValue());
    expect(taken.data).toEqual([]);

    const gap = page.getByRole("form", { name: "Open a gap" });
    await gap.getByLabel("Node").selectOption("EU-AT");
    await gap.getByLabel("Domain").selectOption("type_geometry");
    await expect(gap.getByLabel("Gap id")).toHaveAttribute("placeholder", "GAP-EU-AT-TYPE_GEOMETRY");
    await expect(gap).toContainText("For example GAP-EU-AT-TYPE_GEOMETRY");
    await gap.getByLabel("Node").selectOption("EU-SE");
    await gap.getByLabel("Domain").selectOption("mandatory_particulars");
    await expect(gap.getByLabel("Gap id")).toHaveAttribute("placeholder", "GAP-EU-SE-MANDATORY_PARTICULARS");
    // The chosen reason code is said in one line.
    await gap.getByLabel("Reason").selectOption("data_missing");
    await expect(gap.locator("[data-reason-line]")).toHaveText(/^data_missing · Withheld: /);
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[K04.main] Coverage management: the main path works end to end", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000);
    await signIn(context, staff, baseURL!);
    const errors = watch(page);

    // A rule version is accepted by the person, from the stored extraction (K01/K02 → J02).
    await openRules(page, RULE);
    const card = page.locator(`[data-candidate="${candidate}"]`);
    await card.getByLabel("First key").check();
    await card.getByLabel("Title").fill(`TEST T-205 rule ${run}`);
    await card.getByLabel("Shape").selectOption("mandatory_particular");
    await card.getByLabel("Domain").selectOption("composition");
    await card.getByLabel("Held on node").selectOption("EU-SE");
    await card.getByLabel(/Applicability/).fill('{"all": []}');
    await card.getByLabel(/Effect of the change/).selectOption("new_obligation");
    await card.getByRole("button", { name: "Accept this rule version" }).click();
    await expect(page.locator('[data-said="rules"]')).toHaveText(`Accepted as ${RULE} v1, with your name and the time.`);
    await expect(card).toHaveCount(0);
    await axe(page);

    // A draft, a member, a gap, and the node × domain set to partial with that gap.
    await page.goto("/admin/coverage");
    const create = page.getByRole("form", { name: "Start a draft" });
    await create.getByLabel("New draft id").fill(DRAFT);
    await create.getByRole("button", { name: "Start a draft" }).click();
    await expect(page).toHaveURL(new RegExp(`draft=${DRAFT.replace(".", "\\.")}`));
    const add = page.getByRole("form", { name: "Add a rule version" });
    await add.getByLabel("Accepted rule version").selectOption(`${RULE}:1`);
    await add.getByRole("button", { name: "Put in the draft" }).click();
    await expect(page.locator(`[data-member="${RULE}"]`)).toContainText("MISSING");

    const gap = page.getByRole("form", { name: "Open a gap" });
    await gap.getByLabel("Gap id").fill(GAP);
    await gap.getByLabel("Node").selectOption("EU-SE");
    await gap.getByLabel("Domain").selectOption("composition");
    await gap.getByLabel("Reason").selectOption("partially_encoded");
    await gap.getByLabel("What is missing").fill(`TEST T-205 synthetic gap ${run}`);
    await gap.getByRole("button", { name: "Open the gap" }).click();
    await expect(page.locator('[data-said="open-gap"]')).toHaveText(`Gap ${GAP} is open.`);

    await page.goto(`/admin/coverage?draft=${DRAFT}&node=EU-SE`);
    const cell = page.locator('[data-coverage="EU-SE:composition"]');
    await cell.getByLabel("State").selectOption("partial");
    await cell.getByLabel(/^Gap/).selectOption(GAP);
    await cell.getByLabel("Last checked").fill("2026-10-26");
    await cell.getByRole("button", { name: "Save" }).click();
    await expect(cell).toHaveAttribute("data-state", "partial");
    const row = await admin().schema("ref").from("ruleset_draft_coverage").select("state, gap_id, last_checked_at")
      .eq("draft_id", DRAFT).eq("node_id", "EU-SE").eq("domain", "composition").single();
    expect(row.data).toEqual({ state: "partial", gap_id: GAP, last_checked_at: "2026-10-26" });

    // The release is refused, and the screen says why: no fixture run is recorded yet (T-206).
    const gate = page.locator("[data-release-gate]");
    await expect(gate).toHaveAttribute("data-release-gate", "blocked");
    await expect(gate.locator("[data-blockers]")).toContainText("No fixture run is recorded for this draft");
    await gate.getByRole("button", { name: `Release ${DRAFT}` }).click();
    await expect(page.locator('[data-said="release"]')).toContainText("Refused by the release gate (K05)");
    const released = await admin().schema("ref").from("ruleset_versions").select("id").eq("id", DRAFT);
    expect(released.data).toEqual([]);
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[K04.must.1] Complete only when every rule the domain needs is accepted and tested (BE-10).", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto(`/admin/coverage?draft=${DRAFT}&node=EU-SE`);
    const cell = page.locator('[data-coverage="EU-SE:composition"]');
    // The member rule has no fixtures: complete is refused by the database (P0010) and the state stays partial.
    await cell.getByLabel("State").selectOption("complete");
    await cell.getByRole("button", { name: "Save" }).click();
    await expect(page.locator('[data-said="coverage-composition"]')).toContainText("Refused by BE-10");
    await page.reload();
    await expect(page.locator('[data-coverage="EU-SE:composition"]')).toHaveAttribute("data-state", "partial");

    // Synthetic fixtures for passed, failed and withheld, proposed as `nutrivo fixtures draft` writes them (setup), and
    // one more that the person rejects. Proposed fixtures count for nothing until a person confirms them (#360).
    const panel = (o: string) => ({ language: o === "withheld" ? "und" : "sv", text_objects: o === "failed" ? [] : [{ text: `TEST ${run}` }] });
    const fixtures = await admin()
      .schema("ref")
      .from("rule_fixtures")
      .insert(
        (["passed", "failed", "withheld", "withheld"] as const).map((o, i) => ({
          rule_key: RULE,
          version: 1,
          name: `TEST ${o}${i === 3 ? " extra" : ""} ${run}`,
          input: { panel: panel(o), node: { id: "EU-SE", languages: ["sv"], region: "EU" } },
          expected_outcome: o,
          expected: o === "withheld" ? { reason: "data_missing" } : null,
          status: "proposed",
          proposed_by: "e2e setup",
        })),
      )
      .select("id, name");
    if (fixtures.error) throw fixtures.error;
    await page.reload();
    await expect(page.locator(`[data-member="${RULE}"]`)).toContainText("MISSING FAILED, PASSED, WITHHELD");

    // The accepting person confirms three and rejects the extra one in /admin/rules.
    await page.goto("/admin/rules");
    const review = page.locator(`[data-fixture-review="${RULE}:1"]`);
    await expect(review.locator("[data-fixture]")).toHaveCount(4);
    await expect(review.locator('[data-outcome="failed"] [data-printed]')).toHaveText("Nothing printed");
    await axe(page);
    const extra = fixtures.data.find((f) => f.name.includes("extra"))!;
    await review.locator(`[data-fixture="${extra.id}"]`).getByRole("button", { name: "Reject" }).click();
    await expect(page.locator('[data-said="fixtures"]')).toContainText(`Rejected “TEST withheld extra ${run}”`);
    for (const f of fixtures.data.filter((x) => x !== extra)) {
      await page.locator(`[data-fixture="${f.id}"]`).getByRole("button", { name: "Confirm" }).click();
      await expect(page.locator('[data-said="fixtures"]')).toContainText(`Confirmed “${f.name}”`);
    }
    await expect(page.locator('[data-said="fixtures"]')).toContainText(`${RULE} v1 now has confirmed passed, failed and withheld fixtures.`);
    await expect(page.locator(`[data-fixture-review="${RULE}:1"]`)).toHaveCount(0);
    const decided = await admin().schema("ref").from("rule_fixtures").select("status, decided_by").eq("rule_key", RULE).eq("version", 1);
    expect(decided.data?.map((d) => d.status).sort()).toEqual(["confirmed", "confirmed", "confirmed", "rejected"]);
    const me = await admin().schema("app").from("people").select("id").eq("user_id", staff.userId).single();
    expect(decided.data?.every((d) => d.decided_by === me.data?.id)).toBe(true);

    await page.goto(`/admin/coverage?draft=${DRAFT}&node=EU-SE`);
    await expect(page.locator(`[data-member="${RULE}"]`)).toContainText("3 · TESTED");
    const tested = page.locator('[data-coverage="EU-SE:composition"]');
    await tested.getByLabel("State").selectOption("complete");
    await tested.getByRole("button", { name: "Save" }).click();
    await expect(tested).toHaveAttribute("data-state", "complete");

    // Still no release: tested is not passed, and no run is recorded. The screen shows it, never hides it.
    await expect(page.locator("[data-blockers]")).toContainText("No fixture run is recorded for this draft");
    // A domain the draft's rules do not cover cannot be complete.
    const other = page.locator('[data-coverage="EU-SE:type_geometry"]');
    await other.getByLabel("State").selectOption("complete");
    await other.getByRole("button", { name: "Save" }).click();
    await expect(page.locator('[data-said="coverage-type_geometry"]')).toContainText("Refused by BE-10");
    expect(errors).toEqual([]);
  });

  test("a draft holding every accepted rule's latest version offers nothing more, and reads cleanly", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    // Set up on purpose, so this state never depends on rows another test left behind.
    const full = `2026.11-t205n${run}`;
    const made = await staff.db.schema("app").rpc("create_ruleset_draft", { p_id: full });
    expect(made.error).toBeNull();
    const accepted = await admin().schema("ref").from("rule_versions").select("rule_key, version").eq("status", "accepted");
    if (accepted.error) throw accepted.error;
    const latest = new Map<string, number>();
    for (const v of accepted.data) latest.set(v.rule_key, Math.max(v.version, latest.get(v.rule_key) ?? 0));
    expect(latest.get(RULE)).toBe(1);
    for (const [key, version] of latest) {
      const set = await staff.db.schema("app").rpc("set_draft_member", { p_draft: full, p_rule_key: key, p_version: version });
      expect(set.error, key).toBeNull();
    }
    await page.goto(`/admin/coverage?draft=${full}&node=EU-SE`);
    await expect(page.locator(`[data-member="${RULE}"]`)).toBeVisible();
    await expect(page.locator('[data-offer="none"]')).toContainText("Every accepted rule version is already in the draft.");
    await expect(page.getByRole("form", { name: "Add a rule version" })).toHaveCount(0);
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[T-211] staff link register terms when accepting a rule, re-link it, and see P0048 (D-31)", async ({ page, context, baseURL }) => {
    test.setTimeout(150_000);
    // Setup as the service role: one accepted synthetic term (Swedish only) and one candidate. Synthetic, not law.
    const KEY = `TEST_T211_${RUN}`;
    const LINKED = `TEST.T211.${RUN}`;
    const svSource = await source("sv");
    const accepted = await admin().schema("ref").from("term_entries").insert({
      term_key: KEY, language: "sv", term: `TEST syntetiskt parti ${run}`, kind: "heading", article_ref: "TEST Art. 2(1)",
      source_id: svSource, status: "accepted", jurisdiction: "EU",
    });
    if (accepted.error) throw accepted.error;
    const value = { verified: true, extraction: { found: true, article_ref: "TEST Art. 2(1)", excerpt: `TEST synthetic excerpt two ${run}`, params: { particular: "TEST batch", conditions: [] } } };
    const inserted = await admin().schema("ref").from("rule_candidates").insert({
      source_id: svSource, article: "TEST Art. 2", proposed_rule_key: LINKED, first_value: value, second_value: value, agree: true, decision: "pending",
    }).select("id").single();
    if (inserted.error) throw inserted.error;

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, LINKED);
    const card = page.locator(`[data-candidate="${inserted.data.id}"]`);
    await card.getByLabel("First key").check();
    await card.getByLabel("Title").fill(`TEST T-211 rule ${run}`);
    // The links follow the shape: nothing to choose until it is picked.
    await expect(card.locator("[data-links]")).toContainText("Choose the shape first");
    await card.getByLabel("Shape").selectOption("mandatory_particular");
    await card.getByLabel("Domain").selectOption("mandatory_particulars");
    await card.getByLabel("Held on node").selectOption("EU-FI");
    await card.getByLabel(/Applicability/).fill('{"all": []}');
    await card.getByRole("checkbox", { name: new RegExp(KEY) }).check();
    await card.getByLabel("Scope").selectOption("any_panel");
    await card.getByLabel(/Effect of the change/).selectOption("new_obligation");
    await card.getByRole("button", { name: "Accept this rule version" }).click();
    await expect(page.locator('[data-said="rules"]')).toHaveText(`Accepted as ${LINKED} v1, with your name and the time.`);
    const v1 = await admin().schema("ref").from("rule_versions").select("params").eq("rule_key", LINKED).eq("version", 1).single();
    expect(v1.data?.params).toEqual({ particular: "TEST batch", conditions: [], detect: { term_keys: [KEY] }, scope: "any_panel" });

    // The accepted rule shows its links, and a re-link writes v2 (editorial) with the new ones.
    const row = page.locator(`[data-rule-links="${LINKED}"]`);
    await expect(row.locator("[data-current-links]")).toHaveText(`detected by ${KEY} · scope any panel`);
    await row.getByText("Change the term links").click();
    await row.getByLabel("Scope").selectOption("each_panel_in_node_language");
    await row.getByRole("button", { name: "Save as v2" }).click();
    await expect(page.locator('[data-said="relink"]')).toContainText(`Saved ${LINKED} v2 with the new links.`);
    const v2 = await admin().schema("ref").from("rule_versions").select("effect_type, supersedes_version, params").eq("rule_key", LINKED).eq("version", 2).single();
    expect(v2.data).toEqual({ effect_type: "editorial", supersedes_version: 1, params: { particular: "TEST batch", conditions: [], detect: { term_keys: [KEY] } } });
    await axe(page);

    // P0048 on the coverage screen: EU-FI reads Finnish and Swedish, and the linked term has no Finnish entry.
    const draft = `2026.11-t211${run}`;
    const made = await staff.db.schema("app").rpc("create_ruleset_draft", { p_id: draft });
    expect(made.error).toBeNull();
    const member = await staff.db.schema("app").rpc("set_draft_member", { p_draft: draft, p_rule_key: LINKED, p_version: 2 });
    expect(member.error).toBeNull();
    const fixtures = await admin().schema("ref").from("rule_fixtures").insert(
      (["passed", "failed", "withheld"] as const).map((o) => ({ rule_key: LINKED, version: 2, name: `TEST ${o} ${run}`, input: { test: o }, expected_outcome: o })),
    );
    if (fixtures.error) throw fixtures.error;
    // Decided by the staff person, as app.decide_rule_fixture records it (incident 360): only confirmed ones count.
    const me = await admin().schema("app").from("people").select("id").eq("user_id", staff.userId).single();
    const confirmed = await admin()
      .schema("ref")
      .from("rule_fixtures")
      .update({ status: "confirmed", decided_by: me.data!.id, decided_at: new Date().toISOString() })
      .eq("rule_key", LINKED)
      .eq("version", 2)
      .eq("status", "proposed");
    if (confirmed.error) throw confirmed.error;
    await page.goto(`/admin/coverage?draft=${draft}&node=EU-FI`);
    const cell = page.locator('[data-coverage="EU-FI:mandatory_particulars"]');
    await cell.getByLabel("State").selectOption("complete");
    await cell.getByRole("button", { name: "Save" }).click();
    await expect(page.locator('[data-said="coverage-mandatory_particulars"]')).toContainText("Refused: a linked term lacks one of the node's languages (D-31)");
    await page.reload();
    await expect(page.locator('[data-coverage="EU-FI:mandatory_particulars"]')).not.toHaveAttribute("data-state", "complete");
    expect(errors).toEqual([]);
  });

  test("S-NV2-029: the term queue's routing note and decision row match the design at 1600 px", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    await page.goto(`/admin/terms?entry=${held}`);
    await expect(page.locator(`[data-term-detail="${held}"]`).getByRole("button", { name: "ACCEPT" })).toBeEnabled();
    const maxDiff = nfr.quality.visual_max_diff_pixel_ratio;
    // Regions without mock data (#35 question 2): measured in the design file at 1600 px.
    await expectLikeBaseline(page, page.locator('[data-region="routing"]'), "S-NV2-029", { x: 242, y: 527, width: 280, height: 297, fractionY: 0.625 }, maxDiff);
    await expectLikeBaseline(page, page.locator('[data-region="decision"]'), "S-NV2-029", { x: 567, y: 432, width: 600, height: 77, fractionY: 0.15625 }, maxDiff);
  });

  test("[K02.must.1] T-221: a superseded candidate is marked, offered no Accept, and refused (P0052); the newer one is accepted", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000);
    // Setup as the service role: a stale candidate and the newer row that supersedes it, as the K01/K02 run writes
    // them (first_value.supersedes names the old row). Synthetic, not law.
    const KEY = `TEST.T221.${RUN}`;
    const daSource = await source("da");
    const value = (params: { [key: string]: Json }, extra: { [key: string]: Json } = {}): Json => ({
      verified: true, ...extra, extraction: { found: true, article_ref: "TEST Art. 3(1)", excerpt: `TEST synthetic excerpt three ${run}`, params },
    });
    const old = await admin().schema("ref").from("rule_candidates").insert({
      source_id: daSource, article: "TEST Art. 3", proposed_rule_key: KEY, first_value: value({ particular: "TEST old" }),
      second_value: value({ particular: "TEST old" }), agree: true, decision: "needs_review", created_at: new Date(Date.now() - 86_400_000).toISOString(),
    }).select("id").single();
    if (old.error) throw old.error;
    const newer = await admin().schema("ref").from("rule_candidates").insert({
      source_id: daSource, article: "TEST Art. 3", proposed_rule_key: KEY,
      first_value: value({ particular: "TEST new", conditions: [] }, { supersedes: old.data.id }),
      second_value: value({ particular: "TEST new", conditions: [] }), agree: true, decision: "needs_review",
    }).select("id").single();
    if (newer.error) throw newer.error;

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, KEY);
    const stale = page.locator(`[data-candidate="${old.data.id}"]`);
    await expect(stale).toContainText("Superseded");
    await expect(stale.locator("[data-blocked]")).toHaveAttribute("data-superseded-by", newer.data.id);
    await expect(stale.getByRole("button", { name: "Accept this rule version" })).toHaveCount(0);
    await expect(stale.getByRole("link", { name: "Go to the newer candidate" })).toHaveAttribute("href", `/admin/rules#c-${newer.data.id}`);

    // The database refuses it too, whatever a client sends.
    const refused = await staff.db.schema("app").rpc("accept_candidate", {
      p_candidate: old.data.id, p_use: "first", p_title: "TEST", p_shape: "mandatory_particular", p_domain: "mandatory_particulars",
      p_node: "EU-SE", p_applicability: { all: [] }, p_effect_type: "new_obligation",
    });
    expect(refused.error?.code).toBe("P0052");

    // The newer candidate is accepted as before; the stale row stays as the run left it, still marked.
    const card = page.locator(`[data-candidate="${newer.data.id}"]`);
    await expect(card.locator("[data-blocked]")).toHaveCount(0);
    await card.getByLabel("First key").check();
    await card.getByLabel("Title").fill(`TEST T-221 rule ${run}`);
    await card.getByLabel("Shape").selectOption("mandatory_particular");
    await card.getByLabel("Domain").selectOption("mandatory_particulars");
    await card.getByLabel("Held on node").selectOption("EU-SE");
    await card.getByLabel(/Applicability/).fill('{"all": []}');
    await card.getByLabel(/Effect of the change/).selectOption("new_obligation");
    await card.getByRole("button", { name: "Accept this rule version" }).click();
    await expect(page.locator('[data-said="rules"]')).toHaveText(`Accepted as ${KEY} v1, with your name and the time.`);
    const v1 = await admin().schema("ref").from("rule_versions").select("params").eq("rule_key", KEY).eq("version", 1).single();
    expect(v1.data?.params).toEqual({ particular: "TEST new", conditions: [] });
    const kept = await admin().schema("ref").from("rule_candidates").select("decision, decided_by").eq("id", old.data.id).single();
    expect(kept.data).toEqual({ decision: "needs_review", decided_by: null });
    await expect(stale.locator("[data-blocked]")).toHaveAttribute("data-superseded-by", newer.data.id);
    await expect(stale.getByRole("link", { name: "Go to the newer candidate" })).toHaveCount(0);
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[K02.main] a rejection says why: a wrong extraction is extracted again until its retries are spent, and incomplete params are refused", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000);
    // Setup as the service role: one candidate as a first run writes it, one as the second retry in a row writes it, and
    // one whose params lack what its shape requires. Synthetic, not law.
    const KEY = `TEST.REJECT.${RUN}`;
    const value = (params: { [key: string]: Json }, extra: { [key: string]: Json } = {}): Json => ({
      verified: true, ...extra, extraction: { found: true, article_ref: "TEST Art. 8(1)", excerpt: `TEST synthetic excerpt eight ${run}`, params },
    });
    const whole = { particular: "TEST particular", conditions: [] };
    const add = async (name: string, first: Json) => {
      const made = await admin().schema("ref").from("rule_candidates").insert({
        source_id: enSource, article: "TEST Art. 8", proposed_rule_key: `${KEY}.${name}`, first_value: first, second_value: first, agree: true, decision: "needs_review",
      }).select("id").single();
      if (made.error) throw made.error;
      return made.data.id;
    };
    const [first, last, partial] = [await add("FIRST", value(whole)), await add("LAST", value(whole, { retries: 2 })), await add("PARTIAL", value({ particular: "TEST particular" }))];

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, KEY);
    const said = page.locator('[data-said="rules"]');
    const reject = async (id: string, note: string) => {
      const card = page.locator(`[data-candidate="${id}"]`);
      await card.getByRole("button", { name: "Reject", exact: true }).click();
      await card.getByLabel(/The extraction is wrong/).check();
      await card.getByLabel(/What is wrong/).fill(note);
      return card;
    };
    const card = await reject(first, `TEST wrong point ${run}`);
    await axe(page);
    await card.getByRole("button", { name: "Reject this candidate" }).click();
    await expect(said).toContainText("The next extraction run reads the text again with your note.");
    await expect(card).toHaveCount(0);
    const row = await admin().schema("ref").from("rule_candidates").select("decision, reject_reason, reject_note, extract_again").eq("id", first).single();
    expect(row.data).toEqual({ decision: "rejected", reject_reason: "wrong_extraction", reject_note: `TEST wrong point ${run}`, extract_again: true });
    // It stays in sight until a run writes its newer candidate.
    await expect(page.locator(`[data-waiting="${first}"]`)).toContainText(`Last note: TEST wrong point ${run}`);

    // The third wrong extraction in a row stays with a person, and the page keeps saying so.
    const spent = await reject(last, `TEST still wrong ${run}`);
    await spent.getByRole("button", { name: "Reject this candidate" }).click();
    await expect(said).toContainText("Its retries are used up");
    await expect(page.locator(`[data-spent="${last}"]`)).toContainText(`Last note: TEST still wrong ${run}`);
    await expect(page.locator(`[data-spent="${first}"], [data-waiting="${last}"]`)).toHaveCount(0);
    await axe(page);

    // The run writes the newer candidate: the key leaves the list and is back in the queue.
    const redone = await add("FIRST", value(whole, { retries: 1, supersedes: first }));
    await openRules(page, KEY);
    await expect(page.locator(`[data-candidate="${redone}"]`)).toBeVisible();
    await expect(page.locator(`[data-waiting="${first}"]`)).toHaveCount(0);

    const refused = await staff.db.schema("app").rpc("accept_candidate", {
      p_candidate: partial, p_use: "first", p_title: "TEST", p_shape: "mandatory_particular", p_domain: "mandatory_particulars",
      p_node: "EU-SE", p_applicability: { all: [] }, p_effect_type: "new_obligation",
    });
    expect(refused.error?.code).toBe("22023");
    expect(refused.error?.message).toContain("needs: conditions");
    expect(errors).toEqual([]);
  });

  test("[K02.main] T-217: a claim rule is accepted with the person's examples and min_confidence (prefilled 0.80)", async ({ page, context, baseURL }) => {
    test.setTimeout(120_000);
    // Setup as the service role: a claim candidate as T-213 extracts it, the act's question and criteria only. Synthetic.
    const KEY = `TEST.T217.${RUN}`;
    const daSource = await source("da");
    const params = { question: `TEST synthetic question ${run}?`, criteria: ["TEST synthetic criterion"] };
    const value: Json = { verified: true, extraction: { found: true, article_ref: "TEST Art. 7(1)", excerpt: `TEST synthetic excerpt seven ${run}`, params } };
    const cand = await admin().schema("ref").from("rule_candidates").insert({
      source_id: daSource, article: "TEST Art. 7", proposed_rule_key: KEY, first_value: value, second_value: value, agree: true,
      decision: "needs_review",
    }).select("id").single();
    if (cand.error) throw cand.error;

    // [D04.must.1] The database refuses a claim rule without them, whatever a client sends.
    const refused = await staff.db.schema("app").rpc("accept_candidate", {
      p_candidate: cand.data.id, p_use: "first", p_title: "TEST", p_shape: "claim_judgement", p_domain: "claims_wording",
      p_node: "EU-DK", p_applicability: { all: [] }, p_effect_type: "new_obligation",
    });
    expect(refused.error?.message).toContain("labelled examples and min_confidence");

    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await openRules(page, KEY);
    const card = page.locator(`[data-candidate="${cand.data.id}"]`);
    await expect(card.locator("[data-judgement]")).toHaveCount(0);
    await card.getByLabel("First key").check();
    await card.getByLabel("Title").fill(`TEST T-217 claim rule ${run}`);
    await card.getByLabel("Shape").selectOption("claim_judgement");
    await card.getByLabel("Domain").selectOption("claims_wording");
    await card.getByLabel("Held on node").selectOption("EU-DK");
    await card.getByLabel(/Applicability/).fill('{"all": []}');
    await card.getByLabel(/Effect of the change/).selectOption("new_obligation");
    const judgement = card.locator("[data-judgement]");
    await expect(judgement.getByLabel("min_confidence")).toHaveValue("0.80");
    await judgement.getByLabel("min_confidence").fill("0.85");
    await expect(judgement.getByLabel("Example 1 · printed language")).toHaveValue("da");
    await judgement.getByLabel(/Text exactly as printed/).fill(`TEST syntetisk påstand ${run}`);
    await judgement.getByLabel("Label").selectOption("permitted");
    await judgement.getByRole("button", { name: "Add an example" }).click();
    await judgement.getByLabel("Example 2 · printed language").selectOption("sv");
    await judgement.getByLabel(/Text exactly as printed/).nth(1).fill(`TEST syntetiskt påstående ${run}`);
    await judgement.getByLabel("Label").nth(1).selectOption("prohibited");
    await axe(page);
    await card.getByRole("button", { name: "Accept this rule version" }).click();
    await expect(page.locator('[data-said="rules"]')).toHaveText(`Accepted as ${KEY} v1, with your name and the time.`);
    const v1 = await admin().schema("ref").from("rule_versions").select("params, accepted_by").eq("rule_key", KEY).eq("version", 1).single();
    expect(v1.data?.params).toEqual({
      ...params, min_confidence: 0.85, examples: [
        { lang: "da", text: `TEST syntetisk påstand ${run}`, label: "permitted" },
        { lang: "sv", text: `TEST syntetiskt påstående ${run}`, label: "prohibited" },
      ],
    });
    expect(v1.data?.accepted_by).toBe(await personId(staff.userId));
    expect(errors).toEqual([]);
  });

  test("[K02.main] T-219: a person accepts and rejects detector candidates, then links the accepted one to a rule and re-links it (D-46)", async ({ page, context, baseURL }) => {
    test.setTimeout(150_000);
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    await page.goto(`/admin/detectors?detector=${detAccept}`);
    await expect(page.getByRole("heading", { level: 1, name: "Detector acceptance queue" })).toBeVisible();
    const detail = page.locator(`[data-detector-detail="${detAccept}"]`);
    // The person sees what they accept: key, params as extracted, language, source, article reference, verbatim excerpt.
    await expect(detail.getByRole("heading", { level: 2, name: `${DET}_net` })).toBeVisible();
    await expect(detail.locator('[data-fact="Params"]')).toHaveText('{ "units": [ "TESTg", "TESTkg" ] }');
    await expect(detail.locator('[data-fact="Language"]')).toHaveText("Polish (PL)");
    await expect(detail.locator('[data-fact="Source"]')).toHaveText(`TEST T-205 synthetic act ${RUN}, TEST Art. 9(1)`);
    await expect(detail.locator('[data-fact="Excerpt"]')).toHaveText(`TEST detector excerpt ${run}`);
    await expect(detail.locator('[data-key-read="Second key (K02)"]')).toContainText("detector_extraction_secondary.v1");
    await axe(page);

    // Accept: the person's click, through app.decide_detector; the decision records the person.
    await detail.getByRole("button", { name: "ACCEPT" }).click();
    await expect(page.getByRole("status").filter({ hasText: `Accepted: ${DET}_net (PL)` })).toBeVisible();
    await expect(page.locator(`[data-detector-id="${detAccept}"]`)).toHaveCount(0);
    await expect(page.locator(`[data-accepted-detector="${DET}_net"]`)).toContainText("PL");
    expect(await detectorDecision(detAccept)).toEqual([{ decision: "accept", decided_by: await personId(staff.userId) }]);

    // Reject records a decision too; hold writes nothing.
    await page.goto(`/admin/detectors?detector=${detReject}`);
    await page.locator(`[data-detector-detail="${detReject}"]`).getByRole("button", { name: "REJECT" }).click();
    await expect(page.getByRole("status").filter({ hasText: `Rejected: ${DET}_other (PL)` })).toBeVisible();
    expect(await detectorDecision(detReject)).toEqual([{ decision: "reject", decided_by: await personId(staff.userId) }]);
    await page.goto(`/admin/detectors?detector=${detHeld}`);
    await page.locator(`[data-detector-detail="${detHeld}"]`).getByRole("button", { name: "HOLD FOR REVIEW" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Held for review" })).toBeVisible();
    expect(await detectorDecision(detHeld)).toEqual([]);

    // Linking (D-31 extended): the accepted detector, never a candidate or a rejected one, is offered on a
    // mandatory_particular when it is accepted, as T-211 does for terms.
    const LINKED = `TEST.T219.${RUN}`;
    const value = { verified: true, extraction: { found: true, article_ref: "TEST Art. 9(1)", excerpt: `TEST synthetic excerpt nine ${run}`, params: { particular: "TEST net quantity", conditions: [] } } };
    const inserted = await admin().schema("ref").from("rule_candidates").insert({
      source_id: plSource, article: "TEST Art. 9", proposed_rule_key: LINKED, first_value: value, second_value: value, agree: true, decision: "needs_review",
    }).select("id").single();
    if (inserted.error) throw inserted.error;
    await openRules(page, LINKED);
    const card = page.locator(`[data-candidate="${inserted.data.id}"]`);
    await card.getByLabel("First key").check();
    await card.getByLabel("Title").fill(`TEST T-219 rule ${run}`);
    await expect(card.locator("[data-detector-links]")).toHaveCount(0);
    await card.getByLabel("Shape").selectOption("mandatory_particular");
    await card.getByLabel("Domain").selectOption("mandatory_particulars");
    await card.getByLabel("Held on node").selectOption("EU-SE");
    await card.getByLabel(/Applicability/).fill('{"all": []}');
    const choices = card.locator("[data-detector-links]");
    await expect(choices.getByRole("checkbox", { name: new RegExp(`${DET}_(other|lot)\\b`) })).toHaveCount(0);
    await choices.getByRole("checkbox", { name: new RegExp(`${DET}_net\\b`) }).check();
    await card.getByLabel(/Effect of the change/).selectOption("new_obligation");
    await card.getByRole("button", { name: "Accept this rule version" }).click();
    await expect(page.locator('[data-said="rules"]')).toHaveText(`Accepted as ${LINKED} v1, with your name and the time.`);
    const v1 = await admin().schema("ref").from("rule_versions").select("params").eq("rule_key", LINKED).eq("version", 1).single();
    expect(v1.data?.params).toEqual({ particular: "TEST net quantity", conditions: [], detect: { detector_keys: [`${DET}_net`] } });

    // Re-link: a new editorial version with the person's new links.
    const row = page.locator(`[data-rule-links="${LINKED}"]`);
    await expect(row.locator("[data-current-links]")).toHaveText(`detectors ${DET}_net`);
    await row.getByText("Change the term links").click();
    await expect(row.getByRole("checkbox", { name: new RegExp(`${DET}_net\\b`) })).toBeChecked();
    await row.getByLabel("Scope").selectOption("any_panel");
    await row.getByRole("button", { name: "Save as v2" }).click();
    await expect(page.locator('[data-said="relink"]')).toContainText(`Saved ${LINKED} v2 with the new links.`);
    const v2 = await admin().schema("ref").from("rule_versions").select("effect_type, supersedes_version, params").eq("rule_key", LINKED).eq("version", 2).single();
    expect(v2.data).toEqual({
      effect_type: "editorial", supersedes_version: 1,
      params: { particular: "TEST net quantity", conditions: [], detect: { detector_keys: [`${DET}_net`] }, scope: "any_panel" },
    });
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[K02.must.1] T-219: nothing reaches the rules on extraction alone: a detector candidate is never accepted or linked without a person (D-46)", async ({ page, context, baseURL }) => {
    await signIn(context, staff, baseURL!);
    const errors = watch(page);
    // A second candidate of a key and language already accepted: the screen says why and offers no Accept.
    await page.goto(`/admin/detectors?detector=${detDuplicate}`);
    const detail = page.locator(`[data-detector-detail="${detDuplicate}"]`);
    await expect(detail.locator("[data-detector-blocked]")).toContainText("already accepted for this key and language");
    await expect(detail.getByRole("button", { name: "ACCEPT" })).toBeDisabled();
    await axe(page);
    // The database refuses it too, under the staff person's own session.
    const refused = await staff.db.schema("app").rpc("decide_detector", { p_detector: detDuplicate, p_decision: "accept", p_node: "EU" });
    expect(refused.error?.code).toBe("22023");
    expect(refused.error?.message).toContain(`an accepted detector already exists for ${DET}_net [pl]`);
    expect(await detectorDecision(detDuplicate)).toEqual([]);
    // Nor does an extraction ever enter as anything but a candidate: a detector read from another language's text is
    // refused on insert (BE-11), so it never reaches this queue.
    const derived = await admin().schema("ref").from("particular_detectors").insert({
      detector_key: `${DET}_derived`, kind: "presence_of_code", params: { prefixes: ["TEST-P"] }, language: "pl", jurisdiction: "EU", source_id: enSource,
      article_ref: "TEST Art. 9(1)", excerpt: "TEST", extraction_a: { kind: "presence_of_code", params: { prefixes: ["TEST-P"] } },
      extraction_b: { kind: "presence_of_code", params: { prefixes: ["TEST-P"] } },
    });
    expect(derived.error?.message).toContain("BE-11");

    // An undecided candidate is never offered as a link, and the database refuses linking it.
    await page.goto("/admin/rules");
    await expect(page.getByRole("checkbox", { name: new RegExp(`${DET}_lot\\b`) })).toHaveCount(0);
    const value = { verified: true, extraction: { found: true, article_ref: "TEST Art. 9(2)", excerpt: `TEST synthetic excerpt ten ${run}`, params: { particular: "TEST lot", conditions: [] } } };
    const cand = await admin().schema("ref").from("rule_candidates").insert({
      source_id: plSource, article: "TEST Art. 9", proposed_rule_key: `TEST.T219.LOT.${RUN}`, first_value: value, second_value: value, agree: true, decision: "needs_review",
    }).select("id").single();
    if (cand.error) throw cand.error;
    const linked = await staff.db.schema("app").rpc("accept_candidate", {
      p_candidate: cand.data.id, p_use: "first", p_title: "TEST", p_shape: "mandatory_particular", p_domain: "mandatory_particulars",
      p_node: "EU-SE", p_applicability: { all: [] }, p_effect_type: "new_obligation", p_links: { detect: { detector_keys: [`${DET}_lot`] } },
    });
    expect(linked.error?.code).toBe("22023");
    expect(linked.error?.message).toContain(`detector ${DET}_lot has no accepted entry`);

    // An extraction that already holds a detector link is refused: only the person adds links.
    const linkedValue = { ...value, extraction: { ...value.extraction, params: { particular: "TEST lot", conditions: [], detect: { detector_keys: [`${DET}_net`] } } } };
    const smuggled = await admin().schema("ref").from("rule_candidates").insert({
      source_id: plSource, article: "TEST Art. 9", proposed_rule_key: `TEST.T219.SMUGGLED.${RUN}`, first_value: linkedValue, second_value: linkedValue, agree: true, decision: "needs_review",
    }).select("id").single();
    if (!smuggled.error) {
      const accepted = await staff.db.schema("app").rpc("accept_candidate", {
        p_candidate: smuggled.data.id, p_use: "first", p_title: "TEST", p_shape: "mandatory_particular", p_domain: "mandatory_particulars",
        p_node: "EU-SE", p_applicability: { all: [] }, p_effect_type: "new_obligation",
      });
      expect(accepted.error?.code).toBe("22023");
    }
    const none = await admin().schema("ref").from("rule_versions").select("rule_key").in("rule_key", [`TEST.T219.LOT.${RUN}`, `TEST.T219.SMUGGLED.${RUN}`]);
    expect(none.data).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("no dead controls on any /admin route", async ({ page, context, baseURL }) => {
    test.setTimeout(240_000);
    await signIn(context, staff, baseURL!);
    // A draft of its own, so the crawl's clicks change nothing another test reads.
    const crawlDraft = `2026.11-t205c${run}`;
    const made = await staff.db.schema("app").rpc("create_ruleset_draft", { p_id: crawlDraft });
    expect(made.error).toBeNull();
    // Decisions that write content are exercised by the K03/K04 tests above, not clicked blind here.
    const covered = /^(ACCEPT|REJECT|Reject|Confirm|Accept this rule version|Save as v\d+)$/;
    for (const route of [`/admin/terms?entry=${derived}`, `/admin/detectors?detector=${detHeld}`, "/admin/rules", `/admin/coverage?draft=${crawlDraft}&node=EU-SE`, "/admin/glossary"]) {
      const errors = watch(page);
      await page.goto(route);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForLoadState("networkidle");
      const controls = page.locator("main a, main button, nav[aria-label='Admin'] a").filter({ visible: true });
      const count = await controls.count();
      expect(count, route).toBeGreaterThan(0);
      for (let i = 0; i < count; i++) {
        await page.goto(route);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await page.waitForLoadState("networkidle");
        const control = page.locator("main a, main button, nav[aria-label='Admin'] a").filter({ visible: true }).nth(i);
        const name = (await control.innerText()).trim();
        const tag = await control.evaluate((el) => el.tagName);
        if (tag === "A") {
          const href = await control.getAttribute("href");
          expect(href, `${route}: link "${name}"`).toBeTruthy();
          expect((await page.request.get(href!)).status(), `${route}: link "${name}"`).toBeLessThan(400);
          continue;
        }
        if (covered.test(name) || (await control.isDisabled())) continue;
        const before = await page.evaluate(() => document.body.innerHTML);
        let requested = false;
        page.on("request", () => (requested = true));
        await control.click();
        const invalid = await page.evaluate(() => document.querySelectorAll("form :invalid").length);
        await expect
          .poll(async () => requested || invalid > 0 || (await page.evaluate(() => document.body.innerHTML)) !== before, { message: `${route}: "${name}" does something`, timeout: 5_000 })
          .toBe(true);
        page.removeAllListeners("request");
      }
      await axe(page);
      expect(errors, route).toEqual([]);
    }
  });
});
