# 26 · Norway, Switzerland and Great Britain in the data model (proposal)

**Status: partly decided (D-49, 21 Dec 2026).** Option A's legal regions `NO` and `CH` (markets `NO-NO`, `CH-CH`) and registers scoped by jurisdiction are decided; the priced grouping (`ref.sales_regions`) is not, and waits for the final regions and tiers (T-1151). UK-GB is decided by D-48. Of section 6: Q1 and Q2 are answered (own instruments; ids `NO-NO`, `CH-CH`), Q3 and Q4 wait for T-1151, Q5 is D-48, and Q6 is a founder's change in T-1130. Not yet implemented. The original proposal follows. It answers the OPEN item in D-43
(docs/02-decisions.md, 7 Dec 2026): how Norway and Switzerland sit in the data model, their node ids and the priced
region's display name. It also takes the related open question 3 in docs/14 (UK-GB: one node or England, Wales and
Scotland layers). Co-founder abnutrivo asked for a proposal to review together; the founders decide, and the decision
goes into D-43 (or a new D-row) before any migration is written.

This document states no law. Where the design depends on how EU acts reach Norway or Switzerland, or on how the three
GB nations divide enforcement and registration, it is written as a question for the founders to confirm from the
official sources already listed in docs/14 (Lovdata, Fedlex, legislation.gov.uk), through K01–K05 and acceptance by a
person (non-negotiable 7).

## 1. What D-43 requires

1. NO and CH are sold inside one priced region, "EU + NO + CH" (D-03: each region priced as one).
2. Rules held on `EU` are never evaluated for a Norwegian or Swiss panel. Norwegian and Swiss rules come only from
   Lovdata and Fedlex sources, accepted by a person.
3. No report, certificate, share page or /coverage line calls Norway or Switzerland "EU".
4. A node not yet encoded shows Not assessed, never Clear (non-negotiable 3); registration stays separate
   (non-negotiable 8).
5. docs/03's node count and the seed follow the decision.

## 2. What the schema does today

`ref.jurisdictions` (`20261008000002_reference.sql`) is a two-level tree: a `region` has no parent; every other node
hangs directly under a region (`private.jurisdiction_shape`, P0007). Ids match `^[A-Z]{2,3}(-[A-Z0-9]{2,3})?$`.
The seed (`20261008000006_platform_and_reference_seed.sql`) holds 83 nodes: `EU` + 27, `UK` + `UK-GB` + `UK-NI`,
`US` + `US-FED` + 50.

The single column `parent_id` does **four different jobs**, and that is the whole problem:

| Job | Where | What "parent" means there |
|---|---|---|
| Rule inheritance | engine `worker/src/nutrivo_worker/engine/store.py` `_node` (rules held on the node **or its region**; docs/05 step 3); `private.coverage_supported` and staff reads in `20261026090545_content_staff_rpcs.sql` (lines ~150, ~534); `private.member_terms_guard` / term checks in `20261107163305_rule_term_links.sql` (~115, ~152); fixture drafting `worker/.../fixtures_draft.py` | the legal parent whose rules apply |
| Plan entitlement | market validation in `20261102160249_products_families_stages.sql` (`j.parent_id = any(w.entitled_regions)`); `app.live_billable_counts` `regions` (`20261008000005_functions.sql` ~257); `apps/web/src/lib/plan/regions.ts` (`regionOf`, `inPlan`, `regionName`) and the board's disabled cells; the product form's market picker (`apps/web/src/lib/products/rules.ts` `marketGroups`); markets in reach on settings (`apps/web/src/lib/settings/overview.ts` `marketsInReach`) | the priced region |
| Member scope | `private.node_in_scope` (`20261008000004_security.sql` ~43); diff fan-out recipients (`worker/.../db.py` ~251) | a scope grouping (scope `EU` = every EU market) |
| Display and roll-up | `regionName` (region name next to a market); board roll-up (`20261123161905_board_rollup.sql`) and `app.rollup_state` (`20261008000005_functions.sql` ~221); markets grouped by region (`apps/web/src/lib/products/markets.ts`, `markets-queries.ts`); alert region (`lib/alerts/model.ts`); verdict chrome and coverage (`lib/verdict/model.ts`); the scope picker (`lib/settings/people.ts`); onboarding region cards and counts (`lib/onboarding/rules.ts`, `REGION_COPY` hard-codes EU, UK and US); `worker/.../demo_snapshot.py`; `marketLine` and onboarding's `nodeLabel`, which split the id on `-` | the name a customer reads; each needs a choice of legal or priced region |

This inventory is a starting point, not a proof: the implementation task's first step is the allowlist test below, which lists every SQL, Python and TypeScript reader of `parent_id`.

