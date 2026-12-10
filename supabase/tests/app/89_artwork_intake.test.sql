-- T-1202 (D-44): the artwork bucket refuses what the app does not accept, and app.register_artwork takes a path in a
-- workspace's folder only in the form the app writes, <ws>/<product>/<sha256>.<ext>, with the extension's MIME type.
-- A path with no uuid segment stays accepted (option 1 on #502). Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(13);
set local client_min_messages = warning;

insert into auth.users (id, email) values ('00000000-0000-4000-8202-0000000000e1','ed@t1202.test');
insert into app.people (id, user_id, display_name, email)
values ('10000000-0000-4000-8202-0000000000e1','00000000-0000-4000-8202-0000000000e1','ed','ed@t1202.test');
insert into app.workspaces (id, name) values ('20000000-0000-4000-8202-00000000000a','Workspace A');
insert into app.allowances (workspace_id) values ('20000000-0000-4000-8202-00000000000a');
insert into app.memberships (workspace_id, person_id, role)
values ('20000000-0000-4000-8202-00000000000a','10000000-0000-4000-8202-0000000000e1','editor');
insert into app.families (id, workspace_id, name)
values ('30000000-0000-4000-8202-0000000000a1','20000000-0000-4000-8202-00000000000a','Cats');
insert into app.products (id, workspace_id, family_id, name, stage)
values ('40000000-0000-4000-8202-0000000000a1','20000000-0000-4000-8202-00000000000a',
        '30000000-0000-4000-8202-0000000000a1','Cat adult','active');

-- ─── The bucket ───────────────────────────────────────────────────────────────────────────────────────────────────
select is((select file_size_limit from storage.buckets where id = 'artwork'), 52428800::bigint,
          '[T-1202] the artwork bucket refuses files over 50 MiB');
select is((select array(select unnest(allowed_mime_types) order by 1) from storage.buckets where id = 'artwork'),
          array['application/pdf','image/heic','image/jpeg','image/png','image/tiff'],
          '[T-1202] the artwork bucket takes PDF, PNG, JPEG, HEIC and TIFF only');

select set_config('request.jwt.claims',
  json_build_object('sub','00000000-0000-4000-8202-0000000000e1','role','authenticated')::text, true);
set local role authenticated;

create function pg_temp.reg(file text, sha text, mime text) returns uuid language sql as $$
  select app.register_artwork('40000000-0000-4000-8202-0000000000a1',
    '20000000-0000-4000-8202-00000000000a/40000000-0000-4000-8202-0000000000a1/' || file, sha, null, mime);
$$;

-- ─── Refused with 22023 ───────────────────────────────────────────────────────────────────────────────────────────
select throws_ok($$select pg_temp.reg('label.pdf', repeat('a', 64), 'application/pdf')$$, '22023', null,
                 '[T-1202] a file not named by its sha256 is refused');
select throws_ok($$select pg_temp.reg(repeat('a', 64) || '.pdf', repeat('b', 64), 'application/pdf')$$, '22023', null,
                 '[T-1202] a file named by another sha256 is refused');
select throws_ok($$select pg_temp.reg(repeat('A', 64) || '.pdf', repeat('A', 64), 'application/pdf')$$, '22023', null,
                 '[T-1202] a sha256 that is not 64 lowercase hex characters is refused');
select throws_ok($$select pg_temp.reg('sub/' || repeat('a', 64) || '.pdf', repeat('a', 64), 'application/pdf')$$,
                 '22023', null, '[T-1202] a deeper path in the product folder is refused');
select throws_ok($$select pg_temp.reg(repeat('a', 64) || '.png', repeat('a', 64), 'application/pdf')$$, '22023', null,
                 '[T-1202] a MIME type that does not match the extension is refused');
select throws_ok($$select pg_temp.reg(repeat('a', 64) || '.pdf', repeat('a', 64), null)$$, '22023', null,
                 '[T-1202] a missing MIME type is refused');
select throws_ok($$select pg_temp.reg(repeat('a', 64) || '.ai', repeat('a', 64), 'application/postscript')$$, '22023',
                 null, '[T-1202] an extension the app does not store (.ai is stored as .pdf) is refused');

-- ─── Accepted ─────────────────────────────────────────────────────────────────────────────────────────────────────
select lives_ok($$select pg_temp.reg(repeat('1', 64) || '.pdf', repeat('1', 64), 'application/pdf')$$,
                '[T-1202] the app''s own path and MIME type are accepted (PDF)');
select lives_ok($$select pg_temp.reg(repeat('2', 64) || '.jpg', repeat('2', 64), 'image/jpeg')$$,
                '[T-1202] JPEG under .jpg is accepted');
select lives_ok($$select pg_temp.reg(repeat('3', 64) || '.heif', repeat('3', 64), 'image/heic')$$,
                '[T-1202] HEIF under .heif is accepted as image/heic');
select lives_ok($$select app.register_artwork('40000000-0000-4000-8202-0000000000a1', 'artwork/a/1.pdf', 'sha-1')$$,
                '[T-1202] a path with no uuid segment stays accepted (option 1 on #502; no member can store there)');

reset role;
select * from finish();
rollback;
