-- Incident #667 · a job 'queued' with no pgmq message is re-sent, a bounded number of times, then failed visibly.
--
-- A job's message can be lost outside the enqueue path (on the local stack, a test's pgmq.purge_queue on a database a
-- running worker shares, #667). Without this sweep nothing re-sends it, fails it or reports it: the person waits on a
-- spinner forever (docs/18, "Fail visibly"). The worker calls private.resend_lost_jobs from its reaper pass, inside the
-- Sentry check-in 'job-lost-sweep', and reports each re-send.
--
-- Expand only: one column with a default, so the previous worker and web keep working unchanged.

alter table app.jobs add column resends smallint not null default 0;
comment on column app.jobs.resends is
  'How many times the lost-message sweep re-sent this job''s pgmq message (incident #667, docs/18). Reset when a '
  'finished job is queued again.';

-- A person's retry of a finished job (app.retry_extraction, app.request_envelope) is a new request: its re-sends start
-- again. The reaper's running → queued requeue is not a new request and keeps the count.
create function private.jobs_reset_resends() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  new.resends := 0;
  return new;
end $$;
revoke all on function private.jobs_reset_resends() from public, anon, authenticated;
create trigger jobs_reset_resends before update of status on app.jobs
  for each row when (old.status in ('failed', 'cancelled', 'succeeded') and new.status = 'queued')
  execute function private.jobs_reset_resends();

-- Service role only (the worker's reaper pass). For each job 'queued' for over p_lost_after_s seconds whose queue holds
-- no message for it, in one transaction:
-- - fewer than p_max_resends re-sends so far: send a fresh {job_id} message, count it and restart the clock;
-- - otherwise: mark it 'failed' with the reason code 'job_lost' in last_error (the person sees "retry").
-- A message that is only hidden (read, backing off) still counts as present, so a job that is retrying is never
-- touched. Rows are locked with skip locked, so a concurrent sweep or a person's retry never double-sends; a duplicate
-- message would still be harmless, since the worker's claim runs a job once (docs/18, "Claim").
-- Candidates are chosen set-based, per kind, with the "no message" test before the limit, so a backlog of healthy
-- queued jobs never hides a lost one. At most p_limit jobs per pass, oldest first within a kind; the next pass takes
-- the rest.
create function private.resend_lost_jobs(p_lost_after_s int default 300, p_max_resends int default 3,
                                         p_limit int default 500)
returns table (job_id uuid, kind text, workspace_id uuid, status text, resends int)
language plpgsql security definer set search_path = '' as $$
declare r record; v_present boolean; v_kind text; v_left int := p_limit;
begin
  if not private.is_service_caller() then
    raise exception 'the lost-job sweep is run by the worker only' using errcode = '42501';
  end if;
  if p_lost_after_s is null or p_lost_after_s < 60 or p_max_resends is null or p_max_resends < 1
     or p_limit is null or p_limit < 1 then
    raise exception 'the sweep needs lost_after_s >= 60, max_resends >= 1 and limit >= 1' using errcode = '22023';
  end if;
  if to_regnamespace('pgmq') is null then return; end if;

  for v_kind in
    select distinct j.kind from app.jobs j
    where j.status = 'queued' and j.updated_at < now() - make_interval(secs => p_lost_after_s)
    order by 1
  loop
    exit when v_left <= 0;
    if to_regclass(format('pgmq.%I', 'q_' || v_kind)) is null then
      raise warning 'lost-job sweep: no queue pgmq.q_% for queued jobs of that kind', v_kind;
      continue;
    end if;
    for r in execute format(
      'select j.id, j.kind, j.workspace_id, j.resends, j.attempts from app.jobs j
        where j.kind = $1 and j.status = ''queued'' and j.updated_at < now() - make_interval(secs => $2)
          and not exists (select 1 from pgmq.%I q where q.message ->> ''job_id'' = j.id::text)
        order by j.updated_at
        limit $3
        for update of j skip locked', 'q_' || v_kind) using v_kind, p_lost_after_s, v_left
    loop
      -- Re-checked under the row lock: a sender that committed between the scan and the lock is seen here.
      execute format('select exists (select 1 from pgmq.%I q where q.message ->> ''job_id'' = $1)', 'q_' || r.kind)
        into v_present using r.id::text;
      if v_present then continue; end if;
      v_left := v_left - 1;

      if r.resends >= p_max_resends then
        update app.jobs j set status = 'failed', updated_at = now(),
               last_error = format('job_lost: queued with no queue message after %s re-sends', r.resends)
        where j.id = r.id;
        perform private.write_audit(r.workspace_id, 'job.lost', 'job', r.id::text,
                                    jsonb_build_object('status', 'queued', 'resends', r.resends, 'attempts', r.attempts),
                                    jsonb_build_object('status', 'failed', 'reason', 'job_lost'));
        job_id := r.id; kind := r.kind; workspace_id := r.workspace_id; status := 'failed'; resends := r.resends;
      else
        update app.jobs j set resends = j.resends + 1, updated_at = now() where j.id = r.id;
        perform pgmq.send(r.kind, jsonb_build_object('job_id', r.id));
        perform private.write_audit(r.workspace_id, 'job.resent', 'job', r.id::text,
                                    jsonb_build_object('resends', r.resends, 'attempts', r.attempts),
                                    jsonb_build_object('resends', r.resends + 1, 'reason', 'job_lost'));
        job_id := r.id; kind := r.kind; workspace_id := r.workspace_id; status := 'queued'; resends := r.resends + 1;
      end if;
      return next;
    end loop;
  end loop;
end $$;
revoke all on function private.resend_lost_jobs(int, int, int) from public, anon, authenticated;
grant execute on function private.resend_lost_jobs(int, int, int) to service_role;

-- The sweep's lookup: queued jobs by age.
create index jobs_queued_updated on app.jobs (updated_at) where status = 'queued';
