-- T-1154 · Terms and detectors by jurisdiction (K06.must.3; founder yes on #696). A term entry and a D-46 detector are
-- keyed to the node a person accepts them FOR; the source (here a stored EUR-Lex text, as UK-NI and CH extraction
-- read) is recorded separately. A panel reads its node and that node's ancestors in its own region tree only: an EU
-- entry never serves CH-CH (P0048, P0054 per jurisdiction), never blocks accepting the same key and language for CH-CH,
-- and a candidate without a node is refused. CH and CH-CH are the nodes T-1130 seeds (D-49; until then this file
-- inserted synthetic ones, #696 N3). Everything here is synthetic (TEST.T1154.* rules, test_t1154_* keys).
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(48);
set local client_min_messages = warning;

-- ─── People and a stored EUR-Lex text (CH and CH-CH are seeded, T-1130) ─────────────────────────
-- This file judges one label language: the seeded CH-CH prints de, fr and it, so inside this transaction (rolled back)
-- it prints de only, and every completeness count below is about de.
update ref.jurisdictions set languages = '{de}' where id = 'CH-CH';
insert into auth.users (id, email) values ('00000000-0000-4000-8154-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8154-0000000000a1','00000000-0000-4000-8154-0000000000a1','sam','sam@staff.test');
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8154-0000000000a1','eurlex','TEST-T1154','Synthetic act (German)','https://example.test/de','de',
   'eu_reuse','aa','eurlex/TEST-T1154/de/aa.xhtml');

create function pg_temp.term(p_id text, p_key text, p_node text) returns void language plpgsql as $$
begin
  insert into ref.term_entries (id, term_key, language, term, kind, article_ref, source_id, jurisdiction)
  values (('80000000-0000-4000-8154-' || p_id)::uuid, p_key, 'de', 'synthetischer Begriff', 'heading',
          'Synthetic Act Art. 1', '60000000-0000-4000-8154-0000000000a1', p_node);
  insert into ref.term_evidence (term_entry_id, source_id, unit_label, passage, located_by)
  values (('80000000-0000-4000-8154-' || p_id)::uuid, '60000000-0000-4000-8154-0000000000a1', 'Art. 1',
          'Synthetic passage: synthetischer Begriff.', 'extraction');
end $$;
create function pg_temp.det(p_id text, p_node text) returns void language sql as $$
  insert into ref.particular_detectors (id, detector_key, kind, params, language, source_id, article_ref, excerpt,
                                        extraction_a, extraction_b, jurisdiction)
  values (('90000000-0000-4000-8154-' || p_id)::uuid, 'test_t1154_det', 'presence_of_code', '{"prefixes":["SYN"]}',
          'de', '60000000-0000-4000-8154-0000000000a1', 'Synthetic Act Art. 2', 'Synthetic excerpt.',
          '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}',
          '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}', p_node)
$$;

-- ─── The schema: expand without writing an insert-only row ──────────────────────────────────────
select col_not_null('ref', 'particular_detectors', 'jurisdiction',
                    '[T-1154] a detector carries the node it is extracted for');
select col_hasnt_default('ref', 'particular_detectors', 'jurisdiction',
                         '[T-1154] the EU default is dropped: no later detector insert silently becomes EU');
select col_hasnt_default('ref', 'particular_detector_decisions', 'jurisdiction',
                         '[T-1154] the decision''s node has no default either');
select col_hasnt_default('ref', 'term_entries', 'jurisdiction', '[T-1154] a term entry''s node has no default');
select col_not_null('ref', 'term_entries', 'jurisdiction', '[T-1154] contract: a term entry''s node is not null');
select is((select count(*)::int from pg_constraint where conname = 'term_entries_jurisdiction_required'), 0,
          '[T-1154] contract: the transitional null check is dropped');
select col_is_unique('ref', 'term_entries', array['term_key','language','ruleset_version','jurisdiction'],
                     '[T-1154] contract: one pinned entry per key, language, ruleset and node');
select is((select count(*)::int from ref.term_entries where jurisdiction is null), 0,
          '[T-1154] every term entry carries a node (existing entries were backfilled EU)');
select hasnt_function('app', 'decide_term', array['uuid','text','text'],
                      '[T-1154] no decide_term without a node remains');
select hasnt_function('app', 'decide_detector', array['uuid','text','text'],
                      '[T-1154] no decide_detector without a node remains');
select ok(has_function_privilege('authenticated', 'app.decide_term(uuid,text,text,text)', 'execute')
          and not has_function_privilege('anon', 'app.decide_term(uuid,text,text,text)', 'execute')
          and has_function_privilege('authenticated', 'app.decide_detector(uuid,text,text,text)', 'execute')
          and not has_function_privilege('anon', 'app.decide_detector(uuid,text,text,text)', 'execute'),
          '[T-1154] the decisions run for authenticated users (staff checked inside), never anon');
select ok(not has_function_privilege('authenticated', 'private.jurisdiction_tree(text)', 'execute')
          and not has_function_privilege('authenticated', 'private.detector_accepted_for(text,text,text)', 'execute')
          and not has_function_privilege('anon', 'private.jurisdiction_region(text)', 'execute'),
          '[T-1154] the tree helpers are never granted to clients');

-- ─── Own tree only ──────────────────────────────────────────────────────────────────────────────
select is(private.jurisdiction_tree('EU-DE'), array['EU-DE','EU'], '[T-1154] an EU-DE panel reads EU-DE and EU');
select is(private.jurisdiction_tree('CH-CH'), array['CH-CH','CH'],
          '[T-1154] a CH-CH panel reads CH-CH and CH, never EU');
select is(private.jurisdiction_tree('EU'), array['EU'], '[T-1154] a region reads itself only');
select is(private.jurisdiction_tree('XX-XX'), array[]::text[], '[T-1154] an unknown node reads nothing');

-- ─── A candidate without a node is refused ──────────────────────────────────────────────────────
select throws_ok($$insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id)
                   values ('test_t1154_term', 'de', 'synthetischer Begriff', 'heading', 'Synthetic Act Art. 1',
                           '60000000-0000-4000-8154-0000000000a1')$$,
                 '23502', null, '[T-1154] a term candidate without a node is refused (not null, contract step)');
