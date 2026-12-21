-- T-218 · Structured detectors (D-46, amending D-31; #418). Detectors are accepted reference data: insert-only rows
-- written only from an agreeing K01/K02 extraction of a stored official text, accepted or rejected once by a person
-- (staff at aal2) through app.decide_detector; a rule links them only through a person's acceptance; complete coverage
-- needs every linked detector for every node language (P0054); the digest and the release snapshot cover them.
-- Everything here is synthetic (TEST.T218.* rules, a synthetic act, test_t218_* detectors): no regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(48);
set local client_min_messages = warning;

-- ─── People, sources, candidates ────────────────────────────────────────────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8218-0000000000a1','sam@staff.test'), ('00000000-0000-4000-8218-0000000000b1','nina@n.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8218-0000000000a1','00000000-0000-4000-8218-0000000000a1','sam','sam@staff.test'),
  ('10000000-0000-4000-8218-0000000000b1','00000000-0000-4000-8218-0000000000b1','nina','nina@n.test');
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8218-0000000000a1','eurlex','TEST-T218','Synthetic act (Swedish)','https://example.test/sv','sv',
   'eu_reuse','aa','eurlex/TEST-T218/sv/aa.xhtml'),
  ('60000000-0000-4000-8218-0000000000a2','eurlex','TEST-T218','Synthetic act (unstored)','https://example.test/x','sv',
   'eu_reuse',null,null);
create function pg_temp.x(p_kind text, p_params jsonb) returns jsonb language sql as $$
  select jsonb_build_object('kind', p_kind, 'params', p_params, 'article_ref', 'Synthetic Act Art. 9',
                            'excerpt', 'Synthetic excerpt.', 'verified', true, 'prompt_version', 'test.v1')
$$;
create function pg_temp.detector(p_id uuid, p_key text, p_kind text, p_params jsonb, p_lang text,
                                 p_source uuid default '60000000-0000-4000-8218-0000000000a1',
                                 p_b jsonb default null) returns void language sql as $$
  insert into ref.particular_detectors (id, detector_key, kind, params, language, source_id, article_ref, excerpt,
                                        extraction_a, extraction_b, jurisdiction)
  values (p_id, p_key, p_kind, p_params, p_lang, p_source, 'Synthetic Act Art. 9', 'Synthetic excerpt.',
          pg_temp.x(p_kind, p_params), coalesce(p_b, pg_temp.x(p_kind, p_params)), 'EU')
$$;
create function pg_temp.val(p_params jsonb) returns jsonb language sql as $$
  select jsonb_build_object('extraction', jsonb_build_object('found', true, 'params', p_params,
                              'article_ref', 'Synthetic Act Art. 9', 'excerpt', 'Synthetic excerpt.'),
                            'verified', true, 'prompt_version', 'test.v1')
$$;
insert into ref.rule_candidates (id, source_id, article, proposed_rule_key, first_value, second_value, agree, decision)
values
  ('70000000-0000-4000-8218-0000000000a1','60000000-0000-4000-8218-0000000000a1','Art. 9','TEST.T218.QTY',
   pg_temp.val('{"particular":"synthetic quantity","conditions":[]}'),
   pg_temp.val('{"particular":"synthetic quantity","conditions":[]}'), true, 'pending'),
  ('70000000-0000-4000-8218-0000000000a2','60000000-0000-4000-8218-0000000000a1','Art. 9','TEST.T218.PW',
   pg_temp.val('{"wordings":["synthetic"],"alternatives":[]}'),
   pg_temp.val('{"wordings":["synthetic"],"alternatives":[]}'), true, 'pending');

-- ─── Grants and insert-only ─────────────────────────────────────────────────────────────────────
select ok(not has_function_privilege('anon', 'app.decide_detector(uuid,text,text,text)', 'execute')
          and has_function_privilege('authenticated', 'app.decide_detector(uuid,text,text,text)', 'execute'),
          '[T-218] decide_detector runs for authenticated users (staff and aal2 checked inside), never anon');
select ok(not has_function_privilege('authenticated', 'private.coverage_detectors_missing(text,text,text)', 'execute')
          and not has_function_privilege('authenticated', 'private.valid_detector_params(text,jsonb)', 'execute')
          and not has_function_privilege('anon', 'private.linked_detector_keys(jsonb)', 'execute'),
          '[T-218] the detector helpers are never granted to clients');
