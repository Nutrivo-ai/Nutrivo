# 22 · GitHub, the team and Claude Code on the web

What a founder sets up once so that two founders and their Claude Code sessions build Nutrivo together under the
protocol in docs/15. Claude Code cannot change repository settings, invite people or create accounts; everything
below is a person's job. Steps are in order. The repository is `nutrivo-ai/Nutrivo`, private, in the `nutrivo-ai`
organisation on the GitHub Team plan. It moved there from `ar835/Nutrivo`; GitHub redirects the old address, but
every clone should run `git remote set-url origin https://github.com/nutrivo-ai/Nutrivo.git`, and no one may create a
repository named Nutrivo under `ar835` again (that ends the redirect).

## 1 · Organisation and people
1. **Plan.** GitHub Team enforces rulesets, code-owner review, environments and environment secrets on a private
   repository, and the rest of this page assumes it. It does not offer required reviewers or wait timers on
   environments of a private repository, or the Evaluate mode of rulesets (Enterprise); nothing here needs them.
2. **Both founders are organisation owners**: github.com/orgs/nutrivo-ai/people → Invite member → `abnutrivo` → Role in
   the organization: Owner → Send invitation (it expires after 7 days). Owners change settings, rulesets and apps and
   create `v*` release tags; GitHub recommends at least two. If `abnutrivo` accepted a repository invitation before the
   move, they are an outside collaborator instead: People → Outside collaborators → ⋯ → Invite to organization. Base
   permissions (organisation Settings → Member privileges) can stay at Read or No permission.
3. **Code owners**: `.github/CODEOWNERS` names `@ar835 @abnutrivo` on every line. The `main` ruleset no longer
   requires code-owner review (D-23), but the protocol check reads the `*` line to know whose `scope-approved` and
   `human-approved` labels count, so keep it. Each needs write access, which an owner has; GitHub flags an entry until
   then. A visible `founders` team with write access (`@nutrivo-ai/founders`) can replace the two names later.
4. **Claude GitHub App**: github.com/apps/claude/installations/new → `nutrivo-ai` → Only select repositories →
   `Nutrivo` (later: organisation Settings → GitHub Apps → Claude → Configure). Each founder connects GitHub in
   claude.ai (Settings → Connectors), and sessions choose `nutrivo-ai/Nutrivo`.
5. **Actions policy**: organisation Settings → Actions → General. Allow all actions and reusable workflows, or allow
   GitHub's own plus `astral-sh/setup-uv@*`, `pnpm/action-setup@*`, `supabase/setup-cli@*`,
   `anthropics/claude-code-action@*` and `Infisical/secrets-action@*`. "Require actions to be pinned to a full-length
   commit SHA" can be on: every action is pinned. Workflow permissions stay "Read repository contents and packages"
   (every workflow declares its own). "Allow GitHub Actions to create and approve pull requests" is **on**, at
   organisation and repository level (repository Settings → Actions → General), so `claude-review` can approve
   (D-23).
6. **Labels**: the `tracker` workflow creates every label, the two approval labels included (`scope-approved`,
   `human-approved`). Only a founder applies those two, by hand or through their own Claude Code session (D-24,
   docs/CONTRIBUTING.md).

## 2 · Rulesets (gate G5 enforced, not just agreed)
Imported once the set-up pull request was merged, so the rules did not block their own introduction. Repository →
Settings → Rulesets lists both, each with Enforcement status **Active**, and Settings → Branches holds no classic
branch protection rule (it would combine with them). To recreate one: New ruleset → **Import a ruleset**, once per
file:
- `.github/rulesets/main.json`: `main` only changes through a pull request with resolved threads and green
  `protocol`, `secrets-scan`, `database`, `worker`, `web`, `e2e` and `conformance` on a branch that is up to date with
  `main`. Squash merges only. It requires no approval (D-24): a founder's Claude Code session merges once the checks
  are green, and the `claude-review` workflow (D-23) and the founders still review and approve. Set in the ruleset as
  Require a pull request before merging → Required approvals **0**, "Require approval of the most recent reviewable
  push" off, "Dismiss stale pull request approvals when new commits are pushed" on. A changes-requested review is
  answered before a session merges.
