SHELL := /bin/bash
.DEFAULT_GOAL := help
ENV ?= dev
LANE ?= any
PY := uv run --no-project --with pyyaml python
# The synthetic labels are built, not committed: rebuild them when any generator or input file is newer than the last
# build, so a long-lived checkout does not test against labels an older generator made.
FIXTURES_CURRENT = [ -f fixtures/synth/out/.built ] && [ -z "$$(find fixtures/synth -path fixtures/synth/out -prune -o -type f -newer fixtures/synth/out/.built -print -quit)" ]
RUN = scripts/env/run.sh $(ENV) --
TYPES := apps/web/src/lib/database.types.ts
# Vitest with a JUnit report in reports/web.xml, as CI's web job writes it for conformance.
WEB_TEST = pnpm --dir apps/web test --reporter=default --reporter=junit --outputFile.junit=$(CURDIR)/reports/web.xml
# psql is optional on laptops (scripts/bootstrap/check-tools.sh): without it, use the one in the local stack's container.
PSQL = $(if $(shell command -v psql),psql -Atq postgresql://postgres:postgres@127.0.0.1:54322/postgres,docker exec -i supabase_db_nutrivo psql -Atq -U postgres)

# Every target is a command, never a file: without this, `make fixtures` sees the fixtures/ directory and does nothing.
.PHONY: help pr-check pr-update pr-merge pr-comment pr-open pr-close pr-label bootstrap db-start db-reset db-migrate fixtures typegen env-check doctor design-fetch design-check \
        validate-plan workflows issues-sync next verify-task autopilot status gates db-tap test verify-fast verify e2e \
        e2e-ci smoke acceptance-staging load budgets conformance conformance-update stripe-catalogue

help: ## list targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

# ── Setup ─────────────────────────────────────────────────────────────────────────────────────────
bootstrap: ## install worker and web dependencies
	cd worker && uv sync
	@if [ -f apps/web/package.json ]; then pnpm --dir apps/web install; else echo "apps/web is scaffolded in T-007"; fi
db-start: ## start local Supabase (Docker)
	supabase start
db-reset: ## rebuild the local database from migrations
	supabase db reset
db-migrate: ## apply migrations the running local database lacks (a reused container); keeps its data
	@supabase migration up --local --include-all || { echo "db-migrate failed: fix the migration named above, or, if the local database has one supabase/migrations lacks (another branch's), run make db-reset (never migration repair)." >&2; exit 1; }
fixtures: ## synthetic labels with exact ground truth (needs ghostscript + poppler)
	cd worker && uv run python ../fixtures/synth/generate.py --out ../fixtures/synth/out
	@touch fixtures/synth/out/.built
typegen: ## regenerate database types for the web app
	@mkdir -p $(dir $(TYPES))
	supabase gen types typescript --local --schema app,ref,public > $(TYPES).tmp && mv $(TYPES).tmp $(TYPES) || { rm -f $(TYPES).tmp; exit 1; }

# ── Secrets and services ──────────────────────────────────────────────────────────────────────────
env-check: ## names present or missing in Infisical for ENV (never values); ALL=1 also requires later-task names
	bash scripts/env/check.sh $(ENV) $(if $(ALL),--all,)
doctor: ## prove every service for ENV, with Sentry and Langfuse round-trips (READONLY=1 for prod)
	$(RUN) uv run --no-project --with boto3 python scripts/doctor/doctor.py --env $(ENV) $(if $(READONLY),--readonly,)
stripe-catalogue: ## create or update the Stripe TEST catalogue from config/pricing.ts (ENV=dev only; DRY=1 previews)
	@[ "$(ENV)" = dev ] || { echo "stripe-catalogue runs for ENV=dev only: staging and prod run in GitHub Actions" >&2; exit 1; }
	$(RUN) node --no-warnings scripts/stripe/catalogue.ts $(if $(DRY),--dry-run,)

# ── Design ────────────────────────────────────────────────────────────────────────────────────────
design-fetch: ## download the design set listed in design/MANIFEST.json
	$(RUN) uv run --no-project --with google-auth --with requests python scripts/design/fetch.py
design-check: ## verify every design file by exact size
	python3 scripts/design/fetch.py --check

# ── Protocol ──────────────────────────────────────────────────────────────────────────────────────
validate-plan: ## plan/tasks.yaml is a valid DAG covering every workflow
	$(PY) scripts/protocol/validate-plan.py
workflows: ## regenerate docs/workflows and spec/acceptance.yaml from scripts/workflows/data.py
	$(PY) scripts/workflows/render.py
issues-sync: ## create or update one GitHub issue per task
	$(PY) scripts/protocol/sync-issues.py
next: ## claim the next ready task: LANE=db|worker|web|infra|content|any
	$(PY) scripts/protocol/next-task.py --lane $(LANE) --claim
pr-check: ## PR=123: may it merge (D-24)? lists every reason it may not
	$(PY) scripts/protocol/pr.py check $(PR)
pr-update: ## PR=123: bring it up to date with its base (GitHub's Update branch, a merge commit)
	$(PY) scripts/protocol/pr.py update $(PR)
pr-merge: ## PR=123: squash-merge, only if up to date, every required check green, no changes requested, threads resolved
	$(PY) scripts/protocol/pr.py merge $(PR)
# TITLE and BODY reach pr.py through the environment, never through the recipe text: written as TITLE="$(TITLE)" the
# shell would re-parse a title holding " ' $ or backticks. $(value …) keeps a value given on the make command line from
# being expanded by make; override beats the command-line definition so the raw value is what gets exported.
pr-comment: override export BODY := $(value BODY)
pr-open: override export TITLE := $(value TITLE)
pr-open: override export BODY := $(value BODY)
pr-comment: ## PR=123 BODY=file.md: comment on a PR or issue
	$(PY) scripts/protocol/pr.py comment $(PR)
pr-close: override export BODY := $(value BODY)
pr-close: override export REASON := $(value REASON)
pr-close: ## PR=123 BODY=file.md [REASON=not_planned]: comment why, then close issue or PR 123 (never a task issue)
	$(PY) scripts/protocol/pr.py close $(PR)
pr-label: override export LABEL := $(value LABEL)
pr-label: ## PR=123 LABEL=name: add needs-human, duplicate, question, bug or another label no automation trusts
	$(PY) scripts/protocol/pr.py label $(PR)
pr-open: ## TITLE='…' BODY=file.md: open a PR from the current branch into main (the body names its task; PR_DRY_RUN=1 prints the request instead)
	$(PY) scripts/protocol/pr.py open
verify-task: ## T=T-123: the fast suite, acceptance coverage and the task's checks
	bash scripts/protocol/verify-task.sh $(T)
autopilot: ## run tasks with Claude Code headless: LANE=web MAX_TASKS=3
	LANE=$(LANE) MAX_TASKS=$(or $(MAX_TASKS),1) bash scripts/autopilot/loop.sh
# Ready tasks over repository-scoped REST, as scripts/protocol/lib.py: Claude Code on the web refuses gh issue (GraphQL).
status: ## where the build stands
	@if [ -f .bootstrap-state ]; then echo "Bootstrap notes (this machine):"; sed 's/^/  /' .bootstrap-state; \
	  else echo "No local bootstrap notes (on the web, progress is the T-001…T-006 issues)"; fi
	@if [ -f CONFORMANCE.md ]; then sed -n '3p' CONFORMANCE.md; fi
	@repo="$$(printf '%s' "$${GH_REPO:-$$(git remote get-url origin)}" | sed -E 's#(\.git)?/*$$##; s#.*[:/]([^/:]+/[^/:]+)$$#\1#')"; \
	  echo "Ready tasks:"; gh api "repos/$$repo/issues?labels=task,status:ready&state=open&per_page=10" \
	    --jq '.[] | select(.pull_request | not) | "  #\(.number) \(.title)"' || echo "  (gh api failed: see above)"

# ── Tests ─────────────────────────────────────────────────────────────────────────────────────────
gates: ## all database tests: supabase/tests/gates and supabase/tests/app (and reports/database.tap)
	supabase test db
	@$(MAKE) --no-print-directory db-tap
db-tap: ## per-file TAP of the database tests into reports/database.tap, as CI writes it for conformance
	@mkdir -p reports && for f in $$(find supabase/tests -name '*.sql' | sort); do $(PSQL) < "$$f"; done > reports/database.tap
test: ## worker tests (JUnit in reports/worker.xml) and web unit tests (reports/web.xml)
	@$(FIXTURES_CURRENT) || $(MAKE) fixtures
	@mkdir -p reports
	cd worker && uv run pytest -q --junitxml=../reports/worker.xml
	@if [ -f apps/web/package.json ]; then $(WEB_TEST); fi
verify-fast: ## what the Claude Code Stop hook runs
	@supabase status >/dev/null 2>&1 || supabase start
	@$(MAKE) --no-print-directory db-migrate
	supabase test db
	@$(FIXTURES_CURRENT) || $(MAKE) fixtures
	@mkdir -p reports
	cd worker && uv run ruff check . && uv run pytest -q --junitxml=../reports/worker.xml
	@if [ -f apps/web/package.json ]; then pnpm --dir apps/web lint && pnpm --dir apps/web typecheck && $(WEB_TEST); fi
	$(PY) scripts/protocol/validate-plan.py
	$(PY) -m unittest discover -s scripts/protocol -p 'test_*.py'
	$(PY) -m unittest discover -s scripts/conformance -p 'test_*.py'
	$(PY) -m unittest discover -s scripts/content -p 'test_*.py'
	$(PY) scripts/workflows/render.py --check
	python3 -m unittest discover -s scripts/env -p 'test_*.py'
	python3 -m unittest discover -s scripts/doctor -p 'test_*.py'
	python3 -m unittest discover -s scripts/deploy -p 'test_*.py'
	python3 -m unittest discover -s scripts/drill -p 'test_*.py'
	python3 -m unittest discover -s scripts/runbooks -p 'test_*.py'
	$(PY) -m unittest discover -s scripts/load -p 'test_*.py'
	node --no-warnings --test scripts/stripe/*.test.ts
verify: verify-fast e2e ## everything CI runs
e2e: ## full-stack end-to-end on the local stack
	@if [ -f apps/web/package.json ]; then bash scripts/ci/e2e.sh; else echo "apps/web is scaffolded in T-007"; fi
e2e-ci: e2e ## CI entry point for the end-to-end job
smoke: ## @smoke suite against a deployed environment (ENV=staging|prod; BASE_URL, else APP_BASE_URL)
	@if [ -f apps/web/package.json ]; then mkdir -p reports && BASE_URL="$${BASE_URL:-$$APP_BASE_URL}" SMOKE_ENV="$(ENV)" PLAYWRIGHT_JUNIT_OUTPUT_NAME="$(CURDIR)/reports/smoke-$(ENV).xml" pnpm --dir apps/web e2e --grep @smoke --reporter=junit,list; else echo "apps/web is scaffolded in T-007"; fi
acceptance-staging: ## the full acceptance suite against staging (nightly)
	@# Staging's Infisical holds the canonical names (config/secrets.yaml); the specs read the web's NEXT_PUBLIC_* names,
	@# as scripts/ci/e2e.sh exports them locally. Without them haveStack() skipped 185 of 307 tests (2/150 IDs, #85).
	@if [ -f apps/web/package.json ]; then mkdir -p reports && NEXT_PUBLIC_SUPABASE_URL="$${NEXT_PUBLIC_SUPABASE_URL:-$$SUPABASE_URL}" NEXT_PUBLIC_SUPABASE_ANON_KEY="$${NEXT_PUBLIC_SUPABASE_ANON_KEY:-$$SUPABASE_ANON_KEY}" BASE_URL="$$APP_BASE_URL" PLAYWRIGHT_JUNIT_OUTPUT_NAME="$(CURDIR)/reports/acceptance-staging.xml" pnpm --dir apps/web e2e --grep-invert @local-only --reporter=junit,list; fi
load: ## every budget in spec/nfr.yaml under load: PROFILE=local|ci (staging runs only from nightly.yml, docs/13); reports/LOAD.md
	bash scripts/load/run.sh $(or $(PROFILE),local)
budgets: ## every budget in spec/nfr.yaml and the tests that name it, and the checks that read the repository
	$(PY) scripts/load/budgets.py coverage
	$(PY) scripts/load/budgets.py static
conformance: ## CONFORMANCE.md from local reports
	$(PY) scripts/conformance/report.py
conformance-update: ## add newly passing acceptance IDs to the baseline (it never shrinks)
	$(PY) scripts/conformance/report.py --update-baseline
