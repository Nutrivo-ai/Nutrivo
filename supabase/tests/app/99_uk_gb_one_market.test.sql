-- T-1137 (#540) · Great Britain as D-48 decides (T-1134, #538): one market, UK-GB, under the region UK beside UK-NI.
-- England, Wales and Scotland have no nodes of their own (UK-ENG, UK-WLS and UK-SCT stay reserved), so no migration is
-- needed. Proved here: no rule is held on the region UK; a UK-GB panel reads UK-GB's own rules, never the EU's or
-- UK-NI's; and a domain that is not encoded keeps UK-GB and UK-NI at Not assessed, never Clear (BE-21).
-- Rules here are synthetic (TEST.T1137.*), never regulatory content.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(17);
set local client_min_messages = warning;

-- ─── D-48: one market, no per-nation layer ───────────────────────────────────────────────────────
select results_eq(
  $$select id, parent_id, node_type, name, languages from ref.jurisdictions
     where id = 'UK' or parent_id = 'UK' order by id$$,
  $$values ('UK', null::text, 'region', 'United Kingdom', '{en}'::text[]),
           ('UK-GB', 'UK', 'country', 'Great Britain', '{en}'),
           ('UK-NI', 'UK', 'country', 'Northern Ireland', '{en}')$$,
  '[T-1137] D-48: the region UK has two markets, UK-GB and UK-NI, and no node for England, Wales or Scotland');
select throws_ok($$insert into ref.jurisdictions (id, parent_id, node_type, name) values ('UK-SCT','UK-GB','country','Scotland')$$,
                 'P0007', null, '[T-1137] BE-07: a nation is never a layer below UK-GB');
select is((select count(*)::int from ref.rules where node_id = 'UK'), 0,
          '[T-1137] D-48: no rule is held on the region UK');

-- ─── Coverage: every UK domain is not encoded until a founder accepts it (T-1140) ─────────────────
select results_eq(
  $$select node_id, count(*)::int, bool_and(state = 'not_encoded'), bool_and(gap_id = 'GAP-' || node_id || '-' || upper(domain))
      from ref.coverage_nodes where ruleset_version = '0000.00-empty' and node_id in ('UK','UK-GB','UK-NI')
     group by node_id order by node_id$$,
  $$values ('UK-GB', 6, true, true), ('UK-NI', 6, true, true)$$,
  '[T-1137] BE-10: UK-GB and UK-NI start with all six domains not encoded, each on its own gap; the region holds no coverage');

-- ─── Fixtures: a workspace, staff, synthetic rules and a ruleset ─────────────────────────────────
insert into app.workspaces (id, name) values ('20000000-0000-4000-8137-00000000000a','Workspace A');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8137-00000000000a','20000000-0000-4000-8137-00000000000a','Family A');
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8137-00000000000a','20000000-0000-4000-8137-00000000000a','30000000-0000-4000-8137-00000000000a','Product A');
insert into auth.users (id, email) values ('00000000-0000-4000-8137-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8137-0000000000a1','00000000-0000-4000-8137-0000000000a1','sam','sam@staff.test');
insert into ref.rules (rule_key, shape, domain, node_id, title) values
  ('TEST.T1137.EU_MP', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic EU rule'),
  ('TEST.T1137.GB_MP', 'mandatory_particular', 'mandatory_particulars', 'UK-GB', 'Synthetic GB rule'),
  ('TEST.T1137.NI_MP', 'mandatory_particular', 'mandatory_particulars', 'UK-NI', 'Synthetic NI rule');
insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_excerpt,
                               effect_type, accepted_by, accepted_at)
select k, 1, 'accepted', '{"particular":"synthetic"}', '{"all": []}', 'Synthetic Act Art. 1', 'Synthetic excerpt.',
       'new_obligation', '10000000-0000-4000-8137-0000000000a1', now()
from unnest(array['TEST.T1137.EU_MP','TEST.T1137.GB_MP','TEST.T1137.NI_MP']) k;

-- T1137-PART: EU-SE complete; UK-GB complete but for registration; UK-NI not encoded. T1137-FULL: UK-GB complete.
insert into ref.ruleset_versions (id) values ('T1137-PART'), ('T1137-FULL');
insert into ref.ruleset_members (ruleset_version, rule_key, version)
select v, k, 1 from unnest(array['T1137-PART','T1137-FULL']) v,
                    unnest(array['TEST.T1137.EU_MP','TEST.T1137.GB_MP','TEST.T1137.NI_MP']) k;
insert into ref.coverage_nodes (ruleset_version, node_id, domain, state, rules_encoded, gap_id)
select v, n, d, s, case s when 'complete' then 1 else 0 end, case s when 'complete' then null else 'GAP-' || n || '-' || upper(d) end
from unnest(array['T1137-PART','T1137-FULL']) v, unnest(array['EU-SE','UK-GB','UK-NI']) n,
     unnest(array['mandatory_particulars','composition','claims_wording','type_geometry','language','registration']) d,
     lateral (select case when n = 'UK-NI' or (n = 'UK-GB' and v = 'T1137-PART' and d = 'registration')
                          then 'not_encoded' else 'complete' end as s) x;

-- ─── A UK-GB panel reads UK-GB's own rules ───────────────────────────────────────────────────────
-- The selection the engine (worker engine/store.py) and app.release_ruleset's rules_encoded make: the ruleset's members
-- held on the panel's node or its region.
create function pg_temp.held_for(p_node text) returns text[] language sql as $$
  select coalesce(array_agg(m.rule_key order by m.rule_key), '{}')
  from ref.ruleset_members m join ref.rules r on r.rule_key = m.rule_key
  where m.ruleset_version = 'T1137-PART'
    and r.node_id in (p_node, (select j.parent_id from ref.jurisdictions j where j.id = p_node))
$$;
select is(private.jurisdiction_tree('UK-GB'), array['UK-GB','UK'], '[T-1137] a UK-GB panel reads UK-GB and UK, never EU');
select is(private.jurisdiction_tree('UK-NI'), array['UK-NI','UK'], '[T-1137] a UK-NI panel reads UK-NI and UK, never UK-GB or EU');
select is(pg_temp.held_for('EU-SE'), array['TEST.T1137.EU_MP'], '[T-1137] an EU-SE panel is judged on no UK rule');
select is(pg_temp.held_for('UK-GB'), array['TEST.T1137.GB_MP'],
          '[T-1137] a UK-GB panel is judged on UK-GB''s rules only, never on a rule held on EU or UK-NI');
select is(pg_temp.held_for('UK-NI'), array['TEST.T1137.NI_MP'],
          '[T-1137] a UK-NI panel is judged on UK-NI''s rules only, never on a rule held on EU or UK-GB');

-- ─── BE-21 verdict_guard: one domain not encoded, so never Clear ─────────────────────────────────
create function pg_temp.check_as(p_node text, p_version text, p_state text, p_keys text[]) returns void language sql as $$
  insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state, applied_rule_keys, passed_rule_keys)
  values ('20000000-0000-4000-8137-00000000000a','40000000-0000-4000-8137-00000000000a', p_node, p_version, p_state, p_keys, p_keys)
