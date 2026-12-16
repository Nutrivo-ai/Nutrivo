-- T-308 · Copy deck upload and confirmation (#194 build order 2; answers on #584): app.register_copy_deck, the read
-- the worker writes, app.confirm_copy_deck, RLS and insert-only. A text the model cannot place is unplaced, never half
-- placed; a read is all or nothing; only a confirmed mapping exists as one, once per deck, by an editor.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(74);
set local client_min_messages = warning;

-- ─── A: Alice (admin), Carl (editor), Vera (viewer), Sid (editor scoped to family A2). B: Bob (admin). ──────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8308-0000000000a1','alice@a.test'), ('00000000-0000-4000-8308-0000000000c1','carl@a.test'),
  ('00000000-0000-4000-8308-0000000000f1','vera@a.test'),  ('00000000-0000-4000-8308-0000000000e1','sid@a.test'),
  ('00000000-0000-4000-8308-0000000000b1','bob@b.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8308-%';
insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8308-00000000000a','Workspace A'), ('20000000-0000-4000-8308-00000000000b','Workspace B');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8308-00000000000a','20000000-0000-4000-8308-00000000000a','Family A'),
  ('30000000-0000-4000-8308-0000000000a2','20000000-0000-4000-8308-00000000000a','Family A2'),
  ('30000000-0000-4000-8308-00000000000b','20000000-0000-4000-8308-00000000000b','Family B');
insert into app.memberships (workspace_id, person_id, role, scope_family_ids) values
  ('20000000-0000-4000-8308-00000000000a','10000000-0000-4000-8308-0000000000a1','admin',null),
  ('20000000-0000-4000-8308-00000000000a','10000000-0000-4000-8308-0000000000c1','editor',null),
  ('20000000-0000-4000-8308-00000000000a','10000000-0000-4000-8308-0000000000f1','viewer',null),
  ('20000000-0000-4000-8308-00000000000a','10000000-0000-4000-8308-0000000000e1','editor','{30000000-0000-4000-8308-0000000000a2}'),
  ('20000000-0000-4000-8308-00000000000b','10000000-0000-4000-8308-0000000000b1','admin',null);
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8308-00000000000a','20000000-0000-4000-8308-00000000000a','30000000-0000-4000-8308-00000000000a','Salmon & Rice Adult'),
  ('40000000-0000-4000-8308-00000000000b','20000000-0000-4000-8308-00000000000b','30000000-0000-4000-8308-00000000000b','Product B');
insert into app.artwork_versions (id, workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork) values
  ('50000000-0000-4000-8308-00000000000a','20000000-0000-4000-8308-00000000000a','40000000-0000-4000-8308-00000000000a',
   1, repeat('a', 64), '20000000-0000-4000-8308-00000000000a/40000000-0000-4000-8308-00000000000a/' || repeat('a', 64) || '.pdf', true),
  ('50000000-0000-4000-8308-00000000000b','20000000-0000-4000-8308-00000000000b','40000000-0000-4000-8308-00000000000b',
   1, repeat('b', 64), '20000000-0000-4000-8308-00000000000b/40000000-0000-4000-8308-00000000000b/' || repeat('b', 64) || '.pdf', true);

create temp table t (name text primary key, v jsonb);
grant all on t to authenticated, service_role;
create function pg_temp.as_user(p_uid text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p_uid, 'role', 'authenticated')::text, true)
$$;
create function pg_temp.as_service() returns void language sql as $$
  select set_config('request.jwt.claims', '{"role":"service_role"}', true)
