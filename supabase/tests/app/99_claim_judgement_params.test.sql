-- T-217 · A person's labelled examples and min_confidence on an accepted claim_judgement rule (#427, founder decision
-- of 7 Dec 2026). app.accept_candidate takes them as p_judgement: required for a claim_judgement rule, refused for any
-- other shape, and refused when an extraction already holds either field (a model never writes them).
-- Everything here is synthetic (TEST.T217.* rules, a synthetic act, made-up claims): no regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(25);
set local client_min_messages = warning;

-- ─── Staff (Sam), a synthetic stored source, and candidate rows ─────────────────────────────────
insert into auth.users (id, email) values ('00000000-0000-4000-8217-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8217-0000000000a1','00000000-0000-4000-8217-0000000000a1','sam','sam@staff.test');
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8217-0000000000a1','eurlex','TEST-T217','Synthetic act (Swedish)','https://example.test/t217/sv','sv',
   'eu_reuse','aa','eurlex/TEST-T217/sv/aa.xhtml');
create function pg_temp.val(p_params jsonb) returns jsonb language sql as $$
  select jsonb_build_object('extraction', jsonb_build_object('found', true, 'params', p_params,
                              'article_ref', 'Synthetic Act Art. 7', 'excerpt', 'Synthetic excerpt.'),
                            'verified', true, 'prompt_version', 'test.v4')
$$;
-- a1: a claim rule as T-213 extracts it (question and criteria only); a2: an extraction that holds min_confidence;
-- a3: an extraction that holds examples; b1: a particular (not a claim rule).
insert into ref.rule_candidates (id, source_id, article, proposed_rule_key, first_value, second_value, agree, decision)
values
  ('70000000-0000-4000-8217-0000000000a1','60000000-0000-4000-8217-0000000000a1','Art. 7','TEST.T217.CLAIM',
   pg_temp.val('{"question":"Synthetic question?","criteria":["synthetic criterion"]}'),
   pg_temp.val('{"question":"Synthetic question?","criteria":["synthetic criterion"]}'), true, 'needs_review'),
  ('70000000-0000-4000-8217-0000000000a2','60000000-0000-4000-8217-0000000000a1','Art. 7','TEST.T217.MODEL_MC',
   pg_temp.val('{"question":"Q?","criteria":["c"],"min_confidence":0.5}'),
   pg_temp.val('{"question":"Q?","criteria":["c"],"min_confidence":0.5}'), true, 'needs_review'),
  ('70000000-0000-4000-8217-0000000000a3','60000000-0000-4000-8217-0000000000a1','Art. 7','TEST.T217.MODEL_EX',
   pg_temp.val('{"question":"Q?","criteria":["c"],"examples":[{"lang":"sv","text":"x","label":"permitted"}]}'),
   pg_temp.val('{"question":"Q?","criteria":["c"],"examples":[{"lang":"sv","text":"x","label":"permitted"}]}'), true,
   'needs_review'),
  ('70000000-0000-4000-8217-0000000000b1','60000000-0000-4000-8217-0000000000a1','Art. 7','TEST.T217.PARTICULAR',
   pg_temp.val('{"particular":"synthetic","conditions":[]}'), pg_temp.val('{"particular":"synthetic","conditions":[]}'), true, 'pending');

create function pg_temp.accept(p_candidate text, p_shape text, p_judgement jsonb) returns jsonb language sql as $$
  select app.accept_candidate(p_candidate::uuid, 'first', 'Synthetic', p_shape,
                              case p_shape when 'claim_judgement' then 'claims_wording' else 'mandatory_particulars' end,
                              'EU', '{"all": []}', 'new_obligation', null, null, null, p_judgement)
$$;
create temp table judgement on commit drop as select
  '{"min_confidence": 0.8, "examples": [
     {"lang": "sv", "text": "Syntetiskt påstående ett", "label": "permitted"},
     {"lang": "sv", "text": "Syntetiskt påstående två", "label": "prohibited"},
     {"lang": "de", "text": "Synthetische Angabe", "label": "needs_evidence"}]}'::jsonb as j;
grant select on judgement to authenticated;

-- ─── Grants ─────────────────────────────────────────────────────────────────────────────────────
select ok(has_function_privilege('authenticated',
            'app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)', 'execute')
          and not has_function_privilege('anon',
            'app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)', 'execute'),
          '[T-217] accept_candidate with p_judgement: authenticated (staff checked inside), never anon');
select ok(not exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                      where n.nspname = 'app' and p.proname = 'accept_candidate' and p.pronargs <> 12),
          '[T-217] one accept_candidate only: the old signature is gone, so a call is never ambiguous');
select ok(not has_function_privilege('authenticated', 'private.check_claim_judgement(text,jsonb)', 'execute')
          and not has_function_privilege('anon', 'private.check_claim_judgement(text,jsonb)', 'execute'),
          '[T-217] the judgement check is never granted to clients');

