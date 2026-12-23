# 20 · Frontend: every designed screen, built and working

The goal: every screen in design/ becomes a working route, visually matching its design (1600 px desktop, 390 px for
the Mobile file), wired to real data, with loading, empty, error and no-permission states, and no control that does
nothing.

## 1 · The design files (T-006)
- **Manifest.** `design/MANIFEST.json` lists all 43 files of the Drive folder with their Drive ids and exact sizes:
  - 29 `.dc.html` design files;
  - the copies of `support.js` and `doc-page.js` each folder needs;
  - the `_ds` bundle.
- **Fetch and verify.** `make design-fetch` downloads them and `make design-check` verifies every file by size.
  The design files are never edited.

## 2 · Screen inventory and baselines (T-012, frozen at gate G4)
- **What Claude Code reads.** Every design file, including the 302 KB `product/Nutrivo 2.0.dc.html`, whose left rail
  switches between its 34 screens.
- **What it writes to spec/screens.yaml,** one entry per screen:
  - id, title, design file and the state or frame that shows it;
  - route, required role;
  - workflows;
  - data (tables, views, RPCs);
  - states;
  - viewports.
- **Baselines.** A Playwright script opens each design file locally, switches it to each screen and saves a
  screenshot to `apps/web/tests/visual/baselines/<id>.png`.
  - `pnpm --dir apps/web baselines` (`playwright.baselines.config.ts`) serves design/ over HTTP and sets the design's
    own component state recorded in the entry's `state` (what its rail, tab or step sets).
  - It saves a full page at 1600 px, or for the Mobile file's phones the phone element (`element`).
  - Re-run it only when design/ or the inventory changes.
- **Guard.** `apps/web/src/lib/screens/inventory.test.ts` (in `pnpm test`) checks the inventory against design/:
  - every frame a design file switches to is inventoried exactly once;
  - every design file in product/, public/ and documents/ is covered;
  - every workflow id exists and every baseline is present.
- **What T-012 found** (104 screens):
  - Nutrivo 2.0, 34;
  - Missing Surfaces 5, Onboarding 8, Plans and Checkout 6, Workspace Settings 6, Billing Settings 4,
    Account Recovery 5, Partner Tier 4, Partner Upsell 2, Mobile 6, Empty and Error States 1;
  - 16 public frames, 6 emails, 3 documents.
