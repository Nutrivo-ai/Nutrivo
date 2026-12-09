-- T-1204 (D-44): every audit event records the channel it came through, beside actor_is_external. 'ui' is the default
-- and every row written so far (no other client existed), including rows written directly to app.audit_events such as
-- the auth-session events (intended). 'assistant' is written only for a confirmed proposal (T-1208), which sets the
-- transaction-local nutrivo.audit_channel before calling the same RPC as the UI; nothing sets it before then. 'mcp' is
-- reserved: the column accepts it, private.write_audit refuses it until MCP is specified.
-- Expand only: a column with a constant default is a catalog change, so no existing (insert-only) row is rewritten.

alter table app.audit_events
  add column channel text not null default 'ui' constraint audit_events_channel_check
    check (channel in ('ui', 'assistant', 'mcp'));

comment on column app.audit_events.channel is
  'T-1204, D-44: ui (default) or assistant (a confirmed proposal, T-1208); mcp reserved. Set by private.write_audit.';

-- Same signature and body as 20261008000004, so no caller changes; only the channel is new.
create or replace function private.write_audit(p_ws uuid, p_kind text, p_object_type text, p_object_id text,
                                               p_before jsonb default null, p_after jsonb default null,
                                               p_ruleset text default null) returns void
language plpgsql security definer set search_path = '' as $$
declare v_actor uuid := private.person_id(); v_ext boolean;
        v_channel text := coalesce(nullif(current_setting('nutrivo.audit_channel', true), ''), 'ui');
begin
  if v_channel not in ('ui', 'assistant') then
    raise exception 'audit channel % is not in use', v_channel using errcode = '22023';
  end if;
  if v_actor is not null and p_ws is not null then
    select m.is_external into v_ext from app.memberships m
    where m.workspace_id = p_ws and m.person_id = v_actor and m.ended_at is null limit 1;
  end if;
  insert into app.audit_events (workspace_id, actor_id, actor_is_external, kind, object_type, object_id,
                                before, after, ruleset_version, channel)
  values (p_ws, v_actor, coalesce(v_ext, false), p_kind, p_object_type, p_object_id, p_before, p_after, p_ruleset,
          v_channel);
end $$;
