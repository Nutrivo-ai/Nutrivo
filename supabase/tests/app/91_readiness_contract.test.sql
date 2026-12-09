-- T-1203 (D-44) · the shared read and readiness contract: app.check_readiness, app.request_check's P0053,
-- app.market_verdict, app.report_findings and app.fix_items. Clear only with a latest clear check; every item carries
-- provenance and a rule_key or gap_id; Unknown registration is never clear; the plan gate and RLS hold, and another
-- workspace reads nothing. Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(32);
set local client_min_messages = warning;

-- ─── A: Ed (editor), Vi (viewer). B: Bo (admin). ─────────────────────────────────────────────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8123-0000000000e1','ed@a.test'), ('00000000-0000-4000-8123-0000000000f1','vi@a.test'),
  ('00000000-0000-4000-8123-0000000000b1','bo@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8123-%';
insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8123-00000000000a','Workspace A'), ('20000000-0000-4000-8123-00000000000b','Workspace B');
insert into app.allowances (workspace_id) values
  ('20000000-0000-4000-8123-00000000000a'), ('20000000-0000-4000-8123-00000000000b');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8123-0000000000a1','20000000-0000-4000-8123-00000000000a','Cats'),
  ('30000000-0000-4000-8123-0000000000b1','20000000-0000-4000-8123-00000000000b','Birds');
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8123-00000000000a','10000000-0000-4000-8123-0000000000e1','editor'),
  ('20000000-0000-4000-8123-00000000000a','10000000-0000-4000-8123-0000000000f1','viewer'),
  ('20000000-0000-4000-8123-00000000000b','10000000-0000-4000-8123-0000000000b1','admin');
-- P: the checked product. Q: nothing yet (no artwork, no markets).
insert into app.products (id, workspace_id, family_id, name, stage) values
  ('40000000-0000-4000-8123-0000000000a1','20000000-0000-4000-8123-00000000000a','30000000-0000-4000-8123-0000000000a1','Cat adult','active'),
  ('40000000-0000-4000-8123-0000000000a2','20000000-0000-4000-8123-00000000000a','30000000-0000-4000-8123-0000000000a1','Cat senior','active');
insert into app.product_nodes (product_id, node_id, workspace_id) values
  ('40000000-0000-4000-8123-0000000000a1','EU-DK','20000000-0000-4000-8123-00000000000a'),
  ('40000000-0000-4000-8123-0000000000a1','EU-SE','20000000-0000-4000-8123-00000000000a'),
  ('40000000-0000-4000-8123-0000000000a1','EU-DE','20000000-0000-4000-8123-00000000000a'),
  ('40000000-0000-4000-8123-0000000000a1','EU-FR','20000000-0000-4000-8123-00000000000a');

create function pg_temp.as_user(uid text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', uid, 'role', 'authenticated')::text, true);
$$;
create temp table t (name text primary key, id uuid, v jsonb);
grant all on t to authenticated, service_role;

-- ─── Readiness ─────────────────────────────────────────────────────────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8123-0000000000e1');
set local role authenticated;
insert into t (name, v) values ('q', app.check_readiness('40000000-0000-4000-8123-0000000000a2'));
select is((select v->'ready' from t where name = 'q'), 'false'::jsonb, '[T-1203] a product with nothing to check is not ready');
select is((select array(select b->>'code' from jsonb_array_elements(v->'blockers') b) from t where name = 'q'),
          array['P0002','22023'], '[T-1203] it lists every blocker at once, in request_check''s order: no artwork, no markets');
insert into t (name, id) values ('av', app.register_artwork('40000000-0000-4000-8123-0000000000a1',
  '20000000-0000-4000-8123-00000000000a/40000000-0000-4000-8123-0000000000a1/' || repeat('e', 64) || '.pdf',
  repeat('e', 64), 'label.pdf', 'application/pdf'));
insert into t (name, v) values ('p_queued', app.check_readiness('40000000-0000-4000-8123-0000000000a1'));
select is((select array(select b->>'code' from jsonb_array_elements(v->'blockers') b) from t where name = 'p_queued'),
          array['P0053'], '[T-1203] an artwork whose extraction is queued blocks the check (P0053)');
select throws_ok($$select app.request_check('40000000-0000-4000-8123-0000000000a1')$$, 'P0053', null,
                 '[D04.main] request_check refuses an artwork whose extraction has not finished (P0053)');
reset role;
update app.jobs set status = 'failed' where kind = 'extract' and product_id = '40000000-0000-4000-8123-0000000000a1';
select pg_temp.as_user('00000000-0000-4000-8123-0000000000e1');
set local role authenticated;
select is(app.check_readiness('40000000-0000-4000-8123-0000000000a1'), '{"ready": true, "blockers": []}'::jsonb,
          '[T-1203] a failed extraction is not a blocker: the check withholds what was not read');
insert into t (name, id) values ('job', app.request_check('40000000-0000-4000-8123-0000000000a1'));
select ok((select id from t where name = 'job') is not null, '[D04.main] once it has finished, the check is requested');
reset role;
select pg_temp.as_user('00000000-0000-4000-8123-0000000000f1');
set local role authenticated;
select throws_ok($$select app.check_readiness('40000000-0000-4000-8123-0000000000a1')$$, '42501', null,
                 '[T-1203] a viewer cannot ask whether a product is ready to check');
reset role;

-- ─── The latest check job: DK clear and registered; SE clear, registration unknown; DE never checked in it;
--     FR action. An older check of DK (no job) had an action finding. Ruleset T1203-V covers all four completely. ──
insert into ref.ruleset_versions (id) values ('T1203-V');
insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded, gap_id)
select 'T1203-V', n, d, 'complete', 1, null
from unnest(array['EU-DK','EU-SE','EU-DE','EU-FR']) n,
     unnest(array['mandatory_particulars','composition','claims_wording','type_geometry','language','registration']) d;
update app.product_nodes set ruleset_version = 'T1203-V', last_check_job_id = (select id from t where name = 'job'),
       label_state = case node_id when 'EU-FR' then 'action' else 'clear' end,
       registration_state = case node_id when 'EU-SE' then 'unknown' else 'registered' end
where product_id = '40000000-0000-4000-8123-0000000000a1';
insert into app.checks (id, workspace_id, job_id, product_id, node_id, language, ruleset_version, label_state,
                        artwork_sha, at, applied_rule_keys, passed_rule_keys) values
  ('70000000-0000-4000-8123-0000000000c0','20000000-0000-4000-8123-00000000000a', null,
   '40000000-0000-4000-8123-0000000000a1','EU-DK','da','T1203-V','action','old-sha', now() - interval '2 days','{T1203.R}','{}'),
  ('70000000-0000-4000-8123-0000000000c1','20000000-0000-4000-8123-00000000000a',(select id from t where name = 'job'),
   '40000000-0000-4000-8123-0000000000a1','EU-DK','da','T1203-V','clear', repeat('e', 64), now() - interval '1 hour','{T1203.R}','{T1203.R}'),
  ('70000000-0000-4000-8123-0000000000c2','20000000-0000-4000-8123-00000000000a',(select id from t where name = 'job'),
   '40000000-0000-4000-8123-0000000000a1','EU-SE','sv','T1203-V','clear', repeat('e', 64), now() - interval '1 hour','{T1203.R}','{T1203.R}'),
  ('70000000-0000-4000-8123-0000000000c3','20000000-0000-4000-8123-00000000000a',(select id from t where name = 'job'),
   '40000000-0000-4000-8123-0000000000a1','EU-FR','fr','T1203-V','action', repeat('e', 64), now() - interval '30 minutes','{T1203.R}','{}');
insert into ref.coverage_gaps (gap_id, node_id, domain, reason_code, description, opened_in)
values ('GAP-T1203-FR', 'EU-FR', 'claims_wording', 'not_encoded', 'Synthetic gap for T-1203', 'T1203-V');
insert into app.check_findings (workspace_id, check_id, product_id, node_id, rule_key, gap_id, state, provenance,
                                message, language, reason_code) values
  ('20000000-0000-4000-8123-00000000000a','70000000-0000-4000-8123-0000000000c0','40000000-0000-4000-8123-0000000000a1',
   'EU-DK','T1203.R', null, 'action','deterministic_rule','an old finding','da', null),
  ('20000000-0000-4000-8123-00000000000a','70000000-0000-4000-8123-0000000000c3','40000000-0000-4000-8123-0000000000a1',
   'EU-FR','T1203.R', null, 'action','deterministic_rule','the type of feed is missing','fr', null),
  ('20000000-0000-4000-8123-00000000000a','70000000-0000-4000-8123-0000000000c3','40000000-0000-4000-8123-0000000000a1',
   'EU-FR', null, 'GAP-T1203-FR', 'not_assessed','not_assessed','claims are not encoded','fr', 'not_encoded');

select pg_temp.as_user('00000000-0000-4000-8123-0000000000f1');
set local role authenticated;
-- ─── market_verdict ───────────────────────────────────────────────────────────────────────────────────────────────
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DK')->>'display_state', 'clear',
          '[D07.main] a market with a latest clear check, registered, reads Clear');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DK')->>'check_id',
          '70000000-0000-4000-8123-0000000000c1', '[T-1203] the verdict names the latest check, never an older one');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DK')->>'ruleset_version', 'T1203-V',
          '[T-1203] the verdict pins the check''s ruleset version');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DK')->>'artwork_sha', repeat('e', 64),
          '[T-1203] and the artwork it judged');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-SE')->>'display_state', 'not_assessed',
          '[D06.must.1] Unknown registration is never Clear (non-negotiable 8), whatever the label');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-SE')->>'registration_state', 'unknown',
          '[T-1203] and the registration state is shown apart from the label state');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DE')->>'display_state', 'not_assessed',
          '[D04.must.1] a market with no check in its latest job is never Clear, whatever product_nodes says');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-DE')->>'label_state', 'not_assessed',
          '[D04.must.1] nor is its label state');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-FR')->>'display_state', 'action',
          '[T-1203] an action-needed market reads Action needed');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU')->'counts',
          '{"clear": 1, "action_needed": 1, "not_assessed": 2, "blocked": 0}'::jsonb,
          '[T-1203] a region counts its markets by the state each market''s own verdict shows (DE withheld, not clear)');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU')->'counts',
          (select jsonb_build_object(
             'clear', count(*) filter (where v->>'display_state' = 'clear'),
             'action_needed', count(*) filter (where v->>'display_state' = 'action'),
             'not_assessed', count(*) filter (where v->>'display_state' = 'not_assessed'),
             'blocked', count(*) filter (where v->>'display_state' = 'blocked'))
           from (select app.market_verdict(pn.product_id, pn.node_id) as v from app.product_nodes pn
                 where pn.product_id = '40000000-0000-4000-8123-0000000000a1') per),
          '[T-1203] the counts never say more than the per-market verdicts: they are exactly those verdicts, counted');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU')->>'display_state', 'action',
          '[T-1203] and rolls them up as app.rollup_state does');
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-IT'), null,
          '[T-1203] a market the product is not sold in has no verdict');

