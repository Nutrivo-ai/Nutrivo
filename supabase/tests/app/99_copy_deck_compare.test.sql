-- T-309 · Artwork vs copy deck (#194 build order 2; answers on #585): app.copy_deck_comparisons and their notes, the
-- copy_deck_compare job's two producers, RLS and insert-only. A comparison is quality notes, never a verdict: it
-- changes no check and no finding.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(40);
set local client_min_messages = warning;

-- ─── A: Alice (admin), Vera (viewer). B: Bob (admin). ───────────────────────────────────────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8309-0000000000a1','alice@a.test'), ('00000000-0000-4000-8309-0000000000f1','vera@a.test'),
  ('00000000-0000-4000-8309-0000000000b1','bob@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8309-%';
insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8309-00000000000a','Workspace A'), ('20000000-0000-4000-8309-00000000000b','Workspace B');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8309-00000000000a','20000000-0000-4000-8309-00000000000a','Family A'),
  ('30000000-0000-4000-8309-00000000000b','20000000-0000-4000-8309-00000000000b','Family B');
insert into app.memberships (workspace_id, person_id, role, scope_family_ids) values
  ('20000000-0000-4000-8309-00000000000a','10000000-0000-4000-8309-0000000000a1','admin',null),
  ('20000000-0000-4000-8309-00000000000a','10000000-0000-4000-8309-0000000000f1','viewer',null),
  ('20000000-0000-4000-8309-00000000000b','10000000-0000-4000-8309-0000000000b1','admin',null);
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8309-00000000000a','20000000-0000-4000-8309-00000000000a','30000000-0000-4000-8309-00000000000a','Salmon & Rice Adult');
insert into app.artwork_versions (id, workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork) values
  ('50000000-0000-4000-8309-00000000000a','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   1, repeat('a', 64), '20000000-0000-4000-8309-00000000000a/40000000-0000-4000-8309-00000000000a/' || repeat('a', 64) || '.pdf', true);

-- A finished partial run: a German panel read, one outlined.
insert into app.extraction_runs (id, workspace_id, product_id, artwork_version_id, engine, engine_version, status,
                                 failure_codes, idempotency_key, finished_at) values
  ('60000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','pdfium','t309','partial','{outlined_text}','t309:run1', now());
insert into app.artwork_panels (id, workspace_id, product_id, artwork_version_id, extraction_run_id, page, panel_index,
                                bbox_mm, language, status, failure_code) values
  ('61000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','60000000-0000-4000-8309-000000000001',1,0,'{0,0,100,100}','de','extracted',null),
  ('61000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','60000000-0000-4000-8309-000000000001',1,1,'{0,0,100,100}','und','not_assessable','outlined_text');
insert into app.text_objects (id, workspace_id, product_id, panel_id, text, bbox_mm, reading_order) values
  ('62000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '61000000-0000-4000-8309-000000000001','Kühl und trocken lagern!','{0,0,10,10}',0);
-- A check of the product, as the engine writes it: what a comparison must never change.
insert into app.checks (id, workspace_id, product_id, node_id, ruleset_version, artwork_sha, language, label_state,
                        withheld_rule_keys) values
  ('63000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   'EU-DE','0000.00-empty',repeat('a', 64),'de','not_assessed','{TEST.T309.FIXTURE}');

-- A copy deck, read with one German text and one Polish text.
insert into app.copy_decks (id, workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_format) values
  ('70000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a', repeat('d', 64),
   '20000000-0000-4000-8309-00000000000a/40000000-0000-4000-8309-00000000000a/50000000-0000-4000-8309-00000000000a/' || repeat('d', 64) || '.docx',
   'docx');
insert into app.copy_deck_reads (id, workspace_id, product_id, copy_deck_id, status, text_count, languages, reader_version) values
  ('71000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000001','read',2,'{de,pl}','t309');
insert into app.copy_deck_texts (id, workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language,
                                 section, confidence) values
  ('72000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000001','71000000-0000-4000-8309-000000000001',0,'Kühl und trocken lagern.',
   '{"kind":"paragraph"}','de','storage',0.95),
  ('72000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000001','71000000-0000-4000-8309-000000000001',1,'Przechowywać w suchym miejscu.',
   '{"kind":"paragraph"}','pl','storage',0.95);
set constraints all immediate;
set constraints all deferred;

create function pg_temp.as_user(p_uid text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_uid, 'role', 'authenticated')::text, true)
$$;
grant execute on all functions in schema pg_temp to service_role, authenticated;

-- ─── Shape, grants, RLS ───────────────────────────────────────────────────────────────────────────────────────────
select is((select count(*)::int from pg_class c
           where c.oid in ('app.copy_deck_comparisons'::regclass, 'app.copy_deck_comparison_notes'::regclass)
             and c.relrowsecurity), 2, '[T-309] both comparison tables have row-level security');
select is((select array_agg(policyname || ':' || cmd order by tablename) from pg_policies
           where schemaname = 'app' and tablename in ('copy_deck_comparisons','copy_deck_comparison_notes')),
          array['read_scoped:SELECT','read_scoped:SELECT'], '[T-309] one read policy each, and no write policy');
select ok(not has_table_privilege('authenticated', 'app.copy_deck_comparisons', 'INSERT,UPDATE,DELETE')
          and not has_table_privilege('authenticated', 'app.copy_deck_comparison_notes', 'INSERT,UPDATE,DELETE'),
          '[T-309] no client write grant: members only read a comparison');
select ok(not has_table_privilege('anon', 'app.copy_deck_comparisons', 'SELECT')
          and not has_table_privilege('anon', 'app.copy_deck_comparison_notes', 'SELECT'),
          '[T-309] anon reads nothing');
select is((select count(*)::int from pg_constraint c
           where c.contype = 'f' and c.conrelid in ('app.copy_deck_comparisons'::regclass,
                                                    'app.copy_deck_comparison_notes'::regclass)
             and c.confrelid in ('app.checks'::regclass, 'app.check_findings'::regclass)), 0,
          '[T-309] a comparison points at no check and no finding: a quality note is never a verdict');

-- ─── Producer 1: app.confirm_copy_deck queues the comparison for the latest finished run ─────────────────────────
select pg_temp.as_user('00000000-0000-4000-8309-0000000000a1');
set local role authenticated;
select lives_ok($$select app.confirm_copy_deck('70000000-0000-4000-8309-000000000001', jsonb_build_array(
    jsonb_build_object('text_id','72000000-0000-4000-8309-000000000001','language','de','section','storage'),
    jsonb_build_object('text_id','72000000-0000-4000-8309-000000000002','language','pl','section','storage')))$$,
  '[T-309] an editor confirms the copy deck');
reset role;
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare' and workspace_id = '20000000-0000-4000-8309-00000000000a'), 1,
          '[T-309] the confirmation queues one comparison');
select is((select idempotency_key from app.jobs where kind = 'copy_deck_compare' and workspace_id = '20000000-0000-4000-8309-00000000000a'),
          'copy_deck_compare:' || (select id from app.copy_deck_confirmations where copy_deck_id = '70000000-0000-4000-8309-000000000001') || ':60000000-0000-4000-8309-000000000001',
          '[T-309] keyed by (confirmation, run)');
select is((select payload - 'request_id' from app.jobs where kind = 'copy_deck_compare' and workspace_id = '20000000-0000-4000-8309-00000000000a'),
          jsonb_build_object('artwork_version_id','50000000-0000-4000-8309-00000000000a',
                             'copy_deck_id','70000000-0000-4000-8309-000000000001',
                             'confirmation_id',(select id from app.copy_deck_confirmations where copy_deck_id = '70000000-0000-4000-8309-000000000001'),
                             'extraction_run_id','60000000-0000-4000-8309-000000000001'),
          '[T-309] the payload holds ids only');
select pg_temp.as_user('00000000-0000-4000-8309-0000000000f1');
set local role authenticated;
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare'), 1,
          '[T-309] a member who sees the product sees the comparison job, its progress and its outcome');
reset role;
select pg_temp.as_user('00000000-0000-4000-8309-0000000000b1');
set local role authenticated;
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare'), 0,
          '[T-309] another workspace does not see it');
