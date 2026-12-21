-- T-317 · Term review with its evidence (K03, #670). Each candidate term keeps the passage of its own stored official
-- text that located it (ref.term_evidence): staff-only, insert-only, written by the worker only, checked on insert
-- against its entry's source and term. app.decide_term accepts a term only with located evidence (P0058); rejecting
-- needs none. Everything here is synthetic (TEST.T317, test_t317_* keys, synthetic Swedish words): no regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(27);
set local client_min_messages = warning;

-- ─── Staff (Sam) and a workspace admin who is not staff (Nina) ──────────────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8317-0000000000a1','sam@staff.test'), ('00000000-0000-4000-8317-0000000000b1','nina@n.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8317-0000000000a1','00000000-0000-4000-8317-0000000000a1','sam','sam@staff.test'),
  ('10000000-0000-4000-8317-0000000000b1','00000000-0000-4000-8317-0000000000b1','nina','nina@n.test');
insert into app.workspaces (id, name) values ('20000000-0000-4000-8317-00000000000a','Workspace A');
insert into app.memberships (workspace_id, person_id, role, scope_family_ids) values
  ('20000000-0000-4000-8317-00000000000a','10000000-0000-4000-8317-0000000000b1','admin',null);

insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8317-0000000000a1','eurlex','TEST-T317','Synthetic act (Swedish)','https://example.test/sv','sv',
   'eu_reuse','aa','eurlex/TEST-T317/sv/aa.xhtml'),
  ('60000000-0000-4000-8317-0000000000a2','eurlex','TEST-T317','Synthetic act (Swedish, other)','https://example.test/sv2',
   'sv','eu_reuse','bb','eurlex/TEST-T317/sv/bb.xhtml');
insert into ref.term_entries (id, term_key, language, term, kind, article_ref, source_id, jurisdiction) values
  ('80000000-0000-4000-8317-0000000000a1','test_t317_plain','sv','syntetisk term','heading','Synthetic Act Art. 1',
   '60000000-0000-4000-8317-0000000000a1','EU'),
  ('80000000-0000-4000-8317-0000000000a2','test_t317_linked','sv','syntetiskt protein','analytical_constituent',
   'Synthetic Act Annex II', '60000000-0000-4000-8317-0000000000a1','EU'),
  ('80000000-0000-4000-8317-0000000000a3','test_t317_unlocated','sv','olokaliserad term','heading','Synthetic Act Art. 2',
   '60000000-0000-4000-8317-0000000000a1','EU'),
  ('80000000-0000-4000-8317-0000000000a4','test_t317_rejected','sv','avvisad term','heading','Synthetic Act Art. 3',
   '60000000-0000-4000-8317-0000000000a1','EU');

create function pg_temp.ev(p_entry uuid, p_passage text, p_by text default 'backfill',
                           p_source uuid default '60000000-0000-4000-8317-0000000000a1',
                           p_replaces text default null, p_cond_req boolean default false,
                           p_replaced text default null, p_condition text default null) returns void
language sql as $$
  insert into ref.term_evidence (term_entry_id, source_id, unit_label, passage, replaces, condition_required,
                                 replaced_term, condition, located_by)
  values (p_entry, p_source, 'Art. 1', p_passage, p_replaces, p_cond_req, p_replaced, p_condition, p_by)
$$;

-- ─── Grants, RLS, insert-only ───────────────────────────────────────────────────────────────────
select ok((select relrowsecurity from pg_class where oid = 'ref.term_evidence'::regclass),
          '[T-317] ref.term_evidence has RLS on');
select ok(not has_table_privilege('authenticated', 'ref.term_evidence', 'insert')
          and not has_table_privilege('authenticated', 'ref.term_evidence', 'update')
          and not has_table_privilege('authenticated', 'ref.term_evidence', 'delete')
          and has_table_privilege('authenticated', 'ref.term_evidence', 'select'),
          '[T-317] clients read evidence under RLS and never write it');
select ok(has_table_privilege('service_role', 'ref.term_evidence', 'insert')
          and not has_table_privilege('service_role', 'ref.term_evidence', 'update')
          and not has_table_privilege('service_role', 'ref.term_evidence', 'delete')
          and not has_table_privilege('service_role', 'ref.term_evidence', 'truncate'),
          '[T-317] the worker inserts evidence and can neither update nor delete it');
select ok(not has_table_privilege('anon', 'ref.term_evidence', 'select'),
          '[T-317] anon reads no evidence');
select ok(not has_function_privilege('authenticated', 'private.term_evidence_guard()', 'execute')
          and not has_function_privilege('anon', 'private.term_ws(text)', 'execute'),
          '[T-317] the evidence helpers are never granted to clients');

