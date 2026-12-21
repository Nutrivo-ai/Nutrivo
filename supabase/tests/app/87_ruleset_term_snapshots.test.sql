-- Audit finding 4 (founder decision on #38, 8 Dec 2026): a released ruleset snapshots the accepted term register.
-- The snapshot tables are insert-only, readable by members, and written only by the release. Synthetic rows, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(9);
set local client_min_messages = warning;

insert into ref.term_entries (id, term_key, language, term, kind, article_ref, status, jurisdiction) values
  ('90000000-0000-4000-8870-000000000001','test_t870_a','sv','Testord','heading','synthetic','accepted','EU'),
  ('90000000-0000-4000-8870-000000000002','test_t870_b','sv','Kandidat','heading','synthetic','candidate','EU');
insert into ref.ruleset_versions (id, notes) values ('TEST-T870-REL', 'synthetic release');
select is((select entries from ref.ruleset_term_snapshots where ruleset_version = 'TEST-T870-REL'),
          (select count(*)::int from ref.term_entries where status = 'accepted' and ruleset_version is null),
          'the release records a snapshot of every accepted entry pinned to no ruleset');
select ok(exists (select 1 from ref.ruleset_terms where ruleset_version = 'TEST-T870-REL'
                  and term_entry_id = '90000000-0000-4000-8870-000000000001'),
          'the release snapshots an accepted entry pinned to no ruleset');
select ok(not exists (select 1 from ref.ruleset_terms where ruleset_version = 'TEST-T870-REL'
                      and term_entry_id = '90000000-0000-4000-8870-000000000002'),
          'a candidate is never in the snapshot');
select throws_ok($$ delete from ref.ruleset_terms where ruleset_version = 'TEST-T870-REL' $$, 'P0005', null,
                 'the snapshot is insert-only');
select throws_ok($$ update ref.ruleset_term_snapshots set entries = 0 where ruleset_version = 'TEST-T870-REL' $$,
                 'P0005', null, 'the snapshot marker is insert-only');

set local role service_role;
select throws_ok($$ insert into ref.ruleset_terms values ('TEST-T870-REL', '90000000-0000-4000-8870-000000000002') $$,
                 '42501', null, 'the worker (service role) cannot add a term to a released ruleset');
select throws_ok($$ insert into ref.ruleset_term_snapshots (ruleset_version, entries) values ('TEST-T870-REL', 0) $$,
                 '42501', null, 'the worker (service role) cannot write a snapshot marker');
reset role;

select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8870-000000000001","role":"authenticated"}', true);
set local role authenticated;
select ok(exists (select 1 from ref.ruleset_terms where ruleset_version = 'TEST-T870-REL'),
          'members read the snapshot, as all reference data');
select throws_ok($$ insert into ref.ruleset_terms values ('TEST-T870-REL', '90000000-0000-4000-8870-000000000002') $$,
                 '42501', null, 'members cannot write to the snapshot');
reset role;

select * from finish();
rollback;