select ok(not has_table_privilege('authenticated', 'ref.particular_detectors', 'insert')
          and not has_table_privilege('authenticated', 'ref.particular_detector_decisions', 'insert')
          and not has_table_privilege('service_role', 'ref.particular_detector_decisions', 'insert')
          and not has_table_privilege('service_role', 'ref.ruleset_detectors', 'insert')
          and not has_table_privilege('anon', 'ref.particular_detectors', 'select'),
          '[T-218] no client writes detectors or decisions; the worker inserts candidates only; anon reads nothing');

-- ─── K01/K02 only: what a detector row must be ──────────────────────────────────────────────────
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_qty', 'quantity_with_unit',
                    '{"units":["sq"]}', null, p_b => pg_temp.x('quantity_with_unit', '{"units":["sr"]}'))$$,
                 '22023', 'D-46: a detector is written only when both extractions (K01, K02) agree on its kind and params',
                 '[K02.must.1] a detector the two extractions disagree on is never written');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_qty', 'quantity_with_unit',
                    '{"units":["sq"],"regex":"\\d+"}', null)$$,
                 '22023', null, '[T-218] params outside the kind''s fixed form (here a pattern) are refused');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_id', 'identifier_pattern',
                    '{"segments":[{"digits":[0,3]}]}', null)$$,
                 '22023', null, '[T-218] an identifier segment needs a length range of at least one');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_id', 'identifier_pattern',
                    '{"segments":[{"digits":[1,99999999999]}]}', null)$$,
                 '22023', null, '[T-218] an oversized segment length is refused as params, never a cast error');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_id', 'identifier_pattern',
                    '{"segments":[{"digits":[2.0,3]}]}', null)$$,
                 '22023', null, '[T-218] a segment length written as a decimal is refused, as the engine refuses it');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_qty', 'quantity_with_unit',
                    '{"units":["sq"]}', null, '60000000-0000-4000-8218-0000000000a2')$$,
                 '22023', 'D-46: a detector comes only from a stored official text',
                 '[K01.must.1] a detector from a source that is not stored is refused');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_lot', 'presence_of_code',
                    '{"prefixes":["SYN"]}', 'fi')$$,
                 '22023', 'BE-11: a fi detector comes only from the stored official fi text',
                 '[K03.must.1] a language-bound detector comes only from its own language''s text, never translated');
select lives_ok($$select pg_temp.detector('90000000-0000-4000-8218-0000000000a1', 'test_t218_qty', 'quantity_with_unit',
                   '{"units":["sq","sr"]}', null)$$, '[K01.main] an agreeing extraction writes a candidate detector');
select lives_ok($$select pg_temp.detector('90000000-0000-4000-8218-0000000000a2', 'test_t218_lot', 'presence_of_code',
                   '{"prefixes":["SYN"]}', 'sv')$$, '[T-218] a language-bound candidate from its own language''s text');
select lives_ok($$select pg_temp.detector('90000000-0000-4000-8218-0000000000a3', 'test_t218_id', 'identifier_pattern',
                   '{"segments":[{"literal":"α"},{"letters":[2,2]},{"alnum":[1,10]}]}', null)$$,
                '[T-218] an identifier_pattern candidate of fixed segments');
select lives_ok($$select pg_temp.detector('90000000-0000-4000-8218-0000000000a4', 'test_t218_qty', 'quantity_with_unit',
                   '{"units":["sq"]}', null)$$, '[T-218] a second candidate for the same key');
select throws_ok($$select pg_temp.detector(gen_random_uuid(), 'test_t218_qty', 'presence_of_code',
                    '{"prefixes":["SYN"]}', 'sv')$$,
                 '22023', 'D-46: detector test_t218_qty is of one kind', '[T-218] a detector key keeps one kind');
select is(private.detector_status('90000000-0000-4000-8218-0000000000a1'), 'candidate',
          '[K02.must.1] a new detector is a candidate (needs review): nothing reaches the rules on extraction alone');
select throws_ok($$update ref.particular_detectors set params = '{"units":["x"]}'
                   where id = '90000000-0000-4000-8218-0000000000a1'$$,
                 'P0005', null, '[T-218] detectors are insert-only (BE-05)');

-- ─── Reading: accepted only, unless staff ───────────────────────────────────────────────────────
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8218-0000000000b1","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*)::int from ref.particular_detectors where detector_key like 'test_t218_%'), 0,
          '[T-218] a member never reads a candidate detector');
select throws_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a1', 'accept', 'EU')$$,
                 '42501', null, '[T-218] a person who is not staff cannot decide a detector');
