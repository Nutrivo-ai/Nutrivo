-- T-309 · Artwork vs copy deck (#194 build order 2; answers on #585, 16 Dec 2026): the database slice.
-- A confirmed copy deck (T-308) is compared with the printed text of its artwork version's extraction, per language.
-- The comparison is a set of quality notes, never a legal verdict: 'missing_on_artwork' (in the copy deck, missing on
-- the artwork), 'not_in_copy_deck' (on the artwork, not in the copy deck) and 'changed' (same field, different text).
-- Nothing here reads or writes app.checks or app.check_findings, so a note never changes Clear or Action required, and
-- copy-deck text is never judged (non-negotiable 4). The comparator is deterministic, with no model (Q1 on #585):
-- nutrivo_worker.copydeck.compare, run by the copy_deck_compare job. Additive (expand only).
-- Tests: supabase/tests/app/99_copy_deck_compare.test.sql.
--
-- app.copy_deck_comparisons       one per (confirmation, extraction run): the comparator version, the threshold, the
--                                 languages compared (Q2: in the confirmed deck and on a read panel with a detected
--                                 language), the deck's languages no read panel carries, and the count of each kind
-- app.copy_deck_comparison_notes  one note per difference, with both strings where there are two
-- job copy_deck_compare           queued by app.confirm_copy_deck (the latest finished run) and by each finished
--                                 extraction of an artwork version whose current deck is confirmed
--
-- Both tables are insert-only (BE-05), carry workspace_id and product_id, are read through private.can_see_product
-- and written only by the worker (service role). Composite keys tie the deck, its confirmation and the run to one
-- artwork version in one workspace and product (#8 X1).

-- ─── 0 · Keys the comparison points at ─────────────────────────────────────────────────────────────────────────
alter table app.extraction_runs
  add constraint extraction_runs_ws_product_artwork_id_key unique (workspace_id, product_id, artwork_version_id, id);

-- ─── 1 · Tables ─────────────────────────────────────────────────────────────────────────────────────────────────
create table app.copy_deck_comparisons (
  id                   uuid primary key default gen_random_uuid(),
  workspace_id         uuid not null references app.workspaces(id),
  product_id           uuid not null,
  artwork_version_id   uuid not null,
  copy_deck_id         uuid not null,
  confirmation_id      uuid not null,
  extraction_run_id    uuid not null,
  comparator_version   text not null check (comparator_version <> ''),
  threshold            numeric not null check (threshold > 0 and threshold <= 1),
  languages            text[] not null default '{}',
  deck_only_languages  text[] not null default '{}',
  matched              int not null default 0 check (matched >= 0),
  missing_on_artwork   int not null default 0 check (missing_on_artwork >= 0),
  not_in_copy_deck     int not null default 0 check (not_in_copy_deck >= 0),
  changed              int not null default 0 check (changed >= 0),
  created_at           timestamptz not null default now(),
  unique (confirmation_id, extraction_run_id),     -- idempotent per (confirmation, run)
  unique (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, artwork_version_id, copy_deck_id)
    references app.copy_decks (workspace_id, product_id, artwork_version_id, id),
  foreign key (workspace_id, product_id, copy_deck_id, confirmation_id)
    references app.copy_deck_confirmations (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, artwork_version_id, extraction_run_id)
    references app.extraction_runs (workspace_id, product_id, artwork_version_id, id),
  -- A language is either compared or only in the deck, never both.
  check (not (languages && deck_only_languages))
);
create index copy_deck_comparisons_deck on app.copy_deck_comparisons(copy_deck_id, created_at desc);
create index copy_deck_comparisons_run on app.copy_deck_comparisons(extraction_run_id);
comment on table app.copy_deck_comparisons is
  'T-309: a confirmed copy deck compared with an extraction run of its artwork version; quality notes, never a verdict';

create table app.copy_deck_comparison_notes (
  id               uuid primary key default gen_random_uuid(),
  workspace_id     uuid not null references app.workspaces(id),
  product_id       uuid not null,
  copy_deck_id     uuid not null,
  comparison_id    uuid not null,
  ordinal          int  not null check (ordinal >= 0),
  kind             text not null check (kind in ('missing_on_artwork','not_in_copy_deck','changed')),
  language         text not null,
  section          text check (section is null or section = any(private.copy_deck_sections())),
  deck_text_id     uuid,
  deck_text        text check (deck_text is null or length(deck_text) between 1 and 20000),
  printed_text     text check (printed_text is null or length(printed_text) between 1 and 100000),
  panel_ids        uuid[] not null default '{}',
  text_object_ids  uuid[] not null default '{}',
  similarity       numeric check (similarity is null or (similarity >= 0 and similarity < 1)),
  created_at       timestamptz not null default now(),
  unique (comparison_id, ordinal),
  foreign key (workspace_id, product_id, copy_deck_id, comparison_id)
    references app.copy_deck_comparisons (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, copy_deck_id, deck_text_id)
    references app.copy_deck_texts (workspace_id, product_id, copy_deck_id, id),
  -- Each kind carries exactly what it is about: the deck's text and its field, the printed text and where it is, or both.
  constraint copy_deck_comparison_notes_shape check (
    (kind = 'missing_on_artwork' and deck_text_id is not null and deck_text is not null and section is not null
       and printed_text is null and panel_ids = '{}' and text_object_ids = '{}' and similarity is null)
    or (kind = 'not_in_copy_deck' and deck_text_id is null and deck_text is null and section is null
       and printed_text is not null and cardinality(panel_ids) >= 1 and cardinality(text_object_ids) >= 1
       and similarity is null)
    or (kind = 'changed' and deck_text_id is not null and deck_text is not null and section is not null
       and printed_text is not null and cardinality(panel_ids) >= 1 and cardinality(text_object_ids) >= 1
       and similarity is not null))
);
create index copy_deck_comparison_notes_comparison on app.copy_deck_comparison_notes(comparison_id, language, ordinal);
comment on table app.copy_deck_comparison_notes is
  'T-309: one quality note of a copy deck comparison; never a finding, never a verdict';

-- ─── 2 · RLS, grants, insert-only ───────────────────────────────────────────────────────────────────────────────
do $$
declare t text;
begin
  foreach t in array array['app.copy_deck_comparisons','app.copy_deck_comparison_notes'] loop
    execute format('alter table %s enable row level security', t);
    execute format('create policy read_scoped on %s for select to authenticated using (private.can_see_product(product_id))', t);
    execute format('revoke all on %s from public, anon', t);
    execute format('grant select on %s to authenticated', t);
    execute format('grant select, insert on %s to service_role', t);
    execute format('revoke update, delete, truncate on %s from authenticated, service_role, anon', t);
    execute format('create trigger insert_only_row before update or delete on %s for each row execute function private.reject_mutation()', t);
    execute format('create trigger insert_only_truncate before truncate on %s for each statement execute function private.reject_mutation()', t);
  end loop;
end $$;

-- ─── 3 · Guards ─────────────────────────────────────────────────────────────────────────────────────────────────
-- A note's deck text is one the confirmation placed in that language and that field; its printed text comes from read
-- panels of the comparison's own run in the note's language (by primary subtag), on its own panels; a changed note's
-- similarity reaches the comparison's threshold.
create function private.copy_deck_note_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_c app.copy_deck_comparisons;
begin
  select * into v_c from app.copy_deck_comparisons c where c.id = new.comparison_id;
  if new.deck_text_id is not null and not exists (
       select 1 from app.copy_deck_mappings m
       where m.confirmation_id = v_c.confirmation_id and m.text_id = new.deck_text_id
         and m.language = new.language and m.section = new.section) then
    raise exception 'a note names a text its confirmation placed in that language and section' using errcode = '23514';
  end if;
  if cardinality(new.panel_ids) > 0 and (
       select count(*) from app.artwork_panels p
       where p.id = any(new.panel_ids) and p.extraction_run_id = v_c.extraction_run_id and p.status = 'extracted'
         and lower(split_part(replace(p.language, '_', '-'), '-', 1)) = new.language)
     <> cardinality(new.panel_ids) then
    raise exception 'a note''s printed text comes from read panels of its comparison''s run' using errcode = '23514';
  end if;
  if cardinality(new.text_object_ids) > 0 and (
       select count(*) from app.text_objects o
       where o.id = any(new.text_object_ids) and o.panel_id = any(new.panel_ids))
     <> cardinality(new.text_object_ids) then
    raise exception 'a note''s printed lines lie on its panels' using errcode = '23514';
  end if;
  if new.similarity is not null and new.similarity < v_c.threshold then
    raise exception 'a changed note reaches its comparison''s threshold' using errcode = '23514';
  end if;
  return new;
end $$;
create trigger copy_deck_note_guard before insert on app.copy_deck_comparison_notes
  for each row execute function private.copy_deck_note_guard();

-- At commit after every insert of a comparison or a note: the counts are those of its notes, and every note is in a
-- compared language, so a committed comparison is closed (the worker writes it in one transaction).
create function private.copy_deck_comparison_complete() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_c app.copy_deck_comparisons; v_id uuid;
begin
  if tg_table_name = 'copy_deck_comparisons' then v_id := new.id; else v_id := new.comparison_id; end if;
  select * into v_c from app.copy_deck_comparisons c where c.id = v_id;
  if v_c.missing_on_artwork <> (select count(*) from app.copy_deck_comparison_notes n
                                where n.comparison_id = v_id and n.kind = 'missing_on_artwork')
     or v_c.not_in_copy_deck <> (select count(*) from app.copy_deck_comparison_notes n
                                 where n.comparison_id = v_id and n.kind = 'not_in_copy_deck')
     or v_c.changed <> (select count(*) from app.copy_deck_comparison_notes n
                        where n.comparison_id = v_id and n.kind = 'changed')
     or exists (select 1 from app.copy_deck_comparison_notes n
                where n.comparison_id = v_id and not n.language = any(v_c.languages))
     -- Every language compared or only in the deck is one the person confirmed.
     or not ((v_c.languages || v_c.deck_only_languages) <@ (select k.languages from app.copy_deck_confirmations k
                                                             where k.id = v_c.confirmation_id)) then
    raise exception 'copy deck comparison % does not match its notes', v_id using errcode = '23514';
  end if;
  return null;
end $$;
create constraint trigger copy_deck_comparison_complete after insert on app.copy_deck_comparisons
  deferrable initially deferred for each row execute function private.copy_deck_comparison_complete();
create constraint trigger copy_deck_comparison_complete after insert on app.copy_deck_comparison_notes
  deferrable initially deferred for each row execute function private.copy_deck_comparison_complete();

revoke all on function private.copy_deck_note_guard(), private.copy_deck_comparison_complete()
  from public, anon, authenticated;

-- ─── 4 · Job kind copy_deck_compare (expand) ────────────────────────────────────────────────────────────────────
alter table app.jobs drop constraint jobs_kind_check;
alter table app.jobs add constraint jobs_kind_check
  check (kind in ('extract','check','recheck','bulk_recheck','report','export','notify','session_revoke','diff_fanout',
                  'billing_sync','billing_reconcile','recipe_overage','dunning','scan','expiry_reminders',
                  'envelope','rate_purge','registration_refresh','copy_deck','copy_deck_compare')) not valid;
alter table app.jobs validate constraint jobs_kind_check;
do $$
begin
  if to_regnamespace('pgmq') is not null then
    perform pgmq.create('copy_deck_compare');
  end if;
end $$;
-- No rate limit of its own: a person cannot queue it at will. It follows a confirmation (once per deck, itself after
-- a rate-limited copy_deck read) or an extraction (after a rate-limited extract).

-- Queues the comparison of a confirmation with a finished run, ids only, once per pair. artwork_version_id lets
-- private.job_scope resolve the job's product, so the members who see the product see the job and its outcome.
create function private.enqueue_copy_deck_compare(p_ws uuid, p_av uuid, p_deck uuid, p_confirmation uuid, p_run uuid)
returns uuid language sql security definer set search_path = '' as $$
  select private.enqueue('copy_deck_compare', p_ws,
                         'copy_deck_compare:' || p_confirmation::text || ':' || p_run::text,
                         jsonb_build_object('artwork_version_id', p_av, 'copy_deck_id', p_deck,
                                            'confirmation_id', p_confirmation, 'extraction_run_id', p_run))
$$;
revoke all on function private.enqueue_copy_deck_compare(uuid, uuid, uuid, uuid, uuid) from public, anon, authenticated;

-- A finished extraction of an artwork version whose current deck is confirmed is compared with it. The artwork version
-- row is locked first, so a confirmation and an extraction committing together still queue the comparison: whichever
-- commits second sees the other. FOR NO KEY UPDATE conflicts with app.confirm_copy_deck's FOR UPDATE, which is all the
-- race needs, and not with the FOR KEY SHARE that every foreign-key check on the row takes: the run insert's own, and
-- any open transaction writing a panel, a check or a deck of that version. FOR UPDATE would wait on those, and two
-- extractions of one version could deadlock.
create function private.copy_deck_compare_on_run() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_deck uuid; v_conf uuid;
begin
  perform 1 from app.artwork_versions av where av.id = new.artwork_version_id for no key update;
  select c.id, k.id into v_deck, v_conf
    from app.copy_decks c join app.copy_deck_confirmations k on k.copy_deck_id = c.id
   where c.artwork_version_id = new.artwork_version_id
     and not exists (select 1 from app.copy_decks n where n.supersedes = c.id);
  if v_conf is not null then
    perform private.enqueue_copy_deck_compare(new.workspace_id, new.artwork_version_id, v_deck, v_conf, new.id);
  end if;
  return null;
end $$;
revoke all on function private.copy_deck_compare_on_run() from public, anon, authenticated;
create trigger copy_deck_compare_on_run after insert on app.extraction_runs
  for each row when (new.status in ('succeeded','partial','failed'))
  execute function private.copy_deck_compare_on_run();

-- ─── 5 · app.confirm_copy_deck, now queuing the comparison ──────────────────────────────────────────────────────
-- Unchanged from T-308 (20261215210557_copy_decks.sql) except its last step: once confirmed, the deck is compared with
-- the artwork version's latest finished extraction run, if there is one (otherwise the run's own trigger queues it).
create or replace function app.confirm_copy_deck(p_copy_deck uuid, p_mappings jsonb) returns uuid
language plpgsql security definer set search_path = '' as $fn$
declare v_deck app.copy_decks; v_read app.copy_deck_reads; v_id uuid := gen_random_uuid(); v_bad int;
        v_langs text[]; v_corrected int; v_in private.copy_deck_mapping_in[]; v_run uuid;
begin
  select * into v_deck from app.copy_decks c where c.id = p_copy_deck;
  if v_deck.id is null or not private.can_edit_product(v_deck.product_id) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  perform 1 from app.artwork_versions av where av.id = v_deck.artwork_version_id for update;
  if exists (select 1 from app.copy_decks n where n.supersedes = v_deck.id) then
    raise exception 'this copy deck was replaced by a newer upload; confirm the current one'
      using errcode = 'P0055';
  end if;
  select * into v_read from app.copy_deck_reads r where r.copy_deck_id = v_deck.id;
  if v_read.id is null or v_read.status <> 'read' then
    raise exception 'this copy deck has not been read (%), so there is nothing to confirm',
      coalesce(v_read.reason_code, 'reading') using errcode = 'P0056';
  end if;
  if exists (select 1 from app.copy_deck_confirmations c where c.copy_deck_id = v_deck.id) then
    raise exception 'this copy deck is already confirmed; upload it again to change it' using errcode = 'P0057';
  end if;

  if p_mappings is null or jsonb_typeof(p_mappings) <> 'array' then
    raise exception 'the mapping is a JSON array with one entry per text' using errcode = '22023';
  end if;
  -- Parsed into a variable, never a temp table: a caller could pre-create a temp table of that name in their session.
  begin
    select coalesce(array_agg(row(m.text_id, nullif(m.language, ''), nullif(m.section, ''))::private.copy_deck_mapping_in
                              order by m.text_id), '{}')
      into v_in from jsonb_to_recordset(p_mappings) as m(text_id uuid, language text, section text);
  exception when invalid_text_representation or invalid_parameter_value then
    raise exception 'each mapping entry is {"text_id", "language", "section"}' using errcode = '22023';
  end;
  select count(*) into v_bad from unnest(v_in) m
  where m.text_id is null or (m.language is null) <> (m.section is null)
     or (m.section is not null and not m.section = any(private.copy_deck_sections()))
     or (m.language is not null and not private.copy_deck_language_ok(m.language));
  if v_bad > 0 then
    raise exception 'every entry names a text and either a market language and a section, or neither'
      using errcode = '22023';
  end if;
  if cardinality(v_in) <> v_read.text_count
     or (select count(distinct m.text_id) from unnest(v_in) m
         join app.copy_deck_texts t on t.id = m.text_id and t.read_id = v_read.id) <> v_read.text_count then
    raise exception 'the mapping must name every text of this copy deck exactly once' using errcode = '22023';
  end if;

  select coalesce(array_agg(distinct m.language order by m.language) filter (where m.language is not null), '{}'),
         count(*) filter (where m.language is distinct from t.language or m.section is distinct from t.section)
    into v_langs, v_corrected
    from unnest(v_in) m join app.copy_deck_texts t on t.id = m.text_id;
  insert into app.copy_deck_confirmations (id, workspace_id, product_id, copy_deck_id, read_id, languages, corrected,
                                           confirmed_by)
  values (v_id, v_deck.workspace_id, v_deck.product_id, v_deck.id, v_read.id, v_langs, v_corrected,
          private.person_id());
  insert into app.copy_deck_mappings (workspace_id, product_id, copy_deck_id, confirmation_id, text_id, language,
                                      section, corrected)
  select v_deck.workspace_id, v_deck.product_id, v_deck.id, v_id, m.text_id, m.language, m.section,
         (m.language is distinct from t.language or m.section is distinct from t.section)
  from unnest(v_in) m join app.copy_deck_texts t on t.id = m.text_id
  order by t.ordinal;
  perform private.write_audit(v_deck.workspace_id, 'copy_deck.confirmed', 'copy_deck', v_deck.id::text, null,
                              jsonb_build_object('confirmation_id', v_id, 'languages', v_langs,
                                                 'texts', v_read.text_count, 'corrected', v_corrected));
  -- T-309: compare it with what is printed, from the latest finished run of its artwork version.
  select r.id into v_run from app.extraction_runs r
   where r.artwork_version_id = v_deck.artwork_version_id and r.status in ('succeeded','partial','failed')
   order by r.created_at desc, r.id desc limit 1;
  if v_run is not null then
    perform private.enqueue_copy_deck_compare(v_deck.workspace_id, v_deck.artwork_version_id, v_deck.id, v_id, v_run);
  end if;
  return v_id;
end $fn$;
revoke all on function app.confirm_copy_deck(uuid, jsonb) from public, anon;
grant execute on function app.confirm_copy_deck(uuid, jsonb) to authenticated, service_role;
