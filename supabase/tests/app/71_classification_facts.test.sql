-- T-220 · D03, D04: the classification facts the moisture tiers need (#419 Q2): contains_organic_substances,
-- milk_replacer and milk_product_content. A person confirms them through app.confirm_classification; unknown is null,
-- never a default; the 7-argument form keeps the basis's facts; the two yes/no facts are applicability fields.
-- No level is written here: the facts are the product's own, never the act's values.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(29);
set local client_min_messages = warning;

-- A: Ed (editor), Vi (viewer). B: Bo (admin).
insert into auth.users (id, email) values
  ('00000000-0000-4000-8220-0000000000e1','ed@a.test'), ('00000000-0000-4000-8220-0000000000f1','vi@a.test'),
  ('00000000-0000-4000-8220-0000000000b1','bo@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8220-%';
insert into app.workspaces (id, name, plan, status) values
  ('20000000-0000-4000-8220-00000000000a','Workspace A','basic','active'),
  ('20000000-0000-4000-8220-00000000000b','Workspace B','basic','active');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8220-00000000000a','10000000-0000-4000-8220-0000000000e1','editor'),
  ('20000000-0000-4000-8220-00000000000a','10000000-0000-4000-8220-0000000000f1','viewer'),
  ('20000000-0000-4000-8220-00000000000b','10000000-0000-4000-8220-0000000000b1','admin');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8220-00000000000a','20000000-0000-4000-8220-00000000000a','Minerals');
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8220-0000000000a1','20000000-0000-4000-8220-00000000000a','30000000-0000-4000-8220-00000000000a',
   'Mineral lick','active');
insert into app.product_nodes (product_id, node_id, workspace_id) values
  ('40000000-0000-4000-8220-0000000000a1','EU-DE','20000000-0000-4000-8220-00000000000a');
insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork) values
  ('20000000-0000-4000-8220-00000000000a','40000000-0000-4000-8220-0000000000a1', 1, repeat('d', 64), 'x.pdf', false);
-- The model's suggestion as the worker writes it: unconfirmed, and it never sets the three facts (#429 D1).
insert into app.classifications (id, workspace_id, product_id, species, product_class, citation, provenance, created_at)
values ('50000000-0000-4000-8220-0000000000a5','20000000-0000-4000-8220-00000000000a',
        '40000000-0000-4000-8220-0000000000a1', 'dog', 'mineral',
        '{"basis":"label_text","fields":{"product_class":{"quote":"Mineral feed","panel_index":0,"language":"en"}},"empty":{}}',
        'model_judgement', now() - interval '1 hour');

create temp table t_ids (name text primary key, id uuid);
grant all on t_ids to authenticated;
create function pg_temp.as_user(uid text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', uid, 'role', 'authenticated')::text, true);
$$;
create function pg_temp.row(p_name text) returns app.classifications language sql as $$
  select c from app.classifications c where c.id = (select id from t_ids where name = p_name)
$$;

-- ─── The schema ─────────────────────────────────────────────────────────────────────────────────────────────────
select ok((select bool_and(not a.attnotnull and not a.atthasdef) from pg_attribute a
            where a.attrelid = 'app.classifications'::regclass
              and a.attname in ('contains_organic_substances','milk_replacer','milk_product_content'))
          and (select count(*) from pg_attribute where attrelid = 'app.classifications'::regclass and not attisdropped
                 and attname in ('contains_organic_substances','milk_replacer','milk_product_content')) = 3,
          '[T-220] the three facts are nullable columns with no default: unknown is null, never a value');
select ok(not has_function_privilege('anon', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric)', 'execute')
          and has_function_privilege('authenticated', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric)', 'execute')
          and not has_function_privilege('anon', 'app.confirm_classification(uuid,uuid,text,text,text,text,text)', 'execute'),
          '[T-220] the 10-argument app.confirm_classification is for authenticated users, never anon');
select ok(not has_table_privilege('authenticated', 'app.classifications', 'insert, update, delete'),
          '[T-220] no client writes a classification directly');

-- ─── D03.fail.1: the suggestion leaves every fact for a person ─────────────────────────────────────────────────
select ok((select contains_organic_substances is null and milk_replacer is null and milk_product_content is null
             from app.classifications where id = '50000000-0000-4000-8220-0000000000a5'),
          '[D03.fail.1] a suggestion sets none of the three facts: they are left empty for the person, never guessed');

select pg_temp.as_user('00000000-0000-4000-8220-0000000000e1');
set local role authenticated;
insert into t_ids select 'job0', app.request_check('40000000-0000-4000-8220-0000000000a1');

-- ─── D03.main: the editor confirms the suggestion and states the three facts ───────────────────────────────────
insert into t_ids values ('confirmed', app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  '50000000-0000-4000-8220-0000000000a5', 'dog', null, 'mineral', null, null, false, false, 40));
insert into t_ids select 'job1', app.request_check('40000000-0000-4000-8220-0000000000a1');
reset role;
select ok((pg_temp.row('confirmed')).contains_organic_substances = false and (pg_temp.row('confirmed')).milk_replacer = false
          and (pg_temp.row('confirmed')).milk_product_content = 40 and (pg_temp.row('confirmed')).confirmed_at is not null
          and (pg_temp.row('confirmed')).provenance = 'person',
          '[D03.main] a person confirms the three facts: a new row with the person, the time and each fact');
