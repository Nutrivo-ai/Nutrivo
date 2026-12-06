# 19 · Testing cadence: every feature is tested end to end

Every task ships its acceptance tests. Every acceptance ID in spec/acceptance.yaml is a must-pass test, and the
conformance ratchet means one that passed can never silently fail again.

## Naming tests after acceptance IDs
| Layer | Convention | Example |
|---|---|---|
| Playwright (apps/web) | ID in square brackets in the title | `test('[A01.main] sign-up creates a workspace', …)` |
| pytest (worker) | ID in the test name, dots as underscores | `def test_D04_must_1_no_rule_no_verdict():` |
| pgTAP (supabase/tests/app) | ID in square brackets at the start of the description | `select ok(…, '[A05.must.1] the last admin cannot be demoted')` |

`scripts/conformance/report.py` reads JUnit XML and TAP output, maps results to IDs, writes CONFORMANCE.md, and
fails when a baseline ID regresses (`spec/conformance-baseline.json`).

| Report | Written by | CI job |
|---|---|---|
| `reports/database.tap` | per-file pgTAP (`make db-tap`) | database |
| `reports/worker.xml` | pytest JUnit (`make test`, `make verify-fast`) | worker |
| `reports/web.xml` | Vitest JUnit (`make test`, `make verify-fast`) | web |
| `reports/e2e.xml` | Playwright JUnit (`make e2e`) | e2e |

The `conformance` job downloads every report, runs even when a job before it failed, and fails when an ID in the
baseline (the PR's own or its base's) has a failing, skipped or missing result. An ID counts as passing only when
every result for it passes. IDs that pass but are not in the baseline yet are listed in the job summary:
`make verify-task` adds the ones its run covers (database, worker, web unit); an ID only e2e proves is added by hand
in the task's PR, from that list.

## When what runs
| When | What | Where | Blocks |
|---|---|---|---|
| Before Claude Code finishes | `make verify-fast` (Stop hook) | Laptop | Finishing the session |
| Every PR and merge-queue entry | Protocol, secrets scan, lint, types, unit, pgTAP gates and app tests, contract tests, full-stack Playwright (local Supabase, worker, web, Mailpit, recorded model responses), visual comparison with the design, axe accessibility, conformance ratchet | GitHub Actions | The merge |
| Every merge to main (once `STAGING_DEPLOY_ENABLED` is set, T-010) | Deploy to staging; `@smoke` suite; Sentry and Langfuse round-trip; doctor; rollback on failure | Staging | Later deploys until fixed |
| Nightly | The full acceptance suite against staging with real models and real email; golden labels; claims evaluations; extraction benchmark; performance budgets; schema-drift diff; doctor for every environment; dependency audit | Staging | Opens issues |
| Release (tag) | Approval; production deploy; production smoke on the synthetic workspace; rollback on failure | Production | The release |
| Every 15 minutes after launch (once `SYNTHETIC_ENABLED`, T-1102) | Synthetic check of health, sign-in and verify (`scripts/synthetic/check.py`) inside the Sentry check-in `synthetic-smoke-prod` | Production | Alerts (docs/17) |