select throws_ok($$insert into ref.particular_detectors (detector_key, kind, params, language, source_id, article_ref,
                                                        excerpt, extraction_a, extraction_b)
                   values ('test_t1154_det', 'presence_of_code', '{"prefixes":["SYN"]}', 'de',
                           '60000000-0000-4000-8154-0000000000a1', 'Synthetic Act Art. 2', 'Synthetic excerpt.',
                           '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}',
                           '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}')$$,
                 '23502', null, '[T-1154] a detector candidate without a node is refused');
select throws_ok($$select pg_temp.term('0000000000ff', 'test_t1154_term', 'XX-XX')$$, '23503', null,
                 '[T-1154] a term''s node is a jurisdiction node');

-- Candidates: the same key and language, extracted from the same EUR-Lex text, once for EU and once for CH-CH.
select pg_temp.term('0000000000e1', 'test_t1154_term', 'EU');
select pg_temp.term('0000000000e2', 'test_t1154_term', 'EU');
select pg_temp.term('0000000000c1', 'test_t1154_term', 'CH-CH');
select pg_temp.term('0000000000c2', 'test_t1154_ch_only', 'CH-CH');
select pg_temp.det('0000000000e1', 'EU');
select pg_temp.det('0000000000c1', 'CH-CH');

-- ─── Rules on both trees, in one draft ──────────────────────────────────────────────────────────
insert into ref.rules (rule_key, shape, domain, node_id, title) values
  ('TEST.T1154.EU_T', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic EU term rule'),
  ('TEST.T1154.CH_T', 'mandatory_particular', 'mandatory_particulars', 'CH-CH', 'Synthetic CH term rule'),
  ('TEST.T1154.EU_D', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic EU detector rule'),
  ('TEST.T1154.CH_D', 'mandatory_particular', 'mandatory_particulars', 'CH-CH', 'Synthetic CH detector rule');
insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_id, source_excerpt,
                               effect_type, accepted_by, accepted_at)
select k, 1, 'accepted', p::jsonb, '{"all": []}', 'Synthetic Act Art. 1', '60000000-0000-4000-8154-0000000000a1',
       'Synthetic excerpt.', 'new_obligation', '10000000-0000-4000-8154-0000000000a1', now()
from (values ('TEST.T1154.EU_T', '{"particular":"synthetic","detect":{"term_keys":["test_t1154_term"]}}'),
             ('TEST.T1154.CH_T', '{"particular":"synthetic","detect":{"term_keys":["test_t1154_term"]}}'),
             ('TEST.T1154.EU_D', '{"particular":"synthetic","detect":{"detector_keys":["test_t1154_det"]}}'),
             ('TEST.T1154.CH_D', '{"particular":"synthetic","detect":{"detector_keys":["test_t1154_det"]}}')) v(k, p);

select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8154-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select lives_ok($$select app.create_ruleset_draft('2026.95-t1154', 'synthetic')$$, '[T-1154] a draft is started');
select lives_ok($$select app.set_draft_member('2026.95-t1154', k, 1)
                  from unnest(array['TEST.T1154.EU_T','TEST.T1154.CH_T','TEST.T1154.EU_D','TEST.T1154.CH_D']) k$$,
                '[T-1154] the draft holds the EU and the CH-CH rules');
select lives_ok($$select app.create_ruleset_draft('2026.96-t1154', 'synthetic')$$, '[T-1154] an EU-only draft is started');
select lives_ok($$select app.set_draft_member('2026.96-t1154', 'TEST.T1154.EU_T', 1)$$,
                '[T-1154] the EU-only draft holds the EU term rule');

-- ─── decide_term: the node a person accepts the entry for ───────────────────────────────────────
select throws_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000c1', 'accept', 'EU')$$, '22023',
                 'T-1154: the de term test_t1154_term was extracted for CH-CH, not EU; decide it for its own node',
                 '[T-1154] decide_term refuses a node that differs from the candidate''s');