-- ─── Refused ────────────────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8217-0000000000a1","role":"authenticated","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement', null)$$,
                 '22023', 'T-217: a claim_judgement rule is accepted with your labelled examples and min_confidence',
                 '[D04.must.1] a claim rule is never accepted without a person''s examples and min_confidence');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select j - 'min_confidence' from judgement))$$,
                 '22023', null, '[D04.must.1] examples without min_confidence are refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select j - 'examples' from judgement))$$,
                 '22023', null, '[D04.must.1] min_confidence without examples is refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    '{"min_confidence": 0.8, "examples": []}')$$,
                 '22023', 'T-217: enter at least one labelled example', '[D04.must.1] an empty list of examples is refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select jsonb_set(j, '{min_confidence}', '0') from judgement))$$,
                 '22023', 'T-217: min_confidence is a number above 0 and at most 1',
                 '[D04.must.1] min_confidence 0 is refused: it would pass any answer');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select jsonb_set(j, '{min_confidence}', '"0.8"') from judgement))$$,
                 '22023', null, '[D04.must.1] min_confidence must be a number, not text');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    '{"min_confidence": 0.8, "examples": [{"text": "x", "label": "permitted"}]}')$$,
                 '22023', null, '[D04.must.2] every example names the language it is printed in');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    '{"min_confidence": 0.8, "examples": [{"lang": "sv", "text": "x", "label": "allowed"}]}')$$,
                 '22023', null, '[D04.must.1] an example''s label is permitted, prohibited or needs_evidence');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    '{"min_confidence": 0.8, "examples": [{"lang": "sv", "text": "x", "label": "permitted"},
                                                          {"lang": "sv", "text": " x ", "label": "prohibited"}]}')$$,
                 '22023', 'T-217: an example is entered twice in the same language',
                 '[D04.must.1] the same example twice in one language is refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select jsonb_set(j, '{min_confidence}', '1.5') from judgement))$$,
                 '22023', 'T-217: min_confidence is a number above 0 and at most 1',
                 '[D04.must.1] min_confidence above 1 is refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    (select j || '{"question": "Another question?"}' from judgement))$$,
                 '22023', 'T-217: the judgement takes min_confidence and examples, not question',
                 '[K02.must.1] the judgement never overrides the act''s question or criteria');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    '{"min_confidence": 0.8, "examples": [{"lang": "SV", "text": "x", "label": "permitted"}]}')$$,
                 '22023', null, '[D04.must.2] the language is a two-letter lower-case code');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement',
                    jsonb_build_object('min_confidence', 0.8, 'examples', jsonb_build_array(
                      jsonb_build_object('lang', 'sv', 'text', E'\t\n' || chr(160), 'label', 'permitted'))))$$,
                 '22023', null, '[D04.must.1] an example of only whitespace (tab, newline, no-break space) is refused');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000b1', 'mandatory_particular',
                    (select j from judgement))$$,
                 '22023', null, '[K02.must.1] examples and min_confidence belong to a claim_judgement rule only');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a2', 'claim_judgement',
                    (select j from judgement))$$,
                 '22023', 'T-217: an extraction never holds examples or min_confidence; the accepting person enters them',
                 '[K02.must.1] an extraction holding min_confidence is refused: a model never sets it');
select throws_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a3', 'claim_judgement',
                    (select j from judgement))$$,
                 '22023', null, '[K02.must.1] an extraction holding examples is refused: a model never writes them');

-- ─── Accepted ───────────────────────────────────────────────────────────────────────────────────
select lives_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000a1', 'claim_judgement', (select j from judgement))$$,
                '[K02.main] a person accepts the claim rule with their examples and min_confidence');
select lives_ok($$select pg_temp.accept('70000000-0000-4000-8217-0000000000b1', 'mandatory_particular', null)$$,
                '[K02.main] a rule of another shape is accepted as before, without them');
reset role;

-- ─── What was written ───────────────────────────────────────────────────────────────────────────
select is((select params from ref.rule_versions where rule_key = 'TEST.T217.CLAIM'),
          '{"question":"Synthetic question?","criteria":["synthetic criterion"]}'::jsonb || (select j from judgement),
          '[D04.main] the version holds the act''s question and criteria and the person''s examples and min_confidence');
select is((select accepted_by::text from ref.rule_versions where rule_key = 'TEST.T217.CLAIM'),
          '10000000-0000-4000-8217-0000000000a1', '[D04.must.4] the version names the person who entered them');
select is((select after -> 'judgement' from app.audit_events where kind = 'rule_version.accepted'
           and after ->> 'candidate_id' = '70000000-0000-4000-8217-0000000000a1'),
          (select j from judgement), '[D04.must.3] the audit event records what the person entered');
select is((select count(*)::int from ref.rule_versions
           where rule_key in ('TEST.T217.MODEL_MC', 'TEST.T217.MODEL_EX')), 0,
          '[K02.must.1] nothing reached the rules from an extraction that held them');

select * from finish();
rollback;