$$;
create function pg_temp.id(p_name text) returns uuid language sql as $$ select (v #>> '{}')::uuid from t where name = p_name $$;
-- The path the web stores a deck at, in the copy_decks bucket: <ws>/<product>/<artwork_version>/<sha256>.<ext>.
create function pg_temp.path(p_sha text, p_ext text) returns text language sql as $$
  select '20000000-0000-4000-8308-00000000000a/40000000-0000-4000-8308-00000000000a/50000000-0000-4000-8308-00000000000a/'
         || p_sha || '.' || p_ext
$$;
create function pg_temp.docx() returns text language sql as $$
  select 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' $$;
grant execute on all functions in schema pg_temp to service_role, authenticated;

-- ─── Shape, grants, RLS ───────────────────────────────────────────────────────────────────────────────────────────
select is((select count(*)::int from pg_class c
           where c.oid in ('app.copy_decks'::regclass, 'app.copy_deck_reads'::regclass, 'app.copy_deck_texts'::regclass,
                           'app.copy_deck_confirmations'::regclass, 'app.copy_deck_mappings'::regclass)
             and c.relrowsecurity), 5, '[T-308] RLS is on for every copy deck table');
select ok(not exists (
            select 1 from unnest(array['app.copy_decks','app.copy_deck_reads','app.copy_deck_texts',
                                       'app.copy_deck_confirmations','app.copy_deck_mappings']) tb,
                          unnest(array['insert','update','delete','truncate']) pr
            where has_table_privilege('authenticated', tb, pr))
          and not exists (
            select 1 from unnest(array['app.copy_decks','app.copy_deck_reads','app.copy_deck_texts',
                                       'app.copy_deck_confirmations','app.copy_deck_mappings']) tb
            where has_table_privilege('anon', tb, 'select') or not has_table_privilege('authenticated', tb, 'select')),
          '[T-308] members read the copy deck tables and never write them; anon reaches none');
select ok(not exists (
            select 1 from unnest(array['app.copy_decks','app.copy_deck_reads','app.copy_deck_texts',
                                       'app.copy_deck_confirmations','app.copy_deck_mappings']) tb,
                          unnest(array['update','delete','truncate']) pr
            where has_table_privilege('service_role', tb, pr))
          and (select count(*) from pg_trigger where tgname in ('insert_only_row','insert_only_truncate')
                 and tgrelid in ('app.copy_decks'::regclass, 'app.copy_deck_reads'::regclass,
                                 'app.copy_deck_texts'::regclass, 'app.copy_deck_confirmations'::regclass,
                                 'app.copy_deck_mappings'::regclass)) = 10,
          '[T-308] every copy deck table is insert-only (BE-05): revoked and triggered');
select ok(has_table_privilege('service_role', 'app.copy_deck_reads', 'insert')
          and has_table_privilege('service_role', 'app.copy_deck_texts', 'insert')
          and not has_table_privilege('service_role', 'app.copy_decks', 'insert')
          and not has_table_privilege('service_role', 'app.copy_deck_confirmations', 'insert')
          and not has_table_privilege('service_role', 'app.copy_deck_mappings', 'insert'),
          '[T-308] the worker writes reads and texts only; a confirmation is written only by a person through the RPC');
select ok(has_function_privilege('authenticated', 'app.register_copy_deck(uuid,text,text,text,text)', 'execute')
          and has_function_privilege('authenticated', 'app.confirm_copy_deck(uuid,jsonb)', 'execute')
          and not has_function_privilege('anon', 'app.register_copy_deck(uuid,text,text,text,text)', 'execute')
          and not has_function_privilege('anon', 'app.confirm_copy_deck(uuid,jsonb)', 'execute')
          and not has_function_privilege('authenticated', 'private.copy_deck_read_counts()', 'execute'),
          '[T-308] register_copy_deck and confirm_copy_deck are for signed-in members, never anon');
select ok(exists (select 1 from private.rate_limits where kind = 'copy_deck'),
          '[T-308] a copy deck read is rate limited like an extraction');

-- ─── Register ─────────────────────────────────────────────────────────────────────────────────────────────────────
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000f1');   -- Vera, viewer
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, 'deck.docx', %L)$$,
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), pg_temp.docx()),
                 '42501', null, '[T-308] a viewer cannot upload a copy deck');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000b1');   -- Bob, another workspace
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, 'deck.docx', %L)$$,
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), pg_temp.docx()),
                 '42501', null, '[T-308] another workspace cannot upload a copy deck to this artwork');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000e1');   -- Sid, editor of family A2 only
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, 'deck.docx', %L)$$,
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), pg_temp.docx()),
                 '42501', null, '[T-308] an editor outside the product family cannot upload a copy deck');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');   -- Carl, editor
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, null, %L)$$,
                        '20000000-0000-4000-8308-00000000000a/40000000-0000-4000-8308-00000000000a/' || repeat('1', 64) || '.docx',
                        repeat('1', 64), pg_temp.docx()),
                 '22023', null, '[T-308] a deck is stored in its artwork version folder');
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, null, %L)$$,
                        pg_temp.path(repeat('2', 64), 'docx'), repeat('1', 64), pg_temp.docx()),
                 '22023', null, '[T-308] a deck is named by its own sha256');
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, null, %L)$$,
                        pg_temp.path(repeat('1', 64), 'doc'), repeat('1', 64), 'application/msword'),
                 '22023', null, '[T-308] only .docx, .xlsx and PDF are accepted');
