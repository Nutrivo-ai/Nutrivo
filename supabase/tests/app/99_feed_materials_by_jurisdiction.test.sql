-- T-1148 (#684) · The Catalogue of feed materials by jurisdiction (D-48, D-49): existing rows are EU, the previous
-- release keeps working, and nothing but the EU catalogue stands until the contract step. That each panel reads its own
-- catalogue only is proved where panels are read: worker/tests/test_feed_materials_pg.py.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(15);
set local client_min_messages = warning;

insert into auth.users (id, email) values ('00000000-0000-4000-8148-0000000000a1', 'alice@t1148.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8148-0000000000a1', '00000000-0000-4000-8148-0000000000a1', 'alice', 'alice@t1148.test');
insert into app.workspaces (id, name, plan, status) values
  ('20000000-0000-4000-8148-00000000000a', 'T-1148', 'basic', 'active');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8148-00000000000a', '20000000-0000-4000-8148-00000000000a', 'Family');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8148-00000000000a', '10000000-0000-4000-8148-0000000000a1', 'editor');
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8148-000000000001', '20000000-0000-4000-8148-00000000000a',
   '30000000-0000-4000-8148-00000000000a', 'Product', 'brief');
insert into app.product_nodes (product_id, node_id, workspace_id) values
  ('40000000-0000-4000-8148-000000000001', 'UK-GB', '20000000-0000-4000-8148-00000000000a');

-- ─── The previous release still works ────────────────────────────────────────────────────────────
-- Synthetic rows for this test only (rolled back): never regulatory content.
select is((select pg_get_constraintdef(oid) from pg_constraint
           where conrelid = 'ref.feed_materials'::regclass and contype = 'p'), 'PRIMARY KEY (number)',
          '[T-1148] the previous release keeps the key its importer writes by');
select lives_ok($$insert into ref.feed_materials (number, names) values ('TEST.1148.1', '{"en": "Test"}')
                  on conflict (number) do update set names = excluded.names$$,
                '[T-1148] the previous importer still writes');
select is((select jurisdiction from ref.feed_materials where number = 'TEST.1148.1'), 'EU',
          '[T-1148] and what it writes is EU');
select lives_ok($$insert into ref.feed_materials (jurisdiction, number, names) values ('EU', 'TEST.1148.1', '{"en": "Test 2"}')
                  on conflict (jurisdiction, number) do update set names = excluded.names$$,
                '[T-1148] the new importer writes the same row by its catalogue and number');
select is((select count(*)::int from ref.feed_materials where number = 'TEST.1148.1'), 1, '[T-1148] one row, not two');

-- ─── Nothing but the EU catalogue until the contract step ────────────────────────────────────────
select throws_ok($$insert into ref.feed_materials (jurisdiction, number, names) values ('UK-GB', 'TEST.1148.2', '{}')$$,
                 '23514', null, '[T-1148] no GB row stands before the contract step');
select is((select count(*)::int from ref.feed_materials where jurisdiction <> 'EU'), 0, '[T-1148] every row is EU');
alter table ref.feed_materials drop constraint feed_materials_eu_until_contract;
select throws_ok($$insert into ref.feed_materials (jurisdiction, number, names) values ('UK', 'TEST.1148.2', '{}')$$,
                 '23514', null, '[T-1148] no catalogue is ever held on the umbrella UK (D-48)');
select throws_ok($$insert into ref.feed_materials (jurisdiction, number, names) values ('GB', 'TEST.1148.2', '{}')$$,
                 '23503', null, '[T-1148] a catalogue belongs to a known jurisdiction');
select ok(not has_table_privilege('authenticated', 'ref.feed_materials', 'insert, update, delete')
          and not has_table_privilege('anon', 'ref.feed_materials', 'select')
          and has_table_privilege('authenticated', 'ref.feed_materials', 'select'),
          '[T-1148] the catalogue is read by signed-in people and written by no client, as before');

-- ─── The brief RPC ───────────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
                  '{"sub":"00000000-0000-4000-8148-0000000000a1","role":"authenticated"}', true);
set local role authenticated;
select is(app.set_formula_lines('40000000-0000-4000-8148-000000000001',
            '[{"ingredient": "Test", "feed_material_ref": "TEST.1148.1"}, {"ingredient": "Unmatched"}]'), 2,
          '[T-1148] a formula with a feed material is saved as before');
select throws_ok($$select app.set_formula_lines('40000000-0000-4000-8148-000000000001',
                     '[{"ingredient": "Test", "feed_material_ref": "TEST.1148.9"}]')$$,
                 '22023', 'line 1: the register holds no such entry', '[T-1148] an unknown number is still refused');
reset role;
select results_eq($$select feed_material_jurisdiction, feed_material_ref from app.formula_lines
                    where product_id = '40000000-0000-4000-8148-000000000001' order by position$$,
                  $$values ('EU', 'TEST.1148.1'), (null::text, null::text)$$,
                  '[T-1148] a line records the catalogue its number was picked from, and an unmatched line none');
select is((select count(*)::int from app.formula_lines
           where (feed_material_ref is null) <> (feed_material_jurisdiction is null)), 0,
          '[T-1148] no line names a feed material without its catalogue');
select is((select private.formula_digest('40000000-0000-4000-8148-000000000001')),
          (select md5(string_agg(jsonb_build_array(position, ingredient, percent, feed_material_ref, additive_ref, amount,
                                                   unit)::text, '|' order by position, id))
           from app.formula_lines where product_id = '40000000-0000-4000-8148-000000000001'),
          '[T-1148] the formula digest is what it was, so no pending check is invalidated');

select * from finish();
rollback;
