-- T-1130 (#534) · Norway and Switzerland as D-49 decides (T-1127, #531; answers D-43's data-model item; docs/26 §4).
--
-- 1. Nodes (BE-07). NO and CH are legal regions of their own, each with one market: NO-NO (nb) and CH-CH (de, fr,
--    it). ref.jurisdictions.parent_id stays the legal parent only, so the rules a panel reads (those held on its node
--    or its region: the worker's engine and app.release_ruleset's rules_encoded) never include a rule held on EU.
--    The names are the display names T-1152 prints ("Norway", "Switzerland", never "NO · NO"). 83 nodes become 87.
-- 2. Coverage gaps. One not_encoded gap per domain of each market, opened_in left null so the first release that
--    names them sets it (K05 bookkeeping). No ref.coverage_nodes rows are added: released rulesets are sealed
--    (P0047), and NO or CH rows in a draft would name them in public.coverage_snapshot at the next release, while
--    nothing public names NO or CH until a founder releases their coverage (T-1132, T-1146). Until then a NO-NO or
--    CH-CH check has no coverage row, so private.node_fully_encoded is false and it is never Clear (BE-21); and no
--    workspace can add either market, as no entitled_regions holds NO or CH (D-49: nothing is sold, T-1151).
--    Drafts copy the coverage of the latest release, and app.set_draft_coverage never adds a node, so
--    app.add_draft_coverage_node lets a person put a node's six domains into a draft, not_encoded on its open gaps;
--    the founder who sets NO or CH coverage (T-1132, T-1146) does that, and the release is what makes it public.
-- 3. Rules on the market node (D-49). A rule held on the region NO or CH is refused (P0060), so a later second market
--    in either region never inherits one silently.
-- 4. Registers by node (D-49). ref.feed_additives and ref.feed_materials hold the EU registers only (T-1136, T-1148
--    scope them by jurisdiction; T-1149 and T-1150 import NO's and CH's). Until a node's own registers are accepted,
--    private.node_register_scoped is false for it, and its additive and feed-material rules stay not encoded even
--    once accepted (P0059): its composition domain (which holds them) may only be not_encoded, in a draft or a
--    release, and no additive_condition rule held on it joins a draft or a release, as it would read the EU register.
--    T-1149 and T-1150 replace private.node_register_scoped once their registers are accepted.
-- RLS and grants on ref are unchanged. New P-codes: P0059, P0060 (docs/03).

-- ─── 1. Nodes ────────────────────────────────────────────────────────────────────────────────────
insert into ref.jurisdictions (id, parent_id, node_type, name, languages) values
  ('NO', null, 'region', 'Norway', '{nb}'),
  ('CH', null, 'region', 'Switzerland', '{de,fr,it}');
insert into ref.jurisdictions (id, parent_id, node_type, name, languages) values
  ('NO-NO', 'NO', 'country', 'Norway', '{nb}'),
  ('CH-CH', 'CH', 'country', 'Switzerland', '{de,fr,it}');

-- ─── 2. Coverage gaps, worded as the baseline's (20261008000006) ────────────────────────────────
insert into ref.coverage_gaps (gap_id, node_id, domain, reason_code, description)
select 'GAP-' || j.id || '-' || upper(d.domain), j.id, d.domain, 'not_encoded',
       'No rules are encoded for ' || replace(d.domain, '_', ' ') || ' in ' || j.name || ' yet.'
from ref.jurisdictions j
cross join (values ('mandatory_particulars'),('composition'),('claims_wording'),('type_geometry'),
                   ('language'),('registration')) as d(domain)
where j.id in ('NO-NO', 'CH-CH');

-- Staff only, on an open draft, for a node below a region that the draft does not cover yet, all six domains at once
-- (BE-21: a release holds all six for every node it covers), each not_encoded on the node's open gap.
create function app.add_draft_coverage_node(p_draft text, p_node text) returns void
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_d ref.ruleset_drafts := private.open_draft(p_draft);
        v_missing text;
begin
  if not exists (select 1 from ref.jurisdictions j where j.id = p_node and j.node_type <> 'region') then
    raise exception 'unknown market %; coverage is held per market, never per region', p_node using errcode = '22023';
  end if;
  if exists (select 1 from ref.ruleset_draft_coverage c where c.draft_id = p_draft and c.node_id = p_node) then
    raise exception 'draft % already covers %', p_draft, p_node using errcode = '22023';
  end if;
  select string_agg(d.domain, ', ' order by d.domain) into v_missing
  from unnest(array['mandatory_particulars','composition','claims_wording','type_geometry','language',
                    'registration']) as d(domain)
  where not exists (select 1 from ref.coverage_gaps g where g.gap_id = 'GAP-' || p_node || '-' || upper(d.domain)
                      and g.node_id = p_node and g.domain = d.domain and g.closed_in is null);
  if v_missing is not null then
    raise exception '% has no open gap for %', p_node, v_missing using errcode = '22023';
  end if;
  insert into ref.ruleset_draft_coverage (draft_id, node_id, domain, state, gap_id)
  select p_draft, g.node_id, g.domain, 'not_encoded', g.gap_id
  from ref.coverage_gaps g
  where g.node_id = p_node and g.gap_id = 'GAP-' || p_node || '-' || upper(g.domain);
  perform private.write_audit(null, 'ruleset_draft.coverage_node_added', 'ruleset_draft', p_draft, null,
                              jsonb_build_object('node_id', p_node, 'state', 'not_encoded'));
end $$;
revoke all on function app.add_draft_coverage_node(text,text) from public, anon;
grant execute on function app.add_draft_coverage_node(text,text) to authenticated, service_role;

-- ─── 3. Rules on the market node ─────────────────────────────────────────────────────────────────
create function private.market_held_rules_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.node_id in ('NO', 'CH') then
    raise exception 'D-49: rules for % are held on its market node (%-%), never on the region', new.node_id,
      new.node_id, new.node_id using errcode = 'P0060';
  end if;
  return new;
end $$;
create trigger market_held_rules_guard before insert or update of node_id on ref.rules
  for each row execute function private.market_held_rules_guard();

-- ─── 4. Registers by node ────────────────────────────────────────────────────────────────────────
-- False while the node's own additive and feed-material registers are not accepted. T-1149 (NO) and T-1150 (CH)
-- replace it (create or replace, same signature).
create function private.node_register_scoped(p_node text) returns boolean
language sql immutable set search_path = '' as $$
  select p_node is null or p_node not in ('NO', 'NO-NO', 'CH', 'CH-CH')
$$;

create function private.register_coverage_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.domain = 'composition' and new.state <> 'not_encoded' and not private.node_register_scoped(new.node_id) then
    raise exception 'D-49: composition for % stays not encoded until its own additive and feed-material registers are accepted (T-1149, T-1150)',
      new.node_id using errcode = 'P0059';
  end if;
  return new;
end $$;
create trigger register_coverage_guard before insert or update on ref.ruleset_draft_coverage
  for each row execute function private.register_coverage_guard();
create trigger register_coverage_guard before insert or update on ref.coverage_nodes
  for each row execute function private.register_coverage_guard();

create function private.register_member_guard() returns trigger
language plpgsql set search_path = '' as $$
declare v_node text;
begin
  select r.node_id into v_node from ref.rules r where r.rule_key = new.rule_key and r.shape = 'additive_condition';
  if v_node is not null and not private.node_register_scoped(v_node) then
    raise exception 'D-49: % reads the additive register, and % has no accepted register of its own yet (T-1149, T-1150)',
      new.rule_key, v_node using errcode = 'P0059';
  end if;
  return new;
end $$;
create trigger register_member_guard before insert or update on ref.ruleset_draft_members
  for each row execute function private.register_member_guard();
create trigger register_member_guard before insert on ref.ruleset_members
  for each row execute function private.register_member_guard();

revoke all on function private.market_held_rules_guard(), private.node_register_scoped(text),
                       private.register_coverage_guard(), private.register_member_guard()
  from public, anon, authenticated;
-- The guards call it as the writer: the staff RPCs run as owner, and the service role writes ref directly.
grant execute on function private.node_register_scoped(text) to service_role;
