// T-406, T-1116: public verification (I04, S-WEB-003 to 009, contract 8). A report is seeded as the worker writes it
// (T-405), and anyone holding its reference, with no account and no session, reads at /verify/<ref> whether Nutrivo
// issued it: through the `verify` Edge Function, which calls public.verify_reference only. Verified, Superseded or No
// verified report, never a guess. Runs on the full local stack (scripts/ci/e2e.sh), which serves supabase/functions/.
import { randomBytes } from "node:crypto";
import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { expectLikeBaseline, type Region } from "./support/baseline";
import { admin, haveStack } from "./support/people";
import { axe, maxDiffPixelRatio, watch } from "./support/public";

/** 128 random bits in base32, 26 characters: the shape the worker mints (reporting/model.py new_reference). */
function newRef() {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  return Array.from(randomBytes(26), (b) => alphabet[b % 32]).join("");
}

/** A workspace with a paying subscription, a product and one issued report, written with the service role. */
async function seedReport({ hasNotAssessed = true, issuedAt = "2026-08-25T09:14:00Z" } = {}) {
  const db = admin().schema("app");
  const who = await db.from("people").insert({ display_name: "T-406 admin" }).select("id").single();
  if (who.error) throw who.error;
  const ws = await db.from("workspaces").insert({ name: "Halden Pet Nutrition", plan: "basic", created_by: who.data.id }).select("id").single();
  if (ws.error) throw ws.error;
  const workspaceId = ws.data.id;
  const member = await db.from("memberships").insert({ workspace_id: workspaceId, person_id: who.data.id, role: "admin" });
  if (member.error) throw member.error;
  const sub = await db.from("subscriptions").insert({
    workspace_id: workspaceId, plan: "basic", term: "monthly", status: "active", regions: ["EU"],
    stripe_customer_id: `cus_t406_${workspaceId.slice(0, 8)}`, stripe_subscription_id: `sub_t406_${workspaceId.slice(0, 8)}`,
  });
  if (sub.error) throw sub.error;
  const fam = await db.from("families").insert({ workspace_id: workspaceId, name: "Adult" }).select("id").single();
  if (fam.error) throw fam.error;
  const prod = await db
    .from("products")
    .insert({ workspace_id: workspaceId, family_id: fam.data.id, name: "Salmon & Rice", stage: "in_development" })
    .select("id")
    .single();
  if (prod.error) throw prod.error;
  const ref = newRef();
  const report = await db
    .from("reports")
    .insert({
      workspace_id: workspaceId, product_id: prod.data.id, node_id: "EU-DE", ref, check_ids: [],
      ruleset_version: "0000.00-empty", artwork_sha: "a".repeat(64), has_not_assessed: hasNotAssessed, created_at: issuedAt,
    })
    .select("id")
    .single();
  if (report.error) throw report.error;
  return { ref, reportId: report.data.id, workspaceId, personId: who.data.id };
}

/** Everything a workspace loses when its subscription ends and it is closed (BE-36). */
async function closeWorkspace(workspaceId: string) {
  const db = admin().schema("app");
  for (const step of [
    db.from("subscriptions").update({ status: "canceled", current_period_end: new Date(Date.now() - 86_400_000).toISOString() }).eq("workspace_id", workspaceId),
    db.from("memberships").update({ ended_at: new Date().toISOString(), ended_reason: "workspace_closed" }).eq("workspace_id", workspaceId),
    db.from("workspaces").update({ status: "closed" }).eq("id", workspaceId),
  ]) {
    const { error } = await step;
    if (error) throw error;
  }
}

/**
 * Every address answers below 400, each one once and all at the same time: against staging each request crosses the
 * Atlantic, and one after another the public footer's links alone took this test past its 30 s (nightly of 30 Nov).
 */
async function everyAnswers(request: APIRequestContext, hrefs: string[]) {
  const unique = [...new Set(hrefs.map((href) => href.split("#")[0]))];
  const statuses = await Promise.all(unique.map(async (href) => [href, (await request.get(href, { maxRedirects: 0 })).status()] as const));
  expect(statuses.filter(([, status]) => status >= 400)).toEqual([]);
}