reset role;

-- ─── Producer 2: a finished extraction of the artwork version is compared with the confirmed deck ────────────────
insert into app.extraction_runs (id, workspace_id, product_id, artwork_version_id, engine, engine_version, status,
                                 idempotency_key, finished_at) values
  ('60000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','pdfium','t309b','succeeded','t309:run2', now());
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare'
             and payload ->> 'extraction_run_id' = '60000000-0000-4000-8309-000000000002'), 1,
          '[T-309] a new finished run queues its own comparison');
insert into app.extraction_runs (id, workspace_id, product_id, artwork_version_id, engine, engine_version, status,
                                 idempotency_key) values
  ('60000000-0000-4000-8309-000000000003','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','pdfium','t309c','running','t309:run3');
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare'
             and payload ->> 'extraction_run_id' = '60000000-0000-4000-8309-000000000003'), 0,
          '[T-309] a run that has not finished is not compared');
-- A second artwork version: its deck was confirmed, then replaced by a newer upload nobody has confirmed yet; a third
-- has a deck nobody confirmed. A finished run of either queues nothing: only the current, confirmed deck is compared.
insert into app.artwork_versions (id, workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork) values
  ('50000000-0000-4000-8309-00000000000c','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   2, repeat('c', 64), '20000000-0000-4000-8309-00000000000a/40000000-0000-4000-8309-00000000000a/' || repeat('c', 64) || '.pdf', true);
insert into app.copy_decks (id, workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_format, supersedes) values
  ('70000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000c', repeat('e', 64), 'x/e.docx', 'docx', null),
  ('70000000-0000-4000-8309-000000000003','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000c', repeat('f', 64), 'x/f.docx', 'docx', '70000000-0000-4000-8309-000000000002');
insert into app.copy_deck_reads (id, workspace_id, product_id, copy_deck_id, status, text_count, languages, reader_version) values
  ('71000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000002','read',1,'{de}','t309');
insert into app.copy_deck_texts (id, workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language,
                                 section, confidence) values
  ('72000000-0000-4000-8309-000000000003','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000002','71000000-0000-4000-8309-000000000002',0,'Huhn','{"kind":"paragraph"}','de','composition',0.9);
insert into app.copy_deck_confirmations (id, workspace_id, product_id, copy_deck_id, read_id, languages, corrected, confirmed_by) values
  ('73000000-0000-4000-8309-000000000002','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '70000000-0000-4000-8309-000000000002','71000000-0000-4000-8309-000000000002','{de}',0,'10000000-0000-4000-8309-0000000000a1');
insert into app.copy_deck_mappings (workspace_id, product_id, copy_deck_id, confirmation_id, text_id, language, section, corrected) values
  ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a','70000000-0000-4000-8309-000000000002',
   '73000000-0000-4000-8309-000000000002','72000000-0000-4000-8309-000000000003','de','composition',false);
insert into app.extraction_runs (id, workspace_id, product_id, artwork_version_id, engine, engine_version, status,
                                 idempotency_key, finished_at) values
  ('60000000-0000-4000-8309-000000000004','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000c','pdfium','t309d','succeeded','t309:run4', now());
select is((select count(*)::int from app.jobs where kind = 'copy_deck_compare'
             and payload ->> 'artwork_version_id' = '50000000-0000-4000-8309-00000000000c'), 0,
          '[T-309] a run of a version whose current deck is not confirmed (an older one was) queues nothing');
set constraints all immediate;
set constraints all deferred;

insert into app.artwork_panels (id, workspace_id, product_id, artwork_version_id, extraction_run_id, page, panel_index,
                                bbox_mm, language, status) values
  ('61000000-0000-4000-8309-000000000003','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '50000000-0000-4000-8309-00000000000a','60000000-0000-4000-8309-000000000002',1,0,'{0,0,100,100}','de','extracted');
insert into app.text_objects (id, workspace_id, product_id, panel_id, text, bbox_mm, reading_order) values
  ('62000000-0000-4000-8309-000000000003','20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
   '61000000-0000-4000-8309-000000000003','Neu!','{0,0,10,10}',0);

-- ─── The worker's write: a comparison and its notes, counts checked at commit ──────────────────────────────────
create temp table snap as
  select md5(coalesce(string_agg(x::text, ',' order by x::text), '')) as v
  from (select c.*, f.id as fid, f.state from app.checks c left join app.check_findings f on f.check_id = c.id) x;
grant select on snap to service_role, authenticated;

set local role service_role;
select lives_ok($$
  with c as (
    insert into app.copy_deck_comparisons (id, workspace_id, product_id, artwork_version_id, copy_deck_id,
                                           confirmation_id, extraction_run_id, comparator_version, threshold,
                                           languages, deck_only_languages, matched, changed)
    select '80000000-0000-4000-8309-000000000001','20000000-0000-4000-8309-00000000000a',
           '40000000-0000-4000-8309-00000000000a','50000000-0000-4000-8309-00000000000a',
           '70000000-0000-4000-8309-000000000001', k.id, '60000000-0000-4000-8309-000000000001',
           'copy_deck_compare.v1', 0.8, '{de}', '{pl}', 0, 1
    from app.copy_deck_confirmations k where k.copy_deck_id = '70000000-0000-4000-8309-000000000001' returning id)
  insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id, ordinal, kind,
                                              language, section, deck_text_id, deck_text, printed_text, panel_ids,
                                              text_object_ids, similarity)
  select '20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
         '70000000-0000-4000-8309-000000000001', c.id, 0, 'changed', 'de', 'storage',
         '72000000-0000-4000-8309-000000000001', 'Kühl und trocken lagern.', 'Kühl und trocken lagern!',
         '{61000000-0000-4000-8309-000000000001}', '{62000000-0000-4000-8309-000000000001}', 0.9583 from c$$,
  '[T-309] the worker writes a comparison and its notes');
select lives_ok('set constraints all immediate', '[T-309] its counts agree with its notes at commit');
set constraints all deferred;
select is((select v from snap),
          (select md5(coalesce(string_agg(x::text, ',' order by x::text), ''))
             from (select c.*, f.id as fid, f.state from app.checks c
                   left join app.check_findings f on f.check_id = c.id) x),
          '[T-309] writing a comparison and its notes writes or changes no check, label state or finding');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, section, deck_text_id, deck_text)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'missing_on_artwork','de','claims','72000000-0000-4000-8309-000000000001','Kühl')$$,
  '23514', null, '[T-309] a note names its deck text in the language and field the person confirmed');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, printed_text, panel_ids, text_object_ids)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'not_in_copy_deck','de','x','{61000000-0000-4000-8309-000000000002}',
                           '{62000000-0000-4000-8309-000000000001}')$$,
  '23514', null, '[T-309] printed text never comes from a panel that was not read');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, printed_text, panel_ids, text_object_ids)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'not_in_copy_deck','de','Neu!','{61000000-0000-4000-8309-000000000003}',
                           '{62000000-0000-4000-8309-000000000003}')$$,
  '23514', null, '[T-309] nor from a read panel of another run');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, printed_text, panel_ids, text_object_ids)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'not_in_copy_deck','pl','x','{61000000-0000-4000-8309-000000000001}',
                           '{62000000-0000-4000-8309-000000000001}')$$,
  '23514', null, '[T-309] a printed line is filed only under its panel''s language');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, printed_text, panel_ids, text_object_ids)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'not_in_copy_deck','de','x','{61000000-0000-4000-8309-000000000001}',
                           '{62000000-0000-4000-8309-000000000003}')$$,
  '23514', null, '[T-309] a note''s printed lines lie on its own panels');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, section, deck_text_id, deck_text)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'missing_on_artwork','pl','storage','72000000-0000-4000-8309-000000000001','Kühl')$$,
  '23514', null, '[T-309] a deck text is filed only under the language the person confirmed for it');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, section, deck_text_id, deck_text, printed_text, panel_ids,
                     text_object_ids, similarity)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'changed','de','storage','72000000-0000-4000-8309-000000000001','Kühl','Neu',
                           '{61000000-0000-4000-8309-000000000001}','{62000000-0000-4000-8309-000000000001}', 0.5)$$,
  '23514', null, '[T-309] a changed note reaches its comparison''s threshold');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, section, deck_text_id, deck_text)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'changed','de','storage','72000000-0000-4000-8309-000000000001','Kühl')$$,
  '23514', null, '[T-309] a changed note carries both strings, its printed lines and its similarity');
