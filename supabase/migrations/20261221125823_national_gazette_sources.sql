-- T-1128 · Official source kinds beyond EUR-Lex (K06, D-50; D-43, D-10, BE-11; #532).
-- A stored national official text (kind national_gazette: legislation.gov.uk, Lovdata, Fedlex) backs an accepted rule,
-- term or detector exactly as a stored eurlex text does; anything unstored (no sha256 or storage_path) or secondary
-- (register, authority_page, guidance, other) is still refused. Every path that was gated on kind = 'eurlex' reads the
-- one helper private.stored_official_source:
--   app.accept_candidate        (latest body 20261207220400, which carries 20261107163305 rule-term links and
--                               20261206175514 superseded candidates); plus K06.must.3: a national text never backs a
--                               rule held on the EU core node
--   app.decide_term             (latest body 20261220093204, term evidence); a term only from a source in its language
--   private.particular_detector_guard, app.decide_detector  (20261215091753, D-46 structured detectors)
-- K06.must.4: ref.sources gains publisher and notice; the licence values widen with nlod_2_0 (NLOD 2.0) and publv
-- (PublV SR 170.512.1); 'ogl' is OGL v3. A national_gazette row must name its publisher, its notice and one of those
-- three licences. Expand only: two nullable columns, a wider check, a NOT VALID check (new rows only), replaced
-- functions with unchanged signatures. Nothing here fetches, accepts or sets any status.

-- ─── ref.sources: publisher, notice, licences (K06.must.4) ──────────────────────────────────────
alter table ref.sources add column publisher text check (publisher is null or btrim(publisher) <> ''),
                        add column notice    text check (notice is null or btrim(notice) <> '');
comment on column ref.sources.publisher is
  'K06.must.4: the official publisher, as attributed (e.g. The National Archives, Lovdata, Federal Chancellery)';
comment on column ref.sources.notice is
  'K06.must.4: the attribution or notice the publisher''s licence requires, kept verbatim with the stored text';
alter table ref.sources drop constraint sources_licence_check;
alter table ref.sources add constraint sources_licence_check
  check (licence in ('eu_reuse','ogl','nlod_2_0','publv','public_domain','licensed','restricted','unknown'));
-- New rows only: a row written before this migration is never valid for acceptance anyway (the helper below asks the
-- same of it), so nothing already deployed can make this migration fail.
alter table ref.sources add constraint sources_national_gazette_attribution
  check (kind <> 'national_gazette'
         or (publisher is not null and notice is not null and licence in ('ogl','nlod_2_0','publv'))) not valid;

-- ─── Helpers ─────────────────────────────────────────────────────────────────────────────────────
-- BE-11, D-10, K06.must.1: whether a source is a stored official text (eurlex, or national_gazette with its publisher
-- and notice), in p_language when one is given. Unstored and secondary sources are never official.
create function private.stored_official_source(p_source uuid, p_language text default null) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from ref.sources s
    where s.id = p_source and s.sha256 is not null and s.storage_path is not null
      and (s.kind = 'eurlex'
           or (s.kind = 'national_gazette' and s.publisher is not null and s.notice is not null
               and s.licence in ('ogl','nlod_2_0','publv')))
      and (p_language is null or s.language = p_language))
$$;

-- ─── K03 → J02: accept a candidate (20261207220400, source check widened, K06.must.3) ───────────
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
    perform private.check_term_links(p_shape, p_links);
    perform private.check_claim_judgement(p_shape, p_judgement);
    insert into ref.rules (rule_key, shape, domain, node_id, title)
    values (v_c.proposed_rule_key, p_shape, p_domain, p_node, p_title);
  elsif (p_shape is not null and p_shape <> v_rule.shape) or (p_domain is not null and p_domain <> v_rule.domain)
        or (p_node is not null and p_node <> v_rule.node_id) then
    raise exception 'rule % keeps its shape, domain and node; use a new rule key', v_rule.rule_key
      using errcode = '22023';
  else
    perform private.check_term_links(v_rule.shape, p_links);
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
-- ─── K03: decide a term (20261220093204, source check widened) ──────────────────────────────────
create or replace function app.decide_term(p_term_entry uuid, p_decision text, p_note text default null) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_e ref.term_entries; v_id uuid;
begin
  if p_decision is null or p_decision not in ('accept','reject') then
    raise exception 'a term decision is accept or reject' using errcode = '22023';
  end if;
  select * into v_e from ref.term_entries t where t.id = p_term_entry for update;
  if not found then raise exception 'unknown term entry' using errcode = '22023'; end if;
  if v_e.status <> 'candidate' then
    raise exception 'term entry is already %', v_e.status using errcode = '22023';
  end if;
  if p_decision = 'accept' then
    perform pg_advisory_xact_lock(hashtext('ref.term_entries:' || v_e.term_key || ':' || v_e.language));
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
               and t.status = 'accepted' and t.ruleset_version is not distinct from v_e.ruleset_version) then
      raise exception 'an accepted % term already exists for %', v_e.language, v_e.term_key using errcode = '22023';
    end if;
  end if;
  insert into ref.term_decisions (term_entry_id, decision, decided_by, note)
  values (p_term_entry, p_decision, v_person, p_note) returning id into v_id;
  update ref.term_entries set status = case p_decision when 'accept' then 'accepted' else 'rejected' end
  where id = p_term_entry;
  perform private.write_audit(null, 'term.' || p_decision || 'ed', 'term_entry', p_term_entry::text,
                              jsonb_build_object('status', v_e.status),
                              jsonb_build_object('decision', p_decision, 'term_key', v_e.term_key,
                                                 'language', v_e.language, 'note', p_note));
  return v_id;
end $$;

-- ─── D-46: detector candidates and decisions (20261215091753, source checks widened) ────────────
create or replace function private.particular_detector_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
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
  if not private.stored_official_source(new.source_id) then
    raise exception 'D-46: a detector comes only from a stored official text' using errcode = '22023';
  end if;
  if new.language is not null and not private.stored_official_source(new.source_id, new.language) then
    raise exception 'BE-11: a % detector comes only from the stored official % text', new.language, new.language
      using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtext('ref.particular_detectors:kind:' || new.detector_key));
  if exists (select 1 from ref.particular_detectors d where d.detector_key = new.detector_key and d.kind <> new.kind) then
    raise exception 'D-46: detector % is of one kind', new.detector_key using errcode = '22023';
  end if;
  return new;
end $$;

create or replace function app.decide_detector(p_detector uuid, p_decision text, p_note text default null) returns uuid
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
    if not private.stored_official_source(v_d.source_id, v_d.language) then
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

-- ─── Grants (unchanged signatures keep their grants; restated as the earlier migrations do) ─────
revoke all on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  from public, anon;
grant execute on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  to authenticated, service_role;
revoke all on function app.decide_term(uuid,text,text) from public, anon;
grant execute on function app.decide_term(uuid,text,text) to authenticated;
revoke all on function app.decide_detector(uuid,text,text) from public, anon;
grant execute on function app.decide_detector(uuid,text,text) to authenticated;
revoke all on function private.particular_detector_guard() from public, anon, authenticated;
revoke all on function private.stored_official_source(uuid,text) from public, anon, authenticated;
