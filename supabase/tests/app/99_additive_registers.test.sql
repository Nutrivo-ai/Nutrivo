-- T-1136 (#601) · The register of feed additives by jurisdiction (D-43, D-48): the EU register is never read for a UK-GB
-- product and the GB one never for an EU product; the same number may stand in both; nothing stands on UK.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(19);
set local client_min_messages = warning;

insert into auth.users (id, email) values ('00000000-0000-4000-8136-0000000000a1', 'alice@t1136.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8136-0000000000a1', '00000000-0000-4000-8136-0000000000a1', 'alice', 'alice@t1136.test');
insert into app.workspaces (id, name, plan, status) values
  ('20000000-0000-4000-8136-00000000000a', 'T-1136', 'basic', 'active');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8136-00000000000a', '20000000-0000-4000-8136-00000000000a', 'Family');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8136-00000000000a', '10000000-0000-4000-8136-0000000000a1', 'editor');
insert into app.products (id, workspace_id, family_id, name, stage)
select ('40000000-0000-4000-8136-00000000000' || n)::uuid, '20000000-0000-4000-8136-00000000000a',
       '30000000-0000-4000-8136-00000000000a', 'Product ' || n, 'brief' from unnest(array['1','2','3','4','5']) n;
insert into app.product_nodes (product_id, node_id, workspace_id) values
  ('40000000-0000-4000-8136-000000000001', 'EU-DE', '20000000-0000-4000-8136-00000000000a'),
  ('40000000-0000-4000-8136-000000000002', 'UK-GB', '20000000-0000-4000-8136-00000000000a'),
  ('40000000-0000-4000-8136-000000000003', 'EU-DE', '20000000-0000-4000-8136-00000000000a'),
  ('40000000-0000-4000-8136-000000000003', 'UK-GB', '20000000-0000-4000-8136-00000000000a'),
  ('40000000-0000-4000-8136-000000000004', 'UK-NI', '20000000-0000-4000-8136-00000000000a');   -- 5 has no market

-- ─── Until the contract step ──────────────────────────────────────────────────────────────────────
-- It ships in a later release. Until then a row is EU, whoever writes it, so the previous worker reads what it always did.
select is((select pg_get_constraintdef(oid) from pg_constraint
           where conrelid = 'ref.feed_additives'::regclass and contype = 'p'), 'PRIMARY KEY (id)',
          '[T-1136] the previous release keeps the key its importer writes by');
select throws_ok($$insert into ref.feed_additives (jurisdiction, id, name) values ('UK-GB', 'TEST-1136-X', 'x')$$, '23514',
                 null, '[T-1136] no GB row stands before the contract step');
select lives_ok($$insert into ref.feed_additives (id, name) values ('TEST-1136-OLD', 'x')
                  on conflict (id) do update set name = excluded.name$$,
                '[T-1136] the previous importer still writes');
select is((select jurisdiction from ref.feed_additives where id = 'TEST-1136-OLD'), 'EU',
          '[T-1136] and what it writes is EU');

-- The rest is proved with two registers side by side, as the contract step allows them (rolled back with the test).
alter table app.formula_lines drop constraint formula_lines_additive_ref_fkey;
alter table ref.feed_additives drop constraint feed_additives_eu_until_contract, drop constraint feed_additives_pkey;

-- Synthetic rows for this test only (rolled back): never regulatory content.
insert into ref.feed_additives (jurisdiction, id, name) values
  ('EU', 'TEST-1136-EU', 'EU only'), ('UK-GB', 'TEST-1136-GB', 'GB only'),
  ('EU', 'TEST-1136-BOTH', 'Both, EU row'), ('UK-GB', 'TEST-1136-BOTH', 'Both, GB row');

create function pg_temp.pick(p_product text, p_ref text) returns int language sql as $$
  select app.set_formula_lines(('40000000-0000-4000-8136-00000000000' || p_product)::uuid,
    jsonb_build_array(jsonb_build_object('ingredient', 'Test', 'additive_ref', p_ref)))