- `.github/rulesets/release-tags.json`: only repository admins can create, move or delete `v*` tags, so a production
  release is always a founder's act. Repository admins are the organisation owners, the two founders.

No one bypasses the `main` ruleset. In a genuine emergency an organisation owner can set it to Disabled for that one
merge, then back to Active (Evaluate mode needs GitHub Enterprise, not Team); the audit log records it.

## 3 · Infisical identities and GitHub secrets
Machine identities live at organisation level in Infisical: Access Control → Machine Identities → Create, with the
organisation role **No Access** (their only access comes from a project). Infisical attaches Universal Auth to a new
identity. Open the identity → Authentication → Universal Auth: the **Client ID** has a copy icon and can be copied
again at any time; **Client Secrets → Add Client Secret** (description: who or what it is for; TTL 0 and Max Number of
Uses 0, so it neither expires nor runs out) shows the secret **once**, so paste it straight into its destination. To
cut one person or system off, revoke that client secret, not the identity.

- `claude-dev`: reads dev. One client secret per founder, so each can be revoked alone.
- `github-actions-dev`, `github-actions-staging`, `github-actions-prod`: read their one environment each; staging and
  prod are created at T-010. Infisical's plans count identities (people included), so rename unused identities for
  these rather than adding new ones.

**One Infisical project per environment.** The built-in project roles are Admin, Member, Viewer and No Access, and
Viewer reads every environment of its project. So each project holds exactly one environment, and each identity is a
**Viewer** of its own project only: project → Access Control → Machine Identities → Add Machine Identity to Project →
Assign Existing → the identity → Viewer.
- The dev project is the one in `.infisical.json`, with a single environment whose slug is `dev` (secrets in its root
  folder `/`). Delete its staging and production environments, after moving anything in them.
- At T-010, projects for staging (one environment, slug `staging`) and prod (slug `prod`). The GitHub environments
  `staging` and `production` each get their project's id as the environment variable `INFISICAL_PROJECT_ID`, which
  overrides the repository variable; every workflow that reads staging or prod runs in that environment.

Older projects may still show **Add Additional Privileges** on a project identity (role No Access, then a Secrets
policy allowing Describe Secret and Read Value where Environment equals its environment). Infisical is replacing it
with folder-based access and new projects lack it, so this page does not rely on it. Either way, the deny list in
`.claude/settings.json` is no substitute (docs/16), and the doctor's `infisical-scope` check fails if the identity a
session holds can read staging or prod in the dev project.

In GitHub, repository → Settings:
- **Secrets and variables → Actions → Repository secrets**: `INFISICAL_CLIENT_ID`, `INFISICAL_CLIENT_SECRET` of
  `github-actions-dev`.
- **Secrets and variables → Actions → Variables**: only if the Infisical organisation is in Infisical's EU cloud (its
  address starts with `eu.infisical.com`), `INFISICAL_DOMAIN` = `https://eu.infisical.com`; then, last, because it
  switches the Claude workflows on, `INFISICAL_PROJECT_ID` = the id in `.infisical.json`.
- **Environments → New environment** `staging`: Deployment branches and tags → Selected → add branch `main`;
  Environment secrets → the two names, from `github-actions-staging`; Environment variables → `INFISICAL_PROJECT_ID`,
  the staging project's id (T-010).
- **Environments → New environment** `production`: Deployment branches and tags → Selected → branch `main` and tag
  `v*`; Environment secrets → the two names, from `github-actions-prod`; Environment variables →
  `INFISICAL_PROJECT_ID`, the prod project's id (T-1101).

A founder with a terminal can do section 2 and the dev part of section 3 in one go instead: `gh auth login`, then
`bash scripts/bootstrap/github-setup.sh nutrivo-ai/Nutrivo` (it reads the same ruleset files and copies the identities
from Infisical without printing them). It reads one Infisical project, so set the staging and production secrets and
variables by hand.

