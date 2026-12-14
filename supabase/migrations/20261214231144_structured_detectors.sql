-- T-218 · Structured detectors (D-46, amending D-31; #418, design accepted in principle on 1 Dec 2026).
-- Four Art. 17 particulars of Reg. 767/2009 print no term. A detector is accepted reference data, never a code path or
-- model output: a row here, extracted by K01/K02 from a stored official source and accepted by a person. The engine
-- holds the fixed evaluator for each kind (nutrivo_worker.engine.detectors); params only parameterise it.
--   ref.particular_detectors           insert-only; a row is a candidate (needs_review) until a person decides it.
--                                      Refused unless both extractions agree on the params and the source is a stored
--                                      official text in the detector's own language (BE-11)
--   ref.particular_detector_decisions  insert-only; one decision per detector, recording the person (decided_by)
--   app.decide_detector                staff at aal2: accept or reject; the only way a detector becomes accepted
--   private.check_term_links           a mandatory_particular may link detect.detector_keys (D-31 extended); every
--                                      key needs an accepted detector
--   P0054 (new)                        a node × domain cannot be complete while a held member's linked detector key
--                                      has no accepted detector for one of the node's languages
--   ref.ruleset_detectors              insert-only; the accepted detectors a released ruleset reads, written by the
--                                      release's trigger (as ref.ruleset_terms, #38 finding 4; non-negotiable 5)
--   private.ruleset_draft_digest       also covers the accepted detectors of every linked key; unchanged for a member
--                                      that links none
-- Additive (expand): new tables and functions, replaced private helpers keep their signatures.

-- ─── Tables ──────────────────────────────────────────────────────────────────────────────────────
create table ref.particular_detectors (           -- insert-only: candidates, from K01/K02 only
  id            uuid primary key default gen_random_uuid(),
  detector_key  text not null check (detector_key ~ '^[a-z][a-z0-9_]*$'),
  kind          text not null check (kind in ('quantity_with_unit','identifier_pattern','presence_of_code')),
  params        jsonb not null,
  language      text,                                -- null when language-neutral
  source_id     uuid not null references ref.sources(id),
  article_ref   text not null check (article_ref <> ''),
  excerpt       text not null check (excerpt <> ''), -- verbatim, in the source's language
  extraction_a  jsonb not null,                      -- K01 (first key), as returned and verified
  extraction_b  jsonb not null,                      -- K02 (second key, independent)
  created_at    timestamptz not null default now()
);
create index particular_detectors_key on ref.particular_detectors(detector_key, language);

create table ref.particular_detector_decisions (  -- insert-only: the person's decision, once per detector
  id           uuid primary key default gen_random_uuid(),
  detector_id  uuid not null unique references ref.particular_detectors(id),
  decision     text not null check (decision in ('accept','reject')),
  decided_by   uuid not null references app.people(id),
  note         text,
  created_at   timestamptz not null default now()
);

create table ref.ruleset_detectors (              -- insert-only: what a released ruleset reads
  ruleset_version text not null references ref.ruleset_versions(id),
  detector_id     uuid not null references ref.particular_detectors(id),
  primary key (ruleset_version, detector_id)
);

-- ─── Helpers ─────────────────────────────────────────────────────────────────────────────────────
-- A detector's status, from its decision: candidate (needs_review), accepted or rejected.
create function private.detector_status(p_detector uuid) returns text
language sql stable security definer set search_path = '' as $$
  select coalesce((select case d.decision when 'accept' then 'accepted' else 'rejected' end
                   from ref.particular_detector_decisions d where d.detector_id = p_detector), 'candidate')
$$;

-- Whether params are of the kind's fixed form (docs/05 §Structured detectors). Values are strings copied from the
-- source; nothing here is a pattern or code the engine would run.
create function private.valid_detector_params(p_kind text, p jsonb) returns boolean
language plpgsql immutable set search_path = '' as $$
declare v_seg jsonb; v_key text; v_rng jsonb;
begin
  if p is null or jsonb_typeof(p) <> 'object' then return false; end if;
  if p_kind = 'quantity_with_unit' then
    return (select array_agg(k) from jsonb_object_keys(p) k) = array['units']
       and jsonb_typeof(p -> 'units') = 'array' and jsonb_array_length(p -> 'units') > 0
       and not exists (select 1 from jsonb_array_elements(p -> 'units') e
                       where jsonb_typeof(e) <> 'string' or btrim(e #>> '{}') = '');
  elsif p_kind = 'presence_of_code' then
    return (select array_agg(k) from jsonb_object_keys(p) k) = array['prefixes']
       and jsonb_typeof(p -> 'prefixes') = 'array' and jsonb_array_length(p -> 'prefixes') > 0
       and not exists (select 1 from jsonb_array_elements(p -> 'prefixes') e
                       where jsonb_typeof(e) <> 'string' or btrim(e #>> '{}') = '');
  elsif p_kind = 'identifier_pattern' then
    if (select array_agg(k) from jsonb_object_keys(p) k) <> array['segments']
       or jsonb_typeof(p -> 'segments') <> 'array' or jsonb_array_length(p -> 'segments') = 0 then
      return false;
    end if;
    for v_seg in select e from jsonb_array_elements(p -> 'segments') e loop
      if jsonb_typeof(v_seg) <> 'object' or (select count(*) from jsonb_object_keys(v_seg)) <> 1 then
        return false;
      end if;
      v_key := (select k from jsonb_object_keys(v_seg) k);
      if v_key = 'literal' then
        if jsonb_typeof(v_seg -> 'literal') <> 'string' or v_seg ->> 'literal' = '' then return false; end if;
      elsif v_key in ('letters','digits','alnum') then
        v_rng := v_seg -> v_key;
        if jsonb_typeof(v_rng) <> 'array' or jsonb_array_length(v_rng) <> 2
           or jsonb_typeof(v_rng -> 0) <> 'number' or jsonb_typeof(v_rng -> 1) <> 'number'
           or (v_rng ->> 0)::numeric <> trunc((v_rng ->> 0)::numeric)
           or (v_rng ->> 1)::numeric <> trunc((v_rng ->> 1)::numeric)
           or (v_rng ->> 0)::numeric < 1 or (v_rng ->> 1)::numeric < (v_rng ->> 0)::numeric
           or (v_rng ->> 1)::numeric > 64 then
          return false;
        end if;
      else
        return false;
      end if;
    end loop;
    return true;
  end if;
  return false;
end $$;

-- K01/K02 only: a detector row is refused unless it is a verified, agreeing dual extraction from a stored official
-- text in its own language, of one kind per key. It always enters as a candidate: no column says otherwise.
create function private.particular_detector_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_src ref.sources;
begin
  if not private.valid_detector_params(new.kind, new.params) then
    raise exception 'D-46: % params are not of the kind''s form (docs/05)', new.kind using errcode = '22023';
  end if;
  if jsonb_typeof(new.extraction_a) <> 'object' or jsonb_typeof(new.extraction_b) <> 'object'
     or new.extraction_a -> 'params' is distinct from new.params
     or new.extraction_b -> 'params' is distinct from new.params
     or new.extraction_a ->> 'kind' is distinct from new.kind
     or new.extraction_b ->> 'kind' is distinct from new.kind then
    raise exception 'D-46: a detector is written only when both extractions (K01, K02) agree on its kind and params'
      using errcode = '22023';
  end if;
  select * into v_src from ref.sources s where s.id = new.source_id;
  if v_src.kind is distinct from 'eurlex' or v_src.sha256 is null or v_src.storage_path is null then
    raise exception 'D-46: a detector comes only from a stored official text' using errcode = '22023';
  end if;
  if new.language is not null and v_src.language is distinct from new.language then
    raise exception 'BE-11: a % detector comes only from the stored official % text', new.language, new.language
      using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtext('ref.particular_detectors:kind:' || new.detector_key));
  if exists (select 1 from ref.particular_detectors d where d.detector_key = new.detector_key and d.kind <> new.kind) then
    raise exception 'D-46: detector % is of one kind', new.detector_key using errcode = '22023';
  end if;
  return new;
end $$;
create trigger particular_detector_guard before insert on ref.particular_detectors
  for each row execute function private.particular_detector_guard();

-- The detector keys a rule version's params link to (detect.detector_keys).
create function private.linked_detector_keys(p jsonb) returns text[]
language sql immutable set search_path = '' as $$
  select coalesce(array_agg(distinct k order by k), array[]::text[]) from (
    select jsonb_array_elements_text(case when jsonb_typeof(p -> 'detect' -> 'detector_keys') = 'array'
                                          then p -> 'detect' -> 'detector_keys' else '[]'::jsonb end) as k
  ) keys where k is not null and k <> ''
$$;

-- An accepted detector for the key that serves the language (its own, or language-neutral). Drafts read these.
create function private.detector_accepted_for(p_key text, p_language text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from ref.particular_detectors d
                 join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
                 where d.detector_key = p_key and (d.language is null or d.language = p_language))
$$;

-- ─── D-31 extended: links (replaces T-209's check, same signature) ───────────────────────────────
-- As before, plus: a mandatory_particular's detect may hold term_keys, detector_keys or both (at least one, each a
-- non-empty list); detector_keys only on a mandatory_particular; every detector key needs an accepted detector.
create or replace function private.check_term_links(p_shape text, p_links jsonb) returns void
language plpgsql stable security definer set search_path = '' as $$
declare v_allowed text[] := private.term_link_fields(p_shape); v_field text; v_key text; v_keys jsonb;
        v_detect jsonb; v_sub text;
begin
  if p_links is null then return; end if;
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
                   and t.ruleset_version is null) then
      raise exception 'term % has no accepted entry in the register (K03)', v_key using errcode = '22023';
    end if;
  end loop;
  foreach v_key in array private.linked_detector_keys(p_links) loop
    if not exists (select 1 from ref.particular_detectors d
                   join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
                   where d.detector_key = v_key) then
      raise exception 'D-46: detector % has no accepted entry', v_key using errcode = '22023';
    end if;
  end loop;
end $$;

-- ─── P0054: complete coverage needs every linked detector for every node language ────────────────
create function private.coverage_detectors_missing(p_draft text, p_node text, p_domain text) returns text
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
  where not private.detector_accepted_for(k.detector_key, l.lang)
$$;

create function private.coverage_detectors_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_missing text;
begin
  if new.state = 'complete' then
    v_missing := private.coverage_detectors_missing(new.draft_id, new.node_id, new.domain);
    if v_missing is not null then
      raise exception 'D-46: % % is complete only when every linked detector has an accepted entry for each of its '
        'languages; missing: %', new.node_id, new.domain, v_missing using errcode = 'P0054';
    end if;
  end if;
  return new;
end $$;
create trigger coverage_detectors_guard before insert or update on ref.ruleset_draft_coverage
  for each row execute function private.coverage_detectors_guard();

create function private.member_detectors_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_rule ref.rules; v_c record; v_missing text;
begin
  select * into v_rule from ref.rules r where r.rule_key = new.rule_key;
  for v_c in
    select c.node_id, c.domain from ref.ruleset_draft_coverage c
    join ref.jurisdictions j on j.id = c.node_id
    where c.draft_id = new.draft_id and c.state = 'complete' and c.domain = v_rule.domain
      and (c.node_id = v_rule.node_id or j.parent_id = v_rule.node_id)
  loop
    v_missing := private.coverage_detectors_missing(new.draft_id, v_c.node_id, v_c.domain);
    if v_missing is not null then
      raise exception 'D-46: % % is complete, and this member links detectors without an accepted entry for each of '
        'its languages; missing: %', v_c.node_id, v_c.domain, v_missing using errcode = 'P0054';
    end if;
  end loop;
  return new;
end $$;
create trigger member_detectors_guard after insert or update on ref.ruleset_draft_members
  for each row execute function private.member_detectors_guard();

create function private.released_coverage_detectors_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_missing text;
begin
  if new.state = 'complete' and exists (select 1 from ref.ruleset_drafts d where d.id = new.ruleset_version) then
    v_missing := private.coverage_detectors_missing(new.ruleset_version, new.node_id, new.domain);
    if v_missing is not null then
      raise exception 'D-46: % % cannot be released complete while a linked detector has no accepted entry for each '
        'of its languages; missing: %', new.node_id, new.domain, v_missing using errcode = 'P0054';
    end if;
  end if;
  return new;
end $$;
create trigger released_coverage_detectors_guard before insert on ref.coverage_nodes
  for each row execute function private.released_coverage_detectors_guard();

-- ─── The digest covers the linked detectors ──────────────────────────────────────────────────────
-- As 20261126124807, plus per member the accepted detectors of its linked keys. A member linking no detector hashes
-- exactly as before, so recorded runs stay valid.
create or replace function private.ruleset_draft_digest(p_draft text) returns text
language sql stable security definer set search_path = '' as $$
  select encode(extensions.digest(coalesce(string_agg(
           m.rule_key || ':' || m.version || ':' || coalesce(f.fx, '') || coalesce(':' || t.tx, '')
             || coalesce(':d:' || d.dx, ''), E'\n'
           order by m.rule_key), ''), 'sha256'), 'hex')
  from ref.ruleset_draft_members m
  join ref.rule_versions rv on rv.rule_key = m.rule_key and rv.version = m.version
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
      and te.ruleset_version is null) t on true
  left join lateral (
    select string_agg(md5(jsonb_build_array(pd.id, pd.detector_key, pd.kind, pd.language, pd.params)::text), ','
                      order by pd.detector_key, pd.language, pd.id) as dx
    from ref.particular_detectors pd
    join ref.particular_detector_decisions x on x.detector_id = pd.id and x.decision = 'accept'
    where pd.detector_key = any (private.linked_detector_keys(rv.params))) d on true
  where m.draft_id = p_draft
$$;

-- ─── Release: snapshot the accepted detectors ────────────────────────────────────────────────────
-- Every row of ref.ruleset_versions is a released ruleset; it reads exactly these rows, never the live set. A ruleset
-- released before this migration has none, and no detector existed then.
create function private.snapshot_ruleset_detectors() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into ref.ruleset_detectors (ruleset_version, detector_id)
  select new.id, d.id from ref.particular_detectors d
  join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept';
  return new;
end $$;
create trigger ruleset_detectors_snapshot after insert on ref.ruleset_versions
  for each row execute function private.snapshot_ruleset_detectors();

-- ─── K02 → person: decide a detector ─────────────────────────────────────────────────────────────
-- Accept or reject, once. Staff at aal2 (docs/09). Nothing else sets a detector accepted.
create function app.decide_detector(p_detector uuid, p_decision text, p_note text default null) returns uuid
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
  perform pg_advisory_xact_lock(hashtext('ref.particular_detectors:' || v_d.detector_key || ':'
                                         || coalesce(v_d.language, '')));
  if private.detector_status(p_detector) <> 'candidate' then
    raise exception 'detector is already %', private.detector_status(p_detector) using errcode = '22023';
  end if;
  if p_decision = 'accept' then
    if not exists (select 1 from ref.sources s where s.id = v_d.source_id and s.kind = 'eurlex'
                   and s.sha256 is not null and s.storage_path is not null
                   and (v_d.language is null or s.language = v_d.language)) then
      raise exception 'D-46: a detector is accepted only from a stored official text in its language'
        using errcode = '22023';
    end if;
    if exists (select 1 from ref.particular_detectors d
               join ref.particular_detector_decisions x on x.detector_id = d.id and x.decision = 'accept'
               where d.detector_key = v_d.detector_key and d.language is not distinct from v_d.language) then
      raise exception 'an accepted detector already exists for % [%]', v_d.detector_key,
        coalesce(v_d.language, 'any language') using errcode = '22023';
    end if;
  end if;
  insert into ref.particular_detector_decisions (detector_id, decision, decided_by, note)
  values (p_detector, p_decision, v_person, p_note) returning id into v_id;
  perform private.write_audit(null, 'detector.' || p_decision || 'ed', 'particular_detector', p_detector::text,
                              jsonb_build_object('status', 'candidate'),
                              jsonb_build_object('decision', p_decision, 'detector_key', v_d.detector_key,
                                                 'kind', v_d.kind, 'language', v_d.language, 'note', p_note));
  return v_id;
end $$;

-- ─── RLS and grants ──────────────────────────────────────────────────────────────────────────────
-- Shared reference data: accepted detectors are readable by members; candidates and decisions by staff tooling only.
alter table ref.particular_detectors enable row level security;
alter table ref.particular_detector_decisions enable row level security;
alter table ref.ruleset_detectors enable row level security;
create policy read_accepted on ref.particular_detectors for select to authenticated
  using (private.detector_status(id) = 'accepted' or private.is_staff());
create policy read_staff on ref.particular_detector_decisions for select to authenticated
  using (private.is_staff());
create policy ruleset_detectors_read on ref.ruleset_detectors for select to authenticated using (true);

revoke all on ref.particular_detectors, ref.particular_detector_decisions, ref.ruleset_detectors
  from public, anon, authenticated;
grant select on ref.particular_detectors, ref.particular_detector_decisions, ref.ruleset_detectors to authenticated;
-- The worker writes candidates (K01/K02); decisions only through app.decide_detector; the snapshot only through the
-- release trigger, as the owner.
revoke all on ref.particular_detectors, ref.particular_detector_decisions, ref.ruleset_detectors from service_role;
grant select, insert on ref.particular_detectors to service_role;
grant select on ref.particular_detector_decisions, ref.ruleset_detectors to service_role;

do $$
declare t text;
begin
  foreach t in array array['ref.particular_detectors','ref.particular_detector_decisions','ref.ruleset_detectors'] loop
    execute format('revoke update, delete, truncate on %s from authenticated, service_role, anon', t);
    execute format('create trigger insert_only_row before update or delete on %s for each row execute function private.reject_mutation()', t);
    execute format('create trigger insert_only_truncate before truncate on %s for each statement execute function private.reject_mutation()', t);
  end loop;
end $$;

revoke all on function app.decide_detector(uuid,text,text) from public, anon;
grant execute on function app.decide_detector(uuid,text,text) to authenticated;
revoke all on function private.detector_status(uuid), private.valid_detector_params(text,jsonb),
                       private.particular_detector_guard(), private.linked_detector_keys(jsonb),
                       private.detector_accepted_for(text,text), private.coverage_detectors_missing(text,text,text),
                       private.coverage_detectors_guard(), private.member_detectors_guard(),
                       private.released_coverage_detectors_guard(), private.snapshot_ruleset_detectors()
  from public, anon, authenticated;
-- The read policy calls private.detector_status as the reader.
grant execute on function private.detector_status(uuid) to authenticated;
