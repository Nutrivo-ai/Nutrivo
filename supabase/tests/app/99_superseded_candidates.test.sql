-- T-221 · A superseded rule candidate is never accepted (#419, founder decision of 1 Dec 2026): a newer row of the
-- same source and rule key whose first_value.supersedes names it makes app.accept_candidate refuse it (P0052); the
-- superseded row is never edited; the newest row is accepted as before.
-- Everything here is synthetic (TEST.T221.* rules, a synthetic act): no regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(14);
set local client_min_messages = warning;

-- ─── Staff (Sam), a synthetic stored source, and candidate rows ─────────────────────────────────
insert into auth.users (id, email) values ('00000000-0000-4000-8221-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8221-0000000000a1','00000000-0000-4000-8221-0000000000a1','sam','sam@staff.test');
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path) values
  ('60000000-0000-4000-8221-0000000000a1','eurlex','TEST-T221','Synthetic act (Swedish)','https://example.test/t221/sv','sv',
   'eu_reuse','aa','eurlex/TEST-T221/sv/aa.xhtml'),
  ('60000000-0000-4000-8221-0000000000a2','eurlex','TEST-T221','Synthetic act (Finnish)','https://example.test/t221/fi','fi',
   'eu_reuse','bb','eurlex/TEST-T221/fi/bb.xhtml');
create function pg_temp.val(p_params jsonb, p_prompt text, p_supersedes text default null) returns jsonb language sql as $$
  select jsonb_build_object('extraction', jsonb_build_object('found', true, 'params', p_params,
                              'article_ref', 'Synthetic Act Art. 6', 'excerpt', 'Synthetic excerpt.'),
                            'verified', true, 'prompt_version', p_prompt)
         || case when p_supersedes is null then '{}'::jsonb else jsonb_build_object('supersedes', p_supersedes) end
$$;
-- TEST.T221.TIER: a1 (stale, v3) ← a2 (v4) ← a3 (newest, v5), each naming the row before it, as the K01/K02 run writes.
-- TEST.T221.OTHER: b1 is named by b2, but b2 is another key's row, and c1/c2 another source's: neither supersedes b1.
-- TEST.T221.DONE: d1 is superseded by d2, which a person rejected; d1 stays superseded.
insert into ref.rule_candidates (id, source_id, article, proposed_rule_key, first_value, second_value, agree, decision,
                                 created_at) values
  ('70000000-0000-4000-8221-0000000000a1','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.TIER',
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%"}', 'test.v3'),
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%"}', 'test.v3'), true, 'needs_review',
   now() - interval '2 days'),
  ('70000000-0000-4000-8221-0000000000a2','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.TIER',
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%","conditions":["a"]}', 'test.v4',
               '70000000-0000-4000-8221-0000000000a1'),
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%","conditions":["a"]}', 'test.v4'), true,
   'needs_review', now() - interval '1 day'),
  ('70000000-0000-4000-8221-0000000000a3','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.TIER',
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%","conditions":["a","b"]}', 'test.v5',
               '70000000-0000-4000-8221-0000000000a2'),
   pg_temp.val('{"quantity":"synthetic","operator":"le","value":1,"unit":"%","conditions":["a","b"]}', 'test.v5'), true,
   'needs_review', now()),
  ('70000000-0000-4000-8221-0000000000b1','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.OTHER',
   pg_temp.val('{"particular":"synthetic"}', 'test.v5'), pg_temp.val('{"particular":"synthetic"}', 'test.v5'), true,
   'pending', now() - interval '1 day'),
  ('70000000-0000-4000-8221-0000000000b2','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.ELSE',
   pg_temp.val('{"particular":"synthetic"}', 'test.v5', '70000000-0000-4000-8221-0000000000b1'),
   pg_temp.val('{"particular":"synthetic"}', 'test.v5'), true, 'pending', now()),
  ('70000000-0000-4000-8221-0000000000c2','60000000-0000-4000-8221-0000000000a2','Art. 6','TEST.T221.OTHER',
   pg_temp.val('{"particular":"synthetic"}', 'test.v5', '70000000-0000-4000-8221-0000000000b1'),
   pg_temp.val('{"particular":"synthetic"}', 'test.v5'), true, 'pending', now()),
  ('70000000-0000-4000-8221-0000000000d1','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.DONE',
   pg_temp.val('{"particular":"synthetic"}', 'test.v3'), pg_temp.val('{"particular":"synthetic"}', 'test.v3'), true,
   'needs_review', now() - interval '1 day'),
  ('70000000-0000-4000-8221-0000000000d2','60000000-0000-4000-8221-0000000000a1','Art. 6','TEST.T221.DONE',
   pg_temp.val('{"particular":"synthetic","conditions":[]}', 'test.v5', '70000000-0000-4000-8221-0000000000d1'),
   pg_temp.val('{"particular":"synthetic","conditions":[]}', 'test.v5'), true, 'rejected', now());
create temp table before_rows on commit drop as
  select * from ref.rule_candidates where proposed_rule_key like 'TEST.T221.%';

