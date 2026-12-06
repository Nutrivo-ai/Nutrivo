-- T-221 · A superseded rule candidate is never accepted (#419, founder decision of 1 Dec 2026).
-- The K01/K02 run supersedes a stale candidate with a new row whose first_value.supersedes names the old row's id
-- (docs/12 "Stale candidates"). The old row is never edited and keeps its decision; it stays in the queue, marked.
--   private.candidate_superseded_by  the newest row of the same source and rule key whose first_value.supersedes names
--                                    the candidate, or null
--   app.accept_candidate             refuses a superseded candidate (P0052, new), and refuses while an extraction of
--                                    the same source and key holds the worker's lock (P0052), so a superseding row
--                                    cannot be written between the check and the accept
-- Additive: no table changes, no row edited. accept_candidate keeps its signature, so its grants stay; they are
-- restated below.

-- ─── Helper (runs inside the RPC; no client gets it) ─────────────────────────────────────────────
create function private.candidate_superseded_by(p_candidate uuid) returns uuid
language sql stable set search_path = '' as $$
  select n.id
  from ref.rule_candidates o
  join ref.rule_candidates n
    on n.source_id = o.source_id and n.proposed_rule_key = o.proposed_rule_key and n.id <> o.id
   and n.first_value ->> 'supersedes' = o.id::text
  where o.id = p_candidate
  order by n.created_at desc, n.id
  limit 1
$$;

-- ─── K01/K02 → J02: accept a candidate, unless a newer row supersedes it ─────────────────────────
create or replace function app.accept_candidate(p_candidate uuid, p_use text, p_title text, p_shape text, p_domain text,
                                     p_node text, p_applicability jsonb, p_effect_type text,
                                     p_effective_from date default null, p_sell_through_until date default null,
                                     p_links jsonb default null)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare v_person uuid := private.require_staff(); v_c ref.rule_candidates; v_value jsonb; v_x jsonb;
        v_rule ref.rules; v_prev int; v_version int; v_shape text; v_newer uuid;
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
    insert into ref.rules (rule_key, shape, domain, node_id, title)
    values (v_c.proposed_rule_key, p_shape, p_domain, p_node, p_title);
  elsif (p_shape is not null and p_shape <> v_rule.shape) or (p_domain is not null and p_domain <> v_rule.domain)
        or (p_node is not null and p_node <> v_rule.node_id) then
    raise exception 'rule % keeps its shape, domain and node; use a new rule key', v_rule.rule_key
      using errcode = '22023';
  else
    perform private.check_term_links(v_rule.shape, p_links);
  end if;

  select max(rv.version) filter (where rv.status = 'accepted'), coalesce(max(rv.version), 0) + 1
  into v_prev, v_version from ref.rule_versions rv where rv.rule_key = v_c.proposed_rule_key;
  if v_prev is null and p_effect_type = 'editorial' then
    raise exception 'a rule''s first version is an obligation, never editorial' using errcode = '22023';
  end if;

  insert into ref.rule_versions (rule_key, version, status, params, applicability, article_ref, source_id,
                                 source_excerpt, effect_type, effective_from, sell_through_until,
                                 supersedes_version, extraction_a, extraction_b, accepted_by, accepted_at)
  values (v_c.proposed_rule_key, v_version, 'accepted', (v_x -> 'params') || coalesce(p_links, '{}'::jsonb),
          p_applicability, v_x ->> 'article_ref', v_c.source_id, v_x ->> 'excerpt', p_effect_type, p_effective_from,
          p_sell_through_until, v_prev, v_c.first_value, v_c.second_value, v_person, now());
  update ref.rule_candidates set decision = 'accepted', decided_by = v_person, decided_at = now()
  where id = p_candidate;

  perform private.write_audit(null, 'rule_version.accepted', 'rule_version',
                              v_c.proposed_rule_key || ':' || v_version, null,
                              jsonb_build_object('candidate_id', p_candidate, 'used', p_use, 'agree', v_c.agree,
                                                 'supersedes_version', v_prev, 'effect_type', p_effect_type,
                                                 'effective_from', p_effective_from,
                                                 'sell_through_until', p_sell_through_until, 'links', p_links));
  return jsonb_build_object('rule_key', v_c.proposed_rule_key, 'version', v_version, 'supersedes_version', v_prev);
end $$;

-- ─── Grants ──────────────────────────────────────────────────────────────────────────────────────
revoke all on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb) from public, anon;
grant execute on function app.accept_candidate(uuid,text,text,text,text,text,jsonb,text,date,date,jsonb)
  to authenticated, service_role;
revoke all on function private.candidate_superseded_by(uuid) from public, anon, authenticated;