select throws_ok(format($$select app.register_copy_deck('50000000-0000-4000-8308-00000000000a', %L, %L, null, %L)$$,
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), 'application/pdf'),
                 '22023', null, '[T-308] the MIME type matches the extension');
insert into t values ('deck1', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), 'Deck FR-DE.docx', pg_temp.docx())));
select is(app.register_copy_deck('50000000-0000-4000-8308-00000000000a', pg_temp.path(repeat('1', 64), 'docx'),
                                 repeat('1', 64), 'Deck FR-DE.docx', pg_temp.docx()),
          pg_temp.id('deck1'), '[T-308] the same file again is the same copy deck');
reset role;

select is((select row(c.file_format, c.supersedes is null, c.uploaded_by)::text from app.copy_decks c where c.id = pg_temp.id('deck1')),
          row('docx', true, '10000000-0000-4000-8308-0000000000c1'::uuid)::text,
          '[T-308] the first copy deck of an artwork version supersedes nothing and names its uploader');
select is((select count(*)::int from app.jobs j where j.kind = 'copy_deck' and j.idempotency_key = 'copy_deck:' || pg_temp.id('deck1')),
          1, '[T-308] registering queues one read job, once');
select is((select (j.payload - 'request_id') from app.jobs j where j.idempotency_key = 'copy_deck:' || pg_temp.id('deck1')),
          jsonb_build_object('artwork_version_id', '50000000-0000-4000-8308-00000000000a', 'copy_deck_id', pg_temp.id('deck1')),
          '[T-308] the job payload holds ids only');
select is((select j.product_id from app.jobs j where j.idempotency_key = 'copy_deck:' || pg_temp.id('deck1')),
          '40000000-0000-4000-8308-00000000000a'::uuid, '[T-308] the read job is scoped to its product (T-409)');
select is((select count(*)::int from app.audit_events where kind = 'copy_deck.registered' and object_id = pg_temp.id('deck1')::text),
          1, '[T-308] the upload is audited');

-- ─── The read (the worker, service role) ──────────────────────────────────────────────────────────────────────────
set local role service_role;
select pg_temp.as_service();
select throws_ok(format($$insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, reason_code, reader_version)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, 'failed', 'too_hard', 'r1')$$,
                        pg_temp.id('deck1')),
                 '23514', null, '[T-308] a failed read names one of the listed reasons');
select throws_ok(format($$insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, reason_code, text_count, reader_version)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, 'failed', 'no_text', 3, 'r1')$$,
                        pg_temp.id('deck1')),
                 '23514', null, '[T-308] a failed read holds no text (no partial reads)');
select throws_ok(format($$insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, reader_version)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, 'read', 2001, 'r1')$$,
                        pg_temp.id('deck1')),
                 '23514', null, '[T-308] a read holds at most 2,000 texts');
select throws_ok(format($$insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, reader_version)
                          values ('20000000-0000-4000-8308-00000000000b', '40000000-0000-4000-8308-00000000000a', %L, 'read', 1, 'r1')$$,
                        pg_temp.id('deck1')),
                 '23503', null, '[T-308] a read belongs to its deck''s workspace and product (composite key)');
-- The counts are checked at commit; SET CONSTRAINTS IMMEDIATE checks them at once, inside throws_ok's savepoint.
create function pg_temp.read_without_texts(p_deck uuid) returns void language plpgsql as $$
begin
  insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, languages, reader_version)
  values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', p_deck, 'read', 2, '{fr}', 'r1');
  set constraints all immediate;
end $$;
grant execute on function pg_temp.read_without_texts(uuid) to service_role;
select throws_ok(format($$select pg_temp.read_without_texts(%L)$$, pg_temp.id('deck1')),
                 '23514', null, '[T-308] a read counts exactly the texts written with it');
set constraints all deferred;

with r as (
  insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, unplaced_count, languages,
                                   reader_version, prompt_version)
  values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck1'), 'read', 4, 1,
          '{de,fr}', 'copydeck.r1', 'copy_deck_mapping.v1')
  returning id)
