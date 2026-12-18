# 13 · Testing

| Layer | Where | Run | Owner |
|---|---|---|---|
| Database gates | supabase/tests/gates/ (44 tests) | `make gates` | People only |
| Database app tests | supabase/tests/app/ | `make gates` | Claude Code |
| Worker gates | worker/tests/gates/ | `make test` (active from `.milestone` 3) | People only |
| Worker unit and handler tests | worker/tests/ | `make test` | Claude Code |
| Rule fixtures | ref.rule_fixtures, plus the golden labels from 30 (synthetic labels never, D-32) | `nutrivo fixtures run --draft <id>` before a release, recorded for the gate; `--ruleset <id>` read only (docs/05 §The runner; JSON and JUnit for CI) | Drafted by `nutrivo fixtures draft` from each accepted version's own params and linked accepted terms, checked by the engine, then confirmed or rejected by the accepting person in /admin/rules; only confirmed fixtures count (docs/05 §Proposed and confirmed, #360) |
| Synthetic labels | fixtures/synth/ | `make fixtures` | Generator in the repository |
| Demo seed (Halden Pet Nutrition) | supabase/tests/app/fixtures/demo_halden.psql; tests in 10_demo_seed | `supabase/seed/demo/load.sh` | Claude Code |
| Golden labels | fixtures/golden/ | Release gate from 30 labels | People only |
| Claims evaluations | worker/evals/claims/ | Before any claim rule joins a ruleset | Labels by people |
| Worker database tests | worker/tests/*_pg.py via tests/pgtest.py | `make test` (local stack); required in CI | Claude Code |
| Web unit and end-to-end | apps/web | `pnpm test`, `pnpm e2e`; `make e2e` runs the full stack | Claude Code |
| Conformance report and ratchet | scripts/conformance/ (tests in test_report.py) | `make conformance`; CI's `conformance` | Claude Code |
| Load test and budgets (T-1105) | apps/web/tests/load/, scripts/load/, worker/tests/test_nfr_reliability.py | `make load PROFILE=local\|ci`; `make budgets`; staging only in nightly.yml (on Render Frankfurt once `LOAD_RUNNER=render`) | Claude Code |
| Repository scripts | scripts/env/test_*.py, scripts/doctor/test_*.py, scripts/protocol/test_*.py | `make verify-fast`; CI's `protocol` check | Claude Code |

## The 13 gates (Backend Action Register rows tagged GATE)
The register's text says seven; its data tags thirteen. All thirteen are treated as gates.
| Gate | Test |
|---|---|
| BE-02 RLS on every app table, default deny | 01_tenancy |
| BE-04 Signing grants never implied, never to externals | 01_tenancy |
| BE-05 Insert-only, including for the service key and the owner | 02_record |
| BE-06 Actor state stamped at write time | 01_tenancy |
| BE-08 Stable rule identity across versions | 02_record |
| BE-10 Coverage table with typed gaps | 03_verdict |
| BE-14 Registration state apart from label state | 03_verdict |
| BE-17 Both height measurements per text object | worker/tests/gates (milestone 3) |
| BE-21 No rule, no verdict | 03_verdict |
| BE-23 Applied, passed and withheld recorded per check | 02_record |
| BE-28 Verification with no table access | 01_tenancy |
| BE-32 The free allowance: one recipe on Free (D-34) | 04_billing |
| BE-36 Dunning that never deletes | 04_billing |
Also covered: BE-01, BE-03, BE-07, BE-15, BE-16, BE-18, BE-24, BE-29.

Proof the gates bite (8 Oct 2026): removing `private.verdict_guard` and the audit insert-only trigger made exactly
the matching three tests fail; restoring them made all 44 pass.

## Milestone gating
`@pytest.mark.milestone(n)` tests skip until `.milestone` reaches n. People bump `.milestone`; Claude Code cannot.

## Load test and the budgets of spec/nfr.yaml (T-1105)
Every budget in spec/nfr.yaml has a test that names it: `[nfr:<section>.<key>]` in a Playwright title, or
`test_nfr_<section>_<key>` in pytest and unittest. `scripts/load/test_budgets.py` (verify-fast, CI's protocol check)
fails when a budget has none.

| Budget | How it is measured | Where |
|---|---|---|
| `performance.rpc_p95_ms` | p95 of five RPCs (`rollup_state`, `live_billable_counts`, `billing_context`, `set_intended_claims`, `set_formula_lines`) under a member's session, `concurrency` in flight. The record's detail adds the p50, each RPC's p95 (`p95_by_call`), the `network_floor` and the `network_floor_under_load` (the same floor with `concurrency` requests in flight) | tests/load/1-performance |
| `performance.board_300_recipes_p95_ms` | p95 of `/w/<ws>/board`, server-rendered, for a workspace of `recipes` products in `markets_per_recipe` EU markets: the board's first page, 50 rows (since issue 311 the board pages its rows), with the stats and filters over every product. A pass does not mean 300 rows render in budget. The detail adds the p50, `vercel_regions` (from `x-vercel-id`: the edge and the region that rendered) and `web_floor` (GETs of `/api/health`, rendered per request and calling no service; sequential; it records `failed`, and its `cache` counts `x-vercel-cache`, which should never be HIT) and `tail` (`p90_ms`, `p99_ms`, `max_ms` over the answered calls, `slow`: calls over the budget, and `slow_by_quarter`: those calls by quarter of the run in start order, so cold starts show in the first quarter). It also adds `slow_calls` as for verify (issue 587): each load sends `x-request-id: board-<nnn>` (zero-padded to the 8 characters the web keeps), so a slow load can be found in Sentry and the Vercel logs. One warm-up load (`x-request-id: board-warmup`) goes first and is not a sample; `warmup_ms` is its time (#628) | tests/load/1-performance |
| `performance.search_300_recipes_p95_ms` | Withheld `not_built`: search (F02, BE-41) is after launch | tests/load/1-performance |
| `performance.extraction_10_pages_p95_s` | A ten-page artwork (the synthetic labels joined) uploaded and registered; the extract job's created_at to its terminal update | tests/load/1-performance |
| `performance.check_completion_p95_s` | `request_check` on that artwork; the check job's created_at to its terminal update | tests/load/1-performance |
| `performance.verify_endpoint_p95_ms` | p95 of the `verify` Edge Function for an issued reference, paced under its per-instance limit; 429s counted apart. One warm-up call (`x-request-id: load-warmup`) goes first and is not a sample; the pace is counted from when it has answered (#628: counted from before it, a slow warm-up left the first calls overdue and sent them all at once, `concurrency` wide), and `warmup_ms` is its time. Each call sends `x-region: eu-central-1`, as the app does (src/lib/public/region.ts), so the function runs next to the database wherever the load client is. The detail adds the p50, `edge_regions` (the `x-sb-edge-region` each answer came from), the `network_floor` and `rate_limited_latency`: a 429 takes the same path and stops before the database call, so it is the call's cost without `verify_reference`. It also adds `tail`, as for the board, and `slow_calls` (issue 580): `first_at` and `last_at` bound every call over the budget, and `slowest` lists up to ten of them with the time each started and its `x-request-id` (`load-<n>`), so a burst can be found in the staging Edge Function and Postgres logs | tests/load/1-performance |
| `performance.public_pages_lcp_s` | p95 of Largest Contentful Paint over the public pages and a verification page, each in a fresh browser context (1366 × 768, no throttling) | tests/load/1-performance |
| `availability.*_monthly_percent` | Stand-in: the load run's own success ratio per service. The monthly figure needs 30 days of the synthetic monitor (#83 Q5) | tests/load/2-operations |
| `cost.model_cost_per_check_eur_p95` | Sum of `app.model_calls.cost_eur` per check job of the run; withheld while `cost_eur` is unpriced (T-1207) | tests/load/2-operations |
| `quality.*`, `security.*` | What the repository enforces: thresholds read from nfr, no quarantine tag, conformance `--enforce`, gitleaks, the nightly audit at level high | scripts/load/test_budgets.py |
| `reliability.*` | The worker's Settings and job loop against each value; `job_visibility_timeout_s` is a strict expected failure until #83 Q1 is decided | worker/tests/test_nfr_reliability.py, scripts/load/test_budgets.py |

**Reading a latency p95.** Each sample is measured at the load client, so it is the network floor plus the endpoint's
own time. `network_floor` is the p50/p95 of sequential GETs of Auth's health endpoint (no table) from the same client
in the same run; its `edge` counts the edge location that answered (cf-ray's suffix), which shows where the client
sat, and `failed` the GETs that did not answer. `network_floor_under_load` is taken right after the RPC samples with
the same number in flight, not at the same moment. Hosted Edge Functions run in the region nearest the caller, not
the database's (Supabase, "Regional invocations"), so a client far from eu-central-1 also measures the function's hop
back to the database; `edge_regions` shows where they ran. Neither changes a status: a budget is judged on the samples
alone.

Profiles live in config/load/profiles.yaml. `local` is full size against `supabase start`, the worker and the web's
production build (scripts/load/run.sh starts them, as scripts/ci/e2e.sh does). `ci` is reduced, in ci.yml's `load`
job (not required). `staging` is full size, in nightly.yml's `staging-load`, and run.sh refuses it outside GitHub
Actions and the Render job below. Each profile names the budgets it enforces. The others are reported in reports/LOAD.md and the job summary
as met, exceeded, withheld (with a reason, never counted as met) or staging_only. A budget with no result fails every
profile.

**Where the staging load runs: Frankfurt, on Render** (founder decision in session, 6 Dec 2026). From a US GitHub
runner the network floor alone took most of the 300 ms budgets (verify p95 375 ms on staging against 15 ms locally;
floor p50 165 ms), so a budget measured the Atlantic, not Nutrivo. When the repository variable `LOAD_RUNNER` is
`render` (or the nightly's `load_runner` input says so) and `RENDER_LOAD_SERVICE_ID` names the cron job
`nutrivo-load-staging` (render.yaml, region frankfurt, plan 2c-4g), `staging-load` runs it there through
`scripts/load/render_run.py`, with the Render public API and staging's `RENDER_API_KEY`:
1. checks the service is that cron job, in Frankfurt (never a worker, never production);
2. deploys it (a cron job deploys its branch's latest commit: Render takes no commit id for one) and waits until live;
3. starts a one-off job of it, `scripts/load/render-job.sh <nonce>` (the nonce is the workflow run and attempt), which
   runs `run.sh staging` (allowed there by `LOAD_RUNNER=render` with Render's own `RENDER=true`) on the image
   `scripts/load/Dockerfile`: the official Playwright image at the lockfile's version, pinned by digest;
4. polls the job until it succeeds, fails or is cancelled (100 minutes at most; past that, or when the workflow is
   cancelled, it cancels the job);
5. reads the job's logs back and decodes the report that `render-job.sh` printed: LOAD.md, load.xml and load/*.json as
   one gzipped tar, base64 in lines of 120 characters between begin and end markers with the nonce and a SHA-256.
   Only those paths are accepted. They land in reports/ where run.sh writes them on a runner, so the artifact, the
   conformance report, the issue and the `nightly-staging` check-in are unchanged.
When the run ends without a report (any Render failure: a deploy that failed or never went live, an API refusal, the job
timing out, or its logs holding no complete report), `render_run.py` writes a reports/LOAD.md that says no budget was
measured and why: "the load did not run on Render" before the job started, "no report came back from Render" after.
A deploy that fails also prints the last 200 lines of its Render build log (`/logs` with `type=build` and the deploy's
`buildId`) in the job log, so the nightly's issue names the cause without the Render dashboard (#479). Render's lines
are printed between `::stop-commands::<random token>` and `::<token>::`, so none runs as a workflow command.
The job's variables come from a second Infisical Render sync of the staging project (docs/23 §2). Without
`LOAD_RUNNER=render` or without the service id, `staging-load` runs on the GitHub runner as before. The cron job's
own schedule (yearly) starts the image with no nonce, which does nothing. Tests: `scripts/load/test_render_run.py`,
with a stubbed Render API.

## Tenant-isolation sweep
`apps/web/tests/e2e/tenant-isolation.spec.ts` (tests titled "tenant isolation: …", `@local-only`) is the HTTP layer on
top of the pgTAP tenancy tests (`supabase/tests/gates/01_tenancy.test.sql`, `supabase/tests/app/99_security_sweep`).
It runs in CI's `e2e` job with the rest of the suite (`make e2e-ci`: `supabase start` with the Edge Functions, the
built web app), and locally with `make e2e` or, once the stack and `pnpm start` are up, with the variables of
`scripts/ci/e2e.sh` and `pnpm --dir apps/web exec playwright test tenant-isolation`. What it proves: docs/09 §Tenancy.
How it stays complete without being edited:
- **Generated lists.** `support/tenancy.ts` reads the catalogue as postgres: exposed relations and functions in the
  `[api]` schemas, the Realtime publication's tables and the buckets; the spec walks `apps/web/src/app` for route
  handlers and pages with dynamic segments. Unknown things fail loudly: a relation with no tenant column
  (`ownership()`), a tenant table with no seeded row of A, an RPC uuid parameter missing from `PARAM_TABLE`, a dynamic
  segment missing from `segment()`, and an `ALLOW` entry naming nothing exposed.
- **Seed.** People and workspaces the way the e2e suite makes them (`support/people.ts`); one row per tenant table with
  `seed()` (as postgres, modelled on the demo seed, withheld findings against the empty baseline ruleset, nothing in
  `ref`), every name carrying a random tag that the probes look for in every answer. A new tenant table needs a line
  in `seed()` or an `ALLOW` entry with its reason.
- **Allowlist.** `ALLOW` in the spec: today `app.alerts`, `app.alert_reads` and `app.mark_alerts_read`, which need a
  released `ref.rule_diffs` row that tests never write (their RLS is in pgTAP 98_diff_fanout_alerts). `KNOWN_FINDINGS`
  lists reported defects the cross-reference scan skips, each pinned by a `test.fail` that turns into an unexpected
  pass when the fix lands.
- **Controls.** Each surface checks that the same probe works for the owner (B reads its own products and page, A
  downloads its artwork and receives its own Realtime change), so an empty answer is a refusal, not a broken probe.
- **Rate limits.** The Edge Functions limit per address per minute and other specs share the address: a 429 waits out
  `Retry-After` and asks again. Locally without CI's network, `share` and `stripe-webhook` need `npm:@sentry/deno`
  in the edge runtime's Deno cache; `stripe-webhook` answers 500 misconfigured (no `STRIPE_WEBHOOK_SECRET`) before it
  reads anything, and the spec accepts 400 or 500 so long as nothing is stored.

## End-to-end tests that hold on a loaded runner (#279)
- **Axe after a state change.** Every axe helper calls `settled(page)` (apps/web/tests/e2e/support/settled.ts) first: it
  waits for the page's finite CSS transitions and animations to finish. A colour transition measured half-way reads as a
  contrast failure (the demo path's report tab, `kit-transition`, 120 ms).
- **Never race a Supabase Auth window.** Auth refuses a second email to one address within `max_frequency` (1 s locally,
  60 s hosted), counted from `confirmation_sent_at` or `recovery_sent_at`. A test that needs an address inside the window
  sets that stamp ahead with `sql()` (support/sql.ts) instead of sending an email just before the click. On staging,
  where test setup never runs SQL, `readyForEmail()` waits out the 60 s instead (docs/19).
- **Where mail is read.** Locally and in CI, from Mailpit (`MAILPIT_URL`). In the nightly staging run, from the SES test
  inbox: raw messages in S3, read and deleted by `support/mail.ts` through `support/inbox.ts`, with every test address
  at `TEST_MAIL_DOMAIN` (docs/19 §The nightly acceptance run, docs/23 §6). The MIME parsing and the matching have
  Vitest tests with a stubbed S3 client (`tests/e2e/support/inbox.test.ts`, run by `pnpm test`).
- **Assert the screen's answer, not just a wait.** Step 01's "Check your email" is asserted through `checkEmail()`, which
  fails with the problem the screen showed instead of a bare timeout.
- **Local Auth limits.** With no custom SMTP the CLI runs Auth with `GOTRUE_RATE_LIMIT_EMAIL_SENT=360000` whatever
  `[auth.rate_limit] email_sent` says, and applies no per-IP limit: neither is a cause of local or CI e2e failures.
- **Against a deployment (the nightly's `make acceptance-staging`).** Vercel overwrites `X-Forwarded-For` with the
  caller's own address, so a spec cannot be a visitor of its own there: every anonymous page of the run shares a
  per-visitor budget for each of /verify and /share. The spec that spends the /verify budget on purpose (S-WEB-007) is
  `@local-only`, so it never refuses pages in other workers; CI's full stack proves the limiter on every PR.
  Requests the page makes that are telemetry, not writes (PostHog, and Sentry envelopes with no error in them; staging
  samples every transaction), are told apart by tests/e2e/support/telemetry.ts. With `BASE_URL` set,
  playwright.config.ts waits 15 s for an assertion and 60 s for a test (5 s and 30 s locally): a server action there
  crosses from the US runner to fra1, Supabase and real SMTP before its `router.refresh()` answers (#458). A test that
  waits on the worker longer than that sets its own `test.setTimeout`, larger than every wait in it.
- **Evidence.** Every e2e job uploads `apps/web/test-results` as the `e2e-test-results` artifact: the error context
  (with the page snapshot) and trace of each failed attempt, including one that passed on its retry. The nightly's
  staging run uploads only the error contexts and screenshots as `nightly-test-results` (7 days), never `trace.zip`,
  which holds the test user's session cookies, and its doctor, schema-drift and audit steps run
  whether or not a test failed.