$$;
select ok(not private.node_fully_encoded('T1137-PART', 'UK-GB'),
          '[T-1137] UK-GB is not fully encoded while one of its six domains is not encoded');
select throws_ok($$select pg_temp.check_as('UK-GB', 'T1137-PART', 'clear', '{TEST.T1137.GB_MP}')$$, 'P0021', null,
                 '[T-1137] BE-21: a UK-GB check is never clear while one domain is not encoded, even with EU complete');
select throws_ok($$select pg_temp.check_as('UK-GB', '0000.00-empty', 'clear', '{}')$$, 'P0021', null,
                 '[T-1137] BE-21: a UK-GB check is never clear under the baseline');
select lives_ok($$select pg_temp.check_as('UK-GB', 'T1137-PART', 'not_assessed', '{}')$$,
                '[T-1137] a UK-GB check is stored as not assessed');
select lives_ok($$select pg_temp.check_as('UK-GB', 'T1137-FULL', 'clear', '{TEST.T1137.GB_MP}')$$,
                '[T-1137] control: UK-GB can be clear once all six domains are encoded, so the refusals come from the gap');
select throws_ok($$select pg_temp.check_as('UK-NI', 'T1137-FULL', 'clear', '{}')$$, 'P0021', null,
                 '[T-1137] BE-21: a complete UK-GB never makes UK-NI clear (UK-NI waits for counsel, T-1147)');
select lives_ok($$select pg_temp.check_as('UK-NI', 'T1137-FULL', 'not_assessed', '{}')$$,
                '[T-1137] a UK-NI check is stored as not assessed');

-- ─── Nothing sold ────────────────────────────────────────────────────────────────────────────────
select throws_ok($$select private.check_markets('20000000-0000-4000-8137-00000000000a', array['UK-GB'])$$, '22023', null,
                 '[T-1137] an EU workspace cannot add UK-GB; the UK is sold only from T-1141');

select * from finish();
rollback;