`private.verdict_guard` and `private.product_node_verdict_guard` are node-local: they refuse Clear unless all six
domains of **that node** are `complete` in the pinned ruleset (`private.node_fully_encoded`). They never look at the
parent. `public.coverage_snapshot()` lists `ref.coverage_nodes` rows by `node_id`; it names no region.

**Why NO and CH cannot simply be seeded as children of `EU`:** the engine would select every member rule held on `EU`
for a Norwegian panel (wrong rule, wrong `article_ref`, so wrong provenance: non-negotiable 5), and
`private.coverage_supported` would count those EU rules as supporting NO coverage, so a person could mark NO
`complete` on EU rules alone. `verdict_guard` would then let Clear through, because it trusts coverage. The guard is
not bypassed, it is fed wrong coverage: a non-negotiable 3 failure in substance. The display jobs would also call Norway
"European Union".

**Oracle constraints (non-negotiable 12):**
- `supabase/tests/gates/01_tenancy.test.sql` asserts exactly **83** jurisdictions. Every option below adds nodes, so a
  founder must change that assertion (or ask for it to be changed in session). I will not edit it.
- `supabase/tests/gates/03_verdict.test.sql` asserts that a region is never a leaf and that a node below a region never
  has children. Every option below keeps both; a three-level GB tree would break them (section 5).

## 3. Options for NO and CH

### Option A · Legal regions for NO and CH, plus a separate priced grouping (recommended)

Keep `parent_id` as the **legal** parent only. Add a priced grouping beside it.

```sql
-- legal tree (seed, new migration): each is its own region with one market under it (a region is never a leaf)
insert into ref.jurisdictions (id, parent_id, node_type, name, languages) values
  ('NO', null, 'region', 'Norway', '{}'),       ('CH', null, 'region', 'Switzerland', '{}'),
  ('NO-NO', 'NO', 'country', 'Norway', '{nb}'), ('CH-CH', 'CH', 'country', 'Switzerland', '{de,fr,it}');

-- priced grouping, separate from the legal tree
create table ref.sales_regions (
  id   text primary key,                 -- the value app.workspaces.entitled_regions holds: 'EU', 'UK', 'US'
  name text not null                     -- 'EU + Norway + Switzerland', 'United Kingdom', 'United States'
);
create table ref.sales_region_members (  -- which legal regions a priced region sells
  sales_region text not null references ref.sales_regions(id),
  region_id    text not null references ref.jurisdictions(id),   -- must be node_type 'region' (trigger)
  primary key (sales_region, region_id),
  unique (region_id)                     -- a legal region is sold in exactly one priced region
);
-- members: EU→EU, EU→NO, EU→CH, UK→UK, US→US
-- helper: private.sales_region_of(node text) returns text  (node → its legal region → its priced region)
```

Both tables are reference data in `ref` (authenticated read, service-role write, like `ref.jurisdictions`); no tenant
data, so no new `app` table and no RLS change. Released rulesets do not pin them (pricing is not law).

What changes:
- **Rules and coverage:** nothing. NO rules are held on `NO-NO` (or `NO`), CH rules on `CH-CH` (or `CH`); "node or its
  region" now finds only Norwegian or Swiss rules. `coverage_supported`, `member_terms_guard`, the engine and
  `verdict_guard` are unchanged. The seed opens 12 `not_encoded` gaps (`GAP-NO-NO-*`, `GAP-CH-CH-*`) and both markets
  show Not assessed until their rules are accepted.
- **Entitlement:** market validation, `app.live_billable_counts.regions` and `regions.ts` read
  `private.sales_region_of(node)` (or a `sales_region` column on a view) instead of `parent_id`. Without this,
  `live_billable_counts` would count EU, NO and CH as three regions and over-bill: this is the change that must not be
  missed.
- **Member scope:** unchanged; a member scoped to `EU` does not see NO or CH. Whether the invite screen should offer
  "EU + Norway + Switzerland" as one scope is a UI question (scope stays per legal region in the database).
- **Display:** a market's region line reads its legal region ("Norway", "Switzerland"); plan and billing screens read
  `ref.sales_regions.name`. Reports, certificates, share pages, `verify` (which returns no region) and /coverage never
  show the priced name next to a Norwegian or Swiss market.
- **Pricing:** `config/pricing.ts` counts priced regions, so no change; Stripe metadata keeps `EU`, `UK`, `US`.

Migration path (expand/contract, docs/18):
1. Expand: create the two tables, seed EU/UK/US one-to-one, add `private.sales_region_of`. Behaviour is identical
   because every legal region is its own priced region.
