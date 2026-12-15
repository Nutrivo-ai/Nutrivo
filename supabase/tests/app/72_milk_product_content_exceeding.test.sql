-- T-225 · D03, D04: milk_product_content_exceeding, the milk moisture tier's "compound feed with a milk-product content
-- exceeding …" (Reg. 767/2009 Annex I point 6) as a yes/no fact a person confirms (D-47 item 1). Unknown is null, never
-- a default; the 10- and 7-argument forms keep the basis's fact; it is an applicability field and milk_product_content
-- stays outside them. No level is written here: the fact is the product's own, never the act's value.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(27);
set local client_min_messages = warning;

-- A: Ed (editor), Vi (viewer). B: Bo (admin).
insert into auth.users (id, email) values
  ('00000000-0000-4000-8225-0000000000e1','ed@a.test'), ('00000000-0000-4000-8225-0000000000f1','vi@a.test'),
  ('00000000-0000-4000-8225-0000000000b1','bo@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8225-%';
insert into app.workspaces (id, name, plan, status) values
  ('20000000-0000-4000-8225-00000000000a','Workspace A','basic','active'),
  ('20000000-0000-4000-8225-00000000000b','Workspace B','basic','active');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8225-00000000000a','10000000-0000-4000-8225-0000000000e1','editor'),
  ('20000000-0000-4000-8225-00000000000a','10000000-0000-4000-8225-0000000000f1','viewer'),
  ('20000000-0000-4000-8225-00000000000b','10000000-0000-4000-8225-0000000000b1','admin');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8225-00000000000a','20000000-0000-4000-8225-00000000000a','Puppy');
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8225-0000000000a1','20000000-0000-4000-8225-00000000000a','30000000-0000-4000-8225-00000000000a',
   'Puppy milk','active');
insert into app.product_nodes (product_id, node_id, workspace_id) values
  ('40000000-0000-4000-8225-0000000000a1','EU-DE','20000000-0000-4000-8225-00000000000a');
insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork) values
  ('20000000-0000-4000-8225-00000000000a','40000000-0000-4000-8225-0000000000a1', 1, repeat('e', 64), 'x.pdf', false);
-- The model's suggestion as the worker writes it: unconfirmed, and it never sets the facts (#605 default D1).
insert into app.classifications (id, workspace_id, product_id, species, product_class, citation, provenance, created_at)
values ('50000000-0000-4000-8225-0000000000a5','20000000-0000-4000-8225-00000000000a',
        '40000000-0000-4000-8225-0000000000a1', 'dog', 'complementary',
        '{"basis":"label_text","fields":{"product_class":{"quote":"Complementary feed","panel_index":0,"language":"en"}},"empty":{}}',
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
select ok((select not a.attnotnull and not a.atthasdef and a.atttypid = 'boolean'::regtype from pg_attribute a
            where a.attrelid = 'app.classifications'::regclass and a.attname = 'milk_product_content_exceeding'
              and not a.attisdropped),
          '[T-225] milk_product_content_exceeding is a nullable yes/no column with no default: unknown is null');
select ok((select a.atttypid = 'numeric'::regtype from pg_attribute a
            where a.attrelid = 'app.classifications'::regclass and a.attname = 'milk_product_content' and not a.attisdropped),
          '[T-225] the numeric milk_product_content stays stored, unchanged (expand only)');
select ok(not has_function_privilege('anon', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric,boolean)', 'execute')
          and has_function_privilege('authenticated', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric,boolean)', 'execute')
          and not has_function_privilege('anon', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric)', 'execute')
          and has_function_privilege('authenticated', 'app.confirm_classification(uuid,uuid,text,text,text,text,text,boolean,boolean,numeric)', 'execute')
          and not has_function_privilege('anon', 'app.confirm_classification(uuid,uuid,text,text,text,text,text)', 'execute')
          and has_function_privilege('authenticated', 'app.confirm_classification(uuid,uuid,text,text,text,text,text)', 'execute'),
          '[T-225] the 11-argument app.confirm_classification is for authenticated users, never anon; the 10- and 7-argument forms stay');

-- ─── D03.fail.1: the suggestion leaves the fact for a person ──────────────────────────────────────────────────
select ok((select milk_product_content_exceeding is null from app.classifications
            where id = '50000000-0000-4000-8225-0000000000a5'),
          '[D03.fail.1] a suggestion leaves milk_product_content_exceeding empty for the person, never guessed');

select pg_temp.as_user('00000000-0000-4000-8225-0000000000e1');
set local role authenticated;
insert into t_ids select 'job0', app.request_check('40000000-0000-4000-8225-0000000000a1');

-- ─── D03.main: the editor confirms the suggestion and states the fact ───────────────────────────────────────────
insert into t_ids values ('confirmed', app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  '50000000-0000-4000-8225-0000000000a5', 'dog', null, 'complementary', null, null, null, false, 55, true));
insert into t_ids select 'job1', app.request_check('40000000-0000-4000-8225-0000000000a1');
reset role;
select ok((pg_temp.row('confirmed')).milk_product_content_exceeding = true and (pg_temp.row('confirmed')).milk_replacer = false
          and (pg_temp.row('confirmed')).milk_product_content = 55 and (pg_temp.row('confirmed')).provenance = 'person'
          and (pg_temp.row('confirmed')).confirmed_at is not null,
          '[D03.main] a person confirms milk_product_content_exceeding: a new row with the person, the time and the fact');
