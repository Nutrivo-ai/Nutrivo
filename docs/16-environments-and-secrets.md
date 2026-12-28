# 16 · Environments and secrets

| Environment | Database | Purpose | Infisical environment |
|---|---|---|---|
| local | Supabase in Docker | Development, CI, autopilot | dev (third-party test keys; Supabase keys come from `supabase status`) |
| staging | nutrivo-staging, Frankfurt | Every merge to main from T-010; demos | staging |
| production | nutrivo-prod, Frankfurt | Customers; releases by the owner's `v*` tag (docs/22 §4) | prod |

## Infisical
- **Structure.** One Infisical project per environment, each holding a single environment (`dev`, `staging` or
  `prod`): Infisical's Viewer role reads every environment of its project, so this is how an identity reads exactly one
  (docs/22 §3). `.infisical.json` holds the dev project's id. `config/secrets.yaml` lists every required name: where
  it must exist, what uses it, and which doctor check proves it. One deliberate exception: `SUPABASE_DRILL_ACCESS_TOKEN`
  is not in it or in Infisical. It is made per restore drill, scoped to the drill's copy, set as a GitHub `production`
  environment secret that only `restore-drill.yml` reads, and deleted after the drill (docs/runbooks/restore-drill.md).
- **Machine identities** (universal auth), each a Viewer of its one project and nothing else (docs/22 §3):
  - `claude-dev`: reads dev. Every person's Claude Code on the web environment holds its client id and their own
    client secret as `INFISICAL_CLIENT_ID` / `INFISICAL_CLIENT_SECRET`; the session start hook exchanges them for
    `INFISICAL_TOKEN`. On a laptop, `INFISICAL_TOKEN` in the shell does the same. It never reads staging or prod:
    `make doctor ENV=dev` fails its `infisical-scope` check if it can.
  - `github-actions-dev`, `github-actions-staging`, `github-actions-prod`: one per environment. The dev one is a
    repository secret (CI and the Claude workflows); the staging and prod ones are environment secrets on the GitHub
    environments `staging` and `production`, which only jobs on `main` or a `v*` tag can read. A pull request branch
    therefore never sees staging or production secrets, even if it edits a workflow. Each Infisical environment
    stores its own identity's client id and secret as `INFISICAL_CLIENT_ID` / `INFISICAL_CLIENT_SECRET`, which is
    where `scripts/bootstrap/github-setup.sh` copies them from. `INFISICAL_PROJECT_ID` is a repository variable (the
    dev project); the GitHub environments `staging` and `production` override it with their own project's id.
  - Infisical's secret syncs to Vercel and Render, so nothing is copied by hand. The staging project syncs to the
    Vercel project `nutrivo-staging`'s **Production** environment (deploy-staging builds with
    `vercel pull --environment=production` there, #19) and to the Render services `nutrivo-worker-staging` and `nutrivo-load-staging` (the nightly load test's cron job, docs/23 §7); the prod project to Vercel **Production** and `nutrivo-worker-prod`. The
    syncs carry the canonical names: the web build maps `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `POSTHOG_KEY`,
    `POSTHOG_HOST` and `SENTRY_DSN_WEB` onto the browser's `NEXT_PUBLIC_*` names itself (apps/web/next.config.ts).
    A staging or prod build takes `SUPABASE_URL` and `SUPABASE_ANON_KEY` even when a `NEXT_PUBLIC_SUPABASE_*` value is
    set on the Vercel project, and warns in the build log that the leftover is ignored: delete it there.
  - One secret is shared by the web server and the Edge Functions: `VISITOR_KEY_SECRET` (staging and prod, each its
    own, 32 characters or more). The sync gives it to the web server, which never maps it to a `NEXT_PUBLIC_*` name;
    `scripts/deploy/function-secrets.sh` gives it to the Supabase project. The web server signs the visitor it calls
    `verify`, `share` and `supplier-upload` for, and the functions rate-limit that visitor on its own only with a valid
    signature (docs/09 Rate limits). Dev and the local stack leave it unset: the functions then key on the caller's
    address, which the local gateway passes on.
- **Switches.** Repository variables turn deployments on at their gates: `STAGING_DEPLOY_ENABLED` (T-010, G7),
  `PRODUCTION_DEPLOY_ENABLED` (T-1101, G7) and `SYNTHETIC_ENABLED` (T-1102). Until an organisation owner sets one to `true`, the
  matching workflow does nothing. docs/22-github-and-team.md has the click path.
- **OAuth clients (D-27, T-109).** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `AZURE_OAUTH_CLIENT_ID` and
  `AZURE_OAUTH_CLIENT_SECRET` exist in dev only: `supabase/config.toml` reads them with `env(...)` when the local stack
  is started as `scripts/env/run.sh dev -- supabase start`. Without them the stack still starts (CI does), and the two
  buttons reach Supabase Auth, which answers that the provider is not configured. Staging and production keep their
  own clients in each project's Authentication → Providers settings (a founder step, like the before-user-created hook
  under Authentication → Hooks), because no workflow pushes Auth settings to hosted projects.
- **Staging test inbox (issue 85).** `TEST_MAIL_AWS_ACCESS_KEY_ID` and `TEST_MAIL_AWS_SECRET_ACCESS_KEY` exist in
  staging only: the key of the IAM user `nutrivo-staging-mail-reader`, which can list the SES receipt bucket and read
  and delete its `inbox/` objects, nothing else. The nightly `staging-acceptance` step reads the specs' emails with
  it (docs/19, docs/23 §6); the specs pass it to the S3 client explicitly, never the platform's `AWS_*` keys. Its
  settings `TEST_MAIL_BUCKET`, `TEST_MAIL_REGION` and `TEST_MAIL_DOMAIN` are not secrets and are set in nightly.yml on
  that step alone. The Infisical action loads the whole staging environment, so the other staging jobs hold the key
  as they hold every staging name, but nothing outside that step reads mail.
- **Existing names.** Names you already use can map to the canonical ones in `config/secret-aliases.env`
  (names only, never values): one `CANONICAL=EXISTING` per line, `#` comments allowed. `scripts/env/aliases.py` reads
  it for the run wrapper, `make env-check` and CI alike; a line that is not two upper-case names stops them with its
  line number, never its text.