## 4 · Switches at the gates
Repository → Settings → Secrets and variables → Actions → Variables. Each workflow below does nothing until its
variable is `true`:

| Variable | Set at | Turns on |
|---|---|---|
| `STAGING_DEPLOY_ENABLED` | T-010, gate G7 (first staging deployment approved) | `deploy-staging` on every merge, the nightly staging run |
| `PRODUCTION_DEPLOY_ENABLED` | T-1101, gate G7 | `release-production` on a `v*` tag |
| `SYNTHETIC_ENABLED` | T-1102 | the 15-minute production smoke test |
| `LOAD_RUNNER` = `render`, with `RENDER_LOAD_SERVICE_ID` (founder decision in session, 6 Dec 2026) | Once the Render cron job `nutrivo-load-staging` exists and has its staging sync (docs/23 §7) | the nightly `staging-load` from Render Frankfurt instead of the GitHub runner; `RENDER_LOAD_SERVICE_ID` is that cron job's `crn-…` ID, not a secret |

Before setting `SYNTHETIC_ENABLED` (T-1102): production is deployed (a `v*` release has passed its smoke test),
`APP_BASE_URL`, `SUPABASE_URL` and `SUPABASE_ANON_KEY` are in the prod Infisical environment (optionally
`SYNTHETIC_VERIFY_REF`, a report reference of the synthetic workspace), while production is closed the
`SYNTHETIC_BYPASS_TOKEN` secret and its Vercel firewall rule "synthetic bypass" exist (docs/24 §6), and Actions →
`synthetic` → Run workflow has passed once by hand. From then on it runs every 15 minutes and checks in to the Sentry monitor `synthetic-smoke-prod`
(docs/17). Alert routing is applied by hand: set the variable `SENTRY_ALERT_TEAM` to the Sentry team whose members
receive alerts (default `nutrivo`), give the prod `SENTRY_AUTH_TOKEN` the alerts:write scope, install Sentry's GitHub
integration for this repository, then run Actions → `sentry-alerts` with `check`, then `apply`.

Before setting `PRODUCTION_DEPLOY_ENABLED` (T-1101): point-in-time recovery is on for `nutrivo-prod` and the `doctor`
workflow for prod is green, including its `pitr` check; then the first restore drill has passed (Actions →
`restore-drill`, docs/runbooks/restore-drill.md). The drill uses the `production` environment and only a repository
admin can start it.

**What `deploy-staging` does (T-010).** It runs after `ci` is green on a merge to `main`, or by hand (Run workflow):
1. After a merge, refuses to start while an issue labelled `incident` titled "Staging deploy failed …" is open
   (docs/19).
2. Runs migrations (`supabase db push`), then Edge Functions, then the Render worker, then the Vercel web build, in
   docs/18's order. Before the Edge Functions it sets their secrets in the Supabase project
   (`scripts/deploy/function-secrets.sh`: `STRIPE_WEBHOOK_SECRET`, `SENTRY_DSN_FUNCTIONS`, `VISITOR_KEY_SECRET`,
   `NUTRIVO_ENV`, `NUTRIVO_RELEASE`, never printed); a missing one, a value that is not a `whsec_` signing secret, a
   DSN outside Sentry's EU region or a `VISITOR_KEY_SECRET` shorter than 32 characters stops the deploy there. Before deploying the worker it records the deploy that was live, as its
   rollback target.
