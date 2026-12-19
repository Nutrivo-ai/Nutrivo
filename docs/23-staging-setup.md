# 23 · Setting up staging (gate G7, T-010)

A founder's checklist. Do the steps in order; the staging pipeline (docs/22 §4) does the rest. On 10 Nov 2026, the dev
doctor was green, and Infisical answered 404 for both the staging and prod projects, so staging starts from nothing.
Every name below is canonical (`config/secrets.yaml`). If you already use another name, map it in
`config/secret-aliases.env` instead of renaming it.

## 1. Accounts that must work first
- **Vercel:** preview deploys reported "Account is blocked" on 3 Nov. Clear that first (billing or account status).
- **AWS:** add `bedrock:GetInferenceProfile` and `bedrock:GetAccountDataRetention` (both read only) to the IAM
  policy of the identity whose keys go into staging. The doctor's `bedrock-retention` check needs them. Then set
  Bedrock data retention to **none** in each EU Region (D-11). The staging worker's identity is the IAM user
  `nutrivo-staging-worker`; since 9 Dec 2026 its policy also has the statement `ServiceQuotasReadOnly`
  (`servicequotas:ListServiceQuotas`, resource `*`) for `bedrock-quota` (founder; doctor runs #17 and #18 green).

## 2. Create the resources
| Service | Create | Notes |
|---|---|---|
| Supabase | Project `nutrivo-staging`, region eu-central-1 (Frankfurt) | Keep the database password; it is `SUPABASE_DB_PASSWORD` |
| Infisical | Project `nutrivo-staging`, with one environment, slug `staging` | docs/22 §3: one project per environment |
| Infisical | Machine identity `github-actions-staging` (organisation role No Access), added to that project as **Viewer** | Universal Auth: copy the client ID, and add a client secret (shown once) |
| SES (eu-central-1) | Verify the sending domain; request production access | Until then, SES sends only to verified addresses |
| Sentry, Langfuse, PostHog | Use the existing EU projects, or a staging copy | All must be EU-hosted, or the strict doctor fails |
| Render | A worker service in Frankfurt (the pipeline deploys to it) | Its service ID becomes `RENDER_WORKER_SERVICE_ID` |
| Render | The cron job `nutrivo-load-staging` in Frankfurt, plan 2c-4g (render.yaml), for the nightly load test (§7) | Its ID (`crn-…`) becomes the repository variable `RENDER_LOAD_SERVICE_ID` |
| Vercel | Project `nutrivo-staging` (team Nutrivoai), fra1, Root Directory `apps/web`, no Git connection (#19); `staging.nutrivo.ai` on its Production | Its ID becomes `VERCEL_PROJECT_ID`; the staging Infisical sync targets its Production environment |

## 3. Secrets into Infisical (project `nutrivo-staging`, environment `staging`, folder `/`)
| Name | Where the value comes from |
|---|---|
| `SUPABASE_URL` | Supabase → Project Settings → API → Project URL |
| `SUPABASE_ANON_KEY` | Supabase → Project Settings → API keys → anon (public) |
| `SUPABASE_SERVICE_ROLE_KEY` | Same page → service_role (secret) |
| `SUPABASE_PROJECT_REF` | The project's ID, the subdomain in the project URL |
| `SUPABASE_DB_PASSWORD` | Set when you created the project (reset it under Database settings if lost) |
| `SUPABASE_ACCESS_TOKEN` | supabase.com → Account → Access Tokens → new token |
| `DATABASE_URL` | Supabase → Connect → connection string (session pooler) with the password filled in |
| `AWS_REGION` | `eu-central-1` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | IAM user or role keys with Bedrock invoke, the two read permissions in §1, and SES send |
| `BEDROCK_MODEL_JUDGEMENT`, `BEDROCK_MODEL_TRIAGE`, `BEDROCK_MODEL_EXTRACTION` | The same EU inference-profile IDs as dev (the dev doctor proves they answer). Switch to the `eu.anthropic.claude-*-5-5` profiles once AWS grants access (T-014) |
| `SES_FROM_ADDRESS` | An address on the verified domain, for example `noreply@<domain>` |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY` | Stripe **test mode** → Developers → API keys (live keys only in prod, at G8) |
| `STRIPE_WEBHOOK_SECRET` | Stripe test mode → Webhooks → add an endpoint for the staging `stripe-webhook` function → signing secret. Send the payment, subscription and invoice events docs/08 lists, plus `invoice.voided` and `invoice.marked_uncollectible` (T-704). Turn Smart Retries off under Billing settings |
| `VISITOR_KEY_SECRET` | A long random value (`openssl rand -hex 32`), staging's own. The web signs the visitor it calls `verify`, `share` and `supplier-upload` for with it, and the functions give each signed visitor their own rate limit (docs/09); `scripts/deploy/function-secrets.sh` refuses a missing or shorter-than-32 value |
| `SENTRY_DSN_WEB`, `SENTRY_DSN_WORKER` | Sentry → each project → Settings → Client Keys (DSN) |
| `SENTRY_AUTH_TOKEN`, `SENTRY_ORG`, `SENTRY_PROJECT_WEB`, `SENTRY_PROJECT_WORKER` | Sentry → Settings → Auth Tokens; the organisation and project slugs |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Langfuse → project → Settings → API keys; base URL `https://cloud.langfuse.com` (EU) |
| `LANGFUSE_SAMPLE_RATE` | Optional, not a secret, staging only: `0.1` (set 6 Dec 2026). Thins the job loop's traces on Langfuse's free plan; content operations keep every trace (docs/17) |
| `POSTHOG_KEY`, `POSTHOG_HOST` | PostHog EU → Project settings → project API key; host `https://eu.i.posthog.com` |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | Vercel → Account → Tokens; the team ID and the project ID (Project → Settings → General) |
| `RENDER_API_KEY`, `RENDER_WORKER_SERVICE_ID` | Render → Account → API Keys; the worker service's ID (`srv-…`) |
| `APP_BASE_URL` | The staging web URL, https |
| `STAGING_DOMAIN` | Optional: a custom domain for staging |
| `SYNTHETIC_USER_EMAIL`, `SYNTHETIC_USER_PASSWORD` | A test account for the smoke tests, on a business domain (free mail is refused, D-27) |
| `TEST_MAIL_AWS_ACCESS_KEY_ID`, `TEST_MAIL_AWS_SECRET_ACCESS_KEY` | The access key of the IAM user `nutrivo-staging-mail-reader` (§6). Read by the nightly acceptance run only |
| `INFISICAL_CLIENT_ID`, `INFISICAL_CLIENT_SECRET` | The `github-actions-staging` identity's credentials, stored in its own project (docs/16) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL_*` | **Leave unset.** The worker refuses to start in staging when they are set (D-11) |

Sign-in providers are not Infisical secrets. In the staging Supabase project, under Authentication → Providers, add
Google and Microsoft (organizations tenant) with their own OAuth apps. Under Authentication → Hooks, enable "Before
User Created" (D-27, T-109).

## 4. GitHub
1. Settings → Environments → **staging**: deployment branches = `main` only. Add the environment secrets
   `INFISICAL_CLIENT_ID` and `INFISICAL_CLIENT_SECRET` (`github-actions-staging`), and the environment variable
   `INFISICAL_PROJECT_ID` (the staging project's ID).
2. Actions → **doctor** → Run workflow with `staging` and `all` ticked, `strict` not ticked. Every name must be present.
   Only `postgres`, `supabase-grants` and `app` may skip before the first deploy.
3. Settings → Variables → set **`STAGING_DEPLOY_ENABLED`** = `true`. Run **deploy-staging** once by hand.
4. Run **doctor** again with `all` and `strict` ticked. Link that run on T-010's issue.

## 5. Then, for gate G6
- Give Alex Retzlik's staging user staff access: Actions → **staff-access** → Run workflow with `grant` and his
  email, first with `dry_run` ticked, then unticked (docs/12 §Staff access). Never by SQL in the SQL Editor. He enrols
  an authenticator app at first sign-in to /admin.
- Tell a Claude session that staging is up. It fills the review queue (EUR-Lex fetch, importers, K01/K02 against
  staging; docs/12). Alex then works the queue (T-208).

## 6. The test inbox (issue 85, set up 1 Dec 2026)
The nightly acceptance run reads the emails its specs follow (sign-in and reset links, invitations, shared reports)
from a real inbox (docs/19). Names only; no key is kept here.

| Resource | Name |
|---|---|
| AWS account, Region | Nutrivo's AWS account (the same one SES sends from), eu-west-1: SES receives mail in eu-west-1; staging sends from eu-central-1 |
| SES receiving domain | `test-mail.nutrivo.ai`: domain verified, MX record to SES inbound in eu-west-1; every address is accepted |
| SES receipt rule set (active) | `nutrivo-staging-test-mail`: stores each message, raw MIME, in the bucket below under `inbox/`. Spam and virus scanning is on (founder, 1 Dec 2026), so SES adds `X-SES-Spam-Verdict` and `X-SES-Virus-Verdict`; the specs read only mail with both `PASS`, and turning scanning off would make every mail spec time out |
| S3 bucket | `nutrivo-staging-test-mail`, objects under `inbox/` expire after 1 day |
| IAM user | `nutrivo-staging-mail-reader`: `s3:ListBucket` on the bucket, `s3:GetObject` and `s3:DeleteObject` on `inbox/*` |
| Infisical (staging) | `TEST_MAIL_AWS_ACCESS_KEY_ID`, `TEST_MAIL_AWS_SECRET_ACCESS_KEY`: that user's key (§3) |
| nightly.yml | `TEST_MAIL_BUCKET`, `TEST_MAIL_REGION`, `TEST_MAIL_DOMAIN` on the `staging-acceptance` step: not secrets |

`test-mail.nutrivo.ai` is a business domain for D-27's hook, so the specs' accounts are created there. Hosted Supabase
Auth keeps its 60 s per-address email window; the specs wait it out (docs/13).

**Who sends the mail.** Invitations and shared reports are sent by the worker through SES. Confirmation, magic-link and
recovery mail is sent by **Supabase Auth**, which on staging and prod uses SES as custom SMTP (founder, 25–26 Nov 2026,
issue 365). Supabase's built-in mailer would deliver only to the project team, so custom SMTP is what makes the A01,
A02, A07 and password-reset specs possible on staging.

**Staging's Auth email limit differs from config.toml on purpose.** `supabase/config.toml` sets `[auth.rate_limit]
email_sent = 2` an hour (local), and docs/24 asks the hosted projects to match it. One nightly run sends about 20 Auth
emails (signups, magic links, resets and the A01.fail.1 sends), so **staging** sets "Rate limit for sending emails" to
**100 an hour** (dashboard: Authentication → Rate Limits). Production keeps the docs/24 value. If staging's SES account
is still in the SES sandbox, `test-mail.nutrivo.ai` must also be a verified identity in eu-central-1, the sending
region.

## 7. The nightly load test from Frankfurt (founder decision in session, 6 Dec 2026)
From a US GitHub runner the network floor alone used most of the 300 ms budgets (verify p95 375 ms on staging against
15 ms locally; floor p50 165 ms), so `staging-load` runs in Render's Frankfurt region instead (docs/13 §Load test). Until
the last step below is done, it keeps running on GitHub.

1. **Render → New → Cron Job**, by hand: the workspace has no Blueprint instance (the two workers were created by
   hand), and a new Blueprint from render.yaml would also claim both workers, prod included. Repository
   Nutrivo-ai/Nutrivo, branch `main`, name `nutrivo-load-staging`, Docker, Dockerfile `./scripts/load/Dockerfile`,
   context `.`, no start command (the image's CMD), Frankfurt, plan `2c-4g`, schedule `0 3 1 1 *`, auto-deploy off,
   variables `NUTRIVO_ENV=staging` and `LOAD_RUNNER=render`. Keep it equal to its render.yaml entry. Done 6 Dec 2026.
2. **Infisical → project `nutrivo-staging` → Integrations → Secret Syncs:** add a Render sync from environment
   `staging`, path `/`, scope Service, service `nutrivo-load-staging`, with the same options as the sync to
   `nutrivo-worker-staging` except the initial behaviour: overwrite, with deletion protection on, so `NUTRIVO_ENV` and
   `LOAD_RUNNER` stay on Render and are not imported into Infisical staging (from there they would reach the worker and
   Vercel). The job reads `APP_BASE_URL`, `SUPABASE_URL`,
   `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` and `VISITOR_KEY_SECRET` (the same names the GitHub job gets).
   Never sync the prod project to it.
3. **GitHub → Settings → Secrets and variables → Actions → Variables:** `RENDER_LOAD_SERVICE_ID` = the cron job's
   ID (`crn-…`, on its Settings page; an ID, not a secret), then `LOAD_RUNNER` = `render`.
4. **Actions → nightly → Run workflow** (optional, `load_runner` = `render`) to see one run end to end before the
   schedule does. To go back to GitHub, set `LOAD_RUNNER` to anything else or run with `load_runner` = `github`.

`staging-load` deploys the cron job's latest `main` commit, starts a one-off job of it with `RENDER_API_KEY` (§3), and
reads the report back from the job's logs: no new secret, bucket or vendor. When its image fails to build, the last 200
lines of the build log are printed in the `staging-load` job log and LOAD.md says "Not measured"; the full log is in
Render → `nutrivo-load-staging` → Events → the failed deploy (#479). A build that fails in seconds is most likely a
setting of the hand-made service that differs from step 1 (Dockerfile path, context, branch).
