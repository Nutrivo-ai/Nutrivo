-- Audit finding 1 (founder decision on #38, 8 Dec 2026): app.refresh_expired_registrations marks a market still
-- 'registered' as 'expired' once its latest registration's expiry date has passed, so it never displays Clear
-- (non-negotiable 8); it leaves current and other workspaces' registrations alone, is idempotent, and only the service
-- role may run it. Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(15);
set local client_min_messages = warning;

insert into app.workspaces (id, name) values ('20000000-0000-4000-8860-00000000000a','Workspace A'),
                                             ('20000000-0000-4000-8860-00000000000b','Workspace B');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8860-00000000000a','20000000-0000-4000-8860-00000000000a','Cats'),
  ('30000000-0000-4000-8860-00000000000b','20000000-0000-4000-8860-00000000000b','Dogs');
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8860-0000000000a1','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Lapsed','active'),
  ('40000000-0000-4000-8860-0000000000a2','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Current','active'),
  ('40000000-0000-4000-8860-0000000000a3','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Renewed','active'),
  ('40000000-0000-4000-8860-0000000000a4','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','No expiry','active'),
  ('40000000-0000-4000-8860-0000000000b1','20000000-0000-4000-8860-00000000000b','30000000-0000-4000-8860-00000000000b','Other current','active'),
  ('40000000-0000-4000-8860-0000000000b2','20000000-0000-4000-8860-00000000000b','30000000-0000-4000-8860-00000000000b','Other lapsed','active');
-- Clear needs a fully encoded market (the verdict guard downgrades anything else): a synthetic ruleset, rolled back.
insert into ref.ruleset_versions (id, notes) values ('TEST-T860-ENCODED', 'synthetic pgTAP fixture, rolled back');
insert into ref.coverage_nodes (ruleset_version, node_id, domain, state)
select 'TEST-T860-ENCODED', 'EU-SE', d, 'complete'
from unnest(array['mandatory_particulars','composition','claims_wording','type_geometry','language','registration']) d;
insert into app.product_nodes (product_id, node_id, workspace_id, registration_state, label_state, ruleset_version) values
  ('40000000-0000-4000-8860-0000000000a1','EU-SE','20000000-0000-4000-8860-00000000000a','registered','clear',
   'TEST-T860-ENCODED');
insert into app.product_nodes (product_id, node_id, workspace_id, registration_state) values
  ('40000000-0000-4000-8860-0000000000a4','EU-SE','20000000-0000-4000-8860-00000000000a','registered'),
  ('40000000-0000-4000-8860-0000000000b1','EU-SE','20000000-0000-4000-8860-00000000000b','registered'),
  ('40000000-0000-4000-8860-0000000000b2','EU-SE','20000000-0000-4000-8860-00000000000b','registered'),
  ('40000000-0000-4000-8860-0000000000a2','EU-SE','20000000-0000-4000-8860-00000000000a','registered'),
  ('40000000-0000-4000-8860-0000000000a3','EU-SE','20000000-0000-4000-8860-00000000000a','registered');
-- Lapsed: expired yesterday. Current: expires next year. Renewed: an old expired row, then a newer current one.
insert into app.registrations (workspace_id, product_id, node_id, number, expires_at, created_at) values
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a1','EU-SE','SE-1', current_date - 1, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a2','EU-SE','SE-2', current_date + 365, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a3','EU-SE','SE-3', current_date - 30, now() - interval '40 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a3','EU-SE','SE-3b', current_date + 365, now() - interval '1 day'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a4','EU-SE','SE-4', null, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000b','40000000-0000-4000-8860-0000000000b1','EU-SE','SE-B', current_date + 30, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000b','40000000-0000-4000-8860-0000000000b2','EU-SE','SE-B2', current_date - 3, now() - interval '9 days');

create function pg_temp.reg(p text) returns text language sql as $$
  select registration_state from app.product_nodes where product_id = p::uuid and node_id = 'EU-SE'
$$;

select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8860-000000000001","role":"authenticated"}', true);
set local role authenticated;
select throws_ok($$ select app.refresh_expired_registrations('t') $$, '42501', null,
                 'a member cannot run the registration refresh');
reset role;
select set_config('request.jwt.claims', '{"role":"service_role"}', true);

select is((select display_state from app.product_nodes
            where product_id = '40000000-0000-4000-8860-0000000000a1' and node_id = 'EU-SE'), 'clear',
          'before the refresh, a clear label with a lapsed registration still displays Clear');
select is(app.refresh_expired_registrations('t') ->> 'expired', '2', 'both lapsed registrations are marked expired');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a1'), 'expired', 'the lapsed market is now expired');
select is((select display_state from app.product_nodes
            where product_id = '40000000-0000-4000-8860-0000000000a1' and node_id = 'EU-SE'), 'blocked',
          '[D06.must.1] after it, the clear label with an expired registration displays Blocked (non-negotiable 8)');
select ok(exists (select 1 from app.audit_events where kind = 'registration.expired'
                  and object_id = '40000000-0000-4000-8860-0000000000a1' and after ->> 'job_ref' = 't'),
          'the change is audited with the job reference');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a4'), 'registered', 'a registration with no expiry date stays registered');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000b2'), 'expired',
          'the refresh runs for every workspace: a lapsed registration in another workspace is expired too');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000b1'), 'registered', 'a current registration in another workspace stays registered');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a2'), 'registered', 'a current registration stays registered');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a3'), 'registered',
          'the latest registration decides: a renewal keeps the market registered');
select is(app.refresh_expired_registrations('t') ->> 'expired', '0', 'a second run the same day changes nothing');
select ok(exists (select 1 from cron.job where jobname = 'registration-refresh' and schedule = '47 5 * * *')
          or not exists (select 1 from pg_available_extensions where name = 'pg_cron'),
          'the daily refresh is scheduled at 05:47 UTC where pg_cron exists');
select ok(private.enqueue_registration_refresh() is not null, 'the daily registration_refresh job can be queued (a known job kind)');
select ok(not has_function_privilege('authenticated', 'private.enqueue_registration_refresh()', 'execute')
          and not has_function_privilege('anon', 'private.enqueue_registration_refresh()', 'execute')
          and not has_function_privilege('authenticated', 'app.refresh_expired_registrations(text)', 'execute'),
          'only the service role queues or runs the refresh');

select * from finish();
rollback;
