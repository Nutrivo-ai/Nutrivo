-- Reject reasons, re-extraction and the params check (K01, K02, J02; founder decision of 28 Dec 2026).
-- Rows are synthetic (TEST.REJECT.*, "Synthetic Act"), never law.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select plan(26);

insert into auth.users (id, email) values
  ('00000000-0000-4000-8736-0000000000a1','sam@staff.test'), ('00000000-0000-4000-8736-0000000000b1','ann@a.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8736-0000000000a1','00000000-0000-4000-8736-0000000000a1','sam','sam@staff.test'),
  ('10000000-0000-4000-8736-0000000000b1','00000000-0000-4000-8736-0000000000b1','ann','ann@a.test');
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8736-0000000000a1','eurlex','TEST-REJECT','Synthetic act','https://example.test/act','en','eu_reuse','aa','eurlex/TEST-REJECT/en/aa.xhtml');

create function pg_temp.val(p_params jsonb, p_retries int) returns jsonb language sql as $$
  select jsonb_build_object('extraction', jsonb_build_object('found', true, 'params', p_params,
                              'article_ref', 'Synthetic Act Art. 1', 'excerpt', 'Synthetic excerpt.'),
                            'verified', true, 'prompt_version', 'test.v1')
         || case when p_retries is null then '{}'::jsonb else jsonb_build_object('retries', p_retries) end
$$;
create function pg_temp.id(p text) returns uuid language sql as $$ select ('70000000-0000-4000-8736-0000000000' || p)::uuid $$;
create function pg_temp.cand(p text, p_key text, p_params jsonb, p_retries int default null,
                             p_at timestamptz default now()) returns void language sql as $$
  insert into ref.rule_candidates (id, source_id, article, proposed_rule_key, first_value, second_value, agree, decision, created_at)
  values (pg_temp.id(p), '60000000-0000-4000-8736-0000000000a1', 'Art. 1', p_key, pg_temp.val(p_params, p_retries),
          pg_temp.val(p_params, null), true, 'pending', p_at)
$$;
do $$ declare v_ok jsonb := '{"particular":"synthetic","conditions":[]}'; begin
  perform pg_temp.cand('a0', 'TEST.REJECT.FIRST', v_ok);
  perform pg_temp.cand('a1', 'TEST.REJECT.ONE', v_ok, 1);
  perform pg_temp.cand('a2', 'TEST.REJECT.TWO', v_ok, 2);
  perform pg_temp.cand('b0', 'TEST.REJECT.NOT', v_ok);
  perform pg_temp.cand('c0', 'TEST.REJECT.OLD', v_ok, null, now() - interval '1 day');
  perform pg_temp.cand('c1', 'TEST.REJECT.OLD', v_ok);
  perform pg_temp.cand('d0', 'TEST.REJECT.LEGACY', v_ok);
  perform pg_temp.cand('e0', 'TEST.REJECT.EMPTY', '{}');
  perform pg_temp.cand('e1', 'TEST.REJECT.NOCONDITIONS', '{"particular":"synthetic"}');
  perform pg_temp.cand('e2', 'TEST.REJECT.UNITLESS',
    '{"quantity":"synthetic","operator":"le","value":1,"value_text":"1 %","unit":" ","then":"synthetic","conditions":[]}');
  perform pg_temp.cand('e3', 'TEST.REJECT.WHOLE', v_ok);
end $$;

create function pg_temp.missing(p_shape text, p jsonb) returns text language sql as $$
  select array_to_string(private.missing_params(p_shape, p), ',') $$;
select is(pg_temp.missing('mandatory_particular', '{"particular":"x","conditions":[]}'), '', '[J02.main] no conditions printed is complete');
select is(pg_temp.missing('mandatory_particular', '{}'), 'conditions,particular', '[J02.main] empty params lack every field');
select is(pg_temp.missing('prescribed_wording', '{"wordings":[],"alternatives":[],"applicability":[]}'), 'applicability,wordings',
          '[J02.main] a prescribed wording needs a wording and its applicability');
select is(pg_temp.missing('threshold', '{"quantity":"q","operator":"le","value":"1","value_text":"1 %","unit":null,"then":"t","conditions":[]}'),
          'unit,value', '[J02.main] a threshold needs a number and its unit');
select is(pg_temp.missing('character_height', '{"target":"t","bands":[]}'), 'bands', '[J02.main] a height rule needs a band');
select is(pg_temp.missing('claim_judgement', '{"question":"q","criteria":[]}'), 'criteria', '[J02.main] a claim rule needs a criterion');
select is(pg_temp.missing('additive_condition', '{"check":"declaration_required","species_wordings":{"dog":[],"cat":[]}}'), '',
          '[J02.main] an additive condition may name no species string');