insert into t select 'read1', to_jsonb(id) from r;
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}', 'xx', 'claims', 0.9)$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '23514', null, '[T-308] a text is placed only in a labelling language of a market');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}', 'fr', null, 0.9)$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '23514', null, '[T-308] a text is placed in a language and a section, never half placed');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}', 'fr', 'slogans', 0.9)$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '23514', null, '[T-308] a section is one of the listed sections');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}')$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '23514', null, '[T-308] an unplaced text says why it is unplaced');
insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language,
                                 section, confidence, unplaced_reason) values
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck1'), pg_temp.id('read1'),
   0, 'Aliment complet pour chats adultes', '{"kind":"paragraph","index":0}', 'fr', 'species_and_use', 0.95, null),
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck1'), pg_temp.id('read1'),
   1, 'Saumon (26 %), riz', '{"kind":"paragraph","index":1}', 'fr', 'composition', 0.9, null),
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck1'), pg_temp.id('read1'),
   2, 'Alleinfuttermittel für ausgewachsene Katzen', '{"kind":"paragraph","index":2}', 'de', 'species_and_use', 0.93, null),
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck1'), pg_temp.id('read1'),
   3, 'v2 FINAL', '{"kind":"paragraph","index":3}', null, null, 0.2, 'low_confidence');
select lives_ok('set constraints all immediate', '[T-308] a read with its texts commits');
set constraints all deferred;
create function pg_temp.late_text(p_deck uuid, p_read uuid) returns void language plpgsql as $$
begin
  insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, unplaced_reason)
  values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', p_deck, p_read, 7, 'Hidden', '{}', 'abstained');
  set constraints all immediate;
end $$;
grant execute on function pg_temp.late_text(uuid, uuid) to service_role;
select throws_ok(format($$select pg_temp.late_text(%L, %L)$$, pg_temp.id('deck1'), pg_temp.id('read1')), '23514', null,
                 '[T-308] no text is added to a read once it is written: its counts close it');
set constraints all deferred;
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language, section, confidence)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}', 'fr', 'claims', 0.69)$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '23514', null, '[T-308] a text placed below confidence 0.7 is refused: it must be unplaced');
select throws_ok(format($$insert into app.copy_deck_confirmations (workspace_id, product_id, copy_deck_id, read_id, confirmed_by)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L,
                                  '10000000-0000-4000-8308-0000000000c1')$$, pg_temp.id('deck1'), pg_temp.id('read1')),
                 '42501', null, '[T-308] the worker cannot write a confirmation in a person''s name');
insert into t select name, to_jsonb(id) from (values
  ('t0', (select id from app.copy_deck_texts where read_id = pg_temp.id('read1') and ordinal = 0)),
  ('t1', (select id from app.copy_deck_texts where read_id = pg_temp.id('read1') and ordinal = 1)),
  ('t2', (select id from app.copy_deck_texts where read_id = pg_temp.id('read1') and ordinal = 2)),
  ('t3', (select id from app.copy_deck_texts where read_id = pg_temp.id('read1') and ordinal = 3))) x(name, id);
select throws_ok($$update app.copy_deck_texts set language = 'de' where ordinal = 0$$, '42501', null,
                 '[T-308] the worker cannot edit a text it read (insert-only)');
reset role;
select throws_ok($$update app.copy_deck_texts set language = 'de' where ordinal = 0$$, 'P0005', null,
                 '[T-308] nobody edits a text that was read (insert-only trigger)');
select throws_ok($$delete from app.copy_decks$$, 'P0005', null, '[T-308] nobody deletes a copy deck (insert-only trigger)');

-- ─── Who reads it ─────────────────────────────────────────────────────────────────────────────────────────────────
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000f1');   -- Vera, viewer
select is((select count(*)::int from app.copy_deck_texts), 4, '[T-308] a viewer of the product reads the mapping');
select is((select cardinality(languages) from app.copy_deck_reads where id = pg_temp.id('read1')), 2,
          '[T-308] the read status gives the number of languages read ("read, 2 languages")');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, unplaced_reason)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 9, 'Xyz', '{}', 'abstained')$$,
                        pg_temp.id('deck1'), pg_temp.id('read1')),
                 '42501', null, '[T-308] a member cannot write a text');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000b1');   -- Bob
