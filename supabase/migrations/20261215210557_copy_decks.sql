-- T-308 · Copy deck upload and confirmation (#194 build order 2; answers on #584, 15 Dec 2026): the database slice.
-- A customer uploads their own copy deck (.docx, .xlsx or PDF) for an artwork version; the worker reads its texts
-- and the model only maps each text to a language and a section (never judges, never writes); a text it cannot place
-- is unplaced, never guessed; a person confirms or corrects the mapping, and only a confirmed mapping is ever used
-- (T-309 compares; nothing here does). Additive (expand only). Tests: supabase/tests/app/99_copy_decks.test.sql.
--
-- app.copy_decks            one upload; a new upload for the same artwork version supersedes the current one
--                           (Q5: a new insert-only row naming the deck it replaces; the old row stays as history)
-- app.copy_deck_reads       the outcome of reading a deck, one per deck: read with its counts, or failed with a reason (Q4)
-- app.copy_deck_texts       each text read, where it sits in the file, and the language and section the model gave, or
--                           unplaced with the reason (abstained, low confidence, outside the lists, not answered)
-- app.copy_deck_confirmations, app.copy_deck_mappings
--                           the confirmation by a person: one mapping row per text, the only confirmed source
-- app.register_copy_deck(p_artwork_version, p_storage_path, p_sha256, p_file_name, p_mime)   editor; queues the read
-- app.confirm_copy_deck(p_copy_deck, p_mappings)                                              editor; once per deck
--
-- All five tables are insert-only (BE-05): a correction is a new upload or a new confirmation of a new deck, never an
-- edit. Each carries workspace_id and product_id, is read by private.can_see_product, and is written only by the RPCs
-- (security definer) and the worker (service role). Keys between them are composite, so a row can never point into
-- another workspace or product (#8 X1).

-- ─── 0 · Vocabularies ───────────────────────────────────────────────────────────────────────────────────────────
-- Sections (Q1, provisional, docs/03): where a text belongs on a pet-food label. Anything else is unplaced.
create function private.copy_deck_sections() returns text[]
language sql immutable set search_path = '' as $$
  select array['product_name','species_and_use','composition','analytical_constituents','additives',
               'feeding_instructions','claims','net_quantity','operator','batch_and_dates','storage','other']
$$;
-- Languages: the official labelling languages of the markets in ref.jurisdictions (read, never written here).
create function private.copy_deck_language_ok(p_lang text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from ref.jurisdictions j where p_lang = any(j.languages))
$$;
-- Why a read failed: the codes of Q4 on #584. Any model failure (unavailable, refused, unusable output) is
-- model_unavailable: the model gave no usable answer, so nothing was placed.
create function private.copy_deck_read_failures() returns text[]
language sql immutable set search_path = '' as $$
  select array['unsupported_format','too_large','encrypted','no_text','corrupt','too_many_texts','model_unavailable']
$$;
revoke all on function private.copy_deck_sections(), private.copy_deck_language_ok(text),
  private.copy_deck_read_failures() from public, anon;
grant execute on function private.copy_deck_sections(), private.copy_deck_language_ok(text),
  private.copy_deck_read_failures() to authenticated, service_role;

-- The parent key that copy deck rows point at: the artwork version within its workspace and product.
alter table app.artwork_versions
  add constraint artwork_versions_workspace_product_id_key unique (workspace_id, product_id, id);

-- ─── 1 · Tables ─────────────────────────────────────────────────────────────────────────────────────────────────
create table app.copy_decks (
  id                 uuid primary key default gen_random_uuid(),
  workspace_id       uuid not null references app.workspaces(id),
  product_id         uuid not null,
  artwork_version_id uuid not null,
  file_sha256        text not null check (file_sha256 ~ '^[0-9a-f]{64}$'),
  storage_path       text not null,
  file_name          text check (file_name is null or (length(file_name) between 1 and 255 and file_name !~ '[[:cntrl:]]')),
  file_format        text not null check (file_format in ('docx','xlsx','pdf')),
  supersedes         uuid,
  uploaded_by        uuid references app.people(id),
  created_at         timestamptz not null default now(),
  unique (workspace_id, product_id, id),
  unique (workspace_id, product_id, artwork_version_id, id),
  foreign key (workspace_id, product_id) references app.products (workspace_id, id),
  foreign key (workspace_id, product_id, artwork_version_id)
    references app.artwork_versions (workspace_id, product_id, id),
  foreign key (workspace_id, product_id, artwork_version_id, supersedes)
    references app.copy_decks (workspace_id, product_id, artwork_version_id, id),
  check (supersedes is null or supersedes <> id)
);
-- One per artwork version (Q5): one first deck, and each deck superseded at most once, so the chain has one head.
create unique index copy_decks_one_first on app.copy_decks(artwork_version_id) where supersedes is null;
create unique index copy_decks_one_successor on app.copy_decks(supersedes) where supersedes is not null;
create index copy_decks_artwork on app.copy_decks(artwork_version_id, created_at desc);
create index copy_decks_storage_path on app.copy_decks(storage_path);
comment on table app.copy_decks is
  'T-308: a copy deck uploaded for an artwork version; the current one is the deck no other deck supersedes';

create table app.copy_deck_reads (
  id             uuid primary key default gen_random_uuid(),
  workspace_id   uuid not null references app.workspaces(id),
  product_id     uuid not null,
  copy_deck_id   uuid not null,
  status         text not null check (status in ('read','failed')),
  reason_code    text,
  text_count     int  not null default 0 check (text_count between 0 and 2000),
  unplaced_count int  not null default 0 check (unplaced_count >= 0 and unplaced_count <= text_count),
  languages      text[] not null default '{}',
  model_call_ids uuid[] not null default '{}',
  prompt_version text,
  reader_version text not null,
  created_at     timestamptz not null default now(),
  unique (copy_deck_id),
  unique (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, copy_deck_id) references app.copy_decks (workspace_id, product_id, id),
  -- Q4: a read is all or nothing. A failed read names its reason and holds no text; a read one holds 1 to 2,000.
  constraint copy_deck_reads_outcome check (
    (status = 'read' and reason_code is null and text_count >= 1)
    or (status = 'failed' and reason_code = any(private.copy_deck_read_failures()) and text_count = 0
        and languages = '{}'))
);
comment on column app.copy_deck_reads.languages is
  'The languages the model placed at least one text in: "read, N languages" is cardinality(languages)';

create table app.copy_deck_texts (
  id              uuid primary key default gen_random_uuid(),
  workspace_id    uuid not null references app.workspaces(id),
  product_id      uuid not null,
  copy_deck_id    uuid not null,
  read_id         uuid not null,
  ordinal         int  not null check (ordinal between 0 and 1999),
  text            text not null check (length(text) between 1 and 20000),
  location        jsonb not null check (jsonb_typeof(location) = 'object'),
  language        text,
  section         text check (section is null or section = any(private.copy_deck_sections())),
  confidence      numeric check (confidence is null or confidence between 0 and 1),
  unplaced_reason text check (unplaced_reason is null
                              or unplaced_reason in ('abstained','low_confidence','language_not_allowed',
                                                     'section_not_allowed','not_answered')),
  provenance      text not null default 'model_judgement' check (provenance = 'model_judgement'),
  created_at      timestamptz not null default now(),
  unique (read_id, ordinal),
  unique (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, copy_deck_id, read_id)
    references app.copy_deck_reads (workspace_id, product_id, copy_deck_id, id),
  -- Placed means both a language and a section; unplaced means neither, and why. Never half a guess.
  constraint copy_deck_texts_placed_or_unplaced check (
    (language is not null and section is not null and unplaced_reason is null)
    or (language is null and section is null and unplaced_reason is not null)),
  -- Q3 on #584: the model places a text only from confidence 0.7; below it the text is unplaced.
  constraint copy_deck_texts_placed_with_confidence check (language is null or confidence >= 0.7)
);

create table app.copy_deck_confirmations (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references app.workspaces(id),
  product_id   uuid not null,
  copy_deck_id uuid not null,
  read_id      uuid not null,
  languages    text[] not null default '{}',
  corrected    int  not null default 0 check (corrected >= 0),
  confirmed_by uuid not null references app.people(id),
  created_at   timestamptz not null default now(),
  unique (copy_deck_id),                         -- Q5: read-only once confirmed
  unique (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, copy_deck_id, read_id)
    references app.copy_deck_reads (workspace_id, product_id, copy_deck_id, id)
);

create table app.copy_deck_mappings (
  id              uuid primary key default gen_random_uuid(),
  workspace_id    uuid not null references app.workspaces(id),
  product_id      uuid not null,
  copy_deck_id    uuid not null,
  confirmation_id uuid not null,
  text_id         uuid not null,
  language        text,
  section         text check (section is null or section = any(private.copy_deck_sections())),
  corrected       boolean not null,
  created_at      timestamptz not null default now(),
  unique (confirmation_id, text_id),
  foreign key (workspace_id, product_id, copy_deck_id, confirmation_id)
    references app.copy_deck_confirmations (workspace_id, product_id, copy_deck_id, id),
  foreign key (workspace_id, product_id, copy_deck_id, text_id)
    references app.copy_deck_texts (workspace_id, product_id, copy_deck_id, id),
  -- A person places a text in a language and a section, or leaves it out of the copy deck (both null).
  check ((language is null) = (section is null))
);
create index copy_deck_mappings_deck on app.copy_deck_mappings(copy_deck_id, language);

-- ─── 2 · RLS, grants, insert-only ───────────────────────────────────────────────────────────────────────────────
do $$
declare t text;
begin
  foreach t in array array['app.copy_decks','app.copy_deck_reads','app.copy_deck_texts',
                           'app.copy_deck_confirmations','app.copy_deck_mappings'] loop
    execute format('alter table %s enable row level security', t);
    execute format('create policy read_scoped on %s for select to authenticated using (private.can_see_product(product_id))', t);
    execute format('revoke all on %s from public, anon', t);
    execute format('grant select on %s to authenticated', t);
    execute format('grant select on %s to service_role', t);
    execute format('revoke update, delete, truncate on %s from authenticated, service_role, anon', t);
    execute format('create trigger insert_only_row before update or delete on %s for each row execute function private.reject_mutation()', t);
    execute format('create trigger insert_only_truncate before truncate on %s for each statement execute function private.reject_mutation()', t);
  end loop;
end $$;
-- The worker writes reads and their texts; app.register_copy_deck writes decks. A confirmation and its
-- mappings are a person's, written only by app.confirm_copy_deck (security definer), never by the service role.
revoke insert on app.copy_decks, app.copy_deck_confirmations, app.copy_deck_mappings from service_role;
grant insert on app.copy_deck_reads, app.copy_deck_texts to service_role;

-- ─── 3 · Guards ─────────────────────────────────────────────────────────────────────────────────────────────────
-- The language of a text is an official language of a market; the counts on a read are those of its texts, checked at commit
-- so the worker writes the read and its texts in one transaction and nothing else can add to it.
create function private.copy_deck_text_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.language is not null and not private.copy_deck_language_ok(new.language) then
    raise exception 'language % is not a labelling language of any market', new.language using errcode = '23514';
  end if;
  if exists (select 1 from app.copy_deck_reads r where r.id = new.read_id and r.status <> 'read') then
    raise exception 'a failed read holds no text' using errcode = '23514';
  end if;
  if exists (select 1 from app.copy_deck_confirmations c where c.read_id = new.read_id) then
    raise exception 'a confirmed copy deck is read-only' using errcode = '23514';
  end if;
  return new;
end $$;
create trigger copy_deck_text_guard before insert on app.copy_deck_texts
  for each row execute function private.copy_deck_text_guard();

-- Checked at commit after every insert of a read or of a text, so a text added to a read in a later transaction makes
-- its counts disagree and is refused: a committed read is closed.
create function private.copy_deck_check_read(p_read uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare v_r app.copy_deck_reads; v_n int; v_unplaced int; v_langs text[];
begin
  select * into v_r from app.copy_deck_reads r where r.id = p_read;
  select count(*)::int, count(*) filter (where t.language is null)::int,
         coalesce(array_agg(distinct t.language order by t.language) filter (where t.language is not null), '{}')
    into v_n, v_unplaced, v_langs
    from app.copy_deck_texts t where t.read_id = p_read;
  if v_n <> v_r.text_count or v_unplaced <> v_r.unplaced_count
     or v_langs <> (select coalesce(array_agg(l order by l), '{}') from (select distinct unnest(v_r.languages) l) x)
     or cardinality(v_langs) <> cardinality(v_r.languages) then
    raise exception 'copy deck read % counts % texts, % unplaced, languages %; its texts are %, %, %',
      p_read, v_r.text_count, v_r.unplaced_count, v_r.languages, v_n, v_unplaced, v_langs using errcode = '23514';
  end if;
end $$;
create function private.copy_deck_read_counts() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if tg_table_name = 'copy_deck_reads' then
    perform private.copy_deck_check_read(new.id);
  else
    perform private.copy_deck_check_read(new.read_id);
  end if;
  return null;
end $$;
create constraint trigger copy_deck_read_counts after insert on app.copy_deck_reads
  deferrable initially deferred for each row execute function private.copy_deck_read_counts();
create constraint trigger copy_deck_read_counts after insert on app.copy_deck_texts
  deferrable initially deferred for each row execute function private.copy_deck_read_counts();

-- A confirmation maps every text of its read exactly once, in languages the markets use; checked at commit.
create function private.copy_deck_mapping_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.language is not null and not private.copy_deck_language_ok(new.language) then
    raise exception 'language % is not a labelling language of any market', new.language using errcode = '23514';
  end if;
  if not exists (select 1 from app.copy_deck_texts t join app.copy_deck_confirmations c on c.read_id = t.read_id
                 where t.id = new.text_id and c.id = new.confirmation_id) then
    raise exception 'a mapping names a text of the read it confirms' using errcode = '23514';
  end if;
  return new;
end $$;
create trigger copy_deck_mapping_guard before insert on app.copy_deck_mappings
  for each row execute function private.copy_deck_mapping_guard();

-- Likewise after every insert of a confirmation or a mapping: a committed confirmation is closed.
create function private.copy_deck_confirmation_complete() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_c app.copy_deck_confirmations; v_texts int; v_maps int; v_distinct int; v_langs text[]; v_id uuid;
begin
  if tg_table_name = 'copy_deck_confirmations' then v_id := new.id; else v_id := new.confirmation_id; end if;
  select * into v_c from app.copy_deck_confirmations c where c.id = v_id;
  select r.text_count into v_texts from app.copy_deck_reads r where r.id = v_c.read_id;
  select count(*)::int, count(distinct m.text_id)::int,
         coalesce(array_agg(distinct m.language order by m.language) filter (where m.language is not null), '{}')
    into v_maps, v_distinct, v_langs from app.copy_deck_mappings m where m.confirmation_id = v_c.id;
  if v_maps <> v_texts or v_distinct <> v_texts or v_langs <> v_c.languages
     or v_c.corrected <> (select count(*) from app.copy_deck_mappings m where m.confirmation_id = v_c.id and m.corrected) then
    raise exception 'confirmation % maps % of % texts', v_c.id, v_maps, v_texts using errcode = '23514';
  end if;
  return null;
end $$;
create constraint trigger copy_deck_confirmation_complete after insert on app.copy_deck_confirmations
  deferrable initially deferred for each row execute function private.copy_deck_confirmation_complete();
create constraint trigger copy_deck_confirmation_complete after insert on app.copy_deck_mappings
  deferrable initially deferred for each row execute function private.copy_deck_confirmation_complete();

revoke all on function private.copy_deck_check_read(uuid) from public, anon, authenticated;
revoke all on function private.copy_deck_text_guard(), private.copy_deck_read_counts(),
  private.copy_deck_mapping_guard(), private.copy_deck_confirmation_complete() from public, anon, authenticated;

-- For T-309 and the screen: a deck is current while no newer upload supersedes it. Only the current deck of an
-- artwork version, once confirmed, is that version's copy deck; an older confirmation stays as history.
create function private.copy_deck_is_current(p_deck uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from app.copy_decks c where c.id = p_deck)
     and not exists (select 1 from app.copy_decks n where n.supersedes = p_deck)
$$;
revoke all on function private.copy_deck_is_current(uuid) from public, anon;
grant execute on function private.copy_deck_is_current(uuid) to authenticated, service_role;

-- ─── 4 · Storage ────────────────────────────────────────────────────────────────────────────────────────────────
-- Bucket copy_decks (Q4: 25 MiB; PDF, DOCX, XLSX), private. Uploads to <workspace>/<product>/... by an editor of the
-- product (private.can_upload_artwork, the artwork rule); reads only through a registered deck the reader can see.
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values
      ('copy_decks', 'copy_decks', false, 26214400,
       array['application/pdf',
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'])
    on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit,
                                   allowed_mime_types = excluded.allowed_mime_types;
  end if;
end $$;

create or replace function private.can_read_object(p_bucket text, p_name text) returns boolean
language sql stable security definer set search_path = '' as $$
  select case p_bucket
    when 'artwork' then exists (
      select 1 from app.artwork_versions av
      where av.storage_path in (p_name, 'artwork/' || p_name)
        and split_part(p_name, '/', 1) = av.workspace_id::text
        and private.can_see_product(av.product_id))
    when 'reports' then exists (
      select 1 from app.reports r
      where r.pdf_path in (p_name, 'reports/' || p_name)
        and split_part(p_name, '/', 1) = r.workspace_id::text
        and private.can_see_product(r.product_id)
        and (r.node_id is null or private.node_in_scope(r.workspace_id, r.node_id)))
    when 'documents' then exists (
      select 1 from app.supplier_documents d
      where d.storage_path in (p_name, 'documents/' || p_name)
        and split_part(p_name, '/', 1) = d.workspace_id::text
        and case when d.product_id is null then private.is_member(d.workspace_id)
                 else private.can_see_product(d.product_id) end)
    when 'copy_decks' then exists (
      select 1 from app.copy_decks c
      where c.storage_path = p_name
        and split_part(p_name, '/', 1) = c.workspace_id::text
        and private.can_see_product(c.product_id))
    else false end
$$;

do $$
begin
  if to_regclass('storage.objects') is not null then
    execute 'drop policy if exists read_by_record on storage.objects';
    execute $p$create policy read_by_record on storage.objects for select to authenticated
      using (bucket_id in ('artwork','documents','reports','copy_decks') and private.can_read_object(bucket_id, name))$p$;
    execute 'drop policy if exists member_upload_copy_deck on storage.objects';
    execute $p$create policy member_upload_copy_deck on storage.objects for insert to authenticated
      with check (bucket_id = 'copy_decks' and private.can_upload_artwork(name))$p$;
  end if;
end $$;

-- ─── 5 · Job kind copy_deck (expand) ──────────────────────────────────────────────────────────────────────────
alter table app.jobs drop constraint jobs_kind_check;
alter table app.jobs add constraint jobs_kind_check
  check (kind in ('extract','check','recheck','bulk_recheck','report','export','notify','session_revoke','diff_fanout',
                  'billing_sync','billing_reconcile','recipe_overage','dunning','scan','expiry_reminders',
                  'envelope','rate_purge','registration_refresh','copy_deck')) not valid;
alter table app.jobs validate constraint jobs_kind_check;
do $$
begin
  if to_regnamespace('pgmq') is not null then
    perform pgmq.create('copy_deck');
  end if;
end $$;
-- Each upload is a model call: limited like the extraction that follows an artwork upload (T-1103).
insert into private.rate_limits (kind, per_person, per_workspace) values ('copy_deck', 300, 1500)
on conflict (kind) do nothing;

-- ─── 6 · app.register_copy_deck ─────────────────────────────────────────────────────────────────────────────────
-- An editor of the product registers the file the browser stored at <ws>/<product>/<artwork_version>/<sha256>.<ext>
-- in the copy_decks bucket, with the extension of the declared MIME type (docx, xlsx, pdf; 22023 otherwise). The same
-- file as the current deck returns it (unless its read or its job failed); any other file becomes the current deck, superseding the previous one, and
-- queues its read (job copy_deck, ids only). Returns the deck id.
create function app.register_copy_deck(p_artwork_version uuid, p_storage_path text, p_sha256 text,
                                       p_file_name text default null, p_mime text default null)
returns uuid language plpgsql security definer set search_path = '' as $fn$
declare v_av app.artwork_versions; v_prefix text; v_file text; v_ext text; v_current app.copy_decks; v_id uuid;
begin
  select * into v_av from app.artwork_versions av where av.id = p_artwork_version;
  if v_av.id is null or not private.can_edit_product(v_av.product_id) then
    raise exception 'not permitted' using errcode = '42501';
  end if;

  v_prefix := v_av.workspace_id::text || '/' || v_av.product_id::text || '/' || v_av.id::text || '/';
  if p_storage_path is null or left(p_storage_path, length(v_prefix)) <> v_prefix then
    raise exception 'the copy deck path must be <workspace_id>/<product_id>/<artwork_version_id>/<sha256>.<ext>'
      using errcode = '22023';
  end if;
  v_file := substr(p_storage_path, length(v_prefix) + 1);
  if p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$' or v_file !~ '^[0-9a-f]{64}\.[a-z]+$'
     or split_part(v_file, '.', 2) not in ('docx', 'xlsx', 'pdf') or split_part(v_file, '.', 1) <> p_sha256 then
    raise exception 'the copy deck must be named by its sha256, as <sha256>.docx, .xlsx or .pdf' using errcode = '22023';
  end if;
  v_ext := split_part(v_file, '.', 2);
  if p_mime is distinct from (case v_ext
       when 'pdf' then 'application/pdf'
       when 'docx' then 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
       when 'xlsx' then 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' end) then
    raise exception 'the copy deck''s MIME type must match its extension (docx, xlsx, pdf)' using errcode = '22023';
  end if;
  if p_file_name is not null and (length(p_file_name) not between 1 and 255 or p_file_name ~ '[[:cntrl:]]') then
    raise exception 'the file name must be 1 to 255 printable characters' using errcode = '22023';
  end if;

  -- One current deck per artwork version: registrations for one artwork version take turns.
  perform 1 from app.artwork_versions av where av.id = v_av.id for update;
  select c.* into v_current from app.copy_decks c
  where c.artwork_version_id = v_av.id
    and not exists (select 1 from app.copy_decks n where n.supersedes = c.id);
  -- The same file is the same deck, unless it can no longer be read: its read failed, or its job failed with no read
  -- (the file was missing from storage or did not match its hash). Then uploading it again reads it again, as a new
  -- deck, so no upload is ever stuck (docs/18).
  if v_current.id is not null and v_current.file_sha256 = p_sha256
     and not exists (select 1 from app.copy_deck_reads r where r.copy_deck_id = v_current.id and r.status = 'failed')
     and not (not exists (select 1 from app.copy_deck_reads r where r.copy_deck_id = v_current.id)
              and exists (select 1 from app.jobs j where j.idempotency_key = 'copy_deck:' || v_current.id::text
                            and j.status = 'failed')) then
    return v_current.id;
  end if;

  insert into app.copy_decks (workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_name,
                              file_format, supersedes, uploaded_by)
  values (v_av.workspace_id, v_av.product_id, v_av.id, p_sha256, p_storage_path, p_file_name, v_ext, v_current.id,
          private.person_id())
  returning id into v_id;
  perform private.enqueue('copy_deck', v_av.workspace_id, 'copy_deck:' || v_id::text,
                          jsonb_build_object('artwork_version_id', v_av.id, 'copy_deck_id', v_id));
  perform private.write_audit(v_av.workspace_id, 'copy_deck.registered', 'copy_deck', v_id::text, null,
                              jsonb_build_object('artwork_version_id', v_av.id, 'sha256', p_sha256,
                                                 'format', v_ext, 'supersedes', v_current.id));
  return v_id;
end $fn$;
revoke all on function app.register_copy_deck(uuid, text, text, text, text) from public, anon;
grant execute on function app.register_copy_deck(uuid, text, text, text, text) to authenticated, service_role;

-- ─── 7 · app.confirm_copy_deck ──────────────────────────────────────────────────────────────────────────────────
-- An editor confirms the mapping of the current deck once it was read (P0055 superseded, P0056 not read or the read
-- failed, P0057 already confirmed). p_mappings is a JSON array with one object per text of the read, exactly once:
-- {"text_id": uuid, "language": code | null, "section": one of the sections | null}, both null for a text the person
-- leaves out; 22023 otherwise. A row differing from the placement by the model counts as corrected. Returns the
-- confirmation id.
create type private.copy_deck_mapping_in as (text_id uuid, language text, section text);

create function app.confirm_copy_deck(p_copy_deck uuid, p_mappings jsonb) returns uuid
language plpgsql security definer set search_path = '' as $fn$
declare v_deck app.copy_decks; v_read app.copy_deck_reads; v_id uuid := gen_random_uuid(); v_bad int;
        v_langs text[]; v_corrected int; v_in private.copy_deck_mapping_in[];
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
  return v_id;
end $fn$;
revoke all on function app.confirm_copy_deck(uuid, jsonb) from public, anon;
grant execute on function app.confirm_copy_deck(uuid, jsonb) to authenticated, service_role;
