-- Founder decision of 28 Dec 2026, after #736 (K01, K02, J02).
--
-- 1. Rejecting a rule candidate says why. `wrong_extraction` (with a note saying what is wrong) has the next run extract
--    the target again, up to twice in a row; after that it stays with a person. `not_a_rule` is never extracted again
--    from that stored text. Before this, a rejected key was never extracted again, whatever the reason.
-- 2. app.accept_candidate refuses an extraction that lacks a param its rule's shape requires. An empty `params` object
--    was accepted until now; a mandatory_particular rule then read its title in place of the printed particular.
--
-- Rows rejected before this have no reason and are left as they are.

alter table ref.rule_candidates
  add column reject_reason text check (reject_reason in ('wrong_extraction','not_a_rule')),
  add column reject_note   text,
  add column extract_again boolean not null default false,
  add constraint rule_candidates_reject_reason_decided check (reject_reason is null or decision = 'rejected'),
  add constraint rule_candidates_extract_again_reason
    check (not extract_again or reject_reason is not distinct from 'wrong_extraction');

-- How often a target is extracted again after a rejection before it stays with a person.
create function private.max_extraction_retries() returns int
language sql immutable set search_path = '' as $$ select 2 $$;

-- ─── Reject, with a reason ──────────────────────────────────────────────────────────────────────────────────
drop function app.reject_candidate(uuid, text);
create function app.reject_candidate(p_candidate uuid, p_note text default null, p_reason text default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_c ref.rule_candidates; v_note text := nullif(btrim(p_note), '');
        v_retries int; v_again boolean;
begin
  select * into v_c from ref.rule_candidates c where c.id = p_candidate for update;
  if not found then raise exception 'unknown candidate' using errcode = '22023'; end if;
  if v_c.decision not in ('pending','needs_review') then
    raise exception 'candidate is already %', v_c.decision using errcode = '22023';
  end if;
  -- Null comes only from the web release before this one (docs/18, expand): rejected as it was, never extracted again.
  if p_reason not in ('wrong_extraction','not_a_rule') then
    raise exception 'say why: the reason is wrong_extraction or not_a_rule' using errcode = '22023';
  end if;
  if p_reason = 'wrong_extraction' and v_note is null then
    raise exception 'say what is wrong with the extraction: the next one reads your note' using errcode = '22023';
  end if;
  if char_length(v_note) > 1000 then
    raise exception 'the note is longer than 1000 characters' using errcode = '22023';
  end if;
  -- `retries` is the worker's own count on the row: how many rejections in a row led to this extraction.
  v_retries := case when jsonb_typeof(v_c.first_value -> 'retries') = 'number'
                    then (v_c.first_value ->> 'retries')::int else 0 end;
  -- A superseded candidate already has its newer extraction.
  v_again := coalesce(p_reason, '') = 'wrong_extraction' and v_retries < private.max_extraction_retries()
             and private.candidate_superseded_by(p_candidate) is null;
  update ref.rule_candidates set decision = 'rejected', decided_by = v_person, decided_at = now(),
                                 reject_reason = p_reason, reject_note = v_note, extract_again = v_again
  where id = p_candidate;
  perform private.write_audit(null, 'rule_candidate.rejected', 'rule_candidate', p_candidate::text,
                              jsonb_build_object('decision', v_c.decision),
                              jsonb_build_object('decision', 'rejected', 'reason', p_reason, 'note', v_note,
                                                 'extract_again', v_again));
  return jsonb_build_object('reason', p_reason, 'extract_again', v_again, 'retries', v_retries);
end $$;

-- ─── The params each shape requires ─────────────────────────────────────────────────────────────────────────
-- The required fields of worker/src/nutrivo_worker/content/schemas.py (kept in step by
-- worker/tests/test_reject_retry_pg.py). A list that may be empty (no conditions printed) must still be there: an
-- absent `conditions` would read as an unconditional rule.
create function private.missing_params(p_shape text, p_params jsonb) returns text[]
language sql immutable set search_path = '' as $$
  with need(shape, field, kind) as (values
    ('mandatory_particular', 'particular',       'text'),
    ('mandatory_particular', 'conditions',       'list'),
    ('prescribed_wording',   'wordings',         'filled'),
    ('prescribed_wording',   'alternatives',     'list'),
    ('prescribed_wording',   'applicability',    'filled'),
    ('threshold',            'quantity',         'text'),
    ('threshold',            'operator',         'text'),
    ('threshold',            'value',            'number'),
    ('threshold',            'value_text',       'text'),
    ('threshold',            'unit',             'text'),
    ('threshold',            'then',             'text'),
    ('threshold',            'conditions',       'list'),
    ('character_height',     'target',           'text'),
    ('character_height',     'bands',            'filled'),
    ('claim_judgement',      'question',         'text'),
    ('claim_judgement',      'criteria',         'filled'),
    ('additive_condition',   'check',            'text'),
    ('additive_condition',   'species_wordings', 'object')),
  read as (select n.field, n.kind, p_params -> n.field as v, jsonb_typeof(p_params -> n.field) as t
             from need n where n.shape = p_shape)
  select coalesce(array_agg(r.field order by r.field), '{}') from read r
   where not coalesce(case r.kind
           when 'text'   then r.t = 'string' and btrim(r.v #>> '{}') <> ''
           when 'filled' then r.t = 'array' and r.v <> '[]'::jsonb
           when 'list'   then r.t = 'array'
           else r.t = r.kind end, false)
$$;

create function private.check_extracted_params(p_shape text, p_params jsonb) returns void
language plpgsql immutable set search_path = '' as $$
declare v_missing text[] := private.missing_params(p_shape, p_params);
begin
  if v_missing <> '{}' then
    raise exception 'the extraction lacks params a % rule needs: %; reject it so it is extracted again',
      replace(p_shape, '_', ' '), array_to_string(v_missing, ', ') using errcode = '22023';
  end if;
end $$;

-- ─── Accept: as in 20261228101500, plus the params check ────────────────────────────────────────────────────
create or replace function app.accept_candidate(p_candidate uuid, p_use text, p_title text, p_shape text, p_domain text,
                                     p_node text, p_applicability jsonb, p_effect_type text,
                                     p_effective_from date default null, p_sell_through_until date default null,
                                     p_links jsonb default null, p_judgement jsonb default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_c ref.rule_candidates; v_value jsonb; v_x jsonb;
        v_rule ref.rules; v_prev int; v_version int; v_newer uuid; v_source uuid;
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
  -- T-221, #736: a newer extraction of the same text and key supersedes this row; only the newest row is accepted. The
  -- worker holds this lock, per source row, while it writes a candidate, so one cannot land between this check and the
  -- accept from any stored copy of the text.
  for v_source in select c.source_id from private.same_text_sources(v_c.source_id) c order by c.source_id loop
    if not pg_try_advisory_xact_lock(hashtextextended('ref.rule_candidates:' || v_source::text || ':'
                                                      || v_c.proposed_rule_key, 0)) then
      raise exception 'T-221: an extraction of % from this text is running and may supersede this candidate; try again when it ends',
        v_c.proposed_rule_key using errcode = 'P0052';
    end if;
  end loop;
  v_newer := private.candidate_superseded_by(p_candidate);
  if v_newer is not null then
    raise exception 'T-221: candidate % is superseded by candidate %, a newer extraction of % from the same text; review the newer one',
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
    perform private.check_extracted_params(p_shape, v_x -> 'params');
    insert into ref.rules (rule_key, shape, domain, node_id, title)
    values (v_c.proposed_rule_key, p_shape, p_domain, p_node, p_title);
  elsif (p_shape is not null and p_shape <> v_rule.shape) or (p_domain is not null and p_domain <> v_rule.domain)
        or (p_node is not null and p_node <> v_rule.node_id) then
    raise exception 'rule % keeps its shape, domain and node; use a new rule key', v_rule.rule_key
      using errcode = '22023';
  else
    perform private.check_term_links(v_rule.shape, p_links, v_rule.node_id);
    perform private.check_claim_judgement(v_rule.shape, p_judgement);
    perform private.check_extracted_params(v_rule.shape, v_x -> 'params');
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

-- ─── Grants ─────────────────────────────────────────────────────────────────────────────────────────────────
revoke all on function app.reject_candidate(uuid,text,text) from public, anon;
grant execute on function app.reject_candidate(uuid,text,text) to authenticated, service_role;
revoke all on function private.max_extraction_retries(), private.missing_params(text,jsonb),
  private.check_extracted_params(text,jsonb) from public, anon, authenticated;
revoke all on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  from public, anon;
grant execute on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  to authenticated, service_role;
