-- T-1204 (D-44): app.audit_events.channel is 'ui' by default, set by private.write_audit with no caller change, 'assistant'
-- only when the transaction says so (a confirmed proposal, T-1208), 'mcp' reserved and refused; insert-only still, and a
-- member reads it only in their own workspace. Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(10);
set local client_min_messages = warning;

insert into auth.users (id, email) values
  ('00000000-0000-4000-8880-0000000000a1','ada@a.test'), ('00000000-0000-4000-8880-0000000000b1','bo@b.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8880-0000000000a1','00000000-0000-4000-8880-0000000000a1','Ada Test','ada@a.test'),
  ('10000000-0000-4000-8880-0000000000b1','00000000-0000-4000-8880-0000000000b1','Bo Test','bo@b.test');
insert into app.workspaces (id, name) values ('20000000-0000-4000-8880-00000000000a','Workspace A'),
                                             ('20000000-0000-4000-8880-00000000000b','Workspace B');
insert into app.memberships (workspace_id, person_id, role, is_external) values
  ('20000000-0000-4000-8880-00000000000a','10000000-0000-4000-8880-0000000000a1','admin',true),
  ('20000000-0000-4000-8880-00000000000b','10000000-0000-4000-8880-0000000000b1','admin',false);

select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8880-0000000000a1","role":"authenticated"}', true);
select private.write_audit('20000000-0000-4000-8880-00000000000a', 't1204.ui', 'product', 'p1');
select is((select channel from app.audit_events where kind = 't1204.ui'), 'ui',
          '[O02.main] an event written through private.write_audit with no channel set is ui');
select is((select actor_is_external from app.audit_events where kind = 't1204.ui'), true,
          '[O02.must.1] the channel sits beside the external flag stamped at write time');

select set_config('nutrivo.audit_channel', 'assistant', true);
select private.write_audit('20000000-0000-4000-8880-00000000000a', 't1204.assistant', 'product', 'p1');
select is((select channel from app.audit_events where kind = 't1204.assistant'), 'assistant',
          'a confirmed proposal (T-1208) sets the transaction''s channel and the same write records assistant');
select set_config('nutrivo.audit_channel', 'mcp', true);
select throws_ok($$ select private.write_audit('20000000-0000-4000-8880-00000000000a', 't1204.mcp', 'product', 'p1') $$,
                 '22023', null, 'mcp is reserved: write_audit refuses it until MCP is specified');
select set_config('nutrivo.audit_channel', '', true);

insert into app.audit_events (workspace_id, kind, object_type, object_id)
values ('20000000-0000-4000-8880-00000000000b', 't1204.direct', 'session', 's1');
select is((select channel from app.audit_events where kind = 't1204.direct'), 'ui',
          'a row written directly (such as the auth-session events) takes the default ui');
select throws_ok($$ insert into app.audit_events (workspace_id, kind, object_type, object_id, channel)
                    values ('20000000-0000-4000-8880-00000000000b', 't1204.bad', 'x', 'y', 'email') $$,
                 '23514', null, 'any other channel is refused by the check constraint');
select ok(not exists (select 1 from app.audit_events where channel is null), 'every row has a channel');

set local role authenticated;
select is((select count(*)::int from app.audit_events where kind like 't1204.%'), 2,
          'a member reads the channel of their own workspace''s events only');
select throws_ok($$ update app.audit_events set channel = 'assistant' where kind = 't1204.ui' $$, '42501', null,
                 'a member cannot change a channel');
reset role;
select throws_ok($$ update app.audit_events set channel = 'assistant' where kind = 't1204.ui' $$, null, null,
                 'audit events stay insert-only: not even the owner changes a channel');

select * from finish();
rollback;