## Rules
- Run anything that needs secrets through `scripts/env/run.sh <env> -- <command>`. Secrets exist only in that
  process.
- Never print, echo, log or commit a secret, and never write .env files. Never run `infisical export`,
  `infisical secrets` or `printenv`; Claude Code is denied them.
- The deny list in `.claude/settings.json` is a convenience, not a boundary: a command can wrap a denied one and get
  past it. The boundaries are what each Infisical identity can read (docs/22 §3) and the `main` ruleset (docs/22 §2).
- `make env-check ENV=<env>` lists names present and missing, never values.
- `make doctor ENV=<env>` proves each service works with the stored keys. Its read-only checks of the 23 Oct
  decisions (T-014) also run under `--readonly` in prod:

  | Check | Proves | Required in |
  |---|---|---|
  | `bedrock-profiles` | `AWS_REGION` and every Region each `BEDROCK_MODEL_*` profile lists (`GetInferenceProfile`) are among the six of D-02; an in-Region `anthropic.*` id counts as `AWS_REGION`. In staging and prod every `BEDROCK_MODEL_*` must be an `eu.` profile | dev, staging, prod |
  | `bedrock-retention` | Bedrock data retention (`GetAccountDataRetention`) is `none` in each of those Regions (D-11). It only reads; a founder sets the mode | staging, prod (a warning in dev) |
  | `bedrock-quota` | Each configured `eu.` model's EU cross-Region tokens-per-minute quota (Service Quotas, `AWS_REGION`) is found and above 0; in-Region ids are not checked. Matched by name, so confirm on the first run that it lists the expected quotas (docs/07) | none: a warning in every env |
  | `supabase-grants` | Over `DATABASE_URL` in a read-only transaction: no INSERT, UPDATE, DELETE or TRUNCATE for anon or authenticated on any table or view in `app` or `ref`, none through default privileges on new tables, and no `pgmq_public` schema (D-26) | staging, prod |
  | `anthropic` | In staging and prod, `ANTHROPIC_API_KEY` and every `ANTHROPIC_MODEL_*` are unset (D-11); in dev, the key is valid | staging, prod |

  The AWS identities need `bedrock:GetInferenceProfile` and `bedrock:GetAccountDataRetention` for these, and
  `servicequotas:ListServiceQuotas` (read only) for `bedrock-quota`; without it that check warns and names the permission
  and the IAM user or role to give it to (from `sts:GetCallerIdentity`, which needs no permission; never the account id).
- The worker refuses to start (exit 2) when `NUTRIVO_ENV` is staging or prod and `ANTHROPIC_API_KEY` or any
  `ANTHROPIC_MODEL_*` is set (D-11). The error names the variable, never its value.
- Stripe keys are test mode in dev and staging, and live only in prod after gate G8.
- Search engines (T-315): staging, CI, dev and Vercel preview builds send `X-Robots-Tag: noindex, nofollow` on every
  response, static assets included, and answer `/robots.txt` with `User-agent: *` / `Disallow: /`
  (`apps/web/src/lib/indexing.ts`, wired in `next.config.ts`). Production sends no such header and still has no
  `/robots.txt` (404). The decision is made when `next.config.ts` runs, i.e. at build time, and is inlined as
  `NUTRIVO_BUILD_INDEXABLE` for `/api/robots`, which runs per request where Vercel's runtime has no `NUTRIVO_ENV`. It
  reads two variables:
  - `NUTRIVO_ENV` set to anything but `prod` hides the build. `scripts/deploy/vercel.sh` exports it as the deploy target
    (`staging` or `prod`) before `vercel build`, like `function-secrets.sh`; it is not an Infisical secret
    (`config/secrets.yaml`). `scripts/ci/e2e.sh` sets `ci`. Unset hides nothing, so a production build that lost it
    can never de-index itself.
  - `VERCEL_ENV=preview` hides the Git-connected previews Vercel builds of the `nutrivo` project. The deploy jobs only
    make `--prod` deploys, where it is `production`. Staging is never recognised by `VERCEL_ENV` or its hostname: it is
    its own project's Production deploy (#19).

  Tests: unit tests for prod, staging, preview and unset; `tests/e2e/indexing.spec.ts` on the CI build and nightly on
  staging; its `@smoke` test after every deploy (`make smoke ENV=staging|prod` passes `SMOKE_ENV`) checks that staging
  is hidden and production is not; `scripts/deploy/test_deploy.py` checks that `vercel build` sees the target.
- Email (D-16): the worker sends through SES in eu-central-1 only when `NUTRIVO_ENV` is staging or prod, and through
  the local stack's Mailpit (`MAILPIT_URL`, default `http://127.0.0.1:54324`) everywhere else. `EMAIL_MODE` may only
  confirm that pairing: the worker refuses to start on any other. SES needs `SES_FROM_ADDRESS` and the platform's AWS
  credentials; links use `APP_BASE_URL` (https in staging and prod). A missing one fails the `notify` jobs, visibly,
  rather than the worker.
- Rotate keys quarterly or on any suspicion, then run the doctor.
