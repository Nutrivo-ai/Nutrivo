-- T-1154 · Terms and detectors by jurisdiction, expand step (founder yes, 21 Dec 2026, confirmed on #696; K06.must.3).
-- A term entry and a D-46 detector are keyed to the jurisdiction node a person accepts them FOR (EU, UK-GB, UK-NI,
-- NO-NO, CH-CH, ...). Their backing source (ref.sources, which may be a EUR-Lex text for UK-NI or CH) is recorded
-- separately, as before. Nothing is inherited: an EU entry never serves a UK-NI or CH panel unless a person accepts an
-- entry for that node. A panel reads the entries of its node and that node's ancestors in its own region tree
-- (private.jurisdiction_tree: BE-07 trees are a region and the nodes directly under it), never another tree; a node
-- with none accepted stays not encoded (P0048, P0054: Not assessed, never Clear).
--
-- Expand/contract without updating an insert-only row (non-negotiable 2):
--   ref.term_entries (updatable: decide_term sets its status)
--     (1) a nullable jurisdiction column, (2) an EU backfill (every entry so far was extracted and accepted for EU),
--     plus a check that refuses any new row without a node; (3) every reader below moves to the scoped path. The
--     contract migration (T-1154, second PR) makes the column not null and widens unique (term_key, language,
--     ruleset_version) to include it.
--   ref.particular_detectors, ref.particular_detector_decisions (insert-only)
--     DDL only: add column ... not null default 'EU' (a metadata-only default: no row is written, no trigger fires),
--     then drop default (DDL, no rows written), so no later insert can silently become EU. The detector row's node is
--     authoritative; the decision row repeats it, and a guard refuses a decision whose node differs.
-- Paths that move here: private.detector_accepted_for and the P0054 coverage, member and release guards
-- (20261215091753); P0048 and the rule-term links check (20261107163305, restated in 20261215091753), with
-- app.accept_candidate (20261221125823) and app.relink_rule (20261107163305) restated to pass the rule's node;
-- private.ruleset_draft_digest (20261215091753; #696 N2); app.decide_term and app.decide_detector (20261221125823),
-- each taking the node, refusing one that differs from the candidate's, with the one-accepted check and the advisory
-- lock scoped to (key, language, node). The release term-register pins (20261208085849) and the detector snapshot pin
-- entry ids, each carrying its node, so they snapshot every node and their readers (worker
-- fixtures_runner.accepted_terms, engine.detectors.accepted) scope to the panel's tree. Nothing here accepts,
-- rejects or holds anything, and no decision is changed.

-- ─── Columns ─────────────────────────────────────────────────────────────────────────────────────
-- The EU backfill and default assume every existing entry and detector was extracted for EU. A row backed by a
-- national text (T-1128) might have been meant for another node, and a detector row could never be corrected
-- (insert-only): stop here rather than label it EU.
do $$
begin
  if exists (select 1 from ref.term_entries t join ref.sources s on s.id = t.source_id where s.kind <> 'eurlex')
     or exists (select 1 from ref.particular_detectors d join ref.sources s on s.id = d.source_id
                where s.kind <> 'eurlex') then
    raise exception 'T-1154: a term entry or detector is backed by a non-EUR-Lex source; its node is not known to be '
      'EU, so a person must say which node it is for before this migration runs' using errcode = '22023';
  end if;
end $$;
alter table ref.term_entries add column jurisdiction text references ref.jurisdictions(id);
comment on column ref.term_entries.jurisdiction is
  'T-1154: the node this entry is accepted FOR; written at extraction (K01 extracts for one node). Its source is '
  'source_id, which may be EUR-Lex for a non-EU node. Panels read their node and its ancestors in their own tree.';
update ref.term_entries set jurisdiction = 'EU' where jurisdiction is null;
alter table ref.term_entries add constraint term_entries_jurisdiction_required check (jurisdiction is not null);
create index term_entries_key_node on ref.term_entries(term_key, language, jurisdiction);

alter table ref.particular_detectors
  add column jurisdiction text not null default 'EU' references ref.jurisdictions(id);
alter table ref.particular_detectors alter column jurisdiction drop default;
comment on column ref.particular_detectors.jurisdiction is
  'T-1154: the node this detector is extracted and accepted FOR; authoritative. Written at extraction; no default.';
alter table ref.particular_detector_decisions
  add column jurisdiction text not null default 'EU' references ref.jurisdictions(id);
alter table ref.particular_detector_decisions alter column jurisdiction drop default;
comment on column ref.particular_detector_decisions.jurisdiction is
  'T-1154: repeats the detector''s node (ref.particular_detectors.jurisdiction is authoritative)';
drop index ref.particular_detectors_key;
create index particular_detectors_key on ref.particular_detectors(detector_key, language, jurisdiction);

-- ─── Helpers ─────────────────────────────────────────────────────────────────────────────────────
-- A node and its ancestors in its own region tree: the node and, for a market, its region (BE-07: a node hangs
-- directly under a region). Never a node of another tree. Empty for an unknown node.
create function private.jurisdiction_tree(p_node text) returns text[]
language sql stable security definer set search_path = '' as $$
  select coalesce((select array_remove(array[j.id, j.parent_id], null) from ref.jurisdictions j where j.id = p_node),
                  array[]::text[])
$$;

-- The region at the root of a node's tree (the node itself for a region); null for an unknown node.
create function private.jurisdiction_region(p_node text) returns text
language sql stable security definer set search_path = '' as $$
  select coalesce(j.parent_id, j.id) from ref.jurisdictions j where j.id = p_node
$$;

-- The decision repeats its detector's node; the detector row is authoritative (T-1154).
create function private.detector_decision_node_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.jurisdiction is distinct from (select d.jurisdiction from ref.particular_detectors d
                                        where d.id = new.detector_id) then
    raise exception 'T-1154: a detector decision repeats its detector''s node' using errcode = '22023';
  end if;
  return new;
end $$;
create trigger detector_decision_node_guard before insert on ref.particular_detector_decisions
  for each row execute function private.detector_decision_node_guard();

-- ─── P0054: an accepted detector for the key, in the node's own tree ─────────────────────────────
-- Replaces detector_accepted_for(key, language): an EU detector never completes a CH-CH node.
create function private.detector_accepted_for(p_key text, p_language text, p_node text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from ref.particular_detectors d
                 join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
                 where d.detector_key = p_key and (d.language is null or d.language = p_language)
                   and d.jurisdiction = any (private.jurisdiction_tree(p_node)))
$$;

create or replace function private.coverage_detectors_missing(p_draft text, p_node text, p_domain text) returns text
language sql stable security definer set search_path = '' as $$
  with held as (
    select m.rule_key, rv.params from ref.ruleset_draft_members m
    join ref.rules r on r.rule_key = m.rule_key
    join ref.rule_versions rv on rv.rule_key = m.rule_key and rv.version = m.version
    where m.draft_id = p_draft and r.domain = p_domain
      and r.node_id in (p_node, (select j.parent_id from ref.jurisdictions j where j.id = p_node))),
  keys as (select h.rule_key, unnest(private.linked_detector_keys(h.params)) as detector_key from held h),
  langs as (select unnest(j.languages) as lang from ref.jurisdictions j where j.id = p_node)
  select string_agg(k.rule_key || ' ' || k.detector_key || ' [' || l.lang || ']', ', '
                    order by k.rule_key, k.detector_key, l.lang)
  from keys k cross join langs l
  where not private.detector_accepted_for(k.detector_key, l.lang, p_node)
$$;
drop function private.detector_accepted_for(text, text);

-- ─── P0048: an accepted term entry for the key and language, in the node's own tree ──────────────
create or replace function private.coverage_terms_missing(p_draft text, p_node text, p_domain text) returns text
language sql stable security definer set search_path = '' as $$
  with held as (
    select m.rule_key, rv.params from ref.ruleset_draft_members m
    join ref.rules r on r.rule_key = m.rule_key
    join ref.rule_versions rv on rv.rule_key = m.rule_key and rv.version = m.version
    where m.draft_id = p_draft and r.domain = p_domain
      and r.node_id in (p_node, (select j.parent_id from ref.jurisdictions j where j.id = p_node))),
  keys as (select h.rule_key, unnest(private.linked_term_keys(h.params)) as term_key from held h),
  langs as (select unnest(j.languages) as lang from ref.jurisdictions j where j.id = p_node)
  select string_agg(k.rule_key || ' ' || k.term_key || ' [' || l.lang || ']', ', '
                    order by k.rule_key, k.term_key, l.lang)
  from keys k cross join langs l
  where not exists (select 1 from ref.term_entries t where t.term_key = k.term_key and t.language = l.lang
                    and t.status = 'accepted' and t.ruleset_version is null
                    and t.jurisdiction = any (private.jurisdiction_tree(p_node)))
$$;

-- ─── D-31/D-46 links, scoped to the rule's tree (replaces check_term_links(text, jsonb)) ─────────
-- As 20261215091753, except that a linked key needs an accepted entry or detector held for a node of the rule's own
-- region tree (the panels the rule can reach read only that tree); P0048 and P0054 still hold each node to its own
-- languages before it can be complete.
create function private.check_term_links(p_shape text, p_links jsonb, p_node text) returns void
language plpgsql stable security definer set search_path = '' as $$
declare v_allowed text[] := private.term_link_fields(p_shape); v_field text; v_key text; v_keys jsonb;
        v_detect jsonb; v_sub text; v_region text := private.jurisdiction_region(p_node);
begin
  if p_links is null then return; end if;
  if v_region is null then
    raise exception 'T-1154: links are checked against the rule''s node; % is not a node', p_node
      using errcode = '22023';
  end if;
  if jsonb_typeof(p_links) <> 'object' or p_links = '{}'::jsonb then
    raise exception 'links are an object with at least one field' using errcode = '22023';
  end if;
  for v_field in select jsonb_object_keys(p_links) loop
    if not v_field = any (v_allowed) then
      raise exception 'a % rule takes the links %, not %', p_shape,
        coalesce(nullif(array_to_string(v_allowed, ', '), ''), 'none'), v_field using errcode = '22023';
    end if;
  end loop;
  if p_links ? 'detect' then
    v_detect := p_links -> 'detect';
    if jsonb_typeof(v_detect) <> 'object' or v_detect = '{}'::jsonb then
      raise exception 'detect is {"term_keys": [...]} or, on a mandatory_particular, {"detector_keys": [...]} or both'
        using errcode = '22023';
    end if;
    for v_sub in select jsonb_object_keys(v_detect) loop
      if v_sub = 'detector_keys' and p_shape <> 'mandatory_particular' then
        raise exception 'D-46: only a mandatory_particular links detector_keys' using errcode = '22023';
      end if;
      if v_sub not in ('term_keys','detector_keys') then
        raise exception 'detect takes term_keys or detector_keys, not %', v_sub using errcode = '22023';
      end if;
      v_keys := v_detect -> v_sub;
      if jsonb_typeof(v_keys) is distinct from 'array' or jsonb_array_length(v_keys) = 0
         or exists (select 1 from jsonb_array_elements(v_keys) e where jsonb_typeof(e) <> 'string' or e #>> '{}' = '') then
        raise exception 'detect.% is a list of one or more keys', v_sub using errcode = '22023';
      end if;
    end loop;
  end if;
  if p_links ? 'scope' and (p_links ->> 'scope') is distinct from 'each_panel_in_node_language'
     and (p_links ->> 'scope') is distinct from 'any_panel' then
    raise exception 'scope is each_panel_in_node_language or any_panel' using errcode = '22023';
  end if;
  if p_links ? 'term_key' and (jsonb_typeof(p_links -> 'term_key') <> 'string' or p_links ->> 'term_key' = '') then
    raise exception 'term_key is one term key' using errcode = '22023';
  end if;
  if p_links ? 'alternative_term_keys' then
    v_keys := p_links -> 'alternative_term_keys';
    if jsonb_typeof(v_keys) <> 'array' or jsonb_array_length(v_keys) = 0
       or exists (select 1 from jsonb_array_elements(v_keys) e where jsonb_typeof(e) <> 'string' or e #>> '{}' = '') then
      raise exception 'alternative_term_keys is a list of one or more term keys' using errcode = '22023';
    end if;
  end if;
  if p_links ? 'match' and (p_links ->> 'match') is distinct from 'case_folded'
     and (p_links ->> 'match') is distinct from 'exact' then
    raise exception 'match is case_folded or exact' using errcode = '22023';
  end if;
  if p_shape = 'prescribed_wording' and not p_links ? 'term_key' then
    raise exception 'a prescribed_wording rule links its term_key' using errcode = '22023';
  end if;
  if p_shape in ('threshold', 'character_height') and not coalesce((p_links -> 'detect') ? 'term_keys', false) then
    raise exception 'a % rule links detect.term_keys', p_shape using errcode = '22023';
  end if;
  if p_shape = 'mandatory_particular' and not p_links ? 'detect' then
    raise exception 'a mandatory_particular rule links detect.term_keys or detect.detector_keys' using errcode = '22023';
  end if;
  foreach v_key in array private.linked_term_keys(p_links) loop
    if not exists (select 1 from ref.term_entries t where t.term_key = v_key and t.status = 'accepted'
                   and t.ruleset_version is null and private.jurisdiction_region(t.jurisdiction) = v_region) then
      raise exception 'term % has no accepted entry in the register for the % tree (K03)', v_key, v_region
        using errcode = '22023';
    end if;
  end loop;
  foreach v_key in array private.linked_detector_keys(p_links) loop
    if not exists (select 1 from ref.particular_detectors d
                   join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
                   where d.detector_key = v_key and private.jurisdiction_region(d.jurisdiction) = v_region) then
      raise exception 'D-46: detector % has no accepted entry for the % tree', v_key, v_region using errcode = '22023';
    end if;
  end loop;
end $$;

-- ─── K03 → J02: accept a candidate (20261221125823; links checked against the rule's node) ───────
create or replace function app.accept_candidate(p_candidate uuid, p_use text, p_title text, p_shape text, p_domain text,
                                     p_node text, p_applicability jsonb, p_effect_type text,
                                     p_effective_from date default null, p_sell_through_until date default null,
                                     p_links jsonb default null, p_judgement jsonb default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_c ref.rule_candidates; v_value jsonb; v_x jsonb;
        v_rule ref.rules; v_prev int; v_version int; v_newer uuid;
begin
  if p_use is null or p_use not in ('first','second') then
    raise exception 'choose the first or the second extraction' using errcode = '22023';
  end if;
  select * into v_c from ref.rule_candidates c where c.id = p_candidate for update;
  if not found then raise exception 'unknown candidate' using errcode = '22023'; end if;
  if v_c.decision not in ('pending','needs_review') then
    raise exception 'candidate is already %', v_c.decision using errcode = '22023';
  end if;
  if v_c.proposed_rule_key is null then
    raise exception 'candidate names no rule key' using errcode = '22023';
  end if;
  -- T-221: a newer extraction of the same source and key supersedes this row; only the newest row is accepted. The
  -- worker holds this lock while it writes a superseding row, so one cannot land between this check and the accept.
  if not pg_try_advisory_xact_lock(hashtextextended('ref.rule_candidates:' || v_c.source_id::text || ':'
                                                    || v_c.proposed_rule_key, 0)) then
    raise exception 'T-221: an extraction of % from this source is running and may supersede this candidate; try again when it ends',
      v_c.proposed_rule_key using errcode = 'P0052';
  end if;
  v_newer := private.candidate_superseded_by(p_candidate);
  if v_newer is not null then
    raise exception 'T-221: candidate % is superseded by candidate %, a newer extraction of % from the same source; review the newer one',
      p_candidate, v_newer, v_c.proposed_rule_key using errcode = 'P0052';
  end if;
  if v_c.agree is null or v_c.first_value is null or v_c.second_value is null then
    raise exception 'the second extraction has not run for this candidate' using errcode = '22023';
  end if;
  v_value := case p_use when 'first' then v_c.first_value else v_c.second_value end;
  v_x := v_value -> 'extraction';
  if coalesce((v_value ->> 'verified')::boolean, false) is not true
     or coalesce((v_x ->> 'found')::boolean, false) is not true
     or coalesce(v_x ->> 'excerpt', '') = '' or coalesce(v_x ->> 'article_ref', '') = ''
     or jsonb_typeof(v_x -> 'params') is distinct from 'object' then
    raise exception 'the % extraction is not a verified finding with params, article and excerpt', p_use
      using errcode = '22023';
  end if;
  if (v_x -> 'params') ?| private.all_term_link_fields() then
    raise exception 'D-31: an extraction never holds term links; the accepting person adds them'
      using errcode = '22023';
  end if;
  -- T-217: the act prints neither; a model never supplies them (CLAUDE.md 6 and 7).
  if (v_x -> 'params') ?| private.claim_judgement_fields() then
    raise exception 'T-217: an extraction never holds examples or min_confidence; the accepting person enters them'
      using errcode = '22023';
  end if;
  -- K06 (T-1128): a stored eurlex or national_gazette text; anything unstored or secondary is refused.
  if not private.stored_official_source(v_c.source_id) then
    raise exception 'the candidate''s source is not a stored official text' using errcode = '22023';
  end if;
  if p_effect_type is null then
    raise exception 'type the change: effect_type is required' using errcode = '22023';
  end if;
  if p_sell_through_until < p_effective_from then
    raise exception 'sell_through_until is before effective_from' using errcode = '22023';
  end if;
  if not private.valid_applicability(p_applicability) then
    raise exception 'applicability is not a valid predicate (docs/05)' using errcode = '22023';
  end if;

  select * into v_rule from ref.rules r where r.rule_key = v_c.proposed_rule_key for update;
  if not found then
    if coalesce(p_title, '') = '' or p_shape is null or p_domain is null or p_node is null then
      raise exception 'a new rule needs a title, shape, domain and node' using errcode = '22023';
    end if;
    perform private.check_term_links(p_shape, p_links, p_node);
    perform private.check_claim_judgement(p_shape, p_judgement);
    insert into ref.rules (rule_key, shape, domain, node_id, title)
    values (v_c.proposed_rule_key, p_shape, p_domain, p_node, p_title);
  elsif (p_shape is not null and p_shape <> v_rule.shape) or (p_domain is not null and p_domain <> v_rule.domain)
        or (p_node is not null and p_node <> v_rule.node_id) then
    raise exception 'rule % keeps its shape, domain and node; use a new rule key', v_rule.rule_key
      using errcode = '22023';
  else
    perform private.check_term_links(v_rule.shape, p_links, v_rule.node_id);
    perform private.check_claim_judgement(v_rule.shape, p_judgement);
  end if;

  -- K06.must.3: a national text never backs an EU rule (one held on the EU core node, docs/05); a mapping to an EU
  -- act is confirmed in K02 and accepted from the stored EUR-Lex text, never inherited from the national one.
  if (select s.kind from ref.sources s where s.id = v_c.source_id) = 'national_gazette'
     and (select r.node_id from ref.rules r where r.rule_key = v_c.proposed_rule_key) = 'EU' then
    raise exception 'K06: a national text never backs the EU rule %; accept it from the stored EUR-Lex text (K02)',
      v_c.proposed_rule_key using errcode = '22023';
  end if;

  select max(rv.version) filter (where rv.status = 'accepted'), coalesce(max(rv.version), 0) + 1
  into v_prev, v_version from ref.rule_versions rv where rv.rule_key = v_c.proposed_rule_key;
  if v_prev is null and p_effect_type = 'editorial' then
    raise exception 'a rule''s first version is an obligation, never editorial' using errcode = '22023';
  end if;

  insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_id,
                                 source_excerpt, effect_type, effective_from, sell_through_until,
                                 supersedes_version, extraction_a, extraction_b, accepted_by, accepted_at)
  values (v_c.proposed_rule_key, v_version, 'accepted',
          (v_x -> 'params') || coalesce(p_links, '{}'::jsonb) || coalesce(p_judgement, '{}'::jsonb),
          p_applicability, v_x ->> 'article_ref', v_c.source_id, v_x ->> 'excerpt', p_effect_type, p_effective_from,
          p_sell_through_until, v_prev, v_c.first_value, v_c.second_value, v_person, now());
  update ref.rule_candidates set decision = 'accepted', decided_by = v_person, decided_at = now()
  where id = p_candidate;

  perform private.write_audit(null, 'rule_version.accepted', 'rule_version',
                              v_c.proposed_rule_key || ':' || v_version, null,
                              jsonb_build_object('candidate_id', p_candidate, 'used', p_use, 'agree', v_c.agree,
                                                 'supersedes_version', v_prev, 'effect_type', p_effect_type,
                                                 'effective_from', p_effective_from,
                                                 'sell_through_until', p_sell_through_until, 'links', p_links,
                                                 'judgement', p_judgement));
  return jsonb_build_object('rule_key', v_c.proposed_rule_key, 'version', v_version, 'supersedes_version', v_prev);
end $$;

-- ─── D-31: re-link an accepted rule (20261107163305; links checked against the rule's node) ──────
create or replace function app.relink_rule(p_rule_key text, p_links jsonb, p_note text default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_rule ref.rules; v_prev ref.rule_versions; v_params jsonb;
        v_version int;
begin
  select * into v_rule from ref.rules r where r.rule_key = p_rule_key for update;
  if not found then raise exception 'unknown rule %', p_rule_key using errcode = '22023'; end if;
  select * into v_prev from ref.rule_versions rv where rv.rule_key = p_rule_key and rv.status = 'accepted'
  order by rv.version desc limit 1;
  if not found then
    raise exception 'rule % has no accepted version to re-link', p_rule_key using errcode = '22023';
  end if;
  if p_links is null then raise exception 'give the links' using errcode = '22023'; end if;
  perform private.check_term_links(v_rule.shape, p_links, v_rule.node_id);
  v_params := (v_prev.params - private.all_term_link_fields()) || p_links;
  if v_params = v_prev.params then
    raise exception 'rule % v% already carries these links', p_rule_key, v_prev.version using errcode = '22023';
  end if;
  select max(rv.version) + 1 into v_version from ref.rule_versions rv where rv.rule_key = p_rule_key;

  insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_id,
                                 source_excerpt, effect_type, supersedes_version, extraction_a, extraction_b,
                                 accepted_by, accepted_at)
  values (p_rule_key, v_version, 'accepted', v_params, v_prev.applicability, v_prev.article_ref, v_prev.source_id,
          v_prev.source_excerpt, 'editorial', v_prev.version, v_prev.extraction_a, v_prev.extraction_b, v_person,
          now());
  perform private.write_audit(null, 'rule_version.relinked', 'rule_version', p_rule_key || ':' || v_version,
                              jsonb_build_object('version', v_prev.version,
                                                 'links', (select coalesce(jsonb_object_agg(e.key, e.value), '{}')
                                                           from jsonb_each(v_prev.params) e
                                                           where e.key = any (private.all_term_link_fields()))),
                              jsonb_build_object('version', v_version, 'links', p_links, 'note', p_note));
  return jsonb_build_object('rule_key', p_rule_key, 'version', v_version, 'supersedes_version', v_prev.version);
end $$;
drop function private.check_term_links(text, jsonb);

-- ─── The digest covers only the member rule's own tree (#696 N2) ────────────────────────────────
-- As 20261215091753, except that a member's linked entries and detectors are those held for a node of its rule's
-- region tree: accepting a CH-CH entry never makes an EU draft's fixture run stale. The hashed values are unchanged,
-- so a draft whose entries are all EU hashes exactly as before and recorded runs stay valid.
create or replace function private.ruleset_draft_digest(p_draft text) returns text
language sql stable security definer set search_path = '' as $$
  select encode(extensions.digest(coalesce(string_agg(
           m.rule_key || ':' || m.version || ':' || coalesce(f.fx, '') || coalesce(':' || t.tx, '')
             || coalesce(':d:' || d.dx, ''), E'\n'
           order by m.rule_key), ''), 'sha256'), 'hex')
  from ref.ruleset_draft_members m
  join ref.rule_versions rv on rv.rule_key = m.rule_key and rv.version = m.version
  join ref.rules r on r.rule_key = m.rule_key
  left join lateral (
    select string_agg(md5(jsonb_build_array(rf.id, rf.name, rf.input, rf.expected_outcome, rf.expected)::text), ','
                      order by rf.id) as fx
    from ref.rule_fixtures rf
    where rf.rule_key = m.rule_key and rf.version = m.version and rf.status = 'confirmed') f on true
  left join lateral (
    select string_agg(md5(jsonb_build_array(te.id, te.term_key, te.language, te.term)::text), ','
                      order by te.term_key, te.language, te.id) as tx
    from ref.term_entries te
    where te.term_key = any (private.linked_term_keys(rv.params)) and te.status = 'accepted'
      and te.ruleset_version is null
      and private.jurisdiction_region(te.jurisdiction) = private.jurisdiction_region(r.node_id)) t on true
  left join lateral (
    select string_agg(md5(jsonb_build_array(pd.id, pd.detector_key, pd.kind, pd.language, pd.params)::text), ','
                      order by pd.detector_key, pd.language, pd.id) as dx
    from ref.particular_detectors pd
    join ref.particular_detector_decisions x on x.detector_id = pd.id and x.decision = 'accept'
    where pd.detector_key = any (private.linked_detector_keys(rv.params))
      and private.jurisdiction_region(pd.jurisdiction) = private.jurisdiction_region(r.node_id)) d on true
  where m.draft_id = p_draft
$$;

-- ─── K03: decide a term for its node (replaces decide_term(uuid, text, text)) ───────────────────
-- The person names the node they accept (or reject) the entry for; a node that differs from the one it was extracted
-- for is refused (K01 extracts for one node). One accepted entry per (key, language, node) and ruleset pin: an
-- accepted EU entry never blocks accepting the same key and language for CH-CH.
create function app.decide_term(p_term_entry uuid, p_decision text, p_node text, p_note text default null)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_e ref.term_entries; v_id uuid;
begin
  if p_decision is null or p_decision not in ('accept','reject') then
    raise exception 'a term decision is accept or reject' using errcode = '22023';
  end if;
  select * into v_e from ref.term_entries t where t.id = p_term_entry for update;
  if not found then raise exception 'unknown term entry' using errcode = '22023'; end if;
  if p_node is null or p_node is distinct from v_e.jurisdiction then
    raise exception 'T-1154: the % term % was extracted for %, not %; decide it for its own node',
      v_e.language, v_e.term_key, coalesce(v_e.jurisdiction, 'no node'), coalesce(p_node, 'no node')
      using errcode = '22023';
  end if;
  if v_e.status <> 'candidate' then
    raise exception 'term entry is already %', v_e.status using errcode = '22023';
  end if;
  if p_decision = 'accept' then
    perform pg_advisory_xact_lock(hashtext('ref.term_entries:' || v_e.term_key || ':' || v_e.language || ':'
                                           || v_e.jurisdiction));
    -- K06.must.2: only from a stored official text (eurlex or national_gazette) in the term's own language.
    if not private.stored_official_source(v_e.source_id, v_e.language) then
      raise exception 'BE-11: a % term is accepted only from the stored official % text', v_e.language, v_e.language
        using errcode = '22023';
    end if;
    if not exists (select 1 from ref.term_evidence ev where ev.term_entry_id = v_e.id
                   and ev.source_id = v_e.source_id) then
      raise exception 'T-317: the % term % has no located evidence in its stored source; it can only be rejected',
        v_e.language, v_e.term_key
        using errcode = 'P0058', hint = 'Reject it and extract it again (docs/12).';
    end if;
    if exists (select 1 from ref.term_entries t where t.term_key = v_e.term_key and t.language = v_e.language
               and t.jurisdiction = v_e.jurisdiction and t.status = 'accepted'
               and t.ruleset_version is not distinct from v_e.ruleset_version) then
      raise exception 'an accepted % term already exists for % in %', v_e.language, v_e.term_key, v_e.jurisdiction
        using errcode = '22023';
    end if;
  end if;
  insert into ref.term_decisions (term_entry_id, decision, decided_by, note)
  values (p_term_entry, p_decision, v_person, p_note) returning id into v_id;
  update ref.term_entries set status = case p_decision when 'accept' then 'accepted' else 'rejected' end
  where id = p_term_entry;
  perform private.write_audit(null, 'term.' || p_decision || 'ed', 'term_entry', p_term_entry::text,
                              jsonb_build_object('status', v_e.status),
                              jsonb_build_object('decision', p_decision, 'term_key', v_e.term_key,
                                                 'language', v_e.language, 'jurisdiction', v_e.jurisdiction,
                                                 'note', p_note));
  return v_id;
end $$;
drop function app.decide_term(uuid, text, text);

-- ─── D-46: decide a detector for its node (replaces decide_detector(uuid, text, text)) ──────────
create function app.decide_detector(p_detector uuid, p_decision text, p_node text, p_note text default null)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_d ref.particular_detectors; v_id uuid;
begin
  if not private.aal2() then
    raise exception 'staff decide detectors at aal2: prove your second factor first' using errcode = '42501';
  end if;
  if p_decision is null or p_decision not in ('accept','reject') then
    raise exception 'a detector decision is accept or reject' using errcode = '22023';
  end if;
  select * into v_d from ref.particular_detectors d where d.id = p_detector for share;
  if not found then raise exception 'unknown detector' using errcode = '22023'; end if;
  if p_node is null or p_node is distinct from v_d.jurisdiction then
    raise exception 'T-1154: detector % was extracted for %, not %; decide it for its own node', v_d.detector_key,
      v_d.jurisdiction, coalesce(p_node, 'no node') using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtext('ref.particular_detectors:' || v_d.detector_key || ':'
                                         || coalesce(v_d.language, '') || ':' || v_d.jurisdiction));
  if private.detector_status(p_detector) <> 'candidate' then
    raise exception 'detector is already %', private.detector_status(p_detector) using errcode = '22023';
  end if;
  if p_decision = 'accept' then
    if not private.stored_official_source(v_d.source_id, v_d.language) then
      raise exception 'D-46: a detector is accepted only from a stored official text in its language'
        using errcode = '22023';
    end if;
    if exists (select 1 from ref.particular_detectors d
               join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
               where d.detector_key = v_d.detector_key and d.language is not distinct from v_d.language
                 and d.jurisdiction = v_d.jurisdiction) then
      raise exception 'an accepted detector already exists for % [%] in %', v_d.detector_key,
        coalesce(v_d.language, 'any language'), v_d.jurisdiction using errcode = '22023';
    end if;
  end if;
  insert into ref.particular_detector_decisions (detector_id, decision, decided_by, note, jurisdiction)
  values (p_detector, p_decision, v_person, p_note, v_d.jurisdiction) returning id into v_id;
  perform private.write_audit(null, 'detector.' || p_decision || 'ed', 'particular_detector', p_detector::text,
                              jsonb_build_object('status', 'candidate'),
                              jsonb_build_object('decision', p_decision, 'detector_key', v_d.detector_key,
                                                 'kind', v_d.kind, 'language', v_d.language,
                                                 'jurisdiction', v_d.jurisdiction, 'note', p_note));
  return v_id;
end $$;
drop function app.decide_detector(uuid, text, text);

-- ─── Grants ──────────────────────────────────────────────────────────────────────────────────────
revoke all on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  from public, anon;
grant execute on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  to authenticated, service_role;
revoke all on function app.relink_rule(text,jsonb,text) from public, anon;
grant execute on function app.relink_rule(text,jsonb,text) to authenticated, service_role;
revoke all on function app.decide_term(uuid,text,text,text) from public, anon;
grant execute on function app.decide_term(uuid,text,text,text) to authenticated;
revoke all on function app.decide_detector(uuid,text,text,text) from public, anon;
grant execute on function app.decide_detector(uuid,text,text,text) to authenticated;
revoke all on function private.jurisdiction_tree(text), private.jurisdiction_region(text),
                       private.detector_decision_node_guard(), private.detector_accepted_for(text,text,text),
                       private.check_term_links(text,jsonb,text), private.coverage_detectors_missing(text,text,text),
                       private.coverage_terms_missing(text,text,text)
  from public, anon, authenticated;