-- ─── What evidence must be ──────────────────────────────────────────────────────────────────────
select lives_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a1',
                   'Synthetic passage prints   syntetisk term on one line.')$$,
                '[T-317] evidence printing the term (up to whitespace) is written');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a1', 'Again syntetisk term.')$$,
                 '23505', null, '[T-317] one evidence row per entry: a second is refused');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a3', 'A passage without it.')$$,
                 '22023', 'T-317: the passage does not print the term',
                 '[K03.must.1] evidence that does not print the term is never written');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a3', 'olokaliserad term',
                   p_source => '60000000-0000-4000-8317-0000000000a2')$$,
                 '22023', 'T-317: a term''s evidence comes from the source it was extracted from',
                 '[K03.must.1] [T-317] evidence comes only from the entry''s own stored source, never another text');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a2',
                   'syntetiskt protein in place of rå syntes for pets', 'extraction', p_replaces => 'test_t317_crude',
                   p_cond_req => true, p_replaced => 'rå syntes')$$,
                 '22023', 'T-317: an extraction''s evidence carries every link word its group asks for',
                 '[T-317] an extraction''s evidence for a linked term carries its printed condition');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a2',
                   'syntetiskt protein in place of rå syntes for pets', 'extraction', p_replaces => 'test_t317_crude',
                   p_cond_req => true, p_replaced => 'rå syntes', p_condition => 'for dogs')$$,
                 '22023', 'T-317: a link word is not printed in the passage',
                 '[T-317] a condition not printed in the passage is refused');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a2',
                   'syntetiskt protein for pets', p_condition => 'for pets')$$,
                 '22023', 'T-317: a link word the term''s group does not ask for',
                 '[T-317] link words the group does not ask for are refused');
select lives_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a2',
                   'syntetiskt protein in place of rå syntes for pets', 'extraction', p_replaces => 'test_t317_crude',
                   p_cond_req => true, p_replaced => 'rå syntes', p_condition => 'for pets')$$,
                '[T-317] a linked term''s evidence keeps the printed replaced term and condition');
select throws_ok($$update ref.term_evidence set passage = 'syntetisk term'
                   where term_entry_id = '80000000-0000-4000-8317-0000000000a1'$$,
                 'P0005', null, '[T-317] evidence is insert-only: update refused, even for the owner');
select throws_ok($$delete from ref.term_evidence$$, 'P0005', null,
                 '[T-317] evidence is insert-only: delete refused, even for the owner');

-- ─── A member who is not staff reads nothing ────────────────────────────────────────────────────
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8317-0000000000b1","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*)::int from ref.term_evidence), 0,
          '[T-317] a workspace admin who is not staff reads no evidence');
select throws_ok($$insert into ref.term_evidence (term_entry_id, source_id, unit_label, passage, located_by)
                   values ('80000000-0000-4000-8317-0000000000a3','60000000-0000-4000-8317-0000000000a1','Art. 2',
                           'olokaliserad term','backfill')$$,
                 '42501', null, '[T-317] a member cannot write evidence');
select throws_ok($$select app.decide_term('80000000-0000-4000-8317-0000000000a3', 'reject', 'EU')$$, '42501', null,
                 '[T-317] a member who is not staff cannot decide a term');

-- ─── Staff: read it, and accept only with located evidence (P0058) ──────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8317-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select is((select count(*)::int from ref.term_evidence where source_id = '60000000-0000-4000-8317-0000000000a1'), 2,
          '[T-317] staff read the evidence to review terms');
select throws_ok($$select app.decide_term('80000000-0000-4000-8317-0000000000a3', 'accept', 'EU')$$,
                 'P0058', null, '[K03.main] [T-317] a term without located evidence is never accepted');
select is((select status from ref.term_entries where id = '80000000-0000-4000-8317-0000000000a3'), 'candidate',
          '[T-317] the refused term stays a candidate');
select lives_ok($$select app.decide_term('80000000-0000-4000-8317-0000000000a3', 'reject', 'EU', 'not located')$$,
                '[K03.main] [T-317] a term without located evidence can still be rejected');
select lives_ok($$select app.decide_term('80000000-0000-4000-8317-0000000000a1', 'accept', 'EU', 'checked against the passage')$$,
                '[K03.main] [T-317] a term with located evidence in its own stored text is accepted');
select lives_ok($$select app.decide_term('80000000-0000-4000-8317-0000000000a2', 'accept', 'EU')$$,
                '[T-317] a linked term with its located evidence is accepted');
reset role;
select is((select string_agg(t.term_key || ':' || t.status || '/' || d.decision, ',' order by t.term_key)
           from ref.term_entries t join ref.term_decisions d on d.term_entry_id = t.id
           where t.source_id = '60000000-0000-4000-8317-0000000000a1'),
          'test_t317_linked:accepted/accept,test_t317_plain:accepted/accept,test_t317_unlocated:rejected/reject',
          '[T-317] one decision per click, and none for the refused accept');
select throws_ok($$select pg_temp.ev('80000000-0000-4000-8317-0000000000a3', 'olokaliserad term')$$,
                 '22023', 'T-317: evidence is written for a candidate term entry only',
                 '[T-317] evidence is never added to a decided entry');
select is((select count(*)::int from app.audit_events where kind = 'term.accepted'
           and object_id in ('80000000-0000-4000-8317-0000000000a1','80000000-0000-4000-8317-0000000000a2',
                             '80000000-0000-4000-8317-0000000000a3')), 2,
          '[T-317] only the two acceptances are audited as acceptances');

select * from finish();
rollback;