select throws_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, section, deck_text_id, deck_text)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'withheld','de','storage','72000000-0000-4000-8309-000000000001','Kühl')$$,
  '23514', null, '[T-309] a note is one of the three quality notes and nothing else');
reset role;

-- ─── Insert-only ─────────────────────────────────────────────────────────────────────────────────────────────────
select throws_ok($$update app.copy_deck_comparisons set changed = 0$$, null, null,
                 '[T-309] a comparison is never updated');
select throws_ok($$delete from app.copy_deck_comparisons$$, null, null, '[T-309] nor deleted');
select throws_ok($$truncate app.copy_deck_comparisons cascade$$, null, null, '[T-309] nor truncated');
select throws_ok($$update app.copy_deck_comparison_notes set ordinal = 9$$, null, null, '[T-309] a note is never updated');
select throws_ok($$delete from app.copy_deck_comparison_notes$$, null, null, '[T-309] nor deleted');
select throws_ok($$truncate app.copy_deck_comparison_notes$$, null, null, '[T-309] nor truncated');
select throws_ok($$insert into app.copy_deck_comparisons (workspace_id, product_id, artwork_version_id, copy_deck_id,
                     confirmation_id, extraction_run_id, comparator_version, threshold)
                   select workspace_id, product_id, artwork_version_id, copy_deck_id, confirmation_id,
                          extraction_run_id, 'v', 0.8 from app.copy_deck_comparisons$$,
                 '23505', null, '[T-309] one comparison per (confirmation, run)');

