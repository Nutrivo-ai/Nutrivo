-- T-317 · Term review with its evidence (K03; founders, G6 staging review, 20 Dec 2026; #670).
-- Each candidate term keeps the passage of its own stored official text that its extraction located: the passage as
-- printed, and, where the term's group has them, the printed replaced term, condition and words naming the language
-- (T-232). Review-only reference data: no verdict path reads it (no D-line; the founders approved the plan entry).
-- Staff-only and insert-only, as ref.particular_detector_decisions (20261215091753): RLS on, select to authenticated
-- under a staff policy, insert for the worker only, no client write grants, both reject_mutation triggers.
-- app.decide_term refuses to accept a term without located evidence (P0058); such a term can only be rejected.

create table ref.term_evidence (                -- insert-only; staff tooling only
  id                 uuid primary key default gen_random_uuid(),
  term_entry_id      uuid not null unique references ref.term_entries(id),
  source_id          uuid not null references ref.sources(id),
  unit_label         text not null check (btrim(unit_label) <> ''),         -- 'Art. 15', 'Annex II'
  passage            text not null check (btrim(passage) <> ''),            -- as printed, whitespace collapsed
  -- The targets file's link (T-232): the term key this term may replace, and whether its group prints a condition
  -- or names the language. The printed words follow, when the extraction read them.
  replaces           text check (replaces is null or replaces ~ '^[a-z][a-z0-9_]*$'),
  condition_required boolean not null default false,
  language_required  boolean not null default false,
  replaced_term      text check (replaced_term is null or btrim(replaced_term) <> ''),
  condition          text check (condition is null or btrim(condition) <> ''),
  language_named     text check (language_named is null or btrim(language_named) <> ''),
  -- 'extraction': the passage a model key's excerpt located (`nutrivo content terms`); 'backfill': the printed line
  -- found without a model for a candidate written before T-317 (`nutrivo content terms-evidence`).
  located_by         text not null check (located_by in ('extraction','backfill')),
  created_at         timestamptz not null default now()
);
create index term_evidence_source_idx on ref.term_evidence (source_id);

-- The comparison form of articles.normalise: whitespace, no-break and narrow no-break spaces collapsed.
create function private.term_ws(p text) returns text
language sql immutable set search_path = '' as $$
  select btrim(regexp_replace(coalesce(p, ''), '[\s\u00a0\u202f]+', ' ', 'g'))
$$;

-- What evidence must be to count as located: for a candidate entry, from that entry's own source, with the entry's
-- term and every printed link word inside the passage. An extraction's evidence carries every link word its group
-- asks for (the two keys read them, T-232); a backfill locates without a model and may not have them.
create function private.term_evidence_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_e ref.term_entries;
begin
  select * into v_e from ref.term_entries t where t.id = new.term_entry_id;
  if not found or v_e.status <> 'candidate' then
    raise exception 'T-317: evidence is written for a candidate term entry only' using errcode = '22023';
  end if;
  if v_e.source_id is distinct from new.source_id then
    raise exception 'T-317: a term''s evidence comes from the source it was extracted from' using errcode = '22023';
  end if;
  if strpos(private.term_ws(new.passage), private.term_ws(v_e.term)) = 0 then
    raise exception 'T-317: the passage does not print the term' using errcode = '22023';
  end if;
  if (new.replaced_term is not null and strpos(private.term_ws(new.passage), private.term_ws(new.replaced_term)) = 0)
     or (new.condition is not null and strpos(private.term_ws(new.passage), private.term_ws(new.condition)) = 0)
     or (new.language_named is not null
         and strpos(private.term_ws(new.passage), private.term_ws(new.language_named)) = 0) then
    raise exception 'T-317: a link word is not printed in the passage' using errcode = '22023';
  end if;
  if new.replaced_term is not null and new.replaces is null
     or new.condition is not null and not new.condition_required
     or new.language_named is not null and not new.language_required then
    raise exception 'T-317: a link word the term''s group does not ask for' using errcode = '22023';
  end if;
  if new.located_by = 'extraction'
     and (new.replaces is not null and new.replaced_term is null
          or new.condition_required and new.condition is null
          or new.language_required and new.language_named is null) then
    raise exception 'T-317: an extraction''s evidence carries every link word its group asks for' using errcode = '22023';
  end if;
  return new;
end $$;
create trigger term_evidence_guard before insert on ref.term_evidence
  for each row execute function private.term_evidence_guard();

-- ─── RLS and grants (the 20261215091753 detectors pattern) ──────────────────────────────────────
alter table ref.term_evidence enable row level security;
create policy read_staff on ref.term_evidence for select to authenticated using (private.is_staff());

revoke all on ref.term_evidence from public, anon, authenticated, service_role;
grant select on ref.term_evidence to authenticated;
-- The worker writes evidence (`nutrivo content terms`, `nutrivo content terms-evidence`); nothing updates it.
grant select, insert on ref.term_evidence to service_role;
revoke update, delete, truncate on ref.term_evidence from authenticated, service_role, anon;
create trigger insert_only_row before update or delete on ref.term_evidence
  for each row execute function private.reject_mutation();
create trigger insert_only_truncate before truncate on ref.term_evidence
  for each statement execute function private.reject_mutation();

revoke all on function private.term_ws(text), private.term_evidence_guard() from public, anon, authenticated;

-- ─── K03: accept only with located evidence (P0058) ─────────────────────────────────────────────
-- As 20261026090545, plus one refusal: an entry is accepted only when ref.term_evidence locates its term in its own
-- stored source. Rejecting needs no evidence, so an entry that cannot be located leaves the queue by rejection.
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
    if not exists (select 1 from ref.sources s where s.id = v_e.source_id and s.kind = 'eurlex'
                   and s.language = v_e.language and s.sha256 is not null and s.storage_path is not null) then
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
revoke all on function app.decide_term(uuid,text,text) from public, anon;
grant execute on function app.decide_term(uuid,text,text) to authenticated;
