-- invite_member refuses a scoped family of another workspace, as app.change_member already does (22023 "a scoped
-- family is not in this workspace"). Found 6 Dec 2026 by the tenant-isolation sweep (#470): B's admin could store A's
-- family id in B's own invitation. Nothing of A's became readable (can_see_product joins the product's own workspace),
-- so this is an integrity fix, not a read leak. It also takes change_member's other two scope checks (an empty array
-- and an unknown market), so invite and change accept the same scopes. Same signature and body otherwise, so grants
-- are kept. The web app already sends null, never an empty array, for "all".

create or replace function app.invite_member(p_ws uuid, p_email text, p_role text, p_is_external boolean default false,
                                             p_scope_family_ids uuid[] default null, p_scope_node_ids text[] default null,
                                             p_access_ends_at timestamptz default null) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_inv uuid; v_used int; v_included int; v_pending app.invitations; v_found boolean; v_in_flight boolean;
        v_resends int;
begin
  if not private.has_role(p_ws, '{admin}') then raise exception 'only admins can invite' using errcode = '42501'; end if;
  if cardinality(p_scope_family_ids) = 0 or cardinality(p_scope_node_ids) = 0 then
    raise exception 'a scope lists at least one family or market; null means all of them' using errcode = '22023';
  end if;
  if exists (select 1 from unnest(p_scope_family_ids) s(f)
             where not exists (select 1 from app.families fa where fa.id = s.f and fa.workspace_id = p_ws)) then
    raise exception 'a scoped family is not in this workspace' using errcode = '22023';
  end if;
  if exists (select 1 from unnest(p_scope_node_ids) s(n)
             where not exists (select 1 from ref.jurisdictions j where j.id = s.n)) then
    raise exception 'a scoped market is not a known jurisdiction' using errcode = '22023';
  end if;

  select * into v_pending from app.invitations i
  where i.workspace_id = p_ws and i.email = lower(p_email)::extensions.citext
    and i.accepted_at is null and i.revoked_at is null
  for update;
  v_found := found;

  if (not v_found and p_role in ('admin','portfolio_manager','editor'))
     or (v_found and v_pending.expires_at <= now() and v_pending.role in ('admin','portfolio_manager','editor')) then
    select s.editor_seats into v_included from app.subscriptions s where s.workspace_id = p_ws;
    if v_included is not null then
      select count(*) into v_used from app.memberships m
      where m.workspace_id = p_ws and m.ended_at is null and (m.access_ends_at is null or m.access_ends_at > now())
        and m.role in ('admin','portfolio_manager','editor');
      if v_used >= v_included then
        raise exception 'BE-33: no editor seat left on this plan' using errcode = 'P0033';
      end if;
    end if;
  end if;

  if v_found then
    update app.invitations i set expires_at = now() + interval '7 days' where i.id = v_pending.id;
    v_in_flight := exists (select 1 from app.jobs j
                           where j.kind = 'notify' and j.status in ('queued','running')
                             and (j.idempotency_key = 'invite:' || v_pending.id::text
                                  or j.idempotency_key like 'invite:' || v_pending.id::text || ':resend:%'));
    if not v_in_flight then
      select count(*) into v_resends from app.audit_events a
      where a.workspace_id = p_ws and a.kind = 'invitation.resent' and a.object_id = v_pending.id::text;
      perform private.enqueue('notify', p_ws, 'invite:' || v_pending.id::text || ':resend:' || (v_resends + 1)::text,
                              jsonb_build_object('template', 'invitation', 'invitation_id', v_pending.id));
    end if;
    perform private.write_audit(p_ws, 'invitation.resent', 'invitation', v_pending.id::text,
                                jsonb_build_object('expires_at', v_pending.expires_at),
                                jsonb_build_object('email', v_pending.email, 'role', v_pending.role,
                                                   'is_external', v_pending.is_external,
                                                   'expires_at', now() + interval '7 days',
                                                   'email_queued', not v_in_flight));
    return v_pending.id;
  end if;

  insert into app.invitations (workspace_id, email, role, is_external, scope_family_ids, scope_node_ids,
                               access_ends_at, invited_by)
  values (p_ws, lower(p_email), p_role, p_is_external, p_scope_family_ids, p_scope_node_ids, p_access_ends_at,
          private.person_id())
  returning id into v_inv;
  perform private.enqueue('notify', p_ws, 'invite:' || v_inv::text,
                          jsonb_build_object('template', 'invitation', 'invitation_id', v_inv));
  perform private.write_audit(p_ws, 'invitation.sent', 'invitation', v_inv::text, null,
                              jsonb_build_object('email', lower(p_email), 'role', p_role, 'is_external', p_is_external));
  return v_inv;
end $$;