3. Runs the `@smoke` suite against the build it just deployed (`STAGING_DOMAIN`, or the deployment's own URL): health,
   the home page, the coverage page's read of the database, and the synthetic user (#183, `tests/e2e/smoke-synthetic.spec.ts`), who signs in, runs a full export
   through the queue and the worker to `succeeded` in the workspace "Synthetic monitoring" (made once, the first time,
   then reused), and gets "unknown" from `verify` for a reference that cannot exist. Staging only: it skips without
   `SYNTHETIC_USER_EMAIL`, `SYNTHETIC_USER_PASSWORD` and the service role, and for `make smoke ENV=prod`.
4. Creates the Sentry release (the git SHA) and marks the staging deploy.
5. Runs the doctor with `--strict`, which includes the Sentry, Langfuse and PostHog round-trip. After T-010 a check
   that skips fails, and a Sentry DSN or PostHog host outside the EU fails.
6. On failure, timeout or cancellation, it rolls back only what went live (worker, web), never the database (fix
   forward). A worker deploy that was started but not confirmed live is cancelled. It opens an incident
   issue for the autopilot, and later deploys wait until that issue is closed. A rollback that fails fails the job.

**Before setting `STAGING_DEPLOY_ENABLED`**, the staging prerequisites (the checklist on T-010's issue) must all be in
place. Then:
1. Store the three values the Edge Functions need in the staging Infisical project:
   - `SENTRY_DSN_FUNCTIONS`: the DSN of the Sentry project `nutrivo-functions` (platform Deno, error monitoring
     only, EU: the host ends in `.de.sentry.io`).
   - `STRIPE_WEBHOOK_SECRET`: in Stripe's test mode, Developers → Webhooks → Add endpoint.
     - URL: `https://<staging project ref>.supabase.co/functions/v1/stripe-webhook`.
     - Events: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`,
       `customer.subscription.deleted`, `invoice.paid`, `invoice.payment_failed`.
     - Then the endpoint's signing secret (`whsec_…`).
     - Production gets its own endpoint and secret at gate G8 (T-705).
   - `VISITOR_KEY_SECRET`: a long random value (`openssl rand -hex 32`), generated for staging and never reused in
     production. The Infisical sync carries it to the web on Vercel, the deploy to the functions (docs/09 Rate limits).
2. Run Actions → doctor with `staging` and `all` ticked, `strict` not ticked. Every name must be present. Every
   service check must be green except those that need the first deploy: the schema checks (`postgres`,
   `supabase-grants`), `function-secrets` and `app` may skip.
3. Set the variable and run `deploy-staging` once by hand. Its last step runs the doctor strictly.
3. Run the doctor again with `all` and `strict` ticked. Every required check must now be green. Link this run on the
   issue.

A manual run of `deploy-staging` skips the open-incident guard, so a founder can try a fix before closing the
incident. A failed manual run adds a comment to the open incident instead of opening a second one.

A failed staging deploy rolls the web back with `vercel rollback` on the `nutrivo-staging` project's production slot,
as prod does on `nutrivo` (#19, answers 1 and 2). Before any deploy or rollback the scripts read back the project that
`VERCEL_PROJECT_ID` names and refuse unless it is the target's (`nutrivo-staging` or `nutrivo`), so a wrong ID in
Infisical can never send staging to production (scripts/deploy/vercel-cli.sh).

**The Vercel projects.** Staging deploys to its own project, `nutrivo-staging` (fra1, no Git connection: only
`deploy-staging` deploys to it, as production deploys, with `staging.nutrivo.ai` as its domain; created by abnutrivo on
25 Nov 2026, #19). Production deploys from the Vercel project `nutrivo` in the **Nutrivoai** team
(vercel.com/nutrivoai/nutrivo; Pro plan, because the Hobby plan does not allow commercial use). It is connected to
`Nutrivo-ai/Nutrivo` with Root Directory `apps/web`, so `apps/web/vercel.json` applies: the Next.js preset, the pnpm
install and build commands, and region `fra1` (D-02). The deploy scripts therefore run the Vercel CLI from the
repository root, never inside `apps/web`, which the CLI would resolve as `apps/web/apps/web`. `VERCEL_ORG_ID` and
`VERCEL_PROJECT_ID` in Infisical is `nutrivo-staging`'s ID in the staging project and `nutrivo`'s in prod;
`VERCEL_ORG_ID` is the team's in both. Only that project should be connected to the repository: a second
one builds every push and posts its own status, and both report as "Vercel – nutrivo", so they overwrite each other on
pull requests. As of 10 Nov 2026 an older project is still connected, `nutrivo` in the `nutrivo` team
(vercel.com/nutrivo/nutrivo). It is not under abnutrivo's Vercel logins, and ar835 has been asked to check theirs.
Whoever owns it disconnects it in Vercel (Settings → Git).
Removing the repository from the Vercel GitHub App installation instead would cut off both teams. Set by abnutrivo on
8 Nov 2026, after one of the two reported "Account is blocked" (#187).

## 5 · Claude Code on the web, per person
Each founder runs Claude Code at claude.ai/code in the Claude Team workspace "Nutrivo.ai", with GitHub connected
(a Claude organisation owner enables the GitHub connector), on the repository `nutrivo-ai/Nutrivo`.
Create one cloud environment (at claude.ai/code, the cloud icon above the message box → Cloud → Add cloud
environment; the settings icon beside an environment edits it) and use it for every Nutrivo session:

**Network access → Custom, "Also include default list of common package managers" ticked, and these allowed
domains**:

| Domain | Why |
|---|---|
| `app.infisical.com` (or `eu.infisical.com`, wherever the project lives) | secrets for `scripts/env/run.sh` |
| `registry-1.docker.io`, `auth.docker.io`, `production.cloudflare.docker.com` | local Supabase and the Infisical CLI images |
| `api.anthropic.com`, `bedrock-runtime.eu-central-1.amazonaws.com` | model calls in dev |
| `de.sentry.io`, `*.ingest.de.sentry.io`, `cloud.langfuse.com`, `eu.i.posthog.com` | observability round-trips (doctor) |
| `api.stripe.com` | Stripe test mode |
| `email.eu-central-1.amazonaws.com` | SES in dev |
| `eur-lex.europa.eu`, `publications.europa.eu` | official sources for the content track (K01) |
| `www.googleapis.com`, `drive.google.com`, `drive.usercontent.google.com` | the design set (BOOTSTRAP step 6); Drive serves downloads from the last |

Staging and production hosts (`api.supabase.com`, `api.vercel.com`, `api.render.com`) are deliberately absent:
deployments happen only in GitHub Actions (CLAUDE.md non-negotiable 11).

**Environment variables** (never in the repository):

| Name | Value |
|---|---|
| `INFISICAL_CLIENT_ID`, `INFISICAL_CLIENT_SECRET` | the `claude-dev` identity: its client id, and that person's own client secret |
| `INFISICAL_DOMAIN` | `https://eu.infisical.com`, only if the project is in Infisical's EU cloud |
| `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | recommended: a free Docker Hub account's read-only token avoids pull rate limits |

The repository's session start hook (`.claude/hooks/session-start.sh`) then installs Ghostscript, Poppler, the
pinned Supabase and Infisical CLIs and the worker dependencies, starts Docker and the local Supabase stack, and logs in
to Infisical. If that login fails, fix the values before starting another session: three failed logins within 30
seconds lock `claude-dev` for 5 minutes, for both founders. The hook runs at every session start and installs whatever is missing. Nothing it installs is cached for the
next session: each new session starts in a fresh container, so it takes several minutes to start while the tools
install and the Supabase images (several GB) download. A session that resumes in its own container skips what is
already there. The hook's last line says what is ready and what is not.

In a session, `gh issue` and `gh pr` are refused (the GitHub proxy blocks GraphQL): Claude reads and writes issues
and pull requests with its GitHub tools, and `make next` and `make status` use the REST API, which works. Each
session has its own `claude/...` branch; docs/CONTRIBUTING.md has the rest.

## 6 · Costs and limits worth knowing
- The nightly load test on Render (docs/23 §7): plan 2c-4g at $0.00197 a minute (render.com/pricing, cron jobs), about
  $3.50 a month at an hour a night and $6 at the job's 100-minute limit, with Render's $1 monthly minimum per cron job;
  its one nightly image build uses Render pipeline minutes (500 included on Hobby, 1,000 on Pro).
- GitHub Team includes 3,000 Actions minutes a month for the organisation's private repositories. One pull request's CI is about 10
  job-minutes now and grows with the end-to-end suite; the autopilot and Claude review add their own. Watch
  organisation Settings → Billing and licensing from M1.
- Without the merge queue, `main` requires branches to be up to date: when two pull requests are ready together,
  merge one, then update the other (Update branch button) and let CI rerun.
