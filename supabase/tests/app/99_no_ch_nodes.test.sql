-- T-1130 (#534) · Norway and Switzerland as D-49 decides: legal regions NO and CH with one market each, NO-NO (nb) and
-- CH-CH (de, fr, it); rules held on the market node, so an EU rule is never evaluated for a NO or CH panel (BE-07);
-- every NO and CH domain not encoded and never Clear (BE-10, BE-21, verdict_guard); their composition domain and
-- additive rules held back until their own registers are accepted (P0059); nothing public names them until released;
-- nothing sold. Rules here are synthetic (TEST.T1130.*), never regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(32);
set local client_min_messages = warning;

-- ─── BE-07: the nodes ────────────────────────────────────────────────────────────────────────────
select results_eq(
  $$select id, parent_id, node_type, name, languages from ref.jurisdictions
     where id in ('NO','NO-NO','CH','CH-CH') order by id$$,
  $$values ('CH', null::text, 'region', 'Switzerland', '{de,fr,it}'::text[]),
           ('CH-CH', 'CH', 'country', 'Switzerland', '{de,fr,it}'),
           ('NO', null, 'region', 'Norway', '{nb}'),
           ('NO-NO', 'NO', 'country', 'Norway', '{nb}')$$,
  '[T-1130] NO and CH are legal regions with one market each, NO-NO (nb) and CH-CH (de, fr, it), named Norway and Switzerland');
select is((select count(*)::int from ref.jurisdictions), 87, '[T-1130] 87 nodes: EU + 27, UK + 2, US + 51, NO + 1, CH + 1');
select is(private.jurisdiction_tree('NO-NO'), array['NO-NO','NO'], '[T-1130] a NO-NO panel reads NO-NO and NO, never EU');
select is(private.jurisdiction_tree('CH-CH'), array['CH-CH','CH'], '[T-1130] a CH-CH panel reads CH-CH and CH, never EU');
select throws_ok($$insert into ref.jurisdictions (id, parent_id, node_type, name) values ('NO-SV','NO-NO','country','Svalbard')$$,
                 'P0007', null, '[T-1130] BE-07: a market never has children');

-- ─── Coverage: gaps open, not encoded, nothing released or public ────────────────────────────────
select results_eq(
  $$select node_id, count(*)::int, bool_and(reason_code = 'not_encoded'), bool_and(opened_in is null and closed_in is null),
           bool_and(gap_id = 'GAP-' || node_id || '-' || upper(domain))
      from ref.coverage_gaps where node_id in ('NO','NO-NO','CH','CH-CH') group by node_id order by node_id$$,
  $$values ('CH-CH', 6, true, true, true), ('NO-NO', 6, true, true, true)$$,
  '[T-1130] each market has one open not_encoded gap per domain, opened by the release that first names it');
select is((select count(*)::int from ref.coverage_nodes where node_id in ('NO','NO-NO','CH','CH-CH')), 0,
          '[T-1130] no released ruleset covers NO or CH yet');
select ok(public.coverage_snapshot()::text !~ '"(NO|CH)(-(NO|CH))?"',
          '[T-1130] nothing public names NO or CH until a ruleset with them is released');

-- ─── Fixtures: a workspace, staff, synthetic rules and a ruleset ─────────────────────────────────
insert into app.workspaces (id, name) values ('20000000-0000-4000-8130-00000000000a','Workspace A');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8130-00000000000a','20000000-0000-4000-8130-00000000000a','Family A');
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8130-00000000000a','20000000-0000-4000-8130-00000000000a','30000000-0000-4000-8130-00000000000a','Product A');
insert into auth.users (id, email) values ('00000000-0000-4000-8130-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8130-0000000000a1','00000000-0000-4000-8130-0000000000a1','sam','sam@staff.test');

select throws_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                   values ('TEST.T1130.ON_NO', 'mandatory_particular', 'mandatory_particulars', 'NO', 'Synthetic')$$,
                 'P0060', null, '[T-1130] D-49: no rule is held on the region NO');
select throws_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                   values ('TEST.T1130.ON_CH', 'mandatory_particular', 'mandatory_particulars', 'CH', 'Synthetic')$$,
                 'P0060', null, '[T-1130] D-49: no rule is held on the region CH');