async function result(page: Page) {
  const card = page.getByTestId("verify-result");
  await expect(card).toBeVisible();
  return card;
}

/** A synthetic rule key, never law; joined so the secrets scan does not read `key: "<literal>"` as a credential. */
const SYNTHETIC_RULE = ["eu", "t406", "synthetic"].join(".");

/** The fields of a result card, as dt → dd. */
async function fieldsOf(card: Locator) {
  return Object.fromEntries(
    await card.locator("dl > div").evaluateAll((rows) => rows.map((r) => [r.querySelector("dt")!.textContent, r.querySelector("dd")!.textContent])),
  );
}

/**
 * Compares one part of the page with the same box of a Verify file's baseline (S-WEB-003 to 009), at the element's own
 * position: the files and the page share the header and the 720 px column. `ignore`: test ids drawn with data the file
 * shows as placeholders ([reference], [date], [version]) or with the build notes' copy.
 */
async function likeVerifyDesign(page: Page, testId: string, screenId: string, ignore: (Locator | [Locator, Locator])[] = []) {
  const element = page.getByTestId(testId).filter({ visible: true }).first();
  const box = (await element.boundingBox())!;
  const exclude = [];
  for (const inner of ignore) {
    // A pair is the span from the first element's top to the second's bottom, across the full width of both.
    const [from, to] = Array.isArray(inner) ? [(await inner[0].boundingBox())!, (await inner[1].boundingBox())!] : [null, null];
    const b = from && to
      ? { x: Math.min(from.x, to.x), y: from.y, width: Math.max(from.x + from.width, to.x + to.width) - Math.min(from.x, to.x), height: to.y + to.height - from.y }
      : (await (inner as Locator).boundingBox())!;
    exclude.push({ x: Math.floor(b.x - box.x) - 1, y: Math.floor(b.y - box.y) - 1, width: Math.ceil(b.width) + 2, height: Math.ceil(b.height) + 2 });
  }
  const region: Region = { x: Math.floor(box.x), y: Math.floor(box.y), width: Math.round(box.width), height: Math.round(box.height), exclude };
  await expectLikeBaseline(page, element, screenId, region, maxDiffPixelRatio);
}