-- ─── Who reads it ────────────────────────────────────────────────────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8309-0000000000f1');
set local role authenticated;
select is((select count(*)::int from app.copy_deck_comparisons), 1, '[T-309] a viewer of the product reads its comparison');
select is((select count(*)::int from app.copy_deck_comparison_notes), 1, '[T-309] and its notes');
select throws_ok($$insert into app.copy_deck_comparisons (workspace_id, product_id, artwork_version_id, copy_deck_id,
                     confirmation_id, extraction_run_id, comparator_version, threshold)
                   select workspace_id, product_id, artwork_version_id, copy_deck_id, confirmation_id,
                          '60000000-0000-4000-8309-000000000002', 'v', 0.8 from app.copy_deck_comparisons$$,
                 '42501', null, '[T-309] a member cannot write a comparison');
reset role;
select pg_temp.as_user('00000000-0000-4000-8309-0000000000b1');
set local role authenticated;
select is((select count(*)::int from app.copy_deck_comparisons), 0, '[T-309] another workspace reads no comparison');
select is((select count(*)::int from app.copy_deck_comparison_notes), 0, '[T-309] and no note');
reset role;

set local role service_role;
-- A note added later disagrees with the counts and is refused at commit: a committed comparison is closed.
select lives_ok($$insert into app.copy_deck_comparison_notes (workspace_id, product_id, copy_deck_id, comparison_id,
                     ordinal, kind, language, printed_text, panel_ids, text_object_ids)
                   values ('20000000-0000-4000-8309-00000000000a','40000000-0000-4000-8309-00000000000a',
                           '70000000-0000-4000-8309-000000000001','80000000-0000-4000-8309-000000000001', 1,
                           'not_in_copy_deck','de','Neu','{61000000-0000-4000-8309-000000000001}',
                           '{62000000-0000-4000-8309-000000000001}')$$, '[T-309] (a stray note, before commit)');
select throws_ok('set constraints all immediate', '23514', null,
                 '[T-309] a note the counts do not include fails at commit');
reset role;

select * from finish();
rollback;