$$;
create function pg_temp.picked(p_product text) returns text language sql as $$
  select string_agg(additive_jurisdiction || ':' || additive_ref, ',') from app.formula_lines
  where product_id = ('40000000-0000-4000-8136-00000000000' || p_product)::uuid
$$;

-- ─── The table ───────────────────────────────────────────────────────────────────────────────────
select is((select count(*)::int from ref.feed_additives where id = 'TEST-1136-BOTH'), 2,
          '[T-1136] one number stands in the EU and the GB register as two rows');
select throws_ok($$insert into ref.feed_additives (jurisdiction, id, name) values ('UK', 'TEST-1136-X', 'x')$$, '23514',
                 null, '[T-1136] no register is held on the umbrella UK (D-48)');
select throws_ok($$insert into ref.feed_additives (jurisdiction, id, name) values ('GB', 'TEST-1136-X', 'x')$$, '23503',
                 null, '[T-1136] a register belongs to a known jurisdiction');
select ok(not has_table_privilege('authenticated', 'ref.feed_additives', 'insert, update, delete')
          and not has_table_privilege('anon', 'ref.feed_additives', 'select')
          and has_table_privilege('authenticated', 'ref.feed_additives', 'select'),
          '[T-1136] the register is read by signed-in people and written by no client, as before');
select ok(not has_function_privilege('authenticated', 'private.product_additive_registers(uuid)', 'execute')
          and not has_function_privilege('anon', 'private.product_additive_registers(uuid)', 'execute'),
          '[T-1136] clients cannot call the helper');

-- ─── The brief RPC ───────────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
                  '{"sub":"00000000-0000-4000-8136-0000000000a1","role":"authenticated"}', true);
set local role authenticated;
select is(pg_temp.pick('1', 'TEST-1136-EU'), 1, '[T-1136] an EU product names an EU additive');
select throws_ok($$select pg_temp.pick('1', 'TEST-1136-GB')$$, '22023', 'line 1: the register holds no such entry',
                 '[T-1136] an EU product is refused an additive only the GB register holds');
select is(pg_temp.pick('2', 'TEST-1136-GB'), 1, '[T-1136] a UK-GB product names a GB additive');
select throws_ok($$select pg_temp.pick('2', 'TEST-1136-EU')$$, '22023', 'line 1: the register holds no such entry',
                 '[T-1136] a UK-GB product is refused an additive only the EU register holds');
select throws_ok($$select pg_temp.pick('4', 'TEST-1136-BOTH')$$, '22023', 'line 1: the register holds no such entry',
                 '[T-1136] UK-NI reads neither register until its own question is answered (T-1147)');
select lives_ok($$select pg_temp.pick('3', 'TEST-1136-BOTH')$$, '[T-1136] a product sold in both names a shared number');
select lives_ok($$select pg_temp.pick('2', 'TEST-1136-BOTH')$$, '[T-1136] and so does a UK-GB product');
select lives_ok($$select pg_temp.pick('5', 'TEST-1136-EU')$$,
                '[T-1136] a product with no market yet reads the EU register, as before');
reset role;
select results_eq($$select pg_temp.picked(n) from unnest(array['1','2','3','5']) n$$,
                  $$values ('EU:TEST-1136-EU'), ('UK-GB:TEST-1136-BOTH'), ('EU:TEST-1136-BOTH'), ('EU:TEST-1136-EU')$$,
                  '[T-1136] each line records the register its number was picked from');

-- ─── The formula digest ───────────────────────────────────────────────────────────────────────────
select is((select private.formula_digest('40000000-0000-4000-8136-000000000001')),
          (select md5(jsonb_build_array(position, ingredient, percent, feed_material_ref, additive_ref, amount, unit)::text)
           from app.formula_lines where product_id = '40000000-0000-4000-8136-000000000001'),
          '[T-1136] the formula digest is what it was, so no pending check is invalidated');

select * from finish();
rollback;