reset role;
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8218-0000000000a1","role":"authenticated","aal":"aal1","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select throws_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a1', 'accept', 'EU')$$,
                 '42501', null, '[T-218] staff at aal1 cannot decide a detector: staff work at aal2');
reset role;

-- ─── The person's decision ──────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8218-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select is((select count(*)::int from ref.particular_detectors where detector_key like 'test_t218_%'), 4,
          '[T-218] staff read the candidates to review them');
select throws_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a1', 'amend', 'EU')$$,
                 '22023', null, '[T-218] a decision is accept or reject');
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8218-0000000000a1', 'first', 'QTY',
                    'mandatory_particular', 'mandatory_particulars', 'EU', '{"all": []}', 'new_obligation', null, null,
                    '{"detect":{"detector_keys":["test_t218_qty"]}}')$$,
                 '22023', 'D-46: detector test_t218_qty has no accepted entry for the EU tree',
                 '[T-218] a rule cannot link a detector no person has accepted');
select lives_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a1', 'accept', 'EU', 'synthetic')$$,
                '[T-218] staff at aal2 accept a detector');
select throws_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a1', 'reject', 'EU')$$,
                 '22023', 'detector is already accepted', '[T-218] a detector is decided once');
select throws_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a4', 'accept', 'EU')$$,
                 '22023', null, '[T-218] one accepted detector per key and language');
select lives_ok($$select app.decide_detector('90000000-0000-4000-8218-0000000000a4', 'reject', 'EU')$$,
                '[T-218] the other candidate is rejected');
reset role;
select results_eq($$select decision, decided_by from ref.particular_detector_decisions
                    where detector_id = '90000000-0000-4000-8218-0000000000a1'$$,
                  $$values ('accept'::text, '10000000-0000-4000-8218-0000000000a1'::uuid)$$,
                  '[T-218] the decision records the person');
select is((select count(*)::int from app.audit_events where kind = 'detector.accepted'
           and object_id = '90000000-0000-4000-8218-0000000000a1' and actor_id = '10000000-0000-4000-8218-0000000000a1'),
          1, '[T-218] the acceptance is audited with the staff actor');
select throws_ok($$delete from ref.particular_detector_decisions$$, 'P0005', null,
                 '[T-218] decisions are insert-only (BE-05)');
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8218-0000000000b1","role":"authenticated"}', true);
set local role authenticated;
select is((select array_agg(id::text order by id) from ref.particular_detectors where detector_key like 'test_t218_%'),
          array['90000000-0000-4000-8218-0000000000a1'], '[T-218] a member reads accepted detectors only');
select is((select count(*)::int from ref.particular_detector_decisions), 0,
          '[T-218] decisions are staff tooling only');
reset role;

-- ─── Links (D-31 extended) ──────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8218-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8218-0000000000a2', 'first', 'PW',
                    'prescribed_wording', 'mandatory_particulars', 'EU', '{"all": []}', 'prescribed_wording', null, null,
                    '{"term_key":"x","detect":{"detector_keys":["test_t218_qty"]}}')$$,
                 '22023', null, '[T-218] only a mandatory_particular links detectors');
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8218-0000000000a1', 'first', 'QTY',
                    'mandatory_particular', 'mandatory_particulars', 'EU', '{"all": []}', 'new_obligation', null, null,
                    '{"detect":{"detector_keys":[]}}')$$,
                 '22023', null, '[T-218] detect.detector_keys is a non-empty list');
select lives_ok($$select app.accept_candidate('70000000-0000-4000-8218-0000000000a1', 'first', 'QTY',
                    'mandatory_particular', 'mandatory_particulars', 'EU', '{"all": []}', 'new_obligation', null, null,
                    '{"detect":{"detector_keys":["test_t218_qty"]}}')$$,
                '[T-218] a person accepts a rule linking an accepted detector');
reset role;
select throws_ok($$select private.check_term_links('threshold', '{"detect":{"detector_keys":["test_t218_qty"]}}', 'EU')$$,
                 '22023', null, '[T-218] a threshold still links detect.term_keys; detectors are for mandatory_particular only');
select throws_ok($$select private.check_term_links('character_height', '{"scope":"any_panel"}', 'EU')$$,
                 '22023', null, '[D-31] character_height without detect.term_keys is still refused');
select is((select params from ref.rule_versions where rule_key = 'TEST.T218.QTY' and version = 1),
          '{"particular":"synthetic quantity","conditions":[],"detect":{"detector_keys":["test_t218_qty"]}}'::jsonb,
          '[T-218] the version holds the extraction''s params plus the person''s detector link');

