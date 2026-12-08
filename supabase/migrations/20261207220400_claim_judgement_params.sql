-- T-217 · A person's labelled examples and min_confidence on an accepted claim_judgement rule (#427, founder decision
-- of 7 Dec 2026, option (a) from #417). The act prints a claim rule's question and criteria (extracted, T-213); it
-- prints neither labelled examples nor a confidence threshold, so a person enters both in /admin when accepting the
-- rule (CLAUDE.md 6 and 7: a model never writes them). /admin prefills min_confidence with 0.80; below it the model's
-- answer is withheld, never passed. The examples are kept apart from the evaluation sets in worker/evals/claims/.
--   app.accept_candidate          gains p_judgement ({min_confidence, examples}): required for a claim_judgement rule,
--                                 refused for any other shape, and refused when the extraction already holds either
--                                 field. The accepted version's params are the extraction's params, the term links
--                                 and the person's judgement params; accepted_by names that person.
--   private.check_claim_judgement validates them: min_confidence a number in (0, 1]; examples a non-empty list of
--                                 {lang, text, label}, lang a two-letter printed language, label permitted,
--                                 prohibited or needs_evidence, no example twice.
-- A version without both (accepted before this) stays refused by the worker and withheld claim_not_evaluated.
-- Additive: no table changes, no row edited. accept_candidate keeps its arguments and gains one with a default, so the
-- old signature is dropped and its grants are restated for the new one (as 20261107163305_rule_term_links did).

-- ─── Helpers (run inside the RPC; no client gets them) ────────────────────────────────────────────
create function private.claim_judgement_fields() returns text[]
language sql immutable set search_path = '' as $$
  select array['min_confidence', 'examples']
$$;

-- An example's text without the whitespace (any kind, no-break space included) around it: blank means empty.
create function private.claim_text_key(p_text text) returns text
language sql immutable set search_path = '' as $$
  select regexp_replace(p_text, '^[\s\u00a0]+|[\s\u00a0]+$', '', 'g')
$$;

create function private.check_claim_judgement(p_shape text, p_judgement jsonb) returns void
language plpgsql immutable set search_path = '' as $$
declare v_mc jsonb; v_examples jsonb; v_e jsonb; v_field text;
begin
  if p_shape is distinct from 'claim_judgement' then
    if p_judgement is not null then
      raise exception 'T-217: examples and min_confidence belong to a claim_judgement rule only, not %', p_shape
        using errcode = '22023';
    end if;
    return;
  end if;
  if p_judgement is null or jsonb_typeof(p_judgement) <> 'object' then
    raise exception 'T-217: a claim_judgement rule is accepted with your labelled examples and min_confidence'
      using errcode = '22023';
  end if;
  for v_field in select jsonb_object_keys(p_judgement) loop
    if not v_field = any (private.claim_judgement_fields()) then
      raise exception 'T-217: the judgement takes min_confidence and examples, not %', v_field using errcode = '22023';
    end if;
  end loop;
  v_mc := p_judgement -> 'min_confidence';
  if jsonb_typeof(v_mc) is distinct from 'number' or (v_mc #>> '{}')::numeric <= 0 or (v_mc #>> '{}')::numeric > 1 then
    raise exception 'T-217: min_confidence is a number above 0 and at most 1' using errcode = '22023';
  end if;
  v_examples := p_judgement -> 'examples';
  if jsonb_typeof(v_examples) is distinct from 'array' or jsonb_array_length(v_examples) = 0 then
    raise exception 'T-217: enter at least one labelled example' using errcode = '22023';
  end if;
  for v_e in select e from jsonb_array_elements(v_examples) e loop
    if jsonb_typeof(v_e) <> 'object'
       or (select array_agg(k order by k) from jsonb_object_keys(v_e) k) is distinct from array['label', 'lang', 'text']
       or jsonb_typeof(v_e -> 'lang') <> 'string' or (v_e ->> 'lang') !~ '^[a-z]{2}$'
       or jsonb_typeof(v_e -> 'text') <> 'string' or private.claim_text_key(v_e ->> 'text') = ''
       or (v_e ->> 'label') is null or (v_e ->> 'label') not in ('permitted', 'prohibited', 'needs_evidence') then
      raise exception 'T-217: each example is {lang, text, label}: the printed language, the text as printed, and permitted, prohibited or needs_evidence'
        using errcode = '22023';
    end if;
  end loop;
  if (select count(*) from jsonb_array_elements(v_examples)) <>
     (select count(distinct (e ->> 'lang', private.claim_text_key(e ->> 'text'))) from jsonb_array_elements(v_examples) e) then
    raise exception 'T-217: an example is entered twice in the same language' using errcode = '22023';
  end if;
end $$;

-- ─── K01/K02 → J02: accept a candidate, with the person's links and judgement params ─────────────
drop function app.accept_candidate(uuid, text, text, text, text, text, jsonb, text, date, date, jsonb);
create function app.accept_candidate(p_candidate uuid, p_use text, p_title text, p_shape text, p_domain text,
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
  if not exists (select 1 from ref.sources s where s.id = v_c.source_id and s.kind = 'eurlex'
                 and s.sha256 is not null and s.storage_path is not null) then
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
revoke all on function private.claim_judgement_fields(), private.claim_text_key(text), private.check_claim_judgement(text,jsonb)
  from public, anon, authenticated;