insert into ref.rules (rule_key, shape, domain, node_id, title) values
  ('TEST.T1130.EU_MP', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic EU rule'),
  ('TEST.T1130.EU_ADD', 'additive_condition', 'composition', 'EU', 'Synthetic EU additive rule'),
  ('TEST.T1130.NO_MP', 'mandatory_particular', 'mandatory_particulars', 'NO-NO', 'Synthetic NO rule'),
  ('TEST.T1130.NO_ADD', 'additive_condition', 'composition', 'NO-NO', 'Synthetic NO additive rule'),
  ('TEST.T1130.CH_ADD', 'additive_condition', 'composition', 'CH-CH', 'Synthetic CH additive rule');
select throws_ok($$update ref.rules set node_id = 'CH' where rule_key = 'TEST.T1130.NO_MP'$$, 'P0060', null,
                 '[T-1130] D-49: a rule is never moved onto a region NO or CH');
insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_excerpt,
                               effect_type, accepted_by, accepted_at)
select k, 1, 'accepted', '{"particular":"synthetic"}', '{"all": []}', 'Synthetic Act Art. 1', 'Synthetic excerpt.',
       'new_obligation', '10000000-0000-4000-8130-0000000000a1', now()
from unnest(array['TEST.T1130.EU_MP','TEST.T1130.EU_ADD','TEST.T1130.NO_MP','TEST.T1130.NO_ADD','TEST.T1130.CH_ADD']) k;

insert into ref.ruleset_versions (id) values ('T1130-V');
insert into ref.ruleset_members (ruleset_version, rule_key, version) values
  ('T1130-V', 'TEST.T1130.EU_MP', 1), ('T1130-V', 'TEST.T1130.EU_ADD', 1), ('T1130-V', 'TEST.T1130.NO_MP', 1);
insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded)
select 'T1130-V', n, d, 'complete', 1
from unnest(array['EU-SE','EU-DE']) n,
     unnest(array['mandatory_particulars','composition','claims_wording','type_geometry','language','registration']) d;

-- ─── BE-07: an EU rule is never evaluated for a NO or CH panel ───────────────────────────────────
-- The selection the engine (worker engine/store.py) and app.release_ruleset's rules_encoded make: the ruleset's members
-- held on the panel's node or its region.
create function pg_temp.held_for(p_node text) returns text[] language sql as $$
  select coalesce(array_agg(m.rule_key order by m.rule_key), '{}')
  from ref.ruleset_members m join ref.rules r on r.rule_key = m.rule_key
  where m.ruleset_version = 'T1130-V'
    and r.node_id in (p_node, (select j.parent_id from ref.jurisdictions j where j.id = p_node))
$$;
select is(pg_temp.held_for('EU-SE'), array['TEST.T1130.EU_ADD','TEST.T1130.EU_MP'],
          '[T-1130] the EU rules are evaluated for an EU-SE panel');
select is(pg_temp.held_for('NO-NO'), array['TEST.T1130.NO_MP'],
          '[T-1130] BE-07: a NO-NO panel is judged on NO-NO''s own rules only, never on a rule held on EU');
select is(pg_temp.held_for('CH-CH'), '{}'::text[],
          '[T-1130] BE-07: a CH-CH panel is judged on no EU rule');

-- ─── BE-21 verdict_guard: never Clear ────────────────────────────────────────────────────────────
select lives_ok($$insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state,
                                        applied_rule_keys, passed_rule_keys)
                  values ('20000000-0000-4000-8130-00000000000a','40000000-0000-4000-8130-00000000000a',
                          'EU-SE','T1130-V','clear','{TEST.T1130.EU_MP}','{TEST.T1130.EU_MP}')$$,
                '[T-1130] control: a fully encoded EU market can be clear under this ruleset');
select throws_ok($$insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state,
                                         applied_rule_keys, passed_rule_keys)
                   values ('20000000-0000-4000-8130-00000000000a','40000000-0000-4000-8130-00000000000a',
                           'NO-NO','T1130-V','clear','{TEST.T1130.NO_MP}','{TEST.T1130.NO_MP}')$$,
                 'P0021', null, '[T-1130] BE-21: a NO-NO check is never clear while NO-NO is not encoded, even with EU complete');