## The nightly acceptance run on staging
- `make acceptance-staging` maps staging's canonical `SUPABASE_URL` and `SUPABASE_ANON_KEY` to the `NEXT_PUBLIC_*`
  names the specs read, so every spec gated only on `haveStack()` runs there (#343). Specs that read mail back from
  Mailpit (`haveMail()`) still skip until staging has a real test inbox (a founder decision, #85).
- **Specs that write shared `ref` data are `@local-only`.** A spec that inserts reference rows as the service role
  (rules, rule diffs, horizon items, document requirements, register terms) would show them to every staging
  workspace, so it carries `@local-only` and `make acceptance-staging` leaves it out (`admin`, `alerts`, `briefs`,
  `documents`, `suppliers`).
- **A spec cannot be its own visitor on staging.** Vercel replaces the client's `x-forwarded-for` with the caller's
  address, so every request of the run is one visitor to the per-visitor limits of `/verify` and `/share`. The test
  that spends `/verify`'s budget to reach Too many attempts is `@local-only` (the limiter is proved on every PR's full
  stack); left in, it made the next public-page tests read Too many attempts for a minute (issue 450).
- **Writes are told apart from telemetry.** On staging the browser posts to PostHog and Sentry, so a test that asserts
  "no writes" ignores those (tests/e2e/support/telemetry.ts) but still counts a Sentry envelope carrying an error
  (N02.must.1, issue 450).
- **Test data accumulates on staging.** `person()` makes `@example.test` accounts and their workspaces through the
  service role every night, and the specs leave their `app` rows behind: jobs, checks, findings, reports, shares and
  audit events. Staging is not production, so that is acceptable. Insert-only rows (docs/03) can never be removed, so
  a cleanup (due before the 7-night window of docs/21 item 1 starts counting) can only delete the accounts and the
  mutable rows; the rest stays, tied to test workspaces nobody else
  sees.
- **No email to a test address leaves through SES.** A deployed worker (`mailer_for`, `EMAIL_MODE=ses`) never sends to
  a reserved domain (RFC 2606 and 6761: `.test`, `.example`, `.invalid`, `.localhost`, `example.com`, `.net`, `.org`):
  each would be a hard bounce on the SES account staging and production share (D-16). It is a rejection, recorded as
  one (`ReservedRecipientError`): a delivery lists the person in `progress.rejected` and ends `partly_sent`, a
  single-recipient email fails its job, and nothing reads as sent. So staging's nightly leaves some failed `notify`
  jobs behind by design. Mailpit, locally and in CI, still receives them.
- Test setup never writes to a hosted database: `sql()` and `readyForEmail()` refuse a `DATABASE_URL` whose host is not
  127.0.0.1 or localhost (`tests/e2e/support/sql.ts`, tested in `tests/e2e/guards.spec.ts`).

## Determinism
- **Models.** CI runs in `MODELS_MODE=replay` against recorded responses in `worker/tests/cassettes/`. The nightly run
  records against real models and opens a PR when outputs change.
  - To record by hand on dev, run `scripts/env/run.sh dev -- env MODELS_MODE=record <command>` from `worker/`.
  - Cassettes hold the model's output and token counts, never the inputs.
  - `worker/tests/cassettes/smoke/` is a real Bedrock response, recorded on 23 Oct 2026, that the suite replays.
- **Local stack in worker tests.** Worker tests on Postgres or Mailpit (`test_jobs_pg.py`, `test_sources_pg.py`,
  the fixtures runner's store) use `worker/tests/pgtest.py`: the local Supabase database with real pgmq and its
  Mailpit (`make verify-fast` starts them), or `NUTRIVO_TEST_DATABASE_URL` and `MAILPIT_URL`. Without them they skip
  locally, with a reason starting `no local ` (`connect_or_skip`, `skip_no_database`, `skip_no_service("Mailpit")`).
  The CI `worker` job starts the database and Mailpit and sets `NUTRIVO_REQUIRE_DB=1`, and `conftest.py` turns such a
  skip into a failure, so these tests never pass CI unrun.
- **Email.** Mail goes to Mailpit in the local Supabase stack; tests read it through Mailpit's API at `MAILPIT_URL`
  (`scripts/ci/e2e.sh` exports it from `supabase status`).
- **Stripe.** Test mode. Webhooks are posted to the local function signed with the test secret.
- **Data.**
  - The demo seed reproduces the design's mock data (Halden Pet Nutrition), so screens are comparable with design
    baselines. Its verdicts are all withheld until rules are accepted (supabase/seed/demo/README.md).
  - The synthetic labels provide extraction truth.
  - Golden labels are added from pilots.

## Flaky tests
A flaky test is retried once in CI. If it is still flaky, it gets the `quarantine` tag and an issue. A quarantined
acceptance test counts as failing for conformance and for launch.
