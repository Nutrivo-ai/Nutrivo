-- Audit finding 1 (founder decision on #38, 8 Dec 2026): app.refresh_expired_registrations marks a market still
-- 'registered' as 'expired' once its latest registration's expiry date has passed, so it never displays Clear
-- (non-negotiable 8); it leaves current and other workspaces' registrations alone, is idempotent, and only the service
-- role may run it. Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(8);
set local client_min_messages = warning;

insert into app.workspaces (id, name) values ('20000000-0000-4000-8860-00000000000a','Workspace A');
insert into app.families (id, workspace_id, name)
values ('30000000-0000-4000-8860-00000000000a','20000000-0000-4000-8860-00000000000a','Cats');
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8860-0000000000a1','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Lapsed','active'),
  ('40000000-0000-4000-8860-0000000000a2','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Current','active'),
  ('40000000-0000-4000-8860-0000000000a3','20000000-0000-4000-8860-00000000000a','30000000-0000-4000-8860-00000000000a','Renewed','active');
insert into app.product_nodes (product_id, node_id, workspace_id, registration_state) values
  ('40000000-0000-4000-8860-0000000000a1','EU-SE','20000000-0000-4000-8860-00000000000a','registered'),
  ('40000000-0000-4000-8860-0000000000a2','EU-SE','20000000-0000-4000-8860-00000000000a','registered'),
  ('40000000-0000-4000-8860-0000000000a3','EU-SE','20000000-0000-4000-8860-00000000000a','registered');
-- Lapsed: expired yesterday. Current: expires next year. Renewed: an old expired row, then a newer current one.
insert into app.registrations (workspace_id, product_id, node_id, number, expires_at, created_at) values
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a1','EU-SE','SE-1', current_date - 1, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a2','EU-SE','SE-2', current_date + 365, now() - interval '2 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a3','EU-SE','SE-3', current_date - 30, now() - interval '40 days'),
  ('20000000-0000-4000-8860-00000000000a','40000000-0000-4000-8860-0000000000a3','EU-SE','SE-3b', current_date + 365, now() - interval '1 day');

create function pg_temp.reg(p text) returns text language sql as $$
  select registration_state from app.product_nodes where product_id = p::uuid and node_id = 'EU-SE'
$$;

select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8860-000000000001","role":"authenticated"}', true);
set local role authenticated;
select throws_ok($$ select app.refresh_expired_registrations('t') $$, '42501', null,
                 'a member cannot run the registration refresh');
reset role;
select set_config('request.jwt.claims', '{"role":"service_role"}', true);

select is(app.refresh_expired_registrations('t') ->> 'expired', '1', 'one lapsed registration is marked expired');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a1'), 'expired', 'the lapsed market is now expired');
select isnt((select display_state from app.product_nodes
             where product_id = '40000000-0000-4000-8860-0000000000a1' and node_id = 'EU-SE'), 'clear',
            'an expired registration never displays Clear (non-negotiable 8)');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a2'), 'registered', 'a current registration stays registered');
select is(pg_temp.reg('40000000-0000-4000-8860-0000000000a3'), 'registered',
          'the latest registration decides: a renewal keeps the market registered');
select is(app.refresh_expired_registrations('t') ->> 'expired', '0', 'a second run the same day changes nothing');
select ok(exists (select 1 from cron.job where jobname = 'registration-refresh' and schedule = '47 5 * * *')
          or not exists (select 1 from pg_available_extensions where name = 'pg_cron'),
          'the daily refresh is scheduled at 05:47 UTC where pg_cron exists');

select * from finish();
rollback;