2. Switch every reader the allowlist test returns that means the priced region (at least market validation, billable
   counts, `regions.ts`, the product form's `marketGroups`, settings' `marketsInReach`, board, onboarding), and decide
   legal or priced region for each display and roll-up reader in section 2, with
   tests that an EU entitlement accepts `NO-NO` and `CH-CH` and that billable counts count one region.
3. Seed `NO`, `NO-NO`, `CH`, `CH-CH`, their gaps and the EU→NO, EU→CH memberships (founder changes the gate count to 87).
4. Contract: nothing to drop; `entitled_regions` keeps its values and meaning ("priced regions"), now written down.

Risks: NN3 low (legal tree untouched, gaps seeded `not_encoded`); NN5 low (rules keep their own node and citation);
NN8 none (registration state stays per market). Main risk: a reader of `parent_id` that means "priced region" is
missed in step 2. Mitigation: a test that lists every SQL and TS reader of `parent_id` against an allowlist.

### Option B · NO and CH as children of `EU`, with region rules scoped by node

Seed `NO` and `CH` under `EU` and add `ref.jurisdictions.inherits_region_rules boolean not null default true`, false
for NO and CH. The engine, `coverage_supported`, `member_terms_guard`, staff reads and fixture drafting all add
`and (r.node_id = node or j.inherits_region_rules)`. Rename `EU`'s display name to "EU + Norway + Switzerland" or add a
separate `display_region_name`.

- Entitlement, billable counts and scope work with no change.
- But the legal meaning of `parent_id` becomes "sometimes": every present and future reader must remember the flag,
  and forgetting it fails **open** (EU rules applied to a Norwegian panel; EU rules counted as NO coverage, then Clear).
  That is a direct risk to NN3 and NN5, enforced by convention, not by structure.
- Display: either every EU market's region now reads "EU + Norway + Switzerland" (wrong for an EU-SE report) or a second
  name column is needed anyway, which is half of option A.
- Ids: `NO`/`CH` fit the id pattern as children but break the `EU-xx` convention; `EU-NO` would call Norway EU.

Not recommended.

### Option C · A shared non-EU parent (for example `EEA` or `EFTA`) holding NO and CH

Seed a region `EFTA` (or `EEA`) with `EFTA-NO` and `EFTA-CH` (or `EEA-NO`, `EEA-CH`), priced together with `EU` by the
grouping of option A or by a hard-coded bundle.

- Fixes the EU leak, but creates the same trap one level down: a rule held on `EFTA` would apply to both. Whether any
  instrument actually applies identically in NO and CH is a legal question this design would pre-judge. The founders'
  question 1 below suggests the two reach the EU acts by different routes, so a shared parent is likely the wrong legal
  shape and the label "EEA" would be wrong for Switzerland.