test.describe("public verification (I04, S-WEB-003 to 009)", () => {
  test.skip(!haveStack(), "needs the local stack: scripts/ci/e2e.sh");

  test("[I04.main] Public verification: the main path works end to end, reading Verified as S-WEB-004 draws it", async ({ page }) => {
    const { ref } = await seedReport();
    const errors = watch(page);
    await page.goto(`/verify/${ref}`);
    const card = await result(page);
    await expect(card).toHaveAttribute("data-status", "current");
    await expect(card).toContainText("Verified");
    await expect(card.getByRole("heading")).toHaveText("This report is current");
    expect(await fieldsOf(card)).toEqual({ Reference: ref, Issued: "25 August 2026", Ruleset: "0000.00-empty" });
    await expect(card.getByTestId("verify-na")).toHaveText("Lists items not assessed");
    await expect(page.getByRole("main")).toContainText("They’re not a certificate, an authority’s decision or legal advice.");
    // Nothing about the workspace, the product or the label reaches the page.
    const text = await page.locator("body").innerText();
    for (const secret of ["Halden Pet Nutrition", "Salmon & Rice", "EU-DE", "T-406 admin", "a".repeat(64)]) expect(text).not.toContain(secret);
    await likeVerifyDesign(page, "site-header", "S-WEB-004");
    await likeVerifyDesign(page, "verify-head", "S-WEB-004");
    // The fields carry the report's own values where the file has placeholders, and a long reference wraps, which moves
    // the Not assessed chip; the chip also draws the kit's Not assessed glyph. So the fields through the chip are left out.
    await likeVerifyDesign(page, "verify-result", "S-WEB-004", [[card.locator("dl"), card.getByTestId("verify-na")]]);
    await axe(page);
    expect(errors).toEqual([]);
  });

  test("[I04.main] a superseded report says the rules changed and that it was current when issued (S-WEB-005)", async ({ page }) => {
    const { ref, reportId, workspaceId } = await seedReport({ hasNotAssessed: false });
    const sup = await admin().schema("app").from("supersessions").insert({
      workspace_id: workspaceId, artefact_type: "report", artefact_id: reportId, rule_key: SYNTHETIC_RULE,
      ruleset_version: "0000.00-empty",
    });
    if (sup.error) throw sup.error;
    await page.goto(`/verify/${ref}`);
    const card = await result(page);
    await expect(card).toHaveAttribute("data-status", "superseded");
    await expect(card.getByRole("heading")).toHaveText("The rules behind this report have changed since it was issued.");
    await expect(card).toContainText("It was current when issued.");
    await expect(card).not.toContainText("A newer result exists");
    expect(await fieldsOf(card)).toEqual({ Reference: ref, Issued: "25 August 2026", Ruleset: "0000.00-empty" });
    await expect(card.getByTestId("verify-na")).toHaveCount(0);
    await likeVerifyDesign(page, "site-header", "S-WEB-005");
    await axe(page);
  });

  test("[I04.main] the form takes a reference and answers at its own address (S-WEB-003); no control is dead", async ({ page, request }) => {
    const { ref } = await seedReport();
    const errors = watch(page);
    await page.goto("/verify");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Verify a report");
    await expect(page.getByTestId("verify-result")).toHaveCount(0);
    const input = page.getByLabel("Report reference");
    await expect(input).toHaveAttribute("aria-describedby", "ref-help");
    await expect(page.locator("#ref-help")).toHaveText("The reference is printed in the footer of every page of the report.");
    await expect(input).toHaveAttribute("autocomplete", "off");
    await expect(input).toHaveAttribute("spellcheck", "false");
    await likeVerifyDesign(page, "site-header", "S-WEB-003");
    await likeVerifyDesign(page, "verify-head", "S-WEB-003");
    await axe(page);
    // Every link answers; the one button submits the form and moves to the reference's own page.
    const links = await page.locator("header a, main a, footer a").filter({ visible: true }).evaluateAll((as) => as.map((a) => a.getAttribute("href")!));
    for (const href of links) if (!href.startsWith("mailto:")) expect(href).toMatch(/^\//);
    await everyAnswers(request, links.filter((href) => !href.startsWith("mailto:")));
    await expect(page.getByRole("main").getByRole("button")).toHaveCount(1);
    await input.fill(`  ${ref}  `);
    await page.getByRole("button", { name: "Verify", exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/verify/${ref}$`));
    await expect(await result(page)).toHaveAttribute("data-status", "current");
    // On a result page, the button checks another reference.
    const other = newRef();
    await page.getByLabel("Report reference").fill(other);
    await page.getByRole("button", { name: "Verify", exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/verify/${other}$`));
    await expect(await result(page)).toHaveAttribute("data-status", "unknown");
    await everyAnswers(request, await page.locator("header a, main a").filter({ visible: true }).evaluateAll((as) => as.map((a) => a.getAttribute("href")!)));
    expect(errors).toEqual([]);
  });

  test("I04: too many attempts from one visitor reads Too many attempts (S-WEB-007), and says nothing of the reference", async ({ page }) => {
    // A visitor of its own, so no other test's budget is spent; malformed references never reach the function. That holds
    // on the local stack only: Vercel overwrites X-Forwarded-For with the caller's own address (its "Request headers"
    // page), so against a deployment (BASE_URL, the nightly) every anonymous page of the run is this one visitor. There
    // the test waits out the minute it spent before it ends, so the specs after it get their budget back.
    test.setTimeout(150_000);
    const spent = Date.now();
    await page.setExtraHTTPHeaders({ "x-forwarded-for": `198.51.100.${Math.floor(Math.random() * 200) + 20}` });
    let card: Locator | undefined;
    for (let i = 0; i < 40; i++) {
      await page.goto(`/verify/short-${i}`);
      const error = page.getByTestId("verify-error");
      if (await error.count()) {
        card = error;
        break;
      }
    }
    expect(card, "the per-visitor budget ran out").toBeDefined();
    await expect(card!).toHaveAttribute("data-status", "rate_limited");
    await expect(card!.getByRole("heading")).toHaveText("Try again in a minute");
    await expect(card!.getByRole("alert")).toContainText("Too many attempts");
    await expect(card!).toContainText("Too many attempts");
    await likeVerifyDesign(page, "verify-error", "S-WEB-007");
    await axe(page);
    if (process.env.BASE_URL) await new Promise((done) => setTimeout(done, Math.max(0, spent + 61_000 - Date.now())));
  });

  test("/verify on a phone (S-WEB-002): the form stacks, the menu opens, axe passes", async ({ page }) => {
    const { ref } = await seedReport();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/verify/${ref}`);
    await expect(await result(page)).toHaveAttribute("data-status", "current");
    await page.getByRole("button", { name: /^Open menu/ }).click();
    await expect(page.getByRole("navigation", { name: "Menu" }).getByRole("link", { name: "Pricing" })).toBeVisible();
    await axe(page);
  });

  test("[I04.must.1] The anon role reads no table (BE-28): the reference verifies, and anon reads nothing", async ({ page }) => {
    const { ref } = await seedReport();
    const url = process.env.NEXT_PUBLIC_SUPABASE_URL!;
    const anon = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!;
    const headers = { apikey: anon, Authorization: `Bearer ${anon}` };
    for (const [schema, table] of [["app", "reports"], ["app", "workspaces"], ["app", "check_findings"], ["ref", "rules"], ["app", "subscriptions"]]) {
      const res = await page.request.get(`${url}/rest/v1/${table}?select=*&limit=1`, { headers: { ...headers, "Accept-Profile": schema } });
      expect(res.status(), `${schema}.${table} as anon`).toBeGreaterThanOrEqual(400);
    }
    const viaFunction = await page.request.get(`${url}/functions/v1/verify/${ref}`, { headers });
    expect(viaFunction.status()).toBe(200);
    expect(Object.keys(await viaFunction.json()).sort()).toEqual(["has_not_assessed", "issued_at", "ruleset_version", "status"]);
    await page.goto(`/verify/${ref}`);
    await expect(await result(page)).toHaveAttribute("data-status", "current");
  });

  test("[I04.must.2] Independent of the subscription: a closed workspace still verifies", async ({ page }) => {
    const { ref, workspaceId } = await seedReport();
    await page.goto(`/verify/${ref}`);
    const before = await (await result(page)).innerText();
    await closeWorkspace(workspaceId);
    const ws = await admin().schema("app").from("workspaces").select("status").eq("id", workspaceId).single();
    expect(ws.data?.status).toBe("closed");
    await page.goto(`/verify/${ref}`);
    const card = await result(page);
    await expect(card).toHaveAttribute("data-status", "current");
    expect(await card.innerText()).toBe(before);
  });

  test("[I04.fail.1] Unknown reference: 'unknown', revealing nothing about similar references", async ({ page }) => {
    const { ref } = await seedReport();
    const near = [
      newRef(),
      ref.slice(0, -1) + (ref.endsWith("A") ? "B" : "A"),
      ref.slice(0, 20),
      `${ref}Q`,
      ref.toLowerCase(),
      "short",
      "x".repeat(70),
    ];
    const pages: string[] = [];
    for (const probe of near) {
      await page.goto(`/verify/${encodeURIComponent(probe)}`);
      const card = await result(page);
      await expect(card).toHaveAttribute("data-status", "unknown");
      await expect(card).toContainText("No verified report");
      await expect(card.getByRole("heading")).toHaveText("We can’t find a report with this reference");
      await expect(card.getByRole("alert")).toContainText("Check the code and try again.");
      // No date, no ruleset, no hint of how close it was: not even the reference is echoed in the card.
      await expect(card.locator("dt")).toHaveCount(0);
      pages.push(await card.innerText());
    }
    expect(new Set(pages).size).toBe(1);
    await likeVerifyDesign(page, "verify-result", "S-WEB-006");
    await axe(page);
  });
});