select ok(not has_function_privilege('anon', 'app.reject_candidate(uuid,text,text)', 'execute')
          and has_function_privilege('authenticated', 'app.reject_candidate(uuid,text,text)', 'execute')
          and not has_function_privilege('authenticated', 'private.missing_params(text,jsonb)', 'execute')
          and not has_function_privilege('authenticated', 'private.check_extracted_params(text,jsonb)', 'execute')
          and not has_function_privilege('authenticated', 'private.max_extraction_retries()', 'execute'),
          '[K02.must.1] clients reach the staff RPC only, never its helpers');

set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8736-0000000000b1","role":"authenticated"}', true);
select throws_ok($$select app.reject_candidate('70000000-0000-4000-8736-0000000000a0', 'n', 'wrong_extraction')$$,
                 '42501', null, '[K02.must.1] only staff reject');
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8736-0000000000a1","role":"authenticated","app_metadata":{"nutrivo_staff":true}}', true);

select throws_ok($$select app.reject_candidate('70000000-0000-4000-8736-0000000000a0', 'n', 'dislike')$$,
                 '22023', null, '[K02.main] an unknown reason is refused');
select throws_ok($$select app.reject_candidate('70000000-0000-4000-8736-0000000000a0', '  ', 'wrong_extraction')$$,
                 '22023', null, '[K02.main] a wrong extraction needs a note saying what is wrong');
select throws_ok($$select app.reject_candidate('70000000-0000-4000-8736-0000000000a0', repeat('x', 1001), 'wrong_extraction')$$,
                 '22023', null, '[K02.main] a note has a limit');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000a0', ' wrong paragraph ', 'wrong_extraction'),
          '{"reason":"wrong_extraction","extract_again":true,"retries":0}'::jsonb, '[K02.main] the first wrong extraction is extracted again');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000a1', 'n', 'wrong_extraction') -> 'extract_again', 'true'::jsonb,
          '[K02.main] so is the second');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000a2', 'n', 'wrong_extraction') -> 'extract_again', 'false'::jsonb,
          '[K02.main] the third stays with a person');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000b0', null, 'not_a_rule') -> 'extract_again', 'false'::jsonb,
          '[K02.main] what is not a rule is not extracted again, and needs no note');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000c0', 'n', 'wrong_extraction') -> 'extract_again', 'false'::jsonb,
          '[K02.main] a superseded candidate already has its newer extraction');
select is(app.reject_candidate('70000000-0000-4000-8736-0000000000d0', 'n') -> 'extract_again', 'false'::jsonb,
          '[K02.main] the previous web release still rejects, without a reason');
select throws_ok($$select app.reject_candidate('70000000-0000-4000-8736-0000000000a0', 'n', 'not_a_rule')$$,
                 '22023', null, '[K02.main] a decided candidate keeps its decision and reason');

create function pg_temp.accept(p text, p_shape text) returns text language sql as $$
  select format('select app.accept_candidate(%L, ''first'', ''Synthetic'', %L, ''mandatory_particulars'', ''EU'',
                 ''{"all": []}'', ''new_obligation'')', pg_temp.id(p), p_shape) $$;
select throws_like(pg_temp.accept('e0', 'mandatory_particular'), '%lacks params a mandatory particular rule needs: conditions, particular%',
                   '[J02.main] empty params are refused, naming what is missing');
select throws_like(pg_temp.accept('e1', 'mandatory_particular'), '%needs: conditions;%',
                   '[J02.main] absent conditions are refused: they would read as unconditional');
select throws_like(pg_temp.accept('e2', 'threshold'), '%needs: unit;%', '[J02.main] a blank unit is refused');
select lives_ok(pg_temp.accept('e3', 'mandatory_particular'), '[J02.main] whole params are accepted');
reset role;

select is((select array[decision, reject_reason, reject_note, extract_again::text, (decided_by is not null)::text]
             from ref.rule_candidates where id = pg_temp.id('a0')),
          array['rejected', 'wrong_extraction', 'wrong paragraph', 'true', 'true'], '[K02.main] the row keeps the reason, note and person');
select is((select count(*)::int from ref.rules where rule_key in ('TEST.REJECT.EMPTY','TEST.REJECT.NOCONDITIONS','TEST.REJECT.UNITLESS')),
          0, '[K02.must.1] a refused accept writes no rule');
select is((select e.after ->> 'reason' from app.audit_events e where e.kind = 'rule_candidate.rejected'
             and e.object_id = pg_temp.id('b0')::text), 'not_a_rule', '[K02.main] the reason is audited');
select * from finish();
rollback;
