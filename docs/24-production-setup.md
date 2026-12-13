# 24 · Setting up production (gate G7, T-1101)

A founder's checklist, the production twin of docs/23 (staging). Do the steps in order; `release-production` does the
rest. Production is built from what staging already proved, with three differences: deploys come only from a `v*`
tag that a repository admin creates on a commit already on `main`; the database has point-in-time recovery (PITR) and
a restore drill before any customer data; and Stripe runs in live mode only after gate G8 (T-705).
Every name below is canonical (`config/secrets.yaml`). Doors stay closed until §7.

## 1. Accounts that must work first
- **Supabase:** the production project `nutrivo-prod` (ref `remlouoeznyoyfxxhbyx`, eu-central-1, created 25 Nov 2026)
  on a paid plan with physical backups, because PITR needs both (docs/runbooks/restore-drill.md). The organisation's
  only other project is `nutrivo-staging` (eu-central-1). An early unused project "Nutrivo.ai" in eu-west-1, whose ref
  this line once named by mistake (issue 365), never held customer data and was deleted on 6 Dec 2026 (founder).
- **AWS:** the production IAM identity, the IAM user `nutrivo-prod-worker`, has Bedrock invoke on the EU inference
  profiles, `bedrock:GetInferenceProfile` and `bedrock:GetAccountDataRetention` (read only), SES send and, since
  9 Dec 2026, the statement `ServiceQuotasReadOnly` (`servicequotas:ListServiceQuotas`, resource `*`) for
  `bedrock-quota` (founder; doctor runs #17 and #18 green). Bedrock data retention is **none** in every EU
  Region (D-11). SES has **production access** for the sending domain; in the sandbox it only sends to verified
  addresses, so invitations and reports would not reach customers.
- **Vercel:** production deploys to the existing project `nutrivo` (team Nutrivoai). Staging has its own project,
  `nutrivo-staging` (#19, docs/22 §4), so nothing on `nutrivo` is shared with staging any more.
- **Render:** a worker service `nutrivo-worker-prod` in Frankfurt (`render.yaml`).

## 2. Create the resources
| Service | Create | Notes |
|---|---|---|
| Supabase | Settings on `nutrivo-prod` (§4) | Keep the database password: it is `SUPABASE_DB_PASSWORD` |
| Infisical | Project `nutrivo-prod`, one environment, slug `prod` | One project per environment (docs/22 §3) |
| Infisical | Machine identity `github-actions-prod` (organisation role No Access), added to that project as **Viewer** | Universal Auth: copy the client ID and a client secret (shown once) |
| Infisical | Secret syncs: Vercel project **`nutrivo`**, environment **Production**; Render service `nutrivo-worker-prod` | The build pulls Production (`scripts/deploy/vercel.sh prod`); no copying by hand |
| Sentry, Langfuse, PostHog | The EU projects, or production copies | EU-hosted, or the doctor fails |
| Render | `nutrivo-worker-prod`, Frankfurt | Its ID is `RENDER_WORKER_SERVICE_ID` |
| Vercel | Nothing new: project `nutrivo` | Its ID is `VERCEL_PROJECT_ID`. The deploy refuses unless that ID names `nutrivo` (scripts/deploy/vercel-cli.sh) |

## 3. Secrets into Infisical (project `nutrivo-prod`, environment `prod`, folder `/`)
The same names and sources as staging (docs/23 §3), from the production accounts, with these differences:

| Name | Production |
|---|---|
| `SUPABASE_*`, `DATABASE_URL` | From `nutrivo-prod` (Project Settings → API; Connect → session pooler) |
| `VERCEL_PROJECT_ID` | The **`nutrivo`** project's ID, never `nutrivo-staging`'s |
| `RENDER_WORKER_SERVICE_ID` | `nutrivo-worker-prod`'s `srv-…` |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET` | **Test mode until G8.** At G8 (T-705) a founder swaps in the live keys and the live webhook's signing secret, with Smart Retries off and the events docs/08 lists |
| `SENTRY_DSN_FUNCTIONS` | The production `stripe-webhook` function's DSN (staging has its own) |
| `VISITOR_KEY_SECRET` | A long random value (`openssl rand -hex 32`), its own for production, never staging's. The Infisical sync gives it to the web on Vercel and `scripts/deploy/function-secrets.sh` to the Supabase project, so `verify`, `share` and `supplier-upload` give each visitor of the web their own rate limit (docs/09); without it the release stops at the functions' secrets. Rotate by changing it in Infisical and releasing: for the minutes between the functions' and the web's update, visitors share the web server's limit |
| `APP_BASE_URL` | The production web URL, https |
| `SYNTHETIC_USER_EMAIL`, `SYNTHETIC_USER_PASSWORD` | A synthetic account on a business domain (D-27) |
| `SYNTHETIC_VERIFY_REF` | Optional: a report of the synthetic workspace, once one exists (scripts/synthetic/check.py). Set in Vercel's production environment too, the home page's sample report shows its reference, issue date and ruleset once `verify` answers for it (T-1116); unset, it shows none |
| `SYNTHETIC_BYPASS_TOKEN` | A long random value (`openssl rand -hex 32`) for the Vercel rule "synthetic bypass" while production is closed (§6) |
| `INFISICAL_CLIENT_ID`, `INFISICAL_CLIENT_SECRET` | The `github-actions-prod` identity's |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL_*` | **Leave unset.** The worker refuses to start in prod when they are set (D-11) |

Then `make env-check ENV=prod ALL=1` is the T-1101 check. Only a GitHub Actions run can read prod (CLAUDE.md 11), so
run it through the `doctor` workflow (§5).

## 4. Supabase production settings
- **Auth → Providers:** Google and Microsoft (organizations tenant) with the production OAuth apps; email confirmation
  on. The Before User Created hook (D-27, T-109) is below.
- **Auth → URL configuration:** the site URL and redirect URLs are the production web URL only.
- **Auth → Rate limits:** the values in `supabase/config.toml` (`[auth.rate_limit]`, T-1103).
- **API** (now Integrations → Data API → Settings): exposed schemas `app`, `ref` and `public` only;
  "Automatically expose new tables" **off**; no `pgmq_public` (D-26), and no `graphql_public`, which a new project
  exposes by default (the app uses REST only). Set this **before the first release**: the release's doctor reads `ref`
  through the API and fails without it, so the release rolls back (v0.1.0, 28 Nov 2026, #389). What the doctor proves:
  its `supabase` check that `ref` answers through the API (406 when it is not exposed), and its `supabase-grants` check
  that `anon` and `authenticated` have no table writes in `app` or `ref` and that `pgmq_public` does not exist. No check
  reads the exposed-schema list itself, so that `graphql_public` stays off is this list's to keep.
- **Auth → Hooks:** the Before User Created hook is a dashboard setting, not a migration: the release creates the
  function `private.before_user_created_hook`, but Supabase calls it only once the hook is set (Hooks → Before User
  Created → Postgres → schema `private`, that function). Set it right after the first release, before any sign-up.
- **Add-ons → Point in time recovery:** on, with a retention (docs/runbooks/restore-drill.md, "Before the first drill").

## 5. GitHub
1. Settings → Environments → **production**: the secrets `INFISICAL_CLIENT_ID` and `INFISICAL_CLIENT_SECRET`
   (`github-actions-prod`) and the variable `INFISICAL_PROJECT_ID` (the prod project's ID). Tags `v*` only are
   created by repository admins (`.github/rulesets/release-tags.json`). `SUPABASE_DRILL_ACCESS_TOKEN` is set here
   only per drill and deleted after it (docs/runbooks/restore-drill.md), never in Infisical.
2. Actions → **doctor** → Run workflow with `prod` and `all` ticked, `strict` not ticked. It runs read-only for prod.
   Every name must be present; only the checks that need a first deploy may skip.
3. Settings → Variables → **`PRODUCTION_DEPLOY_ENABLED`** = `true`.
4. Create the first tag on a commit already on `main` (for example `v0.1.0`): GitHub → Releases → Draft a new release
   → new tag on `main`. `release-production` pushes the migrations, sets the functions' secrets, deploys the
   functions, the worker and the web (to `nutrivo`, as production, then promotes), runs `make smoke ENV=prod`, then
   the doctor. A failure rolls back what went live (never the database) and opens a "Production release … rolled
   back" issue (docs/runbooks/rollback.md).
   - The release's doctor runs **with** its write checks (Sentry, Langfuse, PostHog and Bedrock round-trips), so a
     release proves production data reaches them (docs/21, item 5). #10 (ENV-13) asked for `--readonly` here; a founder
     decides which holds (raised on #79).
5. Run **doctor** again with `prod`, `all` and `strict`. Link that run on T-1101's issue.

## 6. Before any customer data (G7)
1. **Restore drill:** the first one, by docs/runbooks/restore-drill.md. Its Sentry cron monitor `restore-drill-prod`
   then expects one a month.
2. **Synthetic monitoring:** before launch the firewall's "pre-launch: app closed" rule (§7) sends `/sign-in` to the
   pilot page, so the check needs its own way through first:
   1. Generate a long random value (for example `openssl rand -hex 32`) and store it in Infisical prod as
      `SYNTHETIC_BYPASS_TOKEN`. `scripts/synthetic/check.py` sends it in the `x-nutrivo-synthetic` header to the
      app's own paths only (`/api/health`, `/sign-in`), never to Supabase, and never prints it.
   2. Vercel → `nutrivo` → Firewall → a custom rule named "synthetic bypass", placed **above** the pre-launch rules:
      if request header `x-nutrivo-synthetic` equals that value **and** the request path is `/sign-in` or
      `/api/health`, then **Bypass**. Publish. Keep it to those two paths: Bypass skips every later rule, rate limits
      and managed rulesets included, for whoever holds the header.
   3. Actions → `synthetic` → Run workflow: all three paths must be ok.
   4. Then Settings → Variables → `SYNTHETIC_ENABLED` = `true`. `synthetic.yml` checks production every 15 minutes
      inside the Sentry monitor `synthetic-smoke-prod` (T-1102). docs/21 item 4 asks for 7 green days.

   Rotating the value means changing it in Infisical and in the rule together. The rule is removed at launch (§7).
3. **Alerts reach named people:** each Sentry monitor and alert rule notifies a named founder (docs/17).

## 7. Opening the doors (at launch, after G6, G8 and G9)
These are deliberately not done at G7; production stays closed to strangers until the founders launch.
- Vercel → `nutrivo` → Firewall: remove the rules "pre-launch: pilot form" and "pre-launch: app closed", and the
  rule "synthetic bypass" (§6), which would otherwise exempt its header from the rate limits; then remove
  `SYNTHETIC_BYPASS_TOKEN` from Infisical prod.
- Vercel → `nutrivo` → Domains: add `app.nutrivo.ai` back, if the app is served there.
- Infisical prod: `NEXT_PUBLIC_SIGNUPS_OPEN` = `true`, so the site's buttons read "Check a label free" instead of
  "Join the pilot" (apps/web/src/lib/public/links.ts); then a release, because it is read at build time.
- Invite the pilot list (the "Nutrivo pilot list" sheet).