-- ─── report_findings and fix_items ────────────────────────────────────────────────────────────────────────────────
select is((select count(*)::int from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU-DK')), 0,
          '[D08.must.2] an older check''s findings are not the latest result (history stays, never mixed in)');
select is((select count(*)::int from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU-FR')), 2,
          '[D07.must.1] the latest check''s findings, per language panel');
select is((select array_agg(distinct panel_language) from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU')),
          array['fr'], '[D07.must.1] each finding names its printed language panel');
select ok((select bool_and(provenance is not null and (rule_key is not null or gap_id is not null))
           from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU')),
          '[D04.must.4] every finding carries provenance and a rule_key or gap_id');
select is((select gap_id from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU-FR') where state = 'not_assessed'),
          'GAP-T1203-FR', '[D07.must.2] every Not assessed carries its gap');
select is((select array_agg(rule_key) from app.fix_items('40000000-0000-4000-8123-0000000000a1')), array['T1203.R'],
          '[T-1203] fix_items lists the action-needed findings of the latest checks only');
select ok((select bool_and(state = 'action' and provenance is not null and (rule_key is not null or gap_id is not null))
           from app.fix_items('40000000-0000-4000-8123-0000000000a1')),
          '[T-1203] each with its provenance and rule_key or gap_id');
reset role;

-- ─── The plan gate and another workspace ─────────────────────────────────────────────────────────────────────────
update app.workspaces set entitled_regions = '{UK}' where id = '20000000-0000-4000-8123-00000000000a';
select pg_temp.as_user('00000000-0000-4000-8123-0000000000f1');
set local role authenticated;
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-FR'), null,
          '[T-1203] a market outside the plan has no verdict to read (J04.must.1)');
select is((select count(*)::int from app.fix_items('40000000-0000-4000-8123-0000000000a1')), 0,
          '[T-1203] nor findings to fix');
reset role;
update app.workspaces set entitled_regions = '{EU}' where id = '20000000-0000-4000-8123-00000000000a';
select pg_temp.as_user('00000000-0000-4000-8123-0000000000b1');
set local role authenticated;
select is(app.market_verdict('40000000-0000-4000-8123-0000000000a1','EU-FR'), null,
          '[T-1203] another workspace reads no verdict of A''s');
select is((select count(*)::int from app.report_findings('40000000-0000-4000-8123-0000000000a1','EU')), 0,
          '[T-1203] no finding of A''s');
select is((select count(*)::int from app.fix_items('40000000-0000-4000-8123-0000000000a1')), 0,
          '[T-1203] and nothing of A''s to fix');
reset role;

select * from finish();
rollback;
