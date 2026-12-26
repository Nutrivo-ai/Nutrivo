# 09 · Security and privacy

## Tenancy
Every `app` table has RLS. Membership is derived from `auth.uid()` through `private` helpers; no policy trusts a
workspace id from the request. Scope narrows a membership to families and market nodes (a region id covers its
children). External members and `access_ends_at` are enforced in the same helpers. Staff access comes from
`app_metadata.nutrivo_staff`, which only the Supabase admin API can set (`nutrivo staff`, run on staging by the
`staff-access` workflow, never SQL; docs/12 §Staff access). The web app uses the service role in one place: `/admin` reads
the staff tooling tables server-side after checking that flag on the person's own session (T-205); its writes are
the staff RPCs under that session, never the service role. The anon role reaches nothing in `app`
or `ref` and can execute only `verify_reference` and `coverage_snapshot`. On the hosted projects the grants are the
migrations' only: no table writes for anon or authenticated, no automatic exposure of new tables, and Queues never
exposed through PostgREST (D-26). New tables, views and sequences in `public` get no anon or authenticated grant by
default (#179 DB-9); a function there still revokes from public itself, because PUBLIC's EXECUTE is a global default.
`private.enqueue`, `private.write_audit` and `private.consume_allowance` are executable by the service role (and the
owner) only: clients reach them through the security definer RPCs (#179 X2). Every trigger function runs with
`search_path = ''` (#179 DB-17). The doctor's read-only `supabase-grants` check proves this on staging and production
(docs/16).

**Helper cost (incident #315).** A read policy calls its helpers once per row, so a helper must not call another
security definer SQL function inside its query: neither can be inlined, and the inner one is set up and planned again
on every outer call (~130 µs a row). `private.can_see_product` writes `family_in_scope`'s predicate out for that reason,
and pgTAP (`supabase/tests/app/99_board_rollup.test.sql`) holds it equal to the composition for every person and
product. A screen that needs a value per row (a roll-up, a count) reads it from one set-returning function rather than
one RPC per row.

**Tenant-isolation sweep (6 Dec 2026, standing in for the parked external pentest).** On every PR, CI's e2e job runs
`apps/web/tests/e2e/tenant-isolation.spec.ts` against the local stack: two people sign in by magic link, each admin
of their own workspace, both seeded with a row in every tenant table and a file in every bucket. B's real JWT and the
anon key then try A's data through every client surface, each list generated rather than hand-written: every table
and view `authenticated`/`anon` holds a privilege on and every function they may execute, in the schemas of
`supabase/config.toml [api]` (reads filtered to A's tenant column and ids, inserts/updates/deletes with A's ids, every
RPC with A's ids and with B's own ids aimed at one of A's); every Storage bucket (list, download, signed URL, info,
overwrite, upload into A's folder, move, copy, remove, and registering A's artwork path as B's); `postgres_changes` on
every table of the `supabase_realtime` publication (the only Realtime that carries rows; no broadcast or presence
channel is authorised); the four Edge Functions; and every Next.js route handler and page whose path takes an id.
Afterwards a digest of everything A owns must be unchanged and no row, queue message or object outside A may carry
one of A's ids. A new exposed table, RPC, bucket, published table or dynamic route is swept without editing the spec;
one it cannot attribute to a tenant or aim at fails it until it is given a tenant column, a seed row or a commented
`ALLOW` entry. Findings so far: none that exposes A's data. `app.invite_member` stored `p_scope_family_ids` from another
workspace (integrity only); migration `20261206195818` fixed it, so the sweep now asserts the refusal. One is
recorded and allowed: Realtime tells a subscriber with no select privilege
(anon) that *some* change happened on `app.jobs`, as a 401 event with no row in it (timing only, no content).

**Public verification (I04, T-406).** The `verify` Edge Function holds the anon key only, never the service role, so
it can execute `verify_reference` and nothing else. It answers status, issue date, ruleset version and whether Not
assessed items existed; a missing and a malformed reference get the identical `unknown` answer, so a caller learns
nothing about near misses. The page `/verify/[ref]` is `noindex` and `Referrer-Policy: no-referrer`, and no log line
carries a reference. Rate limits are best-effort and per instance (below, Rate limits).

## Rate limits, advisors and scans (T-1103)
| Surface | Limit | Where |
|---|---|---|
| `verify` Edge Function | 60 a minute per client, 1,200 per instance, 429 with Retry-After. A client is the visitor the web server names with a valid `VISITOR_KEY_SECRET` signature, else the caller's address (below) | `supabase/functions/verify/verify.js`, `supabase/functions/_shared/client.js` |
| `/verify/[ref]` in the web app | 30 a minute per visitor | `apps/web/src/lib/public/verify.ts` |
| `supplier-upload` Edge Function | 30 a minute per client (the portal's signed visitor for a describe, the browser's address for an upload), 600 per instance; 25 MiB per file | `supabase/functions/supplier-upload/upload.js` |
| `stripe-webhook` Edge Function | No rate limit: only a request with Stripe's signature over the exact payload, at most 300 s old and 1 MiB, reaches the database | `supabase/functions/stripe-webhook/webhook.js` |
| `share` Edge Function (D-30, T-604) | 60 a minute per client (the signed visitor, as `verify`), 1,200 per instance, 429 with Retry-After (`verify`'s limiter) | `supabase/functions/share/share.js` |
| `/share/[token]` in the web app | 30 a minute per visitor (its own budget, separate from `/verify`'s) | `apps/web/src/lib/public/share.ts` |
| Email shares (D-30, T-604) | 50 per workspace per UTC day, every email share counted (revoked ones too, link shares never); refused with P0050 and `{limit, resets_at}` | `app.create_share` (migration 20261125104559) |
| RPCs that queue work or email (T-1103) | Per signed-in person and per workspace, per job kind, over a sliding hour: check and extract 300 / 1,500, report 120 / 600, envelope 60 / 300, export 10 / 30, notify (invitations, document requests, shares) 60 / 200. Refused with P0049 and `{kind, retry_after_s}` (the seconds until the sliding count allows one more; the web shows "Too many requests; try again in N minutes" and does not report it to Sentry); the RPC rolls back, so nothing is queued or sent. The worker, pg_cron and the service role are never limited; a request answered by an existing job is not counted | `private.enqueue` → `private.rate_limit_job`, limits in `private.rate_limits` (defaults pending #81); counters older than two days are purged by the daily `rate_purge` job (Sentry cron `rate-counter-purge`) |
| Supabase Auth | Per IP: 30 sign-ins and sign-ups and 30 code verifications per 5 minutes, 150 token refreshes per 5 minutes; minimum password length 12, as the web requires | `supabase/config.toml` `[auth]`, `[auth.rate_limit]`; the hosted projects set the same in the dashboard |

The Edge Function limits are best-effort and held per instance; a shared, durable limiter is open on #81 (Q1, Q2).

**Who a function counts as one client (1 Dec 2026, founder request).** The web server calls `verify`, `share` and
`supplier-upload` (describe) for its visitors, from Vercel's few egress addresses, and the hosted gateway does not pass
the `X-Forwarded-For` a caller sets on to the function: the nightly load run of 30 Nov 2026 sent 1,000 calls with 250
distinct values after one warm-up call and had 941 refused, exactly one 60-a-minute budget (59 left after the warm-up).
So every visitor of `/verify` shared one budget at the function. Supabase documents no client-IP header for Edge
Functions; Supabase Auth, for the same server-side case, takes a forwarded address only in its own `Sb-Forwarded-For`
header with a secret key (supabase.com/docs/guides/auth/rate-limits). Vercel overwrites `X-Forwarded-For` and
`X-Real-IP` with the client's real address and does not forward external values (vercel.com/docs/headers/request-headers),
so on the web server `visitorOf` is the visitor's own address. Now:
- The web server sends `x-nutrivo-visitor` (that address), `x-nutrivo-visitor-ts` (Unix seconds) and
  `x-nutrivo-visitor-sig`: hex HMAC-SHA256 under `VISITOR_KEY_SECRET` of
  `nutrivo-visitor/v1\n<function>\n<ts>\n<visitor>` (`apps/web/src/lib/public/visitor-proof.ts`).
- The function keys its per-client limit on `visitor:<visitor>` only when the signature is valid, made for that
  function, and at most 300 s old or ahead (`supabase/functions/_shared/client.js`). Anything else (no secret in the
  function, no proof, a malformed, stale or wrong one) keys on `address:<first X-Forwarded-For entry or X-Real-IP>`,
  as before, so a direct caller keeps its own per-address limit and gains nothing by naming someone else. A refused
  proof is logged as `visitor_proof_refused` with its reason, never its values.
- The home page's sample report calls as its own signed visitor, `nutrivo-home-sample`, at most once a minute per web
  server (`sample-report.ts`), so it never spends a visitor's budget and stays bounded.
  Every web server instance signs as that one visitor, so with many instances the home sample can itself be refused;
  the page then shows no sample, which is safe.
- The per-instance cap (1,200 or 600 a minute) still bounds everything together.
- **A missing or mismatched secret is alarmed, not silent**, because it brings back one shared limit for every visitor.
  The web server sends Sentry an error once per process when `VISITOR_KEY_SECRET` is unset in staging or prod
  (`reportMissingVisitorSecret`). `share` sends Sentry the first `unconfigured` or `invalid` refusal per instance.
  `verify` and `supplier-upload` have no Sentry wiring and log the refusal only; the doctor's `function-secrets` check
  proves the functions hold the secret, and the web-side alarm covers Vercel.

**Advisors (local, 14 Nov 2026).** `supabase db advisors --local --type security`: clean apart from INFO
`rls_enabled_no_policy` on `app.model_calls`, which is deliberate (service role only, gate BE-02). Performance: INFO
only (unindexed foreign keys, and unused indexes on a fresh database), left to a measured follow-up (#81 Q5). The
first measured ones are indexed (migration 20261123162450): `formula_lines (product_id, position)`,
`intended_claims (product_id, language)` and `families (workspace_id)`, which the brief RPCs and
`live_billable_counts` filter on; the nightly load test's `rpc_p95_ms` found them.
`supabase db lint`: warnings only (untyped literals assigned to jsonb, unused variables). The full-tree rls-reviewer
pass found certificates issued and read outside the signer's scope and artwork uploads outside family scope, and review
found certificates issued for a report other than the market's latest clear check; migration
`20261114142050_security_sweep.sql` fixes them and adds the RPC rate limits. **Scans:** gitleaks clean on history and tree; `pip-audit` clean
after the T-1103 lock bumps (pillow 13, certifi, opentelemetry, pypdf); `pnpm audit --prod` clean, with one moderate,
dev-only advisory (`minimatch` under `eslint-config-next`). The nightly audit keeps both, at high and above.
One time-boxed `pip-audit` exception (#725): GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940, pillow ImageMath integer divide/modulo SIGFPE, no
fixed release; ImageMath unused by the worker and its dependencies) is ignored in `.github/workflows/nightly.yml` until 2027-01-31; from
1 Feb 2027 the step drops the flag and fails again until pillow is bumped and the exception removed.
`vite` is a direct, exact-pinned devDependency of apps/web although no code imports it (#627): it is only a peer
(of vitest and, optionally, of `@sentry/cloudflare` under `@sentry/nextjs`), and pnpm never moves an auto-installed
peer off its locked version, not through `pnpm update` and not through `overrides`. Bump it there when an advisory needs it.

## The record
Insert-only tables (docs/03-data-model.md) have privileges revoked and a rejecting trigger, so even the service key
and the table owner cannot rewrite history. Certificates form a hash chain per workspace. Every event stamps the
actor's external flag and the ruleset version at write time.

## Tokens and files
Invitation, document-request and share tokens are 32 random bytes generated by the worker; only their SHA-256 is
stored; they expire and are single-use where it makes sense. Job payloads never contain tokens or secrets. An
invitation token is minted inside the `notify` job and exists only in that process and in the email; a retry mints
a new one, which replaces the undelivered one. A link share's token is the exception (T-601, D-30): the person
needs the URL at once, and a job must never carry a token, so `app.create_share` makes the 32 bytes in the database
(`gen_random_bytes`), stores the SHA-256 and returns the token once to the sharer's browser; it is never logged or
stored, and the web's Sentry scrubber redacts `/share/<token>` like `/invite/<token>`. The recipient's page `/share/<token>` reaches `app.open_share` only through the `share` Edge Function (D-30, T-604),
which holds the service role (the web server never does), takes only the token, in a POST body and never a URL, and
logs the outcome and request id, never the token. A revoked, expired, unknown or malformed share token gets the
identical `{"status":"unknown"}` answer, and revoking a share never
touches `public.verify_reference` (BE-27). The recipient's PDF link is signed by that function for 300 s, freshly on
each Download PDF, as the editor's own download under their session (`apps/web/src/lib/share/actions.ts`). Share reads are scoped to the report's product (`app.shares.product_id`).
Buckets are private and path-prefixed by workspace id. Supplier uploads land in quarantine, are scanned (ClamAV),
then promoted (T-802): a supplier link is 32 random bytes minted by the worker, stored only as SHA-256, emailed once, and
sent by the portal to the `supplier-upload` function in a POST body only; it reaches one request and is used up by the
upload, and expired, used, unknown and malformed links get one identical answer. The web's Sentry scrubber redacts
`/supplier/<token>` like `/invite/<token>`, the portal sets `Referrer-Policy: no-referrer` and `noindex`, and jobs, logs
and audit events carry ids only. The scan is `clamscan` inside the worker container (signatures fetched by `freshclam`
at image build); no outside scanning service is used. A file that cannot be scanned is never promoted. Reads of artwork, documents and reports follow the record, not the folder: `private.can_read_object` finds the row
that names the object, requires the object's folder to be that row's workspace, and applies the row's product and
market scope, so a family- or market-scoped member never lists the rest of the workspace's files (#179 DB-5).
`app.register_artwork` refuses a path outside the caller's workspace and product folder (#179 DB-7), and, in that folder, any name but the file's own `<sha256>.<ext>` with the extension's MIME type (T-1202). The artwork bucket allows only PDF, PNG, JPEG, HEIC and TIFF, up to 50 MiB (T-1202, D-44). Signed URLs are short-lived (minutes for viewing, 7 days for exports): a report's PDF, for the editor and for a share's recipient, is signed for 300 s.

## Authentication
Email and password or magic link with email confirmation; TOTP MFA. Signing requires `aal2`, checked in the
database (P0292). Removing a member ends the membership, revokes grants and signs out their sessions.
- **Sign-in (T-103).** `/sign-in`; email links (confirmation, sign-in link, reset) return to `/auth/callback` and become
  a session there.
- **Never revealing an account.** A sign-in link is created only for an existing account (`shouldCreateUser: false`).
  The answers to sign-in, sign-in link and reset never say whether an address has an account.
- **Links.** Every expired or used link lands on `/auth/forgot?link=expired`.
- **Two-step.** In the web app, a person with a verified TOTP factor is challenged to `aal2` before reaching a
  workspace or setting a new password through a reset link, and a person holding a signing grant with no factor enrols
  first (`/auth/mfa`). The enrolment copy names the real reason (T-314): a signing grant or staff status requires it, a
  workspace admin is told it is recommended, and anybody else chose it. The database enforces `aal2` only for signing (P0292). A token at `aal1` for an account with a
  factor still reads and writes under RLS through the API, outside the web app; whether to require `aal2` in the
  database for such accounts is an open question for a founder (#25, question 7).
- **Staff (T-205, #35 Q6).** `/admin` requires `aal2` for every staff member: one with a verified factor proves it,
  one without enrols first (`/auth/mfa`). The layout, the service-role reader and every staff Server Action check it,
  because a layout is not rendered again on client navigation. The staff RPCs themselves do not check `aal2` yet
  (#25, question 7), except `app.decide_rule_fixture` (#360), which refuses a staff session below `aal2` (42501).
- **Business sign-in (D-27, T-109).**
  - Google and Microsoft OAuth sit beside email and password on `/sign-in` (`components/auth/ProviderButtons.tsx`, for
    onboarding too). Microsoft is the `organizations` tenant, so a personal Microsoft account is refused by Microsoft.
    The flow is PKCE: the provider returns to `/auth/callback?via=oauth`, the code becomes a session at aal1, and the
    T-103 two-step gate applies unchanged. A refusal returns to `/sign-in?problem=…` with fixed text; the provider's
    description is only searched for the hook's marker, never shown or logged.
  - No new account is created for a consumer or free-mail address on any route. `private.before_user_created_hook`
    (Supabase Auth's Before User Created hook) refuses it with 403 and the marker `business_email_required`, against
    `private.consumer_email_domains` (versioned by `list_version`; version `2026-10-29.1` is the domains D-27 names).
    It runs only when a user is created, so existing accounts, sign-ins and identities linked to an existing account
    are never refused. The service role's `admin.createUser` does not call it (test setup and staff only).
  - A sign-up on a new free-mail address is refused, while one on an existing address is answered as usual, so the
    answer can tell whether an account from before D-27 exists on a free-mail address (#138).
  - Google and Microsoft are the customer's own identity providers, not sub-processors.
- **Password reset.** It ends every other session (`signOut({scope: 'others'})`).
- **Audit.** Sign-ins and password changes are audited by database triggers on `auth.sessions` and `auth.users`;
  the password, its hash and every token stay out of the audit, logs and Sentry.
- **Sessions.** The proxy refreshes the session cookie on every request and checks it with Supabase Auth, so a
  revoked session stops at once.

## Secrets and logs
Secrets in Infisical per environment. The service-role key never reaches the browser. Logs and Sentry events carry
ids, never label text, names or emails.

## Personal data (GDPR)
Identity lives in `app.people`, apart from `auth.users`. Erasure tombstones a person ("Former member #n", email and
user id removed) while insert-only records keep the actor id. Full export is free on every plan (BE-44).
Retention periods follow the Workspace Settings design.
- **Device storage (D-39).** The app stores nothing on a visitor's device except the Supabase sign-in cookies
  (`sb-*`) after sign-in, so there is no consent banner. PostHog keeps its state in page memory only and Sentry's
  browser SDK stores nothing (no replay; its previous-trace link stays in memory). A signed-in person's analytics are
  tied together by their user id, a public visitor's never are (docs/17). `tests/e2e/storage.spec.ts` proves it.

## Vulnerability reports (D-40)
`security@nutrivo.ai`, published in `/.well-known/security.txt` (RFC 9116; text in `apps/web/src/lib/security-txt.ts`,
its policy link the privacy page). `privacy@nutrivo.ai` stays for privacy and legal requests. Its `Expires` is about a
year ahead; the unit test fails 30 days before it passes, so it is moved forward in time.

## Sub-processors as deployed (DPA Annex III, /legal/sub-processors)
Supabase, Supabase Pte. Ltd. (AWS eu-central-1) · AWS Bedrock, AWS EMEA SARL (EU Regions, through the EU geo profile;
D-02) · AWS SES, AWS EMEA SARL (eu-central-1) · Stripe, Stripe Payments Europe, Ltd. · Vercel, Vercel Inc. (functions in
Frankfurt) · Render, Render Services, Inc. (Frankfurt) · Sentry, Functional Software, Inc. (EU, Frankfurt) · PostHog,
PostHog, Inc. (EU, Frankfurt) · Langfuse, ClickHouse (entity to be confirmed; hosted in the EU, Langfuse EU Cloud
(`cloud.langfuse.com`, which staging and prod workers require); processing not limited to the EU, its DPA §6.1; it
receives only ids, model, prompt version, input hash, token counts, latency and size per model call, never panel or
label text, model output, names or emails, docs/17). Entities from the founder's vendor-DPA tracker, 6 Dec 2026, and the
Langfuse/ClickHouse DPA review, 8 Dec 2026 (D-17). Transfer safeguards, each from the vendor's own DPA (same tracker): EU SCCs only for
Supabase, AWS and Vercel; the EU–US Data Privacy Framework with SCCs for Render (SCCs as fallback), Sentry, PostHog,
Stripe and Langfuse (SCCs if the Data Privacy Framework lapses; its DPA applies without a signature, founder's note
of 8 Dec 2026; the contracting entity is still open with Langfuse Legal). Copies of every vendor DPA are kept in
the founders' Google Drive folder "Nutrivo – vendor DPAs" (never in this repository), as of 9 Dec 2026: Supabase
v2.1 (7 Dec 2026); AWS (part of the AWS Service Terms, no signature); Vercel (17 Mar 2026, covers the Pro and
Enterprise plans only, so it applies only while the team is on Pro: founder check open); Render (undated, saved
9 Dec 2026); Sentry (revision May 2024, signed by DocuSign on 9 Dec 2026 and naming Sunny Ventures AB); PostHog
(signed, naming Sunny Ventures AB); Langfuse Cloud Addendum and ClickHouse Customer DPA (both v20260410); Stripe
(28 Sep 2026). Published in Annex III, DPA 6.5 and privacy 5.3. Anthropic is not a sub-processor: the API is used only in development (D-11). Naming one you
do not use is a contractual problem.

## Before the first paid contract
Backups with point-in-time recovery and a restore drill; Supabase security advisors clean; an
accessibility audit (WCAG 2.2 AA); counsel's view on the EU AI Act (label checking is expected to fall outside
Annex III high-risk uses, with transparency met by marking model judgements). An external pentest is not required before
launch or the first paid contract (D-42); the founders book one manually when it is needed.