select is((select count(*)::int from app.copy_decks) + (select count(*)::int from app.copy_deck_reads)
          + (select count(*)::int from app.copy_deck_texts), 0, '[T-308] another workspace reads no copy deck, read or text');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000e1');   -- Sid
select is((select count(*)::int from app.copy_decks) + (select count(*)::int from app.copy_deck_texts), 0,
          '[T-308] a member outside the product family reads no copy deck');
reset role;
select ok(private.can_read_object('copy_decks', pg_temp.path(repeat('1', 64), 'docx')) is false,
          '[T-308] a member outside the product family cannot read the copy deck file');
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000f1');
select ok(private.can_read_object('copy_decks', pg_temp.path(repeat('1', 64), 'docx'))
          and not private.can_read_object('copy_decks', pg_temp.path(repeat('9', 64), 'docx')),
          '[T-308] a viewer reads a registered copy deck file and no unregistered one');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000b1');
select ok(not private.can_read_object('copy_decks', pg_temp.path(repeat('1', 64), 'docx')),
          '[T-308] another workspace cannot read the copy deck file');

-- ─── Confirm ──────────────────────────────────────────────────────────────────────────────────────────────────────
create function pg_temp.mapping(p_t3_lang text default null, p_t3_section text default null) returns jsonb language sql as $$
  select jsonb_build_array(
    jsonb_build_object('text_id', pg_temp.id('t0'), 'language', 'fr', 'section', 'species_and_use'),
    jsonb_build_object('text_id', pg_temp.id('t1'), 'language', 'fr', 'section', 'composition'),
    jsonb_build_object('text_id', pg_temp.id('t2'), 'language', 'de', 'section', 'claims'),
    jsonb_build_object('text_id', pg_temp.id('t3'), 'language', p_t3_lang, 'section', p_t3_section))
$$;
grant execute on function pg_temp.mapping(text, text) to authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000f1');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping())$$, pg_temp.id('deck1')), '42501', null,
                 '[T-308] a viewer cannot confirm a mapping');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000b1');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping())$$, pg_temp.id('deck1')), '42501', null,
                 '[T-308] another workspace cannot confirm a mapping');
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');   -- Carl
select throws_ok(format($$select app.confirm_copy_deck(%L, '{"text_id": 1}')$$, pg_temp.id('deck1')), '22023', null,
                 '[T-308] the mapping is an array');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping() - 3)$$, pg_temp.id('deck1')), '22023', null,
                 '[T-308] the mapping names every text');
select throws_ok(format($$select app.confirm_copy_deck(%L, (pg_temp.mapping() - 3) || (pg_temp.mapping() -> 0))$$, pg_temp.id('deck1')),
                 '22023', null, '[T-308] the mapping names each text once');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping('fr', null))$$, pg_temp.id('deck1')), '22023', null,
                 '[T-308] a person places a text in a language and a section, or neither');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping('fr', 'slogans'))$$, pg_temp.id('deck1')), '22023', null,
                 '[T-308] a person places a text only in a listed section');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping('xx', 'claims'))$$, pg_temp.id('deck1')), '22023', null,
                 '[T-308] a person places a text only in a labelling language of a market');
select throws_ok(format($$select app.confirm_copy_deck(%L, '[{"text_id": "not-a-uuid", "language": null, "section": null}]')$$,
                        pg_temp.id('deck1')), '22023', null, '[T-308] a malformed text id is refused, not raised as an error');

-- A second upload of another file for the same artwork version: not read yet, so nothing to confirm.
insert into t values ('deck2', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('2', 64), 'pdf'), repeat('2', 64), 'Deck v2.pdf', 'application/pdf')));
select throws_ok(format($$select app.confirm_copy_deck(%L, '[]')$$, pg_temp.id('deck2')), 'P0056', null,
                 '[T-308] nothing is confirmed before it is read');
select throws_ok(format($$select app.confirm_copy_deck(%L, pg_temp.mapping())$$, pg_temp.id('deck1')), 'P0055', null,
                 '[T-308] a superseded copy deck is never confirmed');
reset role;
select is((select supersedes from app.copy_decks where id = pg_temp.id('deck2')), pg_temp.id('deck1'),
          '[T-308] a new upload supersedes the current deck as a new row; the old one stays');