-- ─── Grants ─────────────────────────────────────────────────────────────────────────────────────
select ok(not has_function_privilege('authenticated', 'private.candidate_superseded_by(uuid)', 'execute')
          and not has_function_privilege('anon', 'private.candidate_superseded_by(uuid)', 'execute'),
          '[T-221] the supersession helper is never granted to clients');
select ok(has_function_privilege('authenticated',
            'app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)', 'execute')
          and not has_function_privilege('anon',
            'app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)', 'execute'),
          '[T-221] accept_candidate keeps its grants: authenticated (staff checked inside), never anon');

-- ─── Which row supersedes which ─────────────────────────────────────────────────────────────────
select results_eq(
  $$select private.candidate_superseded_by(id)::text from ref.rule_candidates
    where id in ('70000000-0000-4000-8221-0000000000a1','70000000-0000-4000-8221-0000000000a2',
                 '70000000-0000-4000-8221-0000000000a3','70000000-0000-4000-8221-0000000000b1',
                 '70000000-0000-4000-8221-0000000000d1') order by id$$,
  $$values ('70000000-0000-4000-8221-0000000000a2'), ('70000000-0000-4000-8221-0000000000a3'), (null),
           (null), ('70000000-0000-4000-8221-0000000000d2')$$,
  '[T-221] a row is superseded only by a row of the same source and rule key that names it; the newest row is not');

-- ─── Accepting ──────────────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8221-0000000000a1","role":"authenticated","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000a1', 'first', 'Tier', 'threshold',
                    'composition', 'EU', '{"all": []}', 'new_obligation')$$,
                 'P0052', null, '[K02.must.1] a candidate superseded by a newer extraction is refused (P0052)');
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000a2', 'second', 'Tier', 'threshold',
                    'composition', 'EU', '{"all": []}', 'new_obligation')$$,
                 'P0052',
                 'T-221: candidate 70000000-0000-4000-8221-0000000000a2 is superseded by candidate 70000000-0000-4000-8221-0000000000a3, a newer extraction of TEST.T221.TIER from the same source; review the newer one',
                 '[K02.must.1] a row in the middle of a chain is superseded too, and the refusal names the newer row');
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000d1', 'first', 'Done', 'mandatory_particular',
                    'mandatory_particulars', 'EU', '{"all": []}', 'new_obligation')$$,
                 'P0052', null, '[K02.must.1] a superseded row stays refused when the newer row was rejected');
select lives_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000a3', 'first', 'Tier', 'threshold',
                    'composition', 'EU', '{"all": []}', 'new_obligation')$$,
                '[K02.main] the newest row of a source and rule key is accepted by a person');
select lives_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000b1', 'first', 'Other', 'mandatory_particular',
                    'mandatory_particulars', 'EU', '{"all": []}', 'new_obligation')$$,
                '[K02.main] a row named only by another key''s or another source''s row is not superseded, and is accepted');
select throws_ok($$select app.accept_candidate('70000000-0000-4000-8221-0000000000a1', 'first', null, null, null, null,
                    '{"all": []}', 'editorial')$$,
                 'P0052', null, '[K02.must.1] the superseded row stays refused after the newest row is accepted');
reset role;

-- ─── What was written, and what was not ─────────────────────────────────────────────────────────
select results_eq(
  $$select rule_key, version, (extraction_a ->> 'prompt_version') from ref.rule_versions
    where rule_key like 'TEST.T221.%' order by rule_key, version$$,
  $$values ('TEST.T221.OTHER'::text, 1, 'test.v5'::text), ('TEST.T221.TIER', 1, 'test.v5')$$,
  '[K02.must.1] only the newest rows reached the rules, one version each');
select is((select params from ref.rule_versions where rule_key = 'TEST.T221.TIER'),
          '{"quantity":"synthetic","operator":"le","value":1,"unit":"%","conditions":["a","b"]}'::jsonb,
          '[K02.main] the accepted version holds the newest extraction''s params');
select results_eq(
  $$select id, decision, decided_by, decided_at, first_value, second_value, agree from ref.rule_candidates
    where id in ('70000000-0000-4000-8221-0000000000a1','70000000-0000-4000-8221-0000000000a2',
                 '70000000-0000-4000-8221-0000000000d1') order by id$$,
  $$select id, decision, decided_by, decided_at, first_value, second_value, agree from before_rows
    where id in ('70000000-0000-4000-8221-0000000000a1','70000000-0000-4000-8221-0000000000a2',
                 '70000000-0000-4000-8221-0000000000d1') order by id$$,
  '[K02.must.1] a superseded row is never edited: its decision and values stay as the run left them');
select is((select count(*)::int from app.audit_events where kind = 'rule_version.accepted'
           and (after ->> 'candidate_id') in ('70000000-0000-4000-8221-0000000000a1',
                                              '70000000-0000-4000-8221-0000000000a2',
                                              '70000000-0000-4000-8221-0000000000d1')),
          0, '[K02.must.1] a refused acceptance writes no audit event');
select is((select decision from ref.rule_candidates where id = '70000000-0000-4000-8221-0000000000a3'), 'accepted',
          '[K02.main] the newest row is recorded as accepted');

select * from finish();
rollback;
