-- D-48 (founder, 2 Jan 2027, in session) · A rule is never held on the region UK, as P0060 already refuses for NO and
-- CH (20261222082137_t1130_no_ch_nodes.sql, D-49).
--
-- D-48 says no rule is held on UK, but nothing refused one. A panel reads the rules held on its node and its region,
-- so a rule accepted on UK instead of UK-GB would also be evaluated for Northern Ireland, whose law waits for counsel
-- (T-1147). UK rules are held on UK-GB or UK-NI; both stay allowed. The trigger on ref.rules (insert, or update of
-- node_id) is unchanged and calls the replaced function. It does not see rows already stored, so the migration refuses
-- to apply if a rule is held on UK, and a person then decides where that rule belongs.
-- RLS and grants are unchanged. No new P-code.
create or replace function private.market_held_rules_guard() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.node_id in ('NO', 'CH') then
    raise exception 'D-49: rules for % are held on its market node (%-%), never on the region', new.node_id,
      new.node_id, new.node_id using errcode = 'P0060';
  end if;
  if new.node_id = 'UK' then
    raise exception 'D-48: rules for the UK are held on UK-GB or UK-NI, never on the region UK' using errcode = 'P0060';
  end if;
  return new;
end $$;

do $$
begin
  if exists (select 1 from ref.rules where node_id = 'UK') then
    raise exception 'D-48: a rule is already held on the region UK; a person moves it to UK-GB or UK-NI first'
      using errcode = 'P0060';
  end if;
end $$;
