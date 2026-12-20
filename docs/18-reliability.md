# 18 · Reliability: how production heals itself

| Failure | Detected by | Automatic response | A person is told when |
|---|---|---|---|
| Worker crashes | Render restart; Sentry heartbeat cron | Render restarts it; pgmq redelivers unacknowledged jobs after the visibility timeout | Heartbeat missing for 5 minutes |
| Job throws | Sentry error | Retry with backoff, up to 5 attempts; handlers are idempotent | After the 5th attempt: job `failed`, user sees "retry", Sentry issue |
| Worker dies mid-job | Reaper (pg_cron, every 5 min): `running` for over 15 min | Requeued | Requeued twice |
| Job message lost (#667) | Lost-message sweep in the reaper pass: `queued` for over 5 min with no message in its queue | Message re-sent, up to 3 times; then `failed` with `job_lost` | Every re-send (Sentry warning); the give-up (Sentry error, user sees "retry") |
| Model provider outage | Error rate; circuit breaker | No second provider for customer data (D-11): the job retries, then claim rules are withheld as `model_unavailable`, never passed | Breaker open for 10 minutes |
| Email provider failure | Send errors | Retry from the queue | Persisting for an hour |
| Missed Stripe webhook | Daily reconciliation against the Stripe API | Mirror corrected | Any correction made |
| Bad web deploy | Post-deploy smoke tests | Vercel instant rollback to the previous deployment | Always (incident issue) |
| Bad worker deploy | Smoke tests; error spike | Render rollback to the previous deploy | Always |
| Bad migration | Applied to staging first, then smoke tests | None automatic: fix forward with a new migration; point-in-time recovery for disasters | Always |
| Overload | Queue depth; p95 latency | Backpressure (bounded concurrency per job kind); rate limits on RPCs and Edge Functions | Budgets exceeded |
| Feature misbehaving | Sentry, PostHog | Kill-switch flag off | Always |
| Expired or rotated key | Nightly doctor | — | Next morning |

## The job runtime (worker, T-008)
- **Messages.** A pgmq message carries only `{job_id}`; one queue per kind. A kind with no registered handler is not
  polled.
- **Claim.** A job is claimed with a conditional update: either `queued`, or `running` with `updated_at` older than
  the 15-minute lease. A job that is already `succeeded`, `failed` or `cancelled` never runs again; its duplicate
  message is deleted. A job held by a live worker keeps its message hidden for another lease.
- **Lease.** While a handler runs, its message stays hidden for the lease. A handler that runs longer than that calls
  `ctx.heartbeat()`, which also publishes `app.jobs.progress`.
- **Success.** The status is committed first, then the message is deleted.
- **Failure.**
  - Each failure retries with exponential backoff (10 s · 2^(attempt-1), capped at 15 min, with jitter), applied
    through the message's visibility timeout.
  - The 5th failure, or a `PermanentJobError`, marks the job `failed` with a safe `last_error`, archives the message
    and reports to Sentry.
- **Concurrency.** Bounded per kind (`WORKER_CONCURRENCY`, default 1, or the handler's own limit).
- **Shutdown.** SIGTERM stops polling and drains the jobs in flight.
- **Reaper.**
  - It runs inside the worker every 5 minutes (also `nutrivo reap`), with the Sentry `job-reaper` check-in.
  - It requeues jobs `running` past the lease with a fresh message; a job with no attempts left becomes `failed`
    instead.
  - It warns Sentry when a reaped job has run at least twice.
- **Lost-message sweep (incident #667).**
  - In the same pass, with the Sentry `job-lost-sweep` check-in, the worker calls `private.resend_lost_jobs`. A job
    `queued` for over `lost_after_s` (default 300 s) whose queue holds no message for it, visible or hidden, gets a
    fresh `{job_id}` message, `app.jobs.resends` + 1 and its clock restarted. A job lost again after `max_resends`
    (default 3) re-sends is set `failed` with `last_error` `job_lost: …`; the person sees the usual "retry". Each
    re-send and each give-up is audited (`job.resent`, `job.lost`) and is a Sentry event.
  - Defaults, chosen conservatively because nothing was written down: 5 minutes is well past any enqueue commit and
    any normal pickup (the loop polls every second), and a message hidden for a retry backoff still counts as present,
    so a backing-off job is never touched. Three re-sends spread over at least 15 minutes, then fail visibly.
  - Safe against double sends: rows are locked with `skip locked`, and a duplicate message is harmless anyway, since
    the claim runs a job once (a second message for a running job is hidden, for a finished one deleted).
  - Candidates are chosen per kind with the "no message" test before the limit (an anti-join on the queue), so a
    backlog of healthy queued jobs never hides a lost one; each is re-checked under its row lock.
  - At most 500 jobs a pass, oldest first within a kind. A person's retry of a finished job resets `resends` to 0; the reaper's
    requeue keeps it.
  - Root cause of #667: on the local stack, a worker test's `pgmq.purge_queue` ran while `make load`'s worker shared
    the database, deleting that run's message without a claim or an archive row. Tests now purge only through
    `tests/pgtest.purge_queue`, which fails while any `nutrivo work` connection (`application_name`
    `nutrivo-worker:work`) is open.
  - Whether it should move to pg_cron (a db-lane change) was raised on issue #17 (T-008, closed) and is not
    planned; a db-lane task can propose it.

## Rules that make this work
- **Idempotency.** Every job is keyed and every write is idempotent; unique constraints make repeated effects
  impossible.
- **Migrations are expand, migrate, contract.** Each migration works with the previous worker and web release, since
  deploy order is database, worker, web. Nothing destructive lands in the same release as the code that stops using
  it.
- **Fail visibly.** No silent failures: every terminal job state is shown to the user and recorded in Sentry.
- **Withhold rather than guess.** An unavailable dependency produces Not assessed with a reason, never Clear.
- **Backups.** Point-in-time recovery on production, with a restore drill monthly (T-1101): the prod doctor's `pitr`
  check fails while PITR is off, and a founder restores into a new project from the dashboard, then the `restore-drill`
  workflow checks the copy and records the drill (docs/runbooks/restore-drill.md).
- **Runbooks.** What a person does around these automatic responses is in docs/runbooks/: incident response,
  rollback, the in-place point-in-time restore of production (pitr-restore.md) and the drill; onboarding a pilot is
  docs/pilot-runbook.md. `scripts/runbooks/test_runbooks.py` fails CI when a runbook names a workflow, script, make
  target, Sentry monitor, doctor check, label or RPC that does not exist (T-1106).

## Service levels (spec/nfr.yaml)
- **Availability:** app 99.5% monthly; public verification 99.9%.
- **Speed:** check completion p95 under 2 minutes for a 10-page artwork; verification p95 under 300 ms.
- **Error budget:** when it is spent, feature work stops until reliability is restored.