select is((pg_temp.row('confirmed')).citation::jsonb -> 'edited',
          '["contains_organic_substances", "milk_replacer", "milk_product_content"]'::jsonb,
          '[D03.main] the facts rest on the person: each is recorded as the person''s own, with no label evidence');
select is((pg_temp.row('confirmed')).citation::jsonb #>> '{fields,product_class,quote}', 'Mineral feed',
          '[D03.main] the product class left as suggested keeps its label evidence');
select is((select count(*)::int from app.audit_events where kind = 'classification.confirmed'
            and object_id = (select id::text from t_ids where name = 'confirmed')
            and before ->> 'contains_organic_substances' is null
            and after -> 'contains_organic_substances' = 'false'::jsonb and after -> 'milk_product_content' = '40'::jsonb),
          1, '[D03.main] the audit event carries the facts before and after');
select ok((select confirmed_at is null and contains_organic_substances is null from app.classifications
            where id = '50000000-0000-4000-8220-0000000000a5'),
          '[D03.main] the suggestion itself is never updated (insert-only)');

-- ─── D03.must.1 / D03.must.2: the check is scoped by the latest classification, and a new one is a new job ─────
select is((select (payload ->> 'classification_id')::uuid from app.jobs where id = (select id from t_ids where name = 'job1')),
          (select id from t_ids where name = 'confirmed'),
          '[D03.must.1] the check job is pinned to the confirmed classification that holds the facts');
select ok((select id from t_ids where name = 'job1') <> (select id from t_ids where name = 'job0'),
          '[D03.must.2] confirming the facts makes the previous check stale: the next request is a new check job');

-- A change of one fact alone is a new classification, and so a new check.
select pg_temp.as_user('00000000-0000-4000-8220-0000000000e1');
set local role authenticated;
insert into t_ids values ('organic', app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'confirmed'), 'dog', null, 'mineral', null, null, true, false, 40.0));
insert into t_ids select 'job2', app.request_check('40000000-0000-4000-8220-0000000000a1');
reset role;
select ok((select id from t_ids where name = 'job2') not in (select id from t_ids where name in ('job0','job1')),
          '[D03.must.2] changing only whether it contains organic substances makes a new check job');
select is((pg_temp.row('organic')).citation::jsonb -> 'edited', '["contains_organic_substances"]'::jsonb,
          '[T-220] 40.0 is the same content as 40: only the changed fact is recorded as edited');

-- ─── The 7-argument form (T-402 clients) keeps the basis's facts ────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8220-0000000000e1');
set local role authenticated;
insert into t_ids values ('legacy', app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'organic'), 'dog', 'adult', 'mineral', null, null));
reset role;
select ok((pg_temp.row('legacy')).contains_organic_substances = true and (pg_temp.row('legacy')).milk_replacer = false
          and (pg_temp.row('legacy')).milk_product_content = 40,
          '[T-220] a confirmation through the 7-argument form keeps the basis''s facts, never erases them');