select ok((pg_temp.row('confirmed')).citation::jsonb -> 'edited' ? 'milk_product_content_exceeding',
          '[D03.main] the fact rests on the person: it is recorded as edited, with no label evidence');
select is((select count(*)::int from app.audit_events where kind = 'classification.confirmed'
            and object_id = (select id::text from t_ids where name = 'confirmed')
            and before ->> 'milk_product_content_exceeding' is null
            and after -> 'milk_product_content_exceeding' = 'true'::jsonb),
          1, '[D03.main] the audit event carries the fact before and after');

-- ─── D03.must.1 / D03.must.2 ───────────────────────────────────────────────────────────────────────────────────
select is((select (payload ->> 'classification_id')::uuid from app.jobs where id = (select id from t_ids where name = 'job1')),
          (select id from t_ids where name = 'confirmed'),
          '[D03.must.1] the check job is pinned to the confirmed classification that holds the fact');

select pg_temp.as_user('00000000-0000-4000-8225-0000000000e1');
set local role authenticated;
insert into t_ids values ('flipped', app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'confirmed'), 'dog', null, 'complementary', null, null, null, false, 55, false));
insert into t_ids select 'job2', app.request_check('40000000-0000-4000-8225-0000000000a1');
reset role;
select ok((select id from t_ids where name = 'job2') not in (select id from t_ids where name in ('job0','job1')),
          '[D03.must.2] changing only milk_product_content_exceeding makes the previous check stale: a new check job');
select is((pg_temp.row('flipped')).citation::jsonb -> 'edited', '["milk_product_content_exceeding"]'::jsonb,
          '[T-225] only the changed fact is recorded as edited');

-- ─── The 10-argument (T-220) and 7-argument (T-402) forms keep the basis's fact ─────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8225-0000000000e1');
set local role authenticated;
insert into t_ids values ('ten', app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'flipped'), 'dog', null, 'complementary', null, null, true, false, 60));
insert into t_ids values ('seven', app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'ten'), 'dog', 'growth', 'complementary', null, null));
reset role;
select ok((pg_temp.row('ten')).milk_product_content_exceeding = false and (pg_temp.row('ten')).milk_product_content = 60
          and (pg_temp.row('ten')).contains_organic_substances = true,
          '[T-225] the 10-argument form confirms what it names and keeps the basis''s milk_product_content_exceeding');
select is((pg_temp.row('ten')).citation::jsonb -> 'edited', '["contains_organic_substances", "milk_product_content"]'::jsonb,
          '[T-225] and never records the carried fact as edited');
select ok((pg_temp.row('seven')).milk_product_content_exceeding = false and (pg_temp.row('seven')).milk_product_content = 60
          and (pg_temp.row('seven')).contains_organic_substances = true and (pg_temp.row('seven')).milk_replacer = false,
          '[T-225] the 7-argument form keeps the basis''s four facts, never erases them');

