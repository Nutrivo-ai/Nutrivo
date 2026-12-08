-- Audit finding 1 (founder decision on #38, 8 Dec 2026): a registration whose expiry date has passed is marked expired
-- every day, so a lapsed registration never keeps showing as registered, and its market never displays Clear
-- (non-negotiable 8). Until now only app.record_registration and the worker after a check refreshed the state.
-- Additive only (expand): one job kind and queue, two service-role functions and a daily pg_cron schedule.
--
-- Once a day pg_cron queues one 'registration_refresh' job (05:47 UTC, keyed by the UTC date). The worker runs it
-- inside the Sentry cron check-in 'registration-refresh' (docs/17) and calls app.refresh_expired_registrations,
-- which re-derives the state (private.refresh_registration_state, D06) of every market still marked registered whose
-- latest registration has expired. Idempotent: a rerun the same day finds nothing more to change. No notice is sent
-- (#70 Q2: no template exists for registrations).

-- ─── Job kind 'registration_refresh' (expand) ─────────────────────────────────────────────────────────────────────
alter table app.jobs drop constraint jobs_kind_check;
alter table app.jobs add constraint jobs_kind_check
  check (kind in ('extract','check','recheck','bulk_recheck','report','export','notify','session_revoke','diff_fanout',
                  'billing_sync','billing_reconcile','recipe_overage','dunning','scan','expiry_reminders',
                  'envelope','rate_purge','registration_refresh')) not valid;
alter table app.jobs validate constraint jobs_kind_check;

do $$
begin
  if to_regnamespace('pgmq') is not null then
    perform pgmq.create('registration_refresh');
  end if;
end $$;

create function app.refresh_expired_registrations(p_ref text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_row record; v_n int := 0;
begin
  perform private.require_service();
  for v_row in
    select pn.workspace_id, pn.product_id, pn.node_id
      from app.product_nodes pn
     where pn.registration_state = 'registered'
       and exists (select 1 from (select r.expires_at from app.registrations r
                                   where r.product_id = pn.product_id and r.node_id = pn.node_id
                                   order by r.created_at desc, r.id desc limit 1) latest
                    where latest.expires_at is not null and latest.expires_at < current_date)
  loop
    -- Lock the market first, so a renewal recorded meanwhile is either seen here or waits for this transaction; a
    -- market no longer registered (renewed, or changed since the scan) is left alone.
    perform 1 from app.product_nodes
      where product_id = v_row.product_id and node_id = v_row.node_id and registration_state = 'registered'
      for update;
    continue when not found;
    if private.refresh_registration_state(v_row.product_id, v_row.node_id) = 'expired' then
      v_n := v_n + 1;
      -- Audited like app.record_registration, so a market that turns Blocked overnight says why.
      perform private.write_audit(v_row.workspace_id, 'registration.expired', 'product', v_row.product_id::text,
                                  jsonb_build_object('registration_state', 'registered'),
                                  jsonb_build_object('registration_state', 'expired', 'node', v_row.node_id,
                                                     'job_ref', p_ref));
    end if;
  end loop;
  return jsonb_build_object('expired', v_n);
end $$;
revoke all on function app.refresh_expired_registrations(text) from public, anon, authenticated;
grant execute on function app.refresh_expired_registrations(text) to service_role;

create function private.enqueue_registration_refresh() returns uuid
language plpgsql security definer set search_path = '' as $$
begin
  perform private.require_service();
  return private.enqueue('registration_refresh', null,
                         'registration_refresh:' || to_char(now() at time zone 'UTC', 'YYYY-MM-DD'), '{}'::jsonb);
end $$;
revoke all on function private.enqueue_registration_refresh() from public, anon, authenticated;
grant execute on function private.enqueue_registration_refresh() to service_role;

do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron') then
    create extension if not exists pg_cron;
    perform cron.schedule('registration-refresh', '47 5 * * *', 'select private.enqueue_registration_refresh()');
  else
    raise notice 'pg_cron is not available: the daily registration refresh is not scheduled';
  end if;
end $$;