select throws_ok($$insert into app.copy_decks (workspace_id, product_id, artwork_version_id, file_sha256, storage_path, file_format)
                   values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a',
                           '50000000-0000-4000-8308-00000000000a', repeat('3', 64), 'x', 'pdf')$$,
                 '23505', null, '[T-308] an artwork version has one first copy deck');

-- The second deck could not be read: a terminal state, visible, and nothing to confirm.
set local role service_role;
select pg_temp.as_service();
insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, reason_code, reader_version)
values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck2'), 'failed',
        'no_text', 'copydeck.r1');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, unplaced_reason)
                          select '20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, r.id, 0, 'X', '{}', 'abstained'
                          from app.copy_deck_reads r where r.copy_deck_id = %L$$, pg_temp.id('deck2'), pg_temp.id('deck2')),
                 '23514', null, '[T-308] a failed read holds no text');
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');
select throws_ok(format($$select app.confirm_copy_deck(%L, '[]')$$, pg_temp.id('deck2')), 'P0056', null,
                 '[T-308] a copy deck that could not be read is never confirmed');
insert into t values ('deck2b', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('2', 64), 'pdf'), repeat('2', 64), 'Deck v2.pdf', 'application/pdf')));
select ok(pg_temp.id('deck2b') <> pg_temp.id('deck2')
          and (select supersedes from app.copy_decks where id = pg_temp.id('deck2b')) = pg_temp.id('deck2')
          and (select count(*) from app.jobs where idempotency_key = 'copy_deck:' || pg_temp.id('deck2b')) = 1,
          '[T-308] uploading the same file after a failed read reads it again, as a new deck');

-- Back to deck 1 for the confirmation itself: a third upload of the first file makes it current again.
insert into t values ('deck3', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('1', 64), 'docx'), repeat('1', 64), 'Deck FR-DE.docx', pg_temp.docx())));
select ok(pg_temp.id('deck3') <> pg_temp.id('deck1'), '[T-308] uploading an earlier file again is a new copy deck, read again');
reset role;
set local role service_role;
select pg_temp.as_service();
with r as (
  insert into app.copy_deck_reads (workspace_id, product_id, copy_deck_id, status, text_count, unplaced_count, languages,
                                   reader_version)
  values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck3'), 'read', 2, 1,
          '{fr}', 'copydeck.r1') returning id)
insert into t select 'read3', to_jsonb(id) from r;
insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, language,
                                 section, confidence, unplaced_reason) values
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck3'), pg_temp.id('read3'),
   0, 'Aliment complet pour chats adultes', '{}', 'fr', 'species_and_use', 0.95, null),
  ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', pg_temp.id('deck3'), pg_temp.id('read3'),
   1, 'Alleinfuttermittel', '{}', null, null, null, 'abstained');
set constraints all immediate;
set constraints all deferred;
insert into t select 'u' || ordinal, to_jsonb(id) from app.copy_deck_texts where read_id = pg_temp.id('read3');
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');
select throws_ok(format($$select app.confirm_copy_deck(%L, jsonb_build_array(
                            jsonb_build_object('text_id', %L, 'language', 'fr', 'section', 'species_and_use'),
                            jsonb_build_object('text_id', %L, 'language', 'de', 'section', 'species_and_use')))$$,
                        pg_temp.id('deck3'), pg_temp.id('u0'), pg_temp.id('t2')),
                 '22023', null, '[T-308] a mapping names only texts of its own copy deck');
insert into t values ('conf3', to_jsonb(app.confirm_copy_deck(pg_temp.id('deck3'), jsonb_build_array(
  jsonb_build_object('text_id', pg_temp.id('u0'), 'language', 'fr', 'section', 'species_and_use'),
  jsonb_build_object('text_id', pg_temp.id('u1'), 'language', 'de', 'section', 'species_and_use')))));
select lives_ok('set constraints all immediate', '[T-308] an editor confirms the current, read copy deck');
set constraints all deferred;
select is((select row(c.languages, c.corrected, c.confirmed_by)::text from app.copy_deck_confirmations c where c.id = pg_temp.id('conf3')),
          row('{de,fr}'::text[], 1, '10000000-0000-4000-8308-0000000000c1'::uuid)::text,
          '[T-308] the confirmation records its languages, how many texts the person corrected, and who confirmed');
