-- Tenant-isolation sweep finding (#470), fixed by 20261206195818: app.invite_member refuses a scoped family of another
-- workspace, as app.change_member does, and still accepts its own families or no family scope (null = all families).
-- Like change_member it also refuses an empty scope array and an unknown market.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(7);
set local client_min_messages = warning;

-- ─── Workspace A: Alice (admin), family A1. Workspace B: Bob (admin), family B1. ──────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8131-0000000000a1','alice@a.test'), ('00000000-0000-4000-8131-0000000000b1','bob@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8131-%';
insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8131-00000000000a','Workspace A'), ('20000000-0000-4000-8131-00000000000b','Workspace B');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8131-00000000000a','10000000-0000-4000-8131-0000000000a1','admin'),
  ('20000000-0000-4000-8131-00000000000b','10000000-0000-4000-8131-0000000000b1','admin');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8131-0000000000a1','20000000-0000-4000-8131-00000000000a','Family A1'),
  ('30000000-0000-4000-8131-0000000000b1','20000000-0000-4000-8131-00000000000b','Family B1');

select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8131-0000000000b1","role":"authenticated"}', true);
set local role authenticated;

select throws_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'mallory@x.test', 'viewer', false,
                              array['30000000-0000-4000-8131-0000000000a1']::uuid[]) $$,
  '22023', 'a scoped family is not in this workspace',
  'tenant isolation: B cannot scope its invitation to a family of workspace A');

select throws_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'mallory@x.test', 'viewer', false,
                              array['30000000-0000-4000-8131-0000000000b1','30000000-0000-4000-8131-0000000000a1']::uuid[]) $$,
  '22023', 'a scoped family is not in this workspace',
  'tenant isolation: one foreign family among its own is refused too');

select lives_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'own@x.test', 'viewer', false,
                              array['30000000-0000-4000-8131-0000000000b1']::uuid[]) $$,
  'B can scope an invitation to its own family');

select throws_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'empty@x.test', 'viewer', false, '{}'::uuid[]) $$,
  '22023', 'a scope lists at least one family or market; null means all of them',
  'an empty family scope is refused (null means all families)');

select throws_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'nomkt@x.test', 'viewer', false, null,
                              array['XX-ZZ']::text[]) $$,
  '22023', 'a scoped market is not a known jurisdiction',
  'an unknown market is refused');

select lives_ok(
  $$ select app.invite_member('20000000-0000-4000-8131-00000000000b', 'mkt@x.test', 'viewer', false, null,
                              array['EU-DE']::text[]) $$,
  'a known market scope is accepted');

reset role;
select is((select count(*)::int from app.invitations
           where workspace_id = '20000000-0000-4000-8131-00000000000b'
             and '30000000-0000-4000-8131-0000000000a1' = any(scope_family_ids)),
          0, 'no invitation of B carries a family of A');

select * from finish();
rollback;