select throws_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000c1', 'accept', null)$$, '22023', null,
                 '[T-1154] decide_term refuses a decision that names no node');
select lives_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000e1', 'accept', 'EU')$$,
                '[T-1154] the EU entry is accepted for EU, from the stored EUR-Lex text');
select throws_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000e2', 'accept', 'EU')$$, '22023',
                 'an accepted de term already exists for test_t1154_term in EU',
                 '[T-1154] one accepted entry per key, language and node');

-- ─── decide_detector: the same, for detectors ───────────────────────────────────────────────────
select throws_ok($$select app.decide_detector('90000000-0000-4000-8154-0000000000c1', 'accept', 'EU')$$, '22023',
                 'T-1154: detector test_t1154_det was extracted for CH-CH, not EU; decide it for its own node',
                 '[T-1154] decide_detector refuses a node that differs from the candidate''s');
select lives_ok($$select app.decide_detector('90000000-0000-4000-8154-0000000000e1', 'accept', 'EU')$$,
                '[T-1154] the EU detector is accepted for EU');

-- ─── P0048 and P0054 per jurisdiction: EU complete, CH-CH not from EU entries ───────────────────
reset role;
select is(private.coverage_terms_missing('2026.95-t1154', 'EU-DE', 'mandatory_particulars'), null,
          '[T-1154] EU-DE (de) has the linked term: the EU entry serves its own tree');
select is(private.coverage_detectors_missing('2026.95-t1154', 'EU-DE', 'mandatory_particulars'), null,
          '[T-1154] EU-DE (de) has the linked detector: the EU detector serves its own tree');
select is(private.coverage_terms_missing('2026.95-t1154', 'CH-CH', 'mandatory_particulars'),
          'TEST.T1154.CH_T test_t1154_term [de]',
          '[T-1154] [K06.must.3] the accepted EU entry never serves CH-CH (P0048 per jurisdiction)');
select is(private.coverage_detectors_missing('2026.95-t1154', 'CH-CH', 'mandatory_particulars'),
          'TEST.T1154.CH_D test_t1154_det [de]',
          '[T-1154] [K06.must.3] the accepted EU detector never serves CH-CH (P0054 per jurisdiction)');
select throws_ok($$insert into ref.ruleset_draft_coverage (draft_id, node_id, domain, state)
                   values ('2026.95-t1154', 'CH-CH', 'mandatory_particulars', 'complete')$$, 'P0054', null,
                 '[T-1154] CH-CH cannot be complete on the EU detector: it stays not encoded');
select lives_ok($$update ref.ruleset_draft_coverage set state = 'complete', gap_id = null
                  where draft_id = '2026.95-t1154' and node_id = 'EU-DE' and domain = 'mandatory_particulars'$$,
                '[T-1154] EU-DE can be complete on the EU entry and detector');
create temp table digests as select private.ruleset_draft_digest('2026.96-t1154') as before;