-- ─── Not determined: the person clears the fact; it is null, never false ───────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8225-0000000000e1');
set local role authenticated;
insert into t_ids values ('cleared', app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'seven'), 'dog', 'growth', 'complementary', null, null, true, false, 60, null));
reset role;
select ok((pg_temp.row('cleared')).milk_product_content_exceeding is null and (pg_temp.row('cleared')).milk_product_content = 60,
          '[D04.must.1] milk_product_content_exceeding set back to Not determined is stored unknown (null), never false, and the % is untouched');
select ok((select confirmed_at is null and milk_product_content_exceeding is null from app.classifications
            where id = '50000000-0000-4000-8225-0000000000a5'),
          '[T-225] the suggestion itself is never updated (insert-only)');

-- ─── Refusals ───────────────────────────────────────────────────────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8225-0000000000e1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'confirmed'), 'dog', null, null, null, null, null, null, null, true) $$,
  'P0045', null, '[T-225] a stale basis is refused (P0045), so the fact never overwrites a newer classification');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, 101, true) $$,
  '22023', null, '[T-225] the 11-argument form still refuses a content above 100 %');
reset role;
select pg_temp.as_user('00000000-0000-4000-8225-0000000000f1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, null, true) $$,
  '42501', null, '[T-225] a viewer cannot confirm the fact');
reset role;
select pg_temp.as_user('00000000-0000-4000-8225-0000000000b1');
set local role authenticated;
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, null, true) $$,
  '42501', null, '[T-225] an admin of another workspace cannot confirm the fact');
select throws_ok($$ select app.confirm_classification('40000000-0000-4000-8225-0000000000a1',
  (select id from t_ids where name = 'cleared'), 'dog', null, null, null, null, null, null, null) $$,
  '42501', null, '[T-225] nor through the 10-argument form');
select is((select count(*)::int from app.classifications where workspace_id = '20000000-0000-4000-8225-00000000000a'),
          0, '[T-225] another workspace reads none of A''s classifications or the fact (RLS)');
reset role;

-- ─── D04.must.1: the fact is a predicate field, so the accepting person can state the milk tier's case ─────────
select ok(private.valid_applicability('{"eq": ["milk_product_content_exceeding", true]}')
          and private.valid_applicability('{"has": "milk_product_content_exceeding"}')
          and private.valid_applicability('{"in": ["milk_product_content_exceeding", [true, false]]}'),
          '[D04.must.1] milk_product_content_exceeding is an applicability field (docs/05)');
select ok(private.valid_applicability('{"any": [{"eq": ["milk_replacer", true]},
                                               {"eq": ["milk_product_content_exceeding", true]}]}'),
          '[D04.must.1] the milk tier''s case can be stated from milk_replacer and milk_product_content_exceeding');
select ok(private.valid_applicability('{"all": [{"not": {"eq": ["product_class", "mineral"]}},
                                               {"eq": ["milk_replacer", false]},
                                               {"eq": ["milk_product_content_exceeding", false]}]}'),
          '[D04.must.1] and then the other-feed tier''s, excluding it');
select ok(not private.valid_applicability('{"eq": ["milk_product_content_exceeding", "true"]}')
          and not private.valid_applicability('{"eq": ["milk_product_content_exceeding", 1]}')
          and not private.valid_applicability('{"eq": ["milk_product_content_exceeding", null]}')
          and not private.valid_applicability('{"in": ["milk_product_content_exceeding", [true, "false"]]}')
          and not private.valid_applicability('{"not": {"eq": ["milk_product_content_exceeding", 0]}}'),
          '[D04.must.1] the fact compared with "true", 1 or null is refused, never read as a value');
select ok(not private.valid_applicability('{"eq": ["milk_product_content", 40]}')
          and not private.valid_applicability('{"in": ["milk_product_content", [40]]}')
          and not private.valid_applicability('{"has": "milk_product_content"}'),
          '[D04.must.1] milk_product_content stays outside the predicate fields: no numeric comparison (D-47 item 1)');
select ok(private.valid_applicability('{"eq": ["milk_replacer", true]}')
          and private.valid_applicability('{"eq": ["contains_organic_substances", false]}'),
          '[T-225] the T-220 yes/no facts are still applicability fields');

select * from finish();
rollback;