- **Recorded as proposals.** Routes and roles are not written down elsewhere, so they are proposals. They are listed
  with the other open questions (Q1 to Q5 in the file's header) for G4.
- **Gate G4.** The founders approve the inventory; from then on it is the frontend's target.
- **Launch scope (25 Nov 2026, abnutrivo, after the launch audit on #85).** Five screens that were still placeholders
  move to `scope: later`: Certificates (S-NV2-009), Ingredients & formulas (S-NV2-011), Term register (S-NV2-012),
  Monitoring & alerts (S-NV2-015) and Jurisdiction tree (S-NV2-019). Their routes and rail entries are removed, so no
  customer reaches a placeholder; their designs and baselines stay for when they are built. Five others are built
  before launch as T-1108 to T-1112: Home, the product page, Settings overview, Check in progress and Exports.

## 3 · Demo data identical to the design (T-013)
The mock data inside the design files' component scripts (Halden Pet Nutrition: its people, recipes, markets, artwork,
suppliers and documents) is extracted into one synthetic workspace. The loader and the full list are in
`supabase/seed/demo/` (README.md and `load.sh`). The SQL is `supabase/tests/app/fixtures/demo_halden.psql`, so the pgTAP
container can test it. The seed is loaded into local, CI and the staging demo workspace (T-010), never production. It
makes each built screen directly comparable with its baseline, with one deliberate exception: verdicts. No ruleset is
encoded yet, so every demo check and finding is withheld with its coverage gap (no rule, no verdict). Screens show Not
assessed where the design draws Clear, Action or Blocked, until real checks run against accepted rules (question on
issue #22). `make db-reset` does not load it, because the gate tests assume an empty tenant dataset.

## 4 · Building screens
- **Order.** Tokens and the component kit come first (T-101); then the shell and routing (T-102); then each screen
  inside the task that owns its workflows.
- **Visual check.** Each screen's Playwright visual test compares the route, rendered with demo data, against its
  baseline (`maxDiffPixelRatio` from spec/nfr.yaml, 2%). The PR shows the diff image.
  - **What is compared (founder, 30 Nov 2026).** Where a design frame draws its own demo data (names, counts, a demo
    label), the pixel comparison covers the regions that do not depend on data: state headings, legends, tags, chips
    and toolbars, each measured from the design file at its spec viewport and placed at the design's sub-pixel
    position (`fractionX`, `fractionY` in `tests/e2e/support/baseline.ts`). Everything that depends on data is checked
    by content. Each screen's entry below names its compared regions.
- **Interaction.** A no-dead-controls test clicks every button and link on each screen in the demo workspace. It
  expects a navigation, a dialog, a request or a visible state change, and no console error, failed request or
  unhandled rejection.
- **Accessibility.** axe-core runs on every route (zero serious or critical findings), with keyboard tests for the
  main flows. From T-1104 the bar is WCAG 2.2 AA (below).

## 5 · Everything else in the designs
| Design file | Built as | Task |
|---|---|---|
| Landing Page, Pricing Page, Coverage - public, FAQ and About, Segment Pages, Legal, Marketing Site | Statically rendered marketing routes; coverage from `public.coverage_snapshot()`; invented claims removed (D-19) | T-603 |
| Email Templates | Worker HTML templates (Jinja2), with snapshot tests of rendered previews | T-105, T-602 |
| Export - Label Report, Certificate of Check, Action Plan | WeasyPrint templates; each PDF page rendered to PNG and compared with its design baseline | T-405 |
| Mobile | Responsive routes at 390 px: one recipe's markets, verdict reading, pack photo, alerts | T-1109, T-507, T-902 |
| Empty and Error States | The shared EmptyState and ErrorState components used by every screen | T-101 |
| Account Recovery, Onboarding Flow | Auth and onboarding routes | T-103, T-106 |
| Workspace Settings, Plans and Checkout, Billing Settings | Settings and billing routes | T-107, T-108, T-703 |
| Partner Tier, Partner Upsell | After launch (N01, N03) | — |

### Built in T-1002: the compliance envelope (`apps/web/src/components/briefs/Envelope.tsx`)
- **S-NV2-005 Design envelope** at `/w/[workspace]/briefs/[product]/envelope`, built to the design:
  - three cards (Clear as briefed, Action needed, Not assessed) listing the markets in each;
  - "The envelope": each additive of the brief with its register ceiling per market, or N/A where withheld;
  - "Wording you can use": the term register's own wording per language, with citation and provenance;
  - "Not assessed": every withheld item with its reason and its gap, linked to the coverage node, or "no coverage gap
    recorded";
  - the out-of-scope statement for nutrient adequacy, and the pinned ruleset.
- **States.** Loading, empty (never screened), screening (the job over Realtime, `EnvelopeProgress`), error (read or
  failed job), not found, and a refusal under the button (no permission, no ruleset, no markets).
- **Not built.** The design's "Next actions" and "What to do" column are proposals (E03, LATER), so "Not assessed" takes
  their place (#77 default 4). The "What we can answer with this" panel on S-NV2-004 is not built either: its lines
  would be answers the envelope has not given.
- **S-NV2-004 Brief & formula** gains **Screen this brief** at stage brief (`ScreenThisBrief.tsx`): `app.request_envelope`,
  then Design envelope.
- **Tests** (`tests/e2e/envelope.spec.ts`): E02.main through the worker, E02.must.1 on every section, axe, the
  no-dead-controls crawl, and "The envelope" heading row against the S-NV2-005 baseline.

### Built in T-902: the alerts inbox and the horizon (`apps/web/src/components/alerts`, `apps/web/src/lib/alerts`)
- **S-MIS-001 Alerts inbox** and **S-MOB-006 Alerts** at `/w/[workspace]/alerts`: the desktop layout from `md` up and
  the phone's blocks below it. There is one card per rule change, from `app.alerts` (T-901) under RLS. Each card shows:
  - coming or in force, with its date;
  - the recipes whose latest check used the rule;
  - the rule's title and accepted citation;
  - a sentence composed only from the stored effect type and dates.

  Unread state is the person's own `app.alert_reads`, and **Mark all read** calls `app.mark_alerts_read` in batches of
  500. A press that fails part way says how many alerts it marked. Filters (`?show=in_force|coming`) and one change
  (`?diff=`) live in the URL, and the phone has the same controls with 44 px targets. The unread count always covers
  every change, whatever the filter shows. On the phone, **Open the first** goes to the first unread change's first
  finding.
- **J04.must.1, the plan gate** (`apps/web/src/lib/plan/regions.ts`). A finding in a market whose region is not in
  `app.workspaces.entitled_regions` is neither read nor shown:
  - the inbox names the recipe without a link;
  - the verdict (S-MOB-003) shows "Your plan does not include …", including at a direct URL;
  - the label report (S-NV2-003) and the board's findings view (F04) leave those markets out and say so.
  - the artwork page (S-NV2-025) leaves those markets' checks out of its panel states and reason codes;
  - the design envelope (S-NV2-005) leaves those markets' state, ceilings, wording and withheld items out and names
    them (incident: the envelope read them all).

  The database's RLS does not apply this, and neither do the worker's report PDFs; both are on #73. E2E fixtures that
  sell in the US now give their workspace the US region, as the product RPCs require.
- **S-MIS-002 Horizon** at `/w/[workspace]/horizon`. The nearest withdrawn-authorisation deadline leads, with its days
  left and **Open the two recipes** (the inbox for that change). Below it, in date order:
  - each coming change and each sell-through end, with its recipe count;
  - the `ref.horizon_items` not yet in force, with their stage. A draft has no countdown (BE-37).
- **Not built** (#73, `needs-human`):
  - the inbox's Draft cards and the horizon items' markets and recipe counts (horizon items are not linked to rules or
    recipes);
  - "What we watch ahead of law" (`ref.sources` is staff-only, and its content is not ours to write);
  - the Documents tab (H04 data);
  - "See the instrument" (no source link is readable).

- **Tests:**
  - `tests/e2e/alerts.spec.ts`: J04.main and J04.must.1 on alerts written by the real fan-out, plus the 390 px phone,
    the empty, filtered, scoped and no-access states, keyboard, axe, the no-dead-controls crawl, and three baseline
    regions (the "Coming, and in force" and "A draft is marked as a draft" panels, and the phone's kicker and title);
  - `src/lib/alerts/model.test.ts` and `src/components/alerts/alerts.test.tsx`: the model and every state, including
    loading and error.

### Built in T-1003: promote a brief to artwork (`apps/web/src/components/briefs/PromoteToArtwork.tsx`)
- **S-NV2-004 Brief & formula** gains **Promote to artwork**, an outline button under the intended claims, shown only at
  stage brief. It calls C04's `app.set_product_stage` to `in_development` (E04 step 1) and opens Upload & scope (S-NV2-002)
  for the same product (step 2, D01). It has pending ("Promoting…") and refused states (role, not found, error), and
  failures go to Sentry tagged `area: briefs`, `briefs_step: promote_brief` with the request id. The design has no
  promote control, so its placement and wording are the default proposed on #78 (Q1).
- **Tests** (`tests/e2e/briefs.spec.ts`): E04.main, a viewer's no-permission state with no control and the database's
  42501, axe, and the screen's first no-dead-controls crawl (Paste, Add a line, Save claims, Promote to artwork).

### Built in T-507: the mobile reading views (`apps/web/src/components/mobile`)
- **S-MOB-003 The verdict** at `/w/[workspace]/products/[product]/nodes/[node]`, in the phone's three blocks: the state
  with its glyph, *What to do* with one link (the registration pack, the label report, the coverage gap or Upload &
  scope), and *Where this came from* (provenance with the rule or gap, and the pinned ruleset and artwork hash). A
  parent node names the child that sets its roll-up. It renders at every width; the desktop Product × node layout
  (S-NV2-007) is T-504's.
- **S-MOB-004 Capture** at `/w/[workspace]/capture`: the framing guidance and what a photograph is for, and a statement
  that capture is not available yet. No endpoint takes a pack photo, so it has no Capture control (#57 question 1).
  S-MOB-005 Read back waits for the same answer.
- **Tests** (`tests/e2e/mobile.spec.ts`, at 390 px): every state, axe, 44 px targets, no horizontal scroll, the
  no-dead-controls crawl, and the width-independent regions of the S-MOB-003 and S-MOB-004 baselines (the state label,
  kickers and the capture title) until spec/screens.yaml Q2 settles how a 390 px route compares with a 284 px phone.

### Built in T-506: the board (`apps/web/src/components/board`, `apps/web/src/lib/board`)
- **S-NV2-006 Board** at `/w/[workspace]/board`: the stat tiles (answers unproven, stale against ruleset), the filter
  chips (links, so filters live in the URL), products × markets grouped by region with each region's roll-up cell from
  `app.rollup_state` (read for the whole board in one `app.board_rollup` call, incident #315), the ruleset each
  row was judged against, and the legend. The rows the filters keep are paged, 50 a page in name order (`?page=N`,
  a link like the filters; a filter link starts again at page 1; a page past the end shows the last), with a "Board
  pages" nav under the grid ("ROWS a–b OF n", PREVIOUS, PAGE x OF y, NEXT) shown only when there is more than one
  page; the summary counts every product (founder decision 25 Nov 2026, issue 311). `?view=findings` lists the open findings
  across the portfolio (F04). Empty: "Add a product". An empty workspace keeps the screen title "Board".
- **Not built** (#56): the "Obligations with a date" tile, S-MOB-001 at 390 px (its data is `app.board_rollup`'s
  `product_state`), S-MIS-003's search and saved views (F02, LATER). At 300 recipes the full grid was ~4 MB of HTML;
  paged, the first page is ~0.6 MB (26 KB gzipped), about 275 ms locally against about 480 ms (issue 311).
- **Superseded by T-1113** (below): the page content is now the product matrix; the paging and the findings view stay.

### Built in T-1113: the board as the product matrix (D-33; S-MTX-001 to 011)
- **S-MTX-001** at `/w/[workspace]/board`, from `design/product/Nutrivo Board*.dc.html`, page content inside the built
  rail (crumb "Board", title "Products and markets"): the subline (workspace · n products · m markets), Add a product
  and Upload a label for people who may create products only, the toolbar (Market select, State chips Action needed /
  Not assessed / Blocked, "Showing n of N products · Clear filters", Matrix / Open findings, Comfortable / Compact),
  the grid and the legend. Every filter, the density and the view are in the URL, so they survive a reload or a shared
  link; the market select navigates on change. Rows stay paged 50 a page (issue 311).
- **The grid** is `role=grid`, server-rendered, with sticky headers and a sticky product column inside its own
  scroller (`[data-region="matrix"]`, at most the viewport less the header, so the header row stays in view at 50 × 30).
  `GridKeys` (client) adds a roving tabindex: one tab stop, arrows move to the next cell that can be opened (inert and
  disabled cells are skipped), Home / End within the row (the product link is its first cell), Ctrl+Home / End the grid,
  Enter follows the link. Each cell is two lines, never merged (docs/04 contract 3): the label chip and `REG` with the
  registration's glyph and name, or the Blocked chip naming the registration. Not checked yet opens the product page;
  Not assessed the market's coverage page (S-NV2-021); Action needed and Label clear the product × market (S-NV2-007).
  A market not sold is an inert "–" ("Not a market for this product" to screen readers); one outside the plan is a
  disabled cell, with "Not in your plan · Upgrade" (S-PLN-001) in its header. Column headers count "n of m products
  label clear" (m: the products a check reached there); rows summarise markets with open items and blocked ones.
- **Names**: a cell link (and a phone card's market link) has no `aria-label`. Its name is its visible lines, with the
  product and market before them, "Registration:" for the `REG` tag and where it goes after them as screen-reader
  text, e.g. "Salmon, Sweden: Label clear. Registration: Unknown. Open the market". So the name always contains what
  is seen (WCAG 2.5.3, axe `label-content-name-mismatch`). The header's Upgrade link is underlined, as on the card,
  because a link inside text is never told apart by colour alone (WCAG 1.4.1, axe `link-in-text-block`); the design
  draws it without the underline.
- **Compact** (`?density=compact`, S-MTX-006): 40 px one-line rows, the registration as its glyph (its name in the
  cell's screen-reader text and title), row details for screen readers only. **Phone** (below `md`, S-MTX-002): one card per
  product, a row per market it is sold in, opening what its desktop cell opens; the density switch is not drawn.
- **States**: empty (S-MTX-008, the two links only for people who may create products), loading (`loading.tsx`,
  S-MTX-009), error (S-MTX-010: a failed read shows "The board didn't load", Try again as a link to the same URL, and the
  response's `x-request-id` as the reference, captured in Sentry with it), no permission (S-MTX-011, when the
  workspace row is not readable; no Request access).
- **Departures**: Fix mode (T-1114) is not built yet, so Label clear and Action needed cells open the product × market
  verdict rather than Fix mode. The design's column header "Not assessed · coverage gap" (a market with nothing
  encoded) is not drawn: no contract says when a whole market is unencoded, so every column in the plan shows its
  count and each Not assessed cell links to the market's coverage page, because the board reads no gap id per cell. A
  founder accepted both for release 1.0 (30 Nov 2026, on #367). With a market filter on, the state filter keeps the
  products whose cell in that market has the state, not those with the state in any market. The toolbar is a labelled group rather than
  `role=toolbar`, because its controls are links and a select reached by Tab, not by arrows. The Open findings view
  (F04) is a link in the toolbar, which the design does not draw; the board's species and Stale filters, stat tiles and
  "Checked against" column are gone with the old frame.
- **Tests**: `src/lib/board/model.test.ts` (the shaping), `src/components/board/Board.test.tsx` (every state rendered,
  including Label clear beside Unknown and the error reference, which the local stack cannot reach), and
  `tests/e2e/board.spec.ts`: F01.main (with the legend's Label clear chip against the S-MTX-001 baseline, its
  coordinates measured in the design file itself), the empty state's heading against S-MTX-008 (the regions compared
  follow §4: the matrix frames draw the design's demo products and counts, so they are checked by content), F01.must.1 (no region column; the row's product page reads
  `app.rollup_state` as the viewer), F04.main, keyboard, compact, phone, empty, 50 × 30 sticky headers, paging, axe
  and the no-dead-controls crawl.

### Built in T-1104: WCAG 2.2 AA across apps/web (`tests/e2e/a11y.spec.ts`, `tests/e2e/keyboard.spec.ts`)
- **The sweep.** Every route in `src/app/**/page.tsx` is opened signed out, as a workspace admin with a product in four
  markets, in a workspace with no products, as a viewer, and from outside the workspace, plus /admin for a person
  who is not staff. Each passes axe with the WCAG 2.0, 2.1 and 2.2 A and AA rules at any impact (and no serious or
  critical best-practice finding), has a title of its own and a skip link to its one `<main id="main">`. Workspace
  routes reflow at 320 px. The checks are in `tests/e2e/support/a11y.ts`.
- **Keyboard.** The skip link is the first stop and moves the next Tab into `<main>`; the rail is in reading order
  with the current section marked; on fourteen main screens every control in `<main>` is reached by Tab, focus is
  always visible and not hidden behind other content, and never trapped; the stage radio cards move with the arrows
  and show focus; the phone's More dialog keeps focus and returns it to More on Escape; sign-in runs on the keyboard
  alone and keeps the email after a refused attempt (3.3.7). On reset, the password requirement is the field's accessible
  description and the strength read-out is announced as it changes (1.3.1, 3.3.2, 4.1.3).
- **Fixed.** Page titles on 45 routes (they all read "Nutrivo"); the skip link; an in-text link told apart by colour
  alone (artwork in progress); focus on the hidden stage radios and an invisible file-input stop (Add a product);
  table scrollers that let `sr-only` text widen the page at 320 px (board, people, audit log, coverage, DataTable);
  the sign-in email cleared after a refused attempt; form-field hints that were never linked to their field (reset
  password, invitation); a header landmark on /admin's staff-only page.
- **Open (#82, needs-human).** The public marketing routes are drawn at a fixed 1280 px (design/public), so they
  scroll sideways below that width and do not meet 1.4.10 Reflow; making them reflow needs a narrow-screen design.
  Unknown URLs show Next's default 404, which has no `<main>` and none of the site's chrome; no design draws a 404.

### Built in T-604: sharing a report (`apps/web/src/components/report/SendReport.tsx`, `apps/web/src/components/share`)
- **S-NV2-026 Export, send, share** gets its Email and Share by link controls back, inside the existing cards (#58 Q6):
  Email sends Template 01 to one address; Share by link makes a link shown once (only its SHA-256 is stored); Link
  settings sets the expiry (7, 30 by default, 90 days or none) and lists the shares, each revocable. A share made sends
  `report_shared` (docs/17). 50 email shares per workspace per UTC day (P0050) and the hourly notify limit (P0049) read
  as refusals on the card, never as errors.
- **`/share/[token]`**, the recipient's page, has no design of its own: it is laid out like Public verification
  (S-NV2-027), sharing its frame (`PublicCardFrame` in `components/verify/VerifyScreen.tsx`), with its states (the
  answer, unknown, too many requests, not answered, loading) and three state tiles. The answer card lists the report's
  face facts in an ink card (never a state colour or the accent: a share is not a verdict), with Download PDF (a fresh
  link signed for 300 s by the `share` Edge Function on each click) and a link to `/verify/<ref>`. A revoked, expired,
  unknown or malformed link shows one identical Unknown card. `noindex`, `Referrer-Policy: no-referrer`; axe in
  `share.spec.ts` and `a11y.spec.ts`.

### Built in T-1110: the Settings & roles overview (`apps/web/src/components/settings/Overview.tsx`, `apps/web/src/lib/settings/overview.ts`)
- **S-NV2-017 Settings & roles** at `/w/[workspace]/settings`, the summary of Workspace Settings, in the Nutrivo 2.0
  shell under the design's header ("Settings", "People, signing authority and workspace") with the ruleset chip:
  - "People and roles": active members (`readPeople`, T-107) with their role (the four roles; the design's job titles
    are stored nowhere), last activity, and signing authority from active `app.signing_grants` rows only, as market
    codes, or None (BE-04: never implied by a role; an external person's None is drawn in the action colour, since
    they can never hold one). Pending invitations are counted under the table; one past its expiry is lapsed, as People
    and roles reads it, and is not counted;
  - "Workspace": only the rows with data and a decision behind them (founder decision on #352, 26 Nov 2026): Ruleset
    version (the latest released), Markets enabled (the nodes in the entitled regions, linking Coverage & confidence)
    and Signing policy PER MARKET. The design's Tenancy model and Term register version rows are not built;
  - the Plan card shows what D-03 sells (#352): plan, recipes and editor seats against their limits with viewers free,
    regions (the entitled ones, which the free allowance holds too), and checks this month, unmetered. Seats and
    recipes follow Plan and allowance's rule and its live counts, so the two pages agree on them: the subscription's figures (add-ons counted) only while it is live on a paid plan, else the plan's own; a
    workspace on the free allowance has no recipe or seat check (D-21). It is read only by an internal admin of the whole workspace
    (`app.billing_context`); any other admin is told who manages the plan. The design's "Portfolio, not activity"
    figures (products × jurisdiction nodes) contradict D-03 and are not built. The card's text is `accent-700`, where
    the design draws `accent-900` and `accent-800`, which are not Cobalt tokens.
- **Links, no buttons.** Each section links the page that changes it: People and roles, Workspace, Audit log, Data and
  retention, Your account, Plan and allowance.
- **States.** Loaded; empty (the admin alone: an EmptyState linking People and roles); loading (`loading.tsx`); error
  (the workspace error boundary); no-permission below admin, with nothing read.
- **Tests** (`tests/e2e/settings-overview.spec.ts`): every state, axe, the no-dead-controls crawl, and both section
  headings against the S-NV2-017 baseline; the wording in `src/lib/settings/overview.test.ts`.
- **S-NV2-018 Exports** at `/w/[workspace]/exports` (T-1112, I01 and O03), role viewer, in the Nutrivo 2.0 shell
  under the design's crumb "Exports" and ruleset chip (the latest released ruleset), titled "Reports of Check and the
  full export" (the design's "Two artefacts, and the packs your team works from" names packs that are not built). Only
  what a contract backs is drawn (D-33). Every departure below is as built and confirmed by the founder decision on
  #354 (Alex Baumann, 28 Nov 2026: https://github.com/Nutrivo-ai/Nutrivo/issues/354, "the conservative default is
  confirmed as built, all seven points"):
  - "The export rule" keeps four claims the report and the export make true: Stamped (reference, ruleset version,
    artwork hash and issue time on the report's face), Bounded (section 05 Not assessed always present), Traceable
    (the insert-only `app.reports` row against product and market), Free to take (the full export on every plan,
    BE-44). The design's "term register version" and "who generated it" are not on the report's face, reports are not
    contractually unmetered, and "Sent from the report" is S-NV2-026's, so those are not drawn;
  - "Artefacts": the Report of Check card (sections as `label_report.v2` prints them) and, in the second slot, the full
    export card, `components/exports/FullExport` (T-804, shared with S-WSS-004). Its controls show only to an internal,
    unscoped admin, the conditions of `private.can_export` read from the person's own membership rows (as the board
    reads `can_create_product`); anyone else, a scoped or external admin included, reads one line saying who requests
    it;
  - "Reports of Check": one row per product × market × printed language from each market's current check job
    (`app.product_nodes.last_check_job_id`, as the label report S-NV2-003 reads it, so an older job's panel never
    reads as current), newest first. Up to 500 rows; past that the screen says how many there are and that every
    product's reports are on its Export, send, share screen. Each row shows its report state: issued (reference, issue
    time, Download the PDF, a 5-minute link Storage signs under the person's session, so `private.can_read_object`
    keeps it to the person's own workspace, product and market), preparing (the job followed over Realtime through
    `lib/jobs/useJob`; the page is read again when it finishes, and a job past the worker's 15-minute lease reads
    "taking longer than usual" with Check again), failed (said as is, no retry), unavailable (a succeeded job whose
    report the person cannot read: "No report to show"), or none (Generate the report through `app.request_report`
    for an editor-class role; a viewer is told an editor can generate it). No retry and no viewer request are what
    #195 shipped and #354's decision keeps; both remain open on #188 (docs/04). The full export card follows its job
    the same way;
  - Not built (#354 points 1, 2, 3 and 6): the Certificate of Check card (I03, after launch), the five working packs
    (action plan, portfolio board, obligation register and its ICS, design envelope, dossier pack), the "Never
    exported" box, the per-plan notes (plans are open under D-34), and the Compliance Worker panel. The card text is
    `accent-700` where the design draws `accent-800` and `accent-900`, which are not Cobalt tokens.
- **States.** Loaded; empty (no checked label: an EmptyState linking Add a product for an editor-class role); loading
  (`loading.tsx`); error (the workspace error boundary); no-permission (a person with no seat gets the workspace's
  NoAccess; below an internal, unscoped admin, the export card has no controls); per report: issued, none, preparing,
  taking longer than usual, failed and unavailable.
- **Tests** (`tests/e2e/exports-screen.spec.ts`): I01.main, I01.must.1, O03.main and O03.must.1 on this screen, the
  viewer, an external admin, another workspace's admin (no signed link, no row, no job), empty, the failed, stalled
  and unavailable report states, axe on every state, the no-dead-controls crawl, and the export rule's label, the
  Artefacts label and the Report of Check card title against the S-NV2-018 baseline; the row model in
  `src/lib/exports/reports.test.ts`.

### Built in T-1115: Check in progress as S-CHK-001 to 006 (D-33; same files, plus `apps/web/src/lib/checks/results.ts`)
- **The design's four steps**, from what the job and the extraction already hold:
  - Label read.
  - Panels and languages found: the checked run's panels, and the languages of its extracted panels by name.
  - Markets and languages checked: the job's live `progress.checks`, which the worker heartbeats after every market × panel, against markets × the run's panels, which is the total the worker iterates. It is drawn as one segment per market in the worker's (sorted) order, with Checked, Checking, Waiting or Stopped.
  - Result.
  Each step is done, active, waiting or stopped, with the design's marks. Naming the market-and-panel pair being checked still needs a per-check event, so the screen shows counts only, as the build notes say.
- **Time from the job's own timestamps (D-33).**
  - "Checked in n seconds" is `updated_at − created_at`; the worker sets `updated_at` when it ends the job. It heads the finished state and the Result step.
  - The stamp line reads "Queued at" or "Requested … · n elapsed" while the job runs, and "· finished" or "· failed" once it ends.
  - The job has no started-at timestamp, so the stamp says Requested where the design says Started.
  - `JOB_COLUMNS` now carries `created_at` and `updated_at`.
- **States.**
  - Queued: every step waits.
  - Running: `role=status` with "n of N market and language checks done".
  - Slow: still running past `spec/nfr.yaml` `check_completion_p95_s` (120 s), with "keeps running if you leave" and Back to product.
  - Finished: Checked in n seconds, and per-market chips from the job's own `app.checks` rows. A market is Action needed with its open items and the panel languages; it is Not assessed when any panel is; it is Label clear only when every panel is clear. A panel counts as clear by the same rule as Fix mode (`lib/report/fix.ts`): the engine's own `label_state` clear, no `withheld_rule_keys` and its panel readable (`extracted`); a panel that is not readable reads Not assessed even where the engine counted Action needed (Fix mode's "Couldn't read"); anything else reads Not assessed. The open count is the panel's `check_findings` in state action, where Fix mode counts the items it can render, so in a rare case the two counts can differ; the state cannot. The heading follows the same rule once the chips are read (`settled`): a job the engine counted as done whose every market reads Not assessed shows as withheld and stays, and the screen moves on to Fix mode only after the results are read. Then on to Fix mode (the label report) after 1.5 s, or straight away under reduced motion.
  - Withheld: says nothing is Clear and stays.
  - Failed: `role=alert` with "stopped at n of N, no results were saved", the plain reason, the job id as the error reference, what starts a new check, and Back to product. No Retry check (below).
  - Stalled and unreadable: as in T-1111.
- **No Retry check (founder decision on #369, 1 Dec 2026, option (a); spec/screens.yaml S-CHK-001 to 006 amended to match in #424, merged 1 Dec 2026).** The design and the build notes have Retry check request a new check through `app.request_check`. But a failed job's idempotency key is unchanged until the artwork, ruleset, classification, markets or formula change, and `private.enqueue` returns the existing failed job, so the button could not start a new check. It is left out rather than shown doing nothing. The alert says instead that a new check starts when the label or its scope changes (a new revision, or a change of markets). Requeuing a failed job (as `request_envelope` does) may come later as its own task, and the control would come back with it.
- **The Not assessed chip does not link to gaps itself.** It summarises markets (for example "Not assessed · Austria, Germany"), so it has no single gap to link to. Each market's gaps are linked from Fix mode, which Open Fix mode, right under the chips, opens. This is a deliberate exception to "every Not assessed links to its coverage gap", made at the market-summary level.
- **The finished status waits for its results.** Until the chips are read, the screen still shows the check as running (and its status region is `aria-busy`), so a job that turns out withheld is never shown or announced as Finished first. The stamp line is hidden until then too. The results are read up to three times (1 s, then 3 s apart) before the screen says they cannot be read, pointing to Fix mode.
- **The panel count is read when the page loads.** If a newer extraction of the same artwork version starts after the job was queued, the total can differ from what the worker counted. This is rare; the web sorts runs by `created_at` and the worker also breaks ties by `id`. A per-check event (the backend request above) would remove the need to recount.
- **A retried attempt's count.** The worker does not reset `progress` when it claims a retry, so a retry that is running shows the last attempt's count until its first heartbeat, and a retry that fails before one reports "stopped at n" with that earlier n. A queued retry shows 0 (`fromJob`). Resetting `progress` on claim is a worker change.
- **Panels counted** from the artwork's latest extraction run once it is no longer queued or running, whatever its outcome, as the worker does (`engine/store.py`). With no panels read, Panels and languages found waits rather than showing done.
- **Motion.** The active step and its market segment pulse through `.chk-live`, which `globals.css` animates only under `prefers-reduced-motion: no-preference`.
- **Layout.** The built rail is kept, and the design's own menu and breadcrumb are not built. The label column shows the checked artwork's version and file name: there is no rendered pack image yet. The column is hidden on a phone, where the steps take the full width (S-CHK-006). Radii are Cobalt's 3 px, not the design's 10 px.
- **Tests:**
  - `tests/e2e/check-progress.spec.ts`:
    - `D04.main` through the steps to Fix mode, with the per-market chips;
    - queued then running counted over Realtime;
    - reduced motion;
    - slow;
    - finished with Checked in 38 seconds, including under reduced motion, and opened after it finished (it stays);
    - `D04.fail.1`, with no Retry check;
    - no-permission;
    - the no-dead-controls crawl;
    - 390 px;
    - the visual comparison (docs/20 §4), regions measured from each design file at 1600 px (the phone strip for S-CHK-006), every edge on a whole pixel:
      S-CHK-001 the "Label check · Running" eyebrow, the "Checking the label" headline and the Label read step;
      S-CHK-002 the Queued eyebrow and headline;
      S-CHK-003 the "Running · slow" eyebrow, the "Still checking" headline and the slow note's sentence (its link is Cobalt's, not the design's underlined blue);
      S-CHK-004 the Finished eyebrow and the Label read step (Open Fix mode is the kit's md button, 13.5 px, not the design's 15 px one, so it is checked by content);
      S-CHK-005 the Failed eyebrow and the "Check failed" headline (the alert's action row is not compared: the design's Retry check is left out);
      S-CHK-006 the failed frame's "Check failed" headline at 390 px.
      The steps' counts, chips, timestamps and headlines with a time carry the design's demo figures and are checked by content.
  - `src/components/checks/CheckInProgress.test.tsx` renders every state.
  - `src/lib/checks/inProgress.test.ts` covers the steps, segments, slow (against `spec/nfr.yaml`) and the timing.

### Built in T-1111: Check in progress (`apps/web/src/components/checks/CheckInProgress.tsx`, `apps/web/src/lib/checks/inProgress.ts`)
Superseded on screen by T-1115 above; the routing, the reads under RLS, Realtime and the stalled and unreadable states stay as written here.
- **S-NV2-024 Check in progress** at `/w/[workspace]/products/[product]/checks/[check]`, where `[check]` is the
  `app.jobs` id of the product's `check` job (founder decision on #353, option b, 26 Nov 2026). Run the check on
  S-NV2-002 calls `app.request_check` and goes here; the bar no longer follows the job itself. The job is read under
  RLS (`read_scoped`) and kept current over Realtime (`lib/jobs/watch.ts`); a job of another product or workspace, one
  about a market outside the person's scope, and an id that is not one read the same: "This check is not one you can
  open", with nothing about it shown.
- **Built against today's contract.** The `check` job writes every result set in one transaction at the end and its
  `progress` holds only `outcome`, `checks` and result sets per label state (docs/04), so the design's "1 842 of 2 610
  rules applied", progress bar, "Stage by stage" list and "Findings so far" tallies are not built: that data does not
  exist and nothing is made up. The card shows Queued or Running with the time elapsed since the check was requested
  (`created_at`), the product with the markets checked and the checked artwork's printed languages, and copy that says
  the results are written at once. The progress bar is left out rather than drawn without a fraction (Cobalt §5:
  nothing animates). The design's note "In progress is neutral" is kept while the check is not finished; the elapsed time shows only then too (a finished job's duration is not in what the page reads). Live staged progress is a later worker task.
- **Terminal states.** Done: the job's counts as Label clear (never a bare Clear, as the report since #355), Action needed and Not assessed tiles, each with its glyph and
  name, and Open the report; when the page watched the job finish it moves on to the report by itself after 1.5 s. No
  Blocked tile: blocked is a market's registration state, which a check job does not count. Withheld (finished with
  nothing Clear or Action needed): says every result is Not assessed and nothing is Clear, naming no cause (a coverage
  gap, an unavailable model or an unreadable panel can each withhold), and links the report, where each has its reason;
  with no result set written it says so; it stays. Failed: the plain reason (P0003 no released ruleset) and Back to upload &
  scope. Stalled past the lease and an unreadable first read: "taking longer than usual" / "cannot be read", with Check
  again. The header pins the job's ruleset; the crumb follows the state. A withheld check asked again still says
  Withheld. The job's `payload.request_id` (stamped by `private.enqueue` from Run the check's `x-request-id`) tags the
  watcher's and the stalled state's Sentry events (docs/17).
- **States.** Loaded (queued, running, done, withheld, failed, stalled); loading (`loading.tsx`); error (the workspace
  error boundary for a read failure, the unreadable state for the watcher); no-permission as above.
- **Tests** (`tests/e2e/check-progress.spec.ts`): the real check from Run the check to the report (`D04.main`), each
  state over Realtime with job rows the service role writes and never queues, axe on every state, the no-dead-controls
  crawl, and the page title and the neutral note against the S-NV2-024 baseline; every state rendered in
  `src/components/checks/CheckInProgress.test.tsx`, the mapping in `src/lib/checks/inProgress.test.ts`.

### Built in T-1109: one recipe, its markets (`apps/web/src/components/mobile/Markets.tsx`, `apps/web/src/lib/products/markets.ts`)
- **S-MOB-002 One recipe, its markets** at `/w/[workspace]/products/[product]`, the product page the board's rows link
  to, in the phone's three blocks. The recipe block shows life stage, species and format, then "Four markets" counting
  the markets the person can read. The rows block groups markets by region, each group led by its region row, which is
  `app.rollup_state(product, region)` as the database answers it (BE-15). Each market row is
  `app.product_nodes.display_state` with its open actions ("1 open"). Every row shows its glyph and links to its
  verdict (S-MOB-003). The Checked block gives the latest check's date and ruleset, current or superseded, and the
  markets with no check yet, linking the label report (or Upload & scope when nothing has run). It renders at every
  width: the phone's blocks at 390 px, a bordered column from `md` up, as the verdict does.
- **Same rule as the verdict.** Clear only when the market's latest check job has checks, all clear; anything less is
  Not assessed, so tapping a row never turns Clear into something else. A roll-up better than a market it covers is a
  shape error, never shown.
- **Departures from the design, with no data or contract behind them.** The phone chrome's "1 OF 3 MARKETS" is not
  built: nothing says what it counts. The design draws no region row, yet its note says "US shows barred because Texas
  does", so region rows carry the roll-up. "BARRED" reads "Blocked", the kit's word, as on S-MOB-003. The flavour in
  the design's kicker ("chicken") is stored nowhere.
- **States.** Loaded; never checked (every market Not assessed, Upload & scope); empty (no markets: an EmptyState
  linking Upload & scope); loading (the workspace `loading.tsx`); error (the workspace error boundary); not found and no
  permission (RLS returns no product: ProductNotFound, nothing of the product shown).
- **Tests** (`tests/e2e/product-markets.spec.ts`, at 390 and 1600 px): F01.main, F01.must.1, D07.main, D07.must.1 and
  D07.must.2, every state, axe, 44 px targets, no horizontal scroll, the no-dead-controls crawl, and the Checked
  kicker against the S-MOB-002 baseline (the other parts name the design's recipe or fill the width, spec/screens.yaml
  Q2). The shaping is in `src/lib/products/markets.test.ts`.

### Built in T-1114: the label report as Fix mode (`apps/web/src/components/report/FixMode.tsx`, `apps/web/src/lib/report/fix.ts`)
- **S-FIX-001 to S-FIX-013** at `/w/[workspace]/products/[product]/report` (D-33), page content only inside the built
  rail; it replaces S-NV2-003's content. A Market switch (buttons at 1600 px, a select at 390 px) picks a market. The
  label's panels are the checks of that market's latest check job, one `app.checks` row per printed panel, so each panel
  is its own result set (D07.must.1). Each panel is drawn to scale from its `app.text_objects`. There is no rendered
  artwork image yet, so the drawing is the extracted text where it was printed: S-FIX-001's note asks for the artwork
  itself, and a founder accepted the extracted drawing for release 1.0 (30 Nov 2026, on #368). Pins sit at the finding's text object, or
  at its `bbox_mm`. Only the panels in one of the market's `ref.jurisdictions.languages` carry a state chip; the others
  read "Not a German-language panel".
- **Checklist.** Fixes first, panel by panel. A fix with no place on the artwork heads its group as "Missing from this
  panel" and outlines the panel. Then everything Not assessed, each linked to its coverage gap, or reading "No coverage
  gap recorded" with its reason code (#46 q4, reported to Sentry). Every item shows its rule_key, its citation and its
  real provenance value. A model call adds its confidence and "model abstained" (S-FIX-007); an abstention is withheld,
  so it reads Not assessed. Printed text is quoted from the panel's text object with `lang` set to the panel's language.
  The heading counts open fixes and Not assessed items, never a score. It says "before X is label clear" only when
  nothing is withheld, and reads "X is label clear" only when the engine's `label_state` is clear and nothing is open or
  withheld. Otherwise it reads a grey "X: not assessed" (S-FIX-013).
- **Copy required term (D-31).** The finding's rule version (`rule_version`, else the ruleset's member) gives its links:
  `term_key` for prescribed_wording, `detect.term_keys` for mandatory_particular. The accepted `ref.term_entries` in the
  panel's language are read for those keys, pinned to the check's ruleset first, else unpinned, as the engine reads them.
  The button appears only when exactly one wording results. Otherwise the item reads "No accepted wording · see the rule
  and citation", and Upload revision is its one primary action. Threshold and character-height rules judge printed
  text, so they offer nothing to copy. No wording is ever composed or translated.
- **Banners, one at a time.** A check job of the product queued or running: "Revision uploaded." (or "A check is
  running." on the same artwork) with View check in progress (S-FIX-008). `?job=<check job id>` opens an older result
  read-only: "A newer result exists." with Open it, and no Upload revision (S-FIX-004). A check against a ruleset other
  than the latest released one: "Re-check against …", which calls `app.request_check` and opens Check in progress (editors
  only, S-FIX-005). The re-checking banner shows only in the markets the running job checks (its payload's `node_ids`, a
  market-scoped re-check #274). The header's ruleset chip names the ruleset when every checked market shares one, and
  reads "RULESET · PER MARKET" when they differ (each pin line names its own).
- **Registration.** Each market shows "Registration: …" under its pin line, from `app.product_nodes.registration_state`,
  apart from the label: Unknown when nothing is recorded, so a label clear never reads as cleared for sale (D-33 rule 1,
  CLAUDE.md 8).
- **Not built, and why.** Retry reading (S-FIX-006): `app.retry_extraction` re-queues only a failed extract job, so it
  cannot re-read one panel of a succeeded extraction. An unreadable panel shows "Couldn’t read this panel" and Upload
  revision as its action, for release 1.0 (founder, 30 Nov 2026, on #368). Assign and Send to expert are release 1.5. Mark-as-done does not exist: pins
  clear only through a new check. Download report (PDF) opens Export, send, share (S-NV2-026), where the stored PDF
  downloads. The ruleset chip in the header still opens the product's coverage (D09, #55 q2).
- **States.** Loaded; never checked (Run check for an editor when an artwork exists, and Upload a label); loading
  (`report/loading.tsx`, S-FIX-010); error (S-FIX-011, with the response's own `x-request-id`); no permission (S-FIX-012:
  RLS returns no product; a product that does not exist reads the same, with no Request access).
- **Tests:** `src/lib/report/fix.test.ts` holds the model: D07.main, D07.must.1, D07.must.2, D08.main, D08.must.2, Copy
  required term, and every heading and banner. `tests/e2e/report.spec.ts` runs a real check through the worker for
  D07.main, D07.must.1, D07.must.2, D08.main, D08.must.1 and D08.must.2, plus never checked, no access, axe and the
  no-dead-controls crawl. `tests/e2e/support/fix.ts` reads result sets the same way at both widths, on the visible
  screen only (Next keeps the page navigated away from mounted but hidden). Baselines: the never-checked heading
  (S-FIX-009) and the no-permission heading (S-FIX-012), measured from their design files at 1600 px. The other S-FIX
  frames draw the design's demo label (its findings, pins and panels), so they are compared by content, not by pixels,
  under the founder's rule in §4 (30 Nov 2026, on #368); at 390 px (S-FIX-002) a test checks the Market select, View
  label as a dialog, 44 px targets (pins are drawn at 24 px and reach 44 px through `::before`) and no sideways scroll;
  the error state (S-FIX-011) shares the heading style but has no route-level way to fail on the local stack.
- **Seen, never silent.** Two checks of one job for the same market × panel keep the later one, and a finding with no
  stored citation shows none: neither should happen, and the page reports both to Sentry (`collapsed`, `uncited`)
  rather than masking them. Only a finding with a `rule_key` counts as uncited: a coverage withhold carries no rule and,
  by design, no citation (`engine/core.py`). A withheld finding with no gap is reported too, except a model abstention or unavailable
  model (`model_*` reason codes), which has no gap by nature (CLAUDE.md 6). A product whose only markets are outside the
  plan reads "No market in your plan has a check yet". With `?job=` on an older job, a market that job did not cover shows its latest result,
  editable; only the markets the job covered are read-only.

### Built in T-1108: Today (`apps/web/src/components/today/Today.tsx`, `apps/web/src/lib/today`)
- **S-TDY-001 to S-TDY-007 Today** at `/w/[workspace]` (D-33). It replaces Home's page content (S-NV2-001 and S-ONB-007
  stay at the route as references). The built rail stays and its Home entry is renamed Today (founder, 27 Nov 2026).
  The header shows "Today · <day>" over the workspace's name. Below it are the products, markets and printed panel
  languages, then the ranked open items beside "Label state by market". Everything is read under RLS. Today writes
  nothing: every action is a link to the screen that does it. From incident #674 (the follow-up to #661), the label
  findings are read as the board reads them: the latest jobs' checks by `job_id` first, then their findings by
  `check_id`, so the read touches only the person's own jobs' rows and never walks every workspace's findings.
- **Open items, ranked.** Each kind of item comes from one source and has one primary action:
  1. Blocked registration: `app.product_nodes.display_state = 'blocked'`, from an expired or missing registration
     (BE-14). Action: Open registration (S-NV2-020).
  2. Label findings: the `action` findings of each market's latest check job, in a market the plan holds (J04.must.1).
     Each shows its rule's citation and its real provenance. Action: Open fix (the label report, which T-1114 turns into
     Fix mode).
  3. Expiring documents: clean `app.supplier_documents` of a product that expired or expire within 60 days (H04's first
     notice), unless a later clean document of the same type and supplier replaces them, as H04's reminders decide it
     (`app.queue_expiry_reminders`). Action: Request document (Suppliers, H02);
     a viewer, who cannot request one, gets Open suppliers.
  4. Rule changes: the alert cards the person has not read, one row per recipe. Action: Re-check (Upload & scope, an
     editor's screen); a viewer gets Open alert (the alerts inbox).

  An `action` finding with no `rule_key`, or with `not_assessed` or unknown provenance, is never shown as a verdict
  (CLAUDE.md 6). The database allows one (an `authored_definition` with a `gap_id`), so it is withheld: left out of the
  list and reported to Sentry by the page with its id, never a page error (docs/18).

  At most 50 items are listed. The heading counts every item, and a line names where the rest are: open findings on the
  board's findings view, documents in Suppliers, rule changes in Alerts. Open findings that a market in the plan counts
  but that are not rows here (withheld, or past the 5,000-finding read cap) are counted in the heading and named in a
  line that links to the board, so the page never reads "Nothing open" beside a market that reads Action needed.
  Registration, document and rule-change rows are not findings and carry no provenance tag.
- **Market cards.** Every market the products target is shown, ordered by how many products are sold there. A label
  counts as "Label clear" only when its latest check job's checks are all clear (as S-MOB-003 decides it); anything less
  is Not assessed, which links to the market's coverage. Registration is counted per product ("1 of 2 registered ·
  Unknown for 1", "Blocked · 1 expired"), never one word for a whole market (CLAUDE.md 8). The panel line names the
  languages of the latest checks, or "No check yet", and a market with no check yet reads "Not assessed · no check
  yet" rather than pointing to a coverage gap. A market outside the plan (J04.must.1) reads "Not in your plan" with no
  label counts, as on the board and the report; its registration still shows (founder, 30 Nov 2026).
- **Departures from the design, with no data or contract behind them** (founder on issue 350: show only what the data
  holds):
  - The briefing slot is not drawn, and there are no time estimates (D-33, before release 1.5).
  - "Try the sample label" and "Request access" are not built (no flow).
  - The sample pack photo is not drawn (no real photo yet).
  - The design's own menu is not built.
  - "Upload a label" goes to Add a product, because a label needs a product first. It is shown only to an editor or
    above, and "See plans" only to an admin.
  - The free plan shows its tag and no allowance numbers (D-34 is accepted; T-1117 builds its plans and allowance).
  - The nothing-open sentence counts the markets where every product is label clear and names those not assessed yet.
- **States.**
  - Open items (S-TDY-001, S-TDY-005 with the free-plan tag).
  - Nothing open (S-TDY-003).
  - First time, no product (S-TDY-004).
  - Loading: the workspace `loading.tsx`.
  - Error: the workspace error boundary, with the error's digest as its reference. S-TDY-006 asks for the response's
    request id; the boundary is the shell's (T-102), so this is an open deviation of the shell, not built here.
  - No permission: the layout's NoAccess, without Request access (S-TDY-006).
  - At 390 px (S-TDY-002, S-TDY-007), the same page reflows to one column.
- **Tests:**
  - `tests/e2e/today.spec.ts`: the ranked items with their links, the market cards, the nothing-open, first-time and
    no-permission states, axe, the no-dead-controls crawl, 44 px targets and no horizontal scroll at 390 px, and the
    "Nothing open" heading against the S-TDY-003 baseline.
    Baselines are also compared for "Label state by market" (S-TDY-001), the first-time heading (S-TDY-004), the Free
    plan tag (S-TDY-005, with its own test) and the phone's "Nothing open" (S-TDY-007), each at the design's sub-pixel
    position (`fractionX`, `fractionY`: the built rail is not the design's menu, so columns start at other fractions).
    S-TDY-002's phone shows only demo counts and names, and S-TDY-006 is the shell's loading, error and NoAccess, so
    neither has a region of its own.
  - `src/lib/today/queries.test.ts`: the findings read's shape (checks by job, then findings by check id, never a
    `checks!inner` embed filtered on `checks.job_id`), the check's panel language reattached, and the read cap (#674).
  - `src/lib/today/model.test.ts`: the ranking, the latest-job and plan rules, withholding an action without a rule
    (including an `authored_definition` with none), document replacement, and the registration words.
  - `src/components/today/Today.test.tsx`: a viewer is offered read actions, never Re-check or Request document.
  - `src/components/today/Today.test.tsx`: every state rendered.

### Built in T-1116: the 1.0 public site and /verify (`apps/web/src/app/(public)/page.tsx`, `apps/web/src/components/public/site`, `apps/web/src/components/verify/VerifyScreen.tsx`)
Built from design/public/Nutrivo Site*.dc.html and Nutrivo Verify*.dc.html (S-WEB-001 to 009, D-33), with the build
notes in spec/screens.yaml and the founder's decisions of 30 Nov 2026 on issue #370 (Alex Baumann; cited here as
"decision n"). `/` replaces the S-LND-001 page; `/verify` replaces S-NV2-027's page, whose frame `/share` keeps.
- **The hero is the engine's answer (decisions 1, 2).** `nutrivo demo-snapshot` (worker/src/nutrivo_worker/demo_snapshot.py)
  runs `engine.core.evaluate_check` on the synthetic pack fixtures/synth/demo_pack.json. It checks the DE panel for
  EU-DE, SV for EU-SE and FI for EU-FI, against the latest released ruleset in the database. It writes
  apps/web/src/content/demo-snapshot.json, and the page reads that file at build time (`lib/public/demo.ts`).
  - Until G6 (T-208), every panel is **Not assessed**, with its six gap ids.
  - `worker/tests/test_demo_snapshot_pg.py` fails when the committed file differs from what the engine answers on the
    database, so the file is regenerated after every release and can never be greener than the engine.
  - The reader refuses a snapshot whose panel reads clear over a gap.
  - The snapshot holds no timing, so "Checked in [n] seconds" is left out. The caption reads "Demo data · ruleset <id>".
  - Each Not assessed chip links to its market's open gaps on `/coverage` (`publicHref`, as the app links gaps; the web
    rule that every Not assessed links to its gap). So the desktop label is a labelled group of panels, not one image
    described by its alt text, which could not hold the links.
- **What Not assessed means (decision 3)** is the snapshot's own Not assessed item: a claims one first, on an English
  panel if the pack had one. It shows its domain, the gap's description and its `gap_id`, and links to
  `/coverage?region=…&node=…#node`, the page the app links gaps to. Nothing is written by hand.
- **Sample report (decision 4).** Reference, issue date and ruleset show only when `SYNTHETIC_VERIFY_REF` is set in the
  web app's environment and `verify` answers that it is current (`lib/public/sample-report.ts`); a superseded report
  would read as current under "A report anyone can verify", so it shows no fields. Otherwise the section shows the
  explanation and Verify a report, without fields. There are no placeholders and no QR code (the report has none yet).
  One answer serves every render on a server for 60 s, so home-page traffic makes at most one `verify` call a minute per
  server and never spends the function's per-client or per-instance budget that /verify visitors use.
- **Pricing teaser (decision 5):** Free and Basic from config/pricing.ts (D-03) until D-34 is accepted (T-1117).
- **Footer (decision 6; spec/screens.yaml S-WEB-001 amended to match in #424, merged 1 Dec 2026; worker and fixture files approved as in scope with `scope-approved`):** DPA, Sub-processors (`/legal/dpa#section-05`), Privacy, Contact. Under them, the company line links to `/about#company` (Company information, below). Status and Imprint are left
  out for 1.0. /verify's Unavailable state drops the file's "Status is shown on the status page."
- **/verify copy.** The build notes and the phone file set the wording:
  - Verified: "This report is current", with the reference, issue date and ruleset, and "Lists items not assessed"
    when the function says so.
  - Superseded: "The rules behind this report have changed since it was issued." and "It was current when issued.",
    never "A newer result exists".
  - No verified report, Too many attempts, Unavailable ("Try again shortly.") and Checking.
  - Too many attempts keeps the files' "Try again in a minute" rather than the function's `Retry-After` seconds: both
    the function's and the page's limits are one-minute windows, so the wait is at most a minute, and the card is the
    design's (compared with S-WEB-007).
  - "Lists items not assessed" shows when the function says the report has Not assessed items. When it says there are
    none, the card shows nothing, as the Verified file draws it: the false case is shown by absence.
  - The help line is "The reference is printed in the footer of every page of the report."
  - An unknown reference echoes nothing in the card (I04.fail.1).
- **Departures, mapped to Cobalt (decision 7).** Colours and type are the files' own, which are Cobalt tokens
  (`#5f6570` is `--none`, set as `text-na`). The other mappings:

  | In the files | Built as |
  |---|---|
  | 4–16 px radii | Cobalt's 3 px `rounded-control` (2 px on the decorative grey bars) |
  | The hero card's drop shadow | Removed: Cobalt allows shadows on modals only |
  | The chips' own check, triangle and minus icons | The kit's state glyphs (`StateGlyph`): a state always shows Cobalt's glyph |
  | The carousel dots' `aria-current` | `aria-pressed`, as one pressed button of a group, so the no-dead-controls crawl can press each dot |
  | The phone menu button | Opens a menu of Pricing and Verify a report, which closes on Escape |
  | The header's "Check a label free" | Production's pre-launch "Join the pilot" (`START_LABEL`) |
  | 1280 px containers with 40 px padding (content-box) | `max-w-[1360px]` with `md:px-[40px]` (border-box): the same 1280 px of content |
  | 220 px hero buttons with 20 px padding (content-box) | `md:flex-[0_0_260px]` (border-box) |
  | Line height left at `normal` | `leading-[normal]` (Tailwind's `leading-normal` is 1.5) |
  | Headings with no letter spacing (/verify's card) | `tracking-normal` over the base headings' −0.03em |
  | A scrolling carousel | Focusable (`tabIndex=0`), so it scrolls from the keyboard (axe scrollable-region-focusable) |

- **Tests.**
  - `tests/e2e/public.spec.ts`: P01.must.1 and P02.must.1 on the home page, the gap link checked against the released
    coverage, S-WEB-001 regions (header, introduction, How it works), axe and the crawl at 1600 and 390 px, and the phone
    carousel and menu.
  - `tests/e2e/verify.spec.ts`: I04.main, I04.must.1, I04.must.2 and I04.fail.1 on the new layout, Too many attempts,
    the phone view, and S-WEB-003 to 007 regions.
  - Unit tests: `src/lib/public/demo.test.ts` and `verify.test.ts`, and `worker/tests/test_demo_snapshot*.py`.
  - The carousel ignores the scroll positions a dot's smooth scroll passes through, so the pressed dot never flickers
    back to the slide it left.
  - S-WEB-002 is checked for behaviour, not pixels: its baseline is seven phone frames side by side. S-WEB-008 and 009
    (unavailable, loading) are covered by the copy tests only: no test makes the function fail or hang.

### Company information (founder, 30 Nov 2026)
- The provider information an EU online service must publish (E-Commerce Directive Art. 5, as implemented in Sweden) is
  at `/about#company`: legal entity, trading name, organisation number, address, registered office, legal representative,
  VAT and the privacy and legal contact. Every public footer links to it; the home page's and /verify's footer (T-1116 `SiteFooter`), which the
  design draws with no company line, gains one link. All of it comes from `apps/web/src/lib/public/company.ts`, which the
  footers, the legal pages' contact block and invoices read. No phone number is published.
  Outgoing emails carry the same details in their footer (`worker/src/nutrivo_worker/email_templates.py` `OPERATOR`).
  The legal pages have no footer; their contact block states the details inline. /verify has the site footer (T-1116).
- Deliberate departures from the design, which still draws the old details: these regions are no longer compared with
  their baselines. The legal pages' contact block is no longer compared at all (Legal 2.0, below); /about "The company" and the footer of /faq and /about
  (`tests/e2e/public-faq.spec.ts`); the footers of /pricing and / (`tests/e2e/public.spec.ts`, where the new link moves
  the landing footer's middle line). The email footer departs from the Email Templates design the same way.

### Legal 2.0 (founder, 1 Dec 2026)
- **Decision.** Alex Baumann, 1 Dec 2026: "go live with clean versions of all [legal documents]. We will update them
  as we go." Both founders confirmed the liability cap. The texts are the founder's draft 2.0 of 1 Dec 2026, cleaned so
  that they promise nothing the product does not do today. They have **not** been reviewed by counsel; since 6 Dec 2026 that
  is no longer a launch gate (D-20, docs/21 §8), and they are updated as we go: a changed text gets a new version and date (`LEGAL_VERSION`
  in `apps/web/src/components/public/legal/types.ts`).
- **Published.** Six documents, each "Version 2.5 · 8 December 2026" (2.1: the cookie notice, privacy policy and
  sub-processor list say analytics and error monitoring store nothing on the device, D-39; the footer's Sub-processors
  links /legal/sub-processors. 2.2: the sub-processor list names each vendor's contracting entity and transfer safeguard,
  from the founder's vendor-DPA tracker of 6 Dec 2026, and DPA 6.5 and privacy 5.3 state how transfers are covered. 2.3: after the founder's Langfuse/ClickHouse DPA review of 8 Dec 2026, Langfuse is listed as ClickHouse (entity to be confirmed), hosted in the EU but not limited to it (its DPA §6.1), with the Data Privacy Framework and SCCs if it lapses, and receiving ids and metrics only; DPA 6.4 separates hosting from processing. 2.4, the same day: DPA 6.4 states Langfuse's location (hosted in the EU, Langfuse EU Cloud; processing not limited to the EU, its DPA §6.1) and what it receives. 2.5, the same day: Terms 7.1 and 8.1 state the one-recipe Free plan and Starter of D-34, applied in T-1117), in one legal nav: `/legal/terms` (Terms of
  Service), `/legal/dpa` (Data Processing Agreement with Annexes I–III), `/legal/privacy` (Privacy Policy),
  `/legal/sub-processors` (Sub-processor list, DPA Annex III), `/legal/cookies` (Cookie notice: only "What runs today")
  and `/legal/imprint` (Company information, read from `lib/public/company.ts`). The data modules sit in
  `apps/web/src/components/public/legal/`, one per document, in the design's shape; `legal.test.ts` keeps them free of
  drafting markers and checks the plan figures against `config/pricing.ts` and the company details against
  `COMPANY_INFO`.
- **Cleaned to what is true now.** Plans are those of D-03 as revised by D-34 (`config/pricing.ts`, applied in T-1117):
  the one-recipe Free plan, Starter, Basic, Standard, Advanced. No dormancy, no 30-day export
  window, no in-product assistant, photos are not read, claims are withheld, backups are kept 7 days, security reports
  go to security@nutrivo.ai. When T-1117 or any other change makes a statement untrue, change the text in the same PR.
- **Departures from the design.** The "Draft for review by Swedish counsel" banner is gone and the pages are indexed
  (no `noindex`). The nav holds six tabs where the design draws three, and every title, fact, section and contact block
  carries 2.0's words, so `tests/e2e/public-legal.spec.ts` compares only the legal header with the nav left out;
  /legal/sub-processors, /legal/cookies and /legal/imprint have no design frame, so spec/screens.yaml gives them no
  screen id (S-LGL-001 notes); they are covered by public-legal.spec.ts and legal.test.ts. A section's table may follow the clause that introduces it
  (`tableAfter`, Terms 7.1), and an empty intro or clause list draws nothing.

### Retention and closing copy (founder, 1 Dec 2026)
- Settings · Data and retention says artwork files and supplier documents are held for the life of the workspace
  (tag KEPT), matching the published DPA Annex I: no deletion job exists, so the design's "2 years after" and "6 years"
  are not shown. Workspace settings says a closed workspace "is kept rather than deleted" (no dormancy, D-41).

### Artwork file types (founder, 1 Dec 2026)
- Upload & scope (S-NV2-002) and Add a product's label card accept a PDF-compatible Illustrator `.ai`, HEIC/HEIF and
  TIFF besides PDF, PNG and JPEG (docs/06 accepted types). Copy that departs from the design: the dropzone's mono line
  reads "PDF, AI, PNG, JPEG, HEIC or TIFF · up to 50 MB"; the label card reads "A PDF or Illustrator file of the
  printed label, or a PNG, JPEG, HEIC or TIFF image."; an unsupported file reads "This is not a PDF, Illustrator, PNG,
  JPEG, HEIC or TIFF file."; a PostScript-only `.ai` reads "This Illustrator file has no PDF inside it. Save the
  Illustrator file with 'Create PDF Compatible File' on, or export a PDF."
- The `rasterised` remedy on S-NV2-025 says photos and flat images are not read yet at launch and asks for the print
  PDF with live text. None of these lines is inside a compared baseline region (the Artwork card, the rulebook head
  and the S-NV2-025 regions in upload.spec.ts and classification.spec.ts).

### Built in T-314: staging QA fixes (staging QA 17 Dec 2026, items 6 to 9)
- **Two-step setup copy** (`/auth/mfa`, `lib/auth/rules.ts` `enrolReason`, `enrolCopy`) names the real reason for
  enrolling. A signing grant and staff status say "required" (A02.fail.2, #35 Q6). A workspace admin is told two-step is
  recommended (docs/pilot-runbook.md). Anybody else chose it on /account, and the copy claims no requirement.
- **Check in progress** changes its heading with the job: Check queued, Check in progress, Check finished (also when
  withheld) and Check failed, as the design's frames are titled (`titleFor`). While results are still being read, it
  keeps Check in progress, as the rest of the screen does.
- **Panel captions** count pages from 1. `app.artwork_panels.page` holds pdfium's 0-based page index, as the worker
  writes it, so the caption adds one. The e2e seeds now write 0 for a first page, as the worker does.
- **Time zone of a check: UTC, built in T-316.** See below and docs/10 "Time".
- **Onboarding.** Step 03's heading is the design's "Your first recipe", the name the rail gives it (its recipe fields
  come with C01). Back works where there is somewhere to go back to:
  - On the check-email screen it returns to the account form, to correct the address.
  - On step 03 it shows step 02 as chosen, read-only, with the rail on step 02. The workspace and its region exist by
    then, and Continue returns to step 03.
  - Step 02 has nothing before it to change.
  - Step 03's operator fields have visible labels.
- **Public coverage.** Every row has its FULL DETAIL link, the market shown below included (marked `aria-current`), as
  the design's rows with a node do. UK and US nodes read by name. `public.coverage_snapshot` carries ids only and anon
  cannot read `ref.jurisdictions`, so `lib/jurisdictions/names.ts` copies the seed's names. A test fails if the two
  drift.
- **Public headers** (Coverage and Segment Pages, the 1.0 site, Pricing, FAQ and About, Legal) show a signed-in person an
  Account menu: Open Nutrivo (`/auth/continue`), Your account and Sign out. The public files draw only the signed-out
  header, so the page is rendered signed out and stays static. The session is read in the browser, and the menu replaces
  "Sign in" (or, where the design has no Sign in, appears at the end).
- **Board market count: kept as the design draws it.** The Board's subline counts its columns: the markets the
  workspace's products are sold in, a market outside the plan included (`markets.length` in the Board file). Settings'
  "n IN REACH" counts every market in the purchased regions, as the Workspace Settings file draws it ("27 MARKETS IN
  REACH"). They count different things by design. Making them one number would break one of the two designs, so this is
  explained on #637.
- **Classification's counter** names what it counts: "n of 5 label fields filled (species, life stage, product class,
  intended use and PARNUT status)". The facts a person states are listed too, but not counted.
- **Coverage gap rows** (S-NV2-013 table) lead with the plain sentence, as the design's gaps column reads. The gap ID
  follows it, still linking to the gap on the node page. The node page's "Named gaps on this node" keeps the ID first,
  as the Nutrivo 2.0 file draws it.

### Built in T-316: one time zone, and the T-314 review notes
- **UTC everywhere** (founder decision 19 Dec 2026; docs/10 "Time"). Check in progress was the one screen in the
  browser's zone. It now reads "Requested 09:12:04 UTC · finished 09:12:31 UTC". Fix mode's pin line, Exports and full
  export, the share panel, the brief envelope, the artwork "Received" row, the mobile verdict, a product's markets and
  the admin coverage console's "Latest fixture run" all go through `formatUtc`. Report PDFs already print UTC from the worker's frozen templates and are unchanged.
- **Onboarding step 02 as chosen** reads the workspace's `entitled_regions` and `plan` (`regionChosenLine`): "Back Rail
  covers the EU on Free.", or "… covers the EU and the UK on Standard." after a plan change. With no region it says so.
- **Back from check-email clears the form.** The account form remounts empty, so the person types the corrected address
  (and the password) again. The first address already has an unconfirmed auth user. That is harmless: it is never
  confirmed, and the new submit starts over.
- **Public AccountMenu** reports a failed session read (rejected, or answered with an error) to Sentry. The report has
  the error's name and code only, never the email. The header stays signed out, as the server drew it.

## 6 · Performance
Lighthouse budgets on the public pages (LCP under 2.5 s); a 1.5 s budget for the board with 300 recipes
(spec/nfr.yaml).

**Reads under RLS never filter on an embedded table under a limit or a range (incidents #661, #674, #707).** A
PostgREST read that embeds `other!inner(...)` and filters on `other.column` becomes a LATERAL subquery that Postgres
cannot join: with a LIMIT or a range it walks the outer table in primary-key order across every workspace, running the
RLS helpers on each row, and passes the 8 s statement_timeout as staging's data grows. Read the keys first by an indexed
column, then the rows by those keys, as the board and Today read findings (checks by `job_id`, then findings by
`check_id`) and as `recipeHasArtwork` (`src/lib/products/queries.ts`, on Upload & scope) reads whether a recipe has an
artwork: the family's products by `family_id` (`products_family`), then an artwork of any of them by `product_id`
(#707: the embed it replaces took 1.1 s on average on staging, and a new recipe with no artwork read every workspace's
artworks). `src/lib/products/queries.test.ts` pins that shape and `supabase/tests/app/99_recipe_artwork_read.test.sql`
the indexes it uses.