-- ─── An accepted EU entry never blocks accepting the same key and language for CH-CH ────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8154-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select lives_ok($$select app.decide_detector('90000000-0000-4000-8154-0000000000c1', 'accept', 'CH-CH')$$,
                '[T-1154] an accepted EU detector never blocks accepting the same key and language for CH-CH');
reset role;
select is((select jurisdiction from ref.particular_detector_decisions
           where detector_id = '90000000-0000-4000-8154-0000000000c1'), 'CH-CH',
          '[T-1154] the decision repeats the detector''s node');
select throws_ok($$insert into ref.particular_detector_decisions (detector_id, decision, decided_by, jurisdiction)
                   values ('90000000-0000-4000-8154-0000000000e1', 'reject',
                           '10000000-0000-4000-8154-0000000000a1', 'CH-CH')$$, '22023',
                 'T-1154: a detector decision repeats its detector''s node',
                 '[T-1154] a decision naming another node than its detector''s is refused');
select throws_ok($$insert into ref.ruleset_draft_coverage (draft_id, node_id, domain, state)
                   values ('2026.95-t1154', 'CH-CH', 'mandatory_particulars', 'complete')$$, 'P0048', null,
                 '[T-1154] with its own detector, CH-CH is still not complete on the EU term entry');
set local role authenticated;
select lives_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000c1', 'accept', 'CH-CH')$$,
                '[T-1154] [K06.must.3] an accepted EU entry never blocks accepting the same key and language for CH-CH');
reset role;
select is((select count(*)::int from ref.term_entries where term_key = 'test_t1154_term' and language = 'de'
           and status = 'accepted'), 2, '[T-1154] the EU and the CH-CH entries for one key and language coexist');
select lives_ok($$insert into ref.ruleset_draft_coverage (draft_id, node_id, domain, state)
                  values ('2026.95-t1154', 'CH-CH', 'mandatory_particulars', 'complete')$$,
                '[T-1154] CH-CH is complete only on the entries a person accepted for it');
select is(private.ruleset_draft_digest('2026.96-t1154'), (select before from digests),
          '[T-1154] accepting a CH-CH entry never makes an EU draft''s fixture run stale (#696 N2)');

-- ─── Links: a rule links keys accepted in its own tree ──────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8154-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select lives_ok($$select app.decide_term('80000000-0000-4000-8154-0000000000c2', 'accept', 'CH-CH')$$,
                '[T-1154] a CH-CH-only entry is accepted');
reset role;
select throws_ok($$select private.check_term_links('mandatory_particular',
                    '{"detect":{"term_keys":["test_t1154_ch_only"]}}', 'EU')$$, '22023',
                 'term test_t1154_ch_only has no accepted entry in the register for the EU tree (K03)',
                 '[T-1154] an EU rule never links a key accepted only for CH-CH');
select lives_ok($$select private.check_term_links('mandatory_particular',
                   '{"detect":{"term_keys":["test_t1154_ch_only"]}}', 'CH-CH')$$,
                '[T-1154] a CH-CH rule links a key accepted for CH-CH');

-- ─── Contract: pinned entries per node ──────────────────────────────────────────────────────────
insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id, ruleset_version, jurisdiction)
values ('test_t1154_pinned', 'de', 'synthetischer Begriff', 'heading', 'Synthetic Act Art. 1',
        '60000000-0000-4000-8154-0000000000a1', (select min(id) from ref.ruleset_versions), 'EU');
select lives_ok($$insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id, ruleset_version,
                                                jurisdiction)
                  values ('test_t1154_pinned', 'de', 'synthetischer Begriff', 'heading', 'Synthetic Act Art. 1',
                          '60000000-0000-4000-8154-0000000000a1', (select min(id) from ref.ruleset_versions), 'CH-CH')$$,
                '[T-1154] an entry pinned for EU and one pinned to the same ruleset for CH-CH coexist');
select throws_ok($$insert into ref.term_entries (term_key, language, term, kind, article_ref, source_id, ruleset_version,
                                                 jurisdiction)
                   values ('test_t1154_pinned', 'de', 'anderer Begriff', 'heading', 'Synthetic Act Art. 1',
                           '60000000-0000-4000-8154-0000000000a1', (select min(id) from ref.ruleset_versions), 'EU')$$,
                 '23505', null, '[T-1154] a second pinned entry for the same key, language, ruleset and node is refused');

select * from finish();
rollback;
