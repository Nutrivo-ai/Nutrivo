-- #736 · An older rule candidate is superseded by a newer one of the same text, whichever source row it came from
-- (founder decision of 28 Dec 2026; extends T-221, #419).
-- ref.sources is insert-only, so storing a text again (the #720 recovery) gives it a new row, and the K01/K02 run then
-- writes fresh candidates that name no older one. T-221 looked only within one source row, so the older candidates
-- stayed acceptable beside the newer ones.
--   private.same_text_sources        every stored copy of a source's text: the source itself, and the rows of the same
--                                    kind and language with the same celex (the consolidated version's id for an EUR-Lex
--                                    text) or, where the kind has no celex (national texts, K06), the same url
--   private.candidate_superseded_by  the newest row of the same text and rule key that was written later, or that names
--                                    the candidate in first_value.supersedes; null when there is none
--   app.accept_candidate             as before, and it checks the worker's lock on every stored copy of the text
-- Another language, another act and another consolidated version are other texts and supersede nothing here.
-- Additive: no table changes, no row edited. Signatures and grants stay; the grants are restated below.

-- ─── Helpers (run inside the RPC; no client gets them) ───────────────────────────────────────────
create function private.same_text_sources(p_source uuid) returns table (source_id uuid)
language sql stable set search_path = '' as $$
  select s.id
  from ref.sources o
  join ref.sources s
    on s.id = o.id
    or (s.kind = o.kind and s.language = o.language
        and (s.celex = o.celex or (s.celex is null and o.celex is null and s.url = o.url)))
  where o.id = p_source
$$;

create or replace function private.candidate_superseded_by(p_candidate uuid) returns uuid
language sql stable set search_path = '' as $$
  select n.id
  from ref.rule_candidates o
  join ref.rule_candidates n
    on n.proposed_rule_key = o.proposed_rule_key and n.id <> o.id
   and (n.created_at > o.created_at or n.first_value ->> 'supersedes' = o.id::text)
   and n.source_id in (select t.source_id from private.same_text_sources(o.source_id) t)
  where o.id = p_candidate
  order by n.created_at desc, n.id
  limit 1
$$;

-- ─── K01/K02 → J02: accept a candidate, unless a newer row of the same text supersedes it ────────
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

-- ─── Grants ──────────────────────────────────────────────────────────────────────────────────────
revoke all on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  from public, anon;
grant execute on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb,jsonb)
  to authenticated, service_role;
revoke all on function private.same_text_sources(uuid), private.candidate_superseded_by(uuid)
  from public, anon, authenticated;