select is((select array_agg(row(m.language, m.section, m.corrected)::text order by t.ordinal)
             from app.copy_deck_mappings m join app.copy_deck_texts t on t.id = m.text_id
            where m.confirmation_id = pg_temp.id('conf3')),
          array[row('fr', 'species_and_use', false)::text, row('de', 'species_and_use', true)::text],
          '[T-308] the unplaced text, placed by the person, is a corrected mapping row; the model''s row is unchanged');
select is((select language from app.copy_deck_texts where id = pg_temp.id('u1')), null,
          '[T-308] the model''s unplaced text stays unplaced: the confirmation is new rows');
select ok(private.copy_deck_is_current(pg_temp.id('deck3')) and not private.copy_deck_is_current(pg_temp.id('deck1')),
          '[T-308] only the newest upload is the current copy deck; an older confirmation stays as history');
select throws_ok(format($$select app.confirm_copy_deck(%L, '[]')$$, pg_temp.id('deck3')), 'P0057', null,
                 '[T-308] a copy deck is confirmed once; it is read-only afterwards');
reset role;
select is((select count(*)::int from app.audit_events where kind = 'copy_deck.confirmed' and object_id = pg_temp.id('deck3')::text),
          1, '[T-308] the confirmation is audited');
select throws_ok(format($$insert into app.copy_deck_texts (workspace_id, product_id, copy_deck_id, read_id, ordinal, text, location, unplaced_reason)
                          values ('20000000-0000-4000-8308-00000000000a', '40000000-0000-4000-8308-00000000000a', %L, %L, 5, 'Late', '{}', 'abstained')$$,
                        pg_temp.id('deck3'), pg_temp.id('read3')),
                 '23514', null, '[T-308] no text is added to a confirmed copy deck');
select is((select count(*)::int from app.copy_deck_mappings where copy_deck_id in (pg_temp.id('deck1'), pg_temp.id('deck2'))), 0,
          '[T-308] an unconfirmed copy deck has no confirmed mapping, so nothing can be compared with it');
select throws_ok($$insert into app.copy_deck_mappings (workspace_id, product_id, copy_deck_id, confirmation_id, text_id, language, section, corrected)
                   select m.workspace_id, m.product_id, m.copy_deck_id, m.confirmation_id, m.text_id, 'fr', null, true
                   from app.copy_deck_mappings m limit 1$$,
                 '23514', null, '[T-308] a confirmed mapping row is placed in a language and a section, or neither');

-- A deck whose job failed before any read (its file missing or altered): the same file again is a new deck, read again.
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');
insert into t values ('deck5', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('5', 64), 'xlsx'), repeat('5', 64), 'Deck.xlsx',
                        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')));
reset role;
update app.jobs set status = 'failed', last_error = 'PermanentJobError: copy deck: the file is missing from storage'
where idempotency_key = 'copy_deck:' || pg_temp.id('deck5');
set local role authenticated;
select pg_temp.as_user('00000000-0000-4000-8308-0000000000c1');
insert into t values ('deck5b', to_jsonb(app.register_copy_deck('50000000-0000-4000-8308-00000000000a',
                        pg_temp.path(repeat('5', 64), 'xlsx'), repeat('5', 64), 'Deck.xlsx',
                        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')));
select ok(pg_temp.id('deck5b') <> pg_temp.id('deck5')
          and (select supersedes from app.copy_decks where id = pg_temp.id('deck5b')) = pg_temp.id('deck5')
          and (select count(*) from app.jobs where idempotency_key = 'copy_deck:' || pg_temp.id('deck5b')) = 1,
          '[T-308] a deck whose job failed before any read is never stuck: the same file again is read again');
reset role;

-- ─── Storage ──────────────────────────────────────────────────────────────────────────────────────────────────────
select ok(to_regclass('storage.buckets') is null
          or exists (select 1 from storage.buckets b where b.id = 'copy_decks' and not b.public
                       and b.file_size_limit = 26214400 and cardinality(b.allowed_mime_types) = 3),
          '[T-308] the copy_decks bucket is private, 25 MiB, PDF, DOCX and XLSX only');
select ok(to_regclass('storage.objects') is null
          or exists (select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects'
                       and policyname = 'member_upload_copy_deck' and with_check like '%can_upload_artwork%'),
          '[T-308] only an editor of the product uploads into its copy deck folder');

select * from finish();
rollback;