- It still needs the priced grouping (option A's tables) to put both under the EU price.
- Ids would carry a political grouping into every finding and report.

Not recommended. Option A gives the same pricing without a legal parent that does not exist.

### Summary

| | A · legal regions + priced grouping | B · scoped inheritance | C · shared EEA/EFTA parent |
|---|---|---|---|
| EU rules on NO/CH panel | impossible by structure | prevented by a flag every reader must check | impossible, but NO/CH share a parent |
| verdict_guard / coverage | unchanged | every rule/coverage reader changes | unchanged |
| Pricing / entitlement | readers move to priced region | unchanged | needs A's grouping anyway |
| Display ("never EU") | by construction | needs a second name | by construction ("EFTA" on CH/NO) |
| NN3 / NN5 / NN8 risk | low / low / none | high if a reader is missed / high / none | low / medium (shared parent rules) / none |
| Gate change | count 83→87 | count 83→85 | count 83→86 (a region and two markets) |

## 4. Recommendation for NO and CH

**Option A**, with:
- Node ids `NO-NO` (nb) and `CH-CH` (de, fr, it) under legal regions `NO` and `CH`. Alternatives for the founders:
  `NO-ALL` / `CH-ALL`. The id is visible in gap ids and URLs (`/library/coverage/NO-NO`), never as a label.
  Either choice needs a display rule: `marketLine` (`apps/web/src/lib/products/rules.ts`) and onboarding's `nodeLabel`
  split the id on `-`, so `NO-NO` would print "NO · NO" (and `NO-ALL` "NO · ALL"); a region with one market should
  print the market's name only ("Norway").
- Priced region id stays `EU` (no change to `entitled_regions`, Stripe metadata or existing workspaces), display name
  **"EU + Norway + Switzerland"** on plan, pricing and billing screens only. Alternative: a new id such as `EUNOCH`,
  which is clearer in logs but needs a data migration of `entitled_regions` and Stripe metadata.
- Rules for NO and CH held on the market node (`NO-NO`, `CH-CH`), leaving the regions `NO` and `CH` ruleless, so a
  future second market in either region (not expected) does not inherit silently.
- Docs follow: docs/03 node count (87) and the vocabularies row, docs/08 regions paragraph, docs/05 step 3 ("its legal
  region"), docs/04 where a contract returns a region name.

## 5. Great Britain: one node or England, Wales and Scotland

Today the `UK` region has `UK-GB` and `UK-NI`. docs/14 records per-nation enforcement and registration instruments for
England, Wales and Scotland (and, for Dir 2002/32, per-nation Parts), and EU-origin assimilated law (`eur/…`) for the
labelling acts. Whether those per-nation instruments create any **label-level** difference is not yet known and is a
content question.

Related trap (same as NO/CH): `UK` parents both GB and NI. Docs/14 records that EU acts reach NI through the Windsor
Framework while GB has assimilated law, so a rule held on `UK` would apply to both. Whatever the GB answer, **UK rules
should be held on `UK-GB` or `UK-NI`, never on `UK`**; a small guard (no `ref.rules` row on a region whose children
follow different regimes, or simply none on `UK`) would make that structural. To confirm with the founders.

| Option | Schema | Effect | Risk |
|---|---|---|---|
| G1 · one `UK-GB` node (status quo) | none | one market, one check, one report per GB label; per-nation differences, if any, become rule applicability conditions or a documented gap | if a label-level per-nation difference exists and is not encoded, `UK-GB` must stay partial with a gap (NN3 holds, nothing goes Clear) |
| G2 · three markets `UK-ENG`, `UK-WLS`, `UK-SCT` replacing `UK-GB` | countries under `UK` (fits BE-07 and the id pattern); `UK-GB` contracted after migrating any `product_nodes` | three markets, three checks and reports per GB label; mostly identical rules held three times or on `UK`, which would leak to NI | triples customer work and alerts; rules on `UK` leak to NI (NN5); registration per nation could diverge from label state cleanly (NN8 fine) |
| G3 · one `UK-GB` market with per-nation layers for the enforcement and registration domains | a third level is forbidden by the gate (a node below a region has no children); would need a side table `ref.node_layers` and per-layer registration state | one label check, per-nation registration | needs the oracle changed; registration state per layer complicates `display_state` (NN8) |

**Recommendation: G1 for 1.0.** Keep `UK-GB` as one market, hold no rules on `UK`, and let the content task answer,
from legislation.gov.uk, whether the England, Wales and Scotland instruments differ on anything printed on a label. If
they do only for registration or enforcement (not the label), registration state stays per `UK-GB` market and the
reason for any unknown registration is shown, never Clear (NN8). If a label-level difference turns up, revisit G2,
not G3 (G2 fits the existing shape and gates). The ids `UK-ENG`, `UK-WLS`, `UK-SCT` stay reserved.

## 6. Questions for the founders (confirm from official sources; not stated here as law)

1. **How EU feed acts reach Norway and Switzerland.** docs/14 notes that each NO forskrift on Lovdata "makes the EU act
   apply under the EEA Agreement", and that Switzerland "has its own ordinances, matched to the EU acts by heading".
   Please confirm from Lovdata/Norsk Lovtidend and Fedlex/AS (and, for CH, any bilateral agreement text the founders
   rely on) that NO and CH rules must be extracted from their own instruments, and that no EU rule may be reused for
   them even where the wording matches. Option A assumes yes.
2. Node ids `NO-NO` / `CH-CH` or `NO-ALL` / `CH-ALL` (either way, a one-market region prints its name only, section 4).
3. Priced region id: keep `EU` or rename (for example `EUNOCH`); display name "EU + Norway + Switzerland".
4. Member scope: should "EU + Norway + Switzerland" be offered as one scope choice on invites (UI only), or the three
   legal regions separately?
5. GB: G1 for 1.0 and the "no rules on `UK`" guard; confirm whether any England, Wales or Scotland instrument differs
   at label level (content task, docs/14 question 3).
6. The gate count in `supabase/tests/gates/01_tenancy.test.sql` (83 → 87 under option A): a founder changes it, or
   asks for the change in a session.

## 7. After the decision

One task per step of section 3 option A's migration path (database first, then worker readers, then UI), each with
pgTAP tests: an EU entitlement accepts `NO-NO`/`CH-CH`; billable counts count "EU + NO + CH" once; no member rule
held on `EU` is selected for `NO-NO` or `CH-CH`; `coverage_supported` refuses `complete` for `NO-NO` backed only by EU
rules; a report or share for `NO-NO` never names "European Union".