-- ─── P0054, the digest and the release snapshot ─────────────────────────────────────────────────
-- A rule linking the Swedish-only lot detector: EU-FI (fi, sv) lacks a Finnish one.
insert into ref.rules (rule_key, shape, domain, node_id, title)
values ('TEST.T218.LOT', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic lot');
insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_id, source_excerpt,
                               effect_type, accepted_by, accepted_at)
values ('TEST.T218.LOT', 1, 'accepted', '{"particular":"synthetic lot","detect":{"detector_keys":["test_t218_lot"]}}',
        '{"all": []}', 'Synthetic Act Art. 9', '60000000-0000-4000-8218-0000000000a1', 'Synthetic excerpt.',
        'new_obligation', '10000000-0000-4000-8218-0000000000a1', now());
insert into ref.rule_fixtures (rule_key, version, name, input, expected_outcome)
select k, 1, 'synthetic ' || o, '{"panel":"synthetic"}', o
from unnest(array['TEST.T218.QTY','TEST.T218.LOT']) k, unnest(array['passed','failed','withheld']) o;
update ref.rule_fixtures set status = 'confirmed', decided_by = '10000000-0000-4000-8218-0000000000a1', decided_at = now()
where rule_key like 'TEST.T218.%' and status = 'proposed';   -- decided by a person (#360)
set local role authenticated;
-- Draft A holds the quantity rule only: its language-neutral detector serves every node language.
select lives_ok($$select app.create_ruleset_draft('2026.93-t218', 'synthetic')$$, '[T-218] draft A is started');
select lives_ok($$select app.set_draft_member('2026.93-t218', 'TEST.T218.QTY', 1)$$,
                '[T-218] the quantity rule is a member of draft A');
select lives_ok($$select app.set_draft_coverage('2026.93-t218', 'EU-FI', 'mandatory_particulars', 'complete')$$,
                '[T-218] a language-neutral accepted detector serves every node language');
reset role;
create temp table digests as select private.ruleset_draft_digest('2026.93-t218') as before;
set local role authenticated;
select throws_ok($$select app.set_draft_member('2026.93-t218', 'TEST.T218.LOT', 1)$$, 'P0054', null,
                 '[T-218] a member linking a detector without an entry for a node language is refused under complete coverage');
-- Draft B holds both rules before any coverage is complete.
select lives_ok($$select app.create_ruleset_draft('2026.94-t218', 'synthetic')$$, '[T-218] draft B is started');
select lives_ok($$select app.set_draft_member('2026.94-t218', 'TEST.T218.LOT', 1)$$,
                '[T-218] the lot rule is a member of draft B');
select lives_ok($$select app.set_draft_member('2026.94-t218', 'TEST.T218.QTY', 1)$$,
                '[T-218] the quantity rule is a member of draft B');
select throws_ok($$select app.set_draft_coverage('2026.94-t218', 'EU-FI', 'mandatory_particulars', 'complete')$$,
                 'P0054', null, '[T-218] EU-FI (fi, sv) cannot be complete while the lot detector has no Finnish or neutral entry');
reset role;
-- A detector accepted later changes draft A's digest only through a key it links: accepting a second quantity
-- detector (Swedish) for the linked key makes an earlier fixture run stale.
select pg_temp.detector('90000000-0000-4000-8218-0000000000a5', 'test_t218_qty', 'quantity_with_unit',
                        '{"units":["sq"]}', 'sv');
insert into ref.particular_detector_decisions (detector_id, decision, decided_by, jurisdiction)
values ('90000000-0000-4000-8218-0000000000a5', 'accept', '10000000-0000-4000-8218-0000000000a1', 'EU');
select isnt(private.ruleset_draft_digest('2026.93-t218'), (select before from digests),
            '[T-218] a linked detector is in the digest, so a fixture run before it changed goes stale');
-- The release snapshot: every accepted detector, never a candidate or a rejected one.
insert into ref.ruleset_versions (id) values ('2026.93-t218');
select is((select array_agg(detector_id::text order by detector_id) from ref.ruleset_detectors
           where ruleset_version = '2026.93-t218'),
          array['90000000-0000-4000-8218-0000000000a1','90000000-0000-4000-8218-0000000000a5'],
          '[T-218] a release snapshots the accepted detectors it reads (non-negotiable 5)');

select * from finish();
rollback;