select throws_ok($$insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state,
                                         applied_rule_keys, passed_rule_keys)
                   values ('20000000-0000-4000-8130-00000000000a','40000000-0000-4000-8130-00000000000a',
                           'CH-CH','0000.00-empty','clear','{}','{}')$$,
                 'P0021', null, '[T-1130] BE-21: a CH-CH check is never clear under the baseline');
select lives_ok($$insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state,
                                        applied_rule_keys, passed_rule_keys)
                  values ('20000000-0000-4000-8130-00000000000a','40000000-0000-4000-8130-00000000000a',
                          'NO-NO','T1130-V','not_assessed','{}','{}')$$,
                '[T-1130] a NO-NO check is stored as not assessed');

-- ─── P0059: registers not yet the node's own ─────────────────────────────────────────────────────
select throws_ok($$insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, gap_id)
                   values ('T1130-V', 'NO-NO', 'composition', 'partial', 'GAP-NO-NO-COMPOSITION')$$,
                 'P0059', null, '[T-1130] D-49: NO-NO composition is never released as more than not encoded');
select throws_ok($$insert into ref.ruleset_members (ruleset_version, rule_key, version) values ('T1130-V', 'TEST.T1130.CH_ADD', 1)$$,
                 'P0059', null, '[T-1130] D-49: an accepted CH-CH additive rule is never released while CH-CH reads the EU register');

-- ─── Through the staff RPCs: a draft gets NO-NO only when a person adds it ────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8130-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;
select lives_ok($$select app.create_ruleset_draft('2026.97-t1130', 'synthetic')$$, '[T-1130] a draft is started');
reset role;
select is((select count(*)::int from ref.ruleset_draft_coverage where draft_id = '2026.97-t1130'
           and node_id in ('NO-NO','CH-CH')), 0, '[T-1130] a new draft does not cover NO or CH by itself');
set local role authenticated;
select throws_ok($$select app.add_draft_coverage_node('2026.97-t1130', 'NO')$$, '22023', null,
                 '[T-1130] coverage is added per market, never for a region');
select lives_ok($$select app.add_draft_coverage_node('2026.97-t1130', 'NO-NO')$$,
                '[T-1130] a person adds NO-NO to a draft');
reset role;
select results_eq($$select count(*)::int, bool_and(state = 'not_encoded'), bool_and(gap_id = 'GAP-NO-NO-' || upper(domain))
                     from ref.ruleset_draft_coverage where draft_id = '2026.97-t1130' and node_id = 'NO-NO'$$,
                  $$values (6, true, true)$$, '[T-1130] NO-NO enters the draft with all six domains not encoded on its gaps');
set local role authenticated;
select throws_ok($$select app.add_draft_coverage_node('2026.97-t1130', 'NO-NO')$$, '22023', null,
                 '[T-1130] a node is added to a draft once');
select throws_ok($$select app.set_draft_coverage('2026.97-t1130', 'NO-NO', 'composition', 'partial', null, null,
                                                 'GAP-NO-NO-COMPOSITION')$$,
                 'P0059', null, '[T-1130] D-49: NO-NO composition stays not encoded in a draft until NO''s registers are accepted');
select lives_ok($$select app.set_draft_coverage('2026.97-t1130', 'NO-NO', 'mandatory_particulars', 'partial', null, null,
                                                'GAP-NO-NO-MANDATORY_PARTICULARS')$$,
                '[T-1130] other NO-NO domains follow the ordinary coverage rules');
select throws_ok($$select app.set_draft_member('2026.97-t1130', 'TEST.T1130.NO_ADD', 1)$$, 'P0059', null,
                 '[T-1130] D-49: an accepted NO-NO additive rule stays out of a draft while NO-NO reads the EU register');
select lives_ok($$select app.set_draft_member('2026.97-t1130', 'TEST.T1130.EU_ADD', 1)$$,
                '[T-1130] an EU additive rule still joins a draft');
reset role;
select is((select count(*)::int from app.audit_events where kind = 'ruleset_draft.coverage_node_added'
           and object_id = '2026.97-t1130'), 1, '[T-1130] adding a node to a draft is audited');

-- ─── Nothing sold ────────────────────────────────────────────────────────────────────────────────
select throws_ok($$select private.check_markets('20000000-0000-4000-8130-00000000000a', array['NO-NO'])$$, '22023', null,
                 '[T-1130] D-49: an EU workspace cannot add a NO-NO market; nothing is sold for NO or CH (T-1151)');

select * from finish();
rollback;