select is((pg_temp.row('legacy')).citation::jsonb -> 'edited', '["life_stage"]'::jsonb,
          '[T-220] and records only what the person changed');

-- ─── Unknown again: a person may clear a fact; it is then null, never another value ────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8220-0000000000e1');
set local role authenticated;
insert into t_ids values ('cleared', app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'legacy'), 'dog', 'adult', 'mineral', null, null, null, null, null));
reset role;
select ok((pg_temp.row('cleared')).contains_organic_substances is null and (pg_temp.row('cleared')).milk_replacer is null
          and (pg_temp.row('cleared')).milk_product_content is null,
          '[D04.must.1] a fact the person sets back to Not determined is stored unknown (null), never false or 0');

-- ─── Refusals ───────────────────────────────────────────────────────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8220-0000000000e1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, 100.5) $$,
  '22023', null, '[T-220] a milk-product content above 100 % is refused');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, -1) $$,
  '22023', null, '[T-220] a negative milk-product content is refused');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'confirmed'), 'dog', null, null, null, null, true, null, null) $$,
  'P0045', null, '[T-220] a stale basis is refused (P0045), so a fact never overwrites a newer classification');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'confirmed'), 'dog', null, null, null, null) $$,
  'P0045', null, '[T-220] the 7-argument form refuses a stale basis too');
reset role;
select pg_temp.as_user('00000000-0000-4000-8220-0000000000f1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, true, null, null) $$,
  '42501', null, '[T-220] a viewer cannot confirm a fact');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null) $$,
  '42501', null, '[T-220] nor through the 7-argument form');
reset role;
select pg_temp.as_user('00000000-0000-4000-8220-0000000000b1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8220-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, true, null, null) $$,
  '42501', null, '[T-220] an admin of another workspace cannot confirm a fact');
select is((select count(*)::int from app.classifications where workspace_id = '20000000-0000-4000-8220-00000000000a'),
          0, '[T-220] another workspace reads none of A''s classifications or their facts (RLS)');
reset role;

-- ─── D04.must.1: the facts are predicate fields, so an accepting person can state a tier's case ────────────────
select ok(private.valid_applicability('{"all": [{"eq": ["product_class", "mineral"]},
                                               {"eq": ["contains_organic_substances", false]}]}')
          and private.valid_applicability('{"eq": ["milk_replacer", true]}')
          and private.valid_applicability('{"has": "contains_organic_substances"}'),
          '[D04.must.1] contains_organic_substances and milk_replacer are applicability fields (docs/05)');
select ok(not private.valid_applicability('{"eq": ["milk_product_content", 40]}')
          and not private.valid_applicability('{"in": ["milk_product_content", [40]]}'),
          '[D04.must.1] milk_product_content is not a predicate field until a numeric comparison is decided (#429 Q1)');
select ok(not private.valid_applicability('{"eq": ["milk_replacer", "true"]}')
          and not private.valid_applicability('{"eq": ["milk_replacer", 1]}')
          and not private.valid_applicability('{"eq": ["contains_organic_substances", "false"]}')
          and not private.valid_applicability('{"eq": ["contains_organic_substances", 0]}')
          and not private.valid_applicability('{"eq": ["milk_replacer", null]}')
          and not private.valid_applicability('{"not": {"eq": ["milk_replacer", "true"]}}'),
          '[D04.must.1] a yes/no fact compared with "true", 1 or null is refused, never read as a value (review of #552)');
select ok(private.valid_applicability('{"in": ["milk_replacer", [true, false]]}')
          and not private.valid_applicability('{"in": ["milk_replacer", ["true"]]}')
          and not private.valid_applicability('{"in": ["contains_organic_substances", [true, 1]]}'),
          '[D04.must.1] in on a yes/no fact takes only a list of booleans');
select ok(not private.valid_applicability('{"eq": ["organic", false]}')
          and not private.valid_applicability('{"eq": ["contains_organic_substances"]}'),
          '[D04.must.1] any other field or form is still refused');

select * from finish();
rollback;
