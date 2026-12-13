-- T-1202 (D-44): artwork intake hardening, also on the UI path.
-- 1. The artwork bucket refuses what the app does not accept: PDF (a PDF-compatible .ai is stored as the PDF it is),
--    PNG, JPEG, HEIC and TIFF (apps/web/src/lib/artwork/upload.ts ACCEPTED), and anything over 50 MiB.
-- 2. app.register_artwork, same signature, body from 20261103130000 with the allowance and dunning branches kept: a path
--    that names a workspace or product (a uuid segment) must be <ws>/<product>/<sha256>.<ext>, named by p_sha256, with
--    p_mime the extension's type; else 22023, as the other path refusals. A path with no uuid segment stays accepted
--    (founder, option 1 on #502): no member can store an object there, so it opens no file, and gate 04 registers one.
--    The worker's canonical-path and magic-byte checks stay the backstop.

do $$
begin
  if to_regclass('storage.buckets') is not null then
    update storage.buckets set file_size_limit = 52428800,
      allowed_mime_types = array['application/pdf','image/png','image/jpeg','image/heic','image/tiff']
    where id = 'artwork';
  end if;
end $$;

create or replace function app.register_artwork(p_product uuid, p_storage_path text, p_sha256 text,
                                                 p_file_name text default null, p_mime text default null)
returns uuid language plpgsql security definer set search_path = '' as $fn$
declare v_ws uuid; v_status text; v_plan text; v_new boolean; v_version int; v_av uuid; v_used int; v_allowed int;
        v_path text; v_file text; v_mime text;
begin
  if not private.can_edit_product(p_product) then raise exception 'not permitted' using errcode = '42501'; end if;
  select pr.workspace_id into v_ws from app.products pr where pr.id = p_product;

  if p_storage_path is null or length(p_storage_path) not between 3 and 1024
     or left(p_storage_path, 1) = '/' or right(p_storage_path, 1) = '/' or position('//' in p_storage_path) > 0
     or p_storage_path ~ '(^|/)\.\.?(/|$)' or p_storage_path ~ '[\\[:cntrl:]]' then
    raise exception 'the artwork path must be <workspace_id>/<product_id>/<file>, with no empty, "." or ".." part'
      using errcode = '22023';
  end if;
  v_path := case when p_storage_path like 'artwork/%' then substr(p_storage_path, 9) else p_storage_path end;
  if p_storage_path ~* '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
     and left(v_path, 74) <> v_ws::text || '/' || p_product::text || '/' then
    raise exception 'the artwork path must be in this workspace''s folder for this product' using errcode = '42501';
  end if;
  -- T-1202 (D-44, option 1 on #502): a path in a workspace's folder is the one the app writes,
  -- <ws>/<product>/<sha256>.<ext>, its name the file's own hash and its extension the declared MIME type's.
  if p_storage_path ~* '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' then
    v_file := substr(v_path, 75);
    if p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$' or v_file !~ '^[0-9a-f]{64}\.[a-z]+$'
       or split_part(v_file, '.', 1) <> p_sha256 then
      raise exception 'the artwork path must be <workspace_id>/<product_id>/<sha256>.<ext>, named by the file''s sha256'
        using errcode = '22023';
    end if;
    v_mime := case split_part(v_file, '.', 2)
                when 'pdf' then 'application/pdf' when 'png' then 'image/png'
                when 'jpg' then 'image/jpeg' when 'jpeg' then 'image/jpeg'
                when 'heic' then 'image/heic' when 'heif' then 'image/heic'
                when 'tif' then 'image/tiff' when 'tiff' then 'image/tiff' end;
    if v_mime is null or p_mime is distinct from v_mime then
      raise exception 'the artwork''s MIME type must match its extension (pdf, png, jpg, heic, tif)' using errcode = '22023';
    end if;
  end if;
  select w.status, w.plan into v_status, v_plan from app.workspaces w where w.id = v_ws;

  select av.id into v_av from app.artwork_versions av where av.product_id = p_product and av.file_sha256 = p_sha256;
  if v_av is not null then return v_av; end if;

  v_new := not exists (select 1 from app.artwork_versions av where av.product_id = p_product);
  if v_new and v_status in ('new_artwork_stopped','closed') then
    raise exception 'BE-36: new artworks are paused until payment is resolved; everything else keeps working'
      using errcode = 'P0036';
  end if;
  if v_new and v_plan = 'free' then
    select a.labels_used, a.labels_allowed into v_used, v_allowed from app.allowances a
    where a.workspace_id = v_ws for update;
    if v_used >= v_allowed then
      raise exception 'BE-32: all % free label artworks are used', v_allowed using errcode = 'P0032';
    end if;
  end if;

  select coalesce(max(av.version), 0) + 1 into v_version from app.artwork_versions av where av.product_id = p_product;
  insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path, file_name,
                                    mime_type, is_new_artwork, uploaded_by)
  values (v_ws, p_product, v_version, p_sha256, p_storage_path, p_file_name, p_mime, v_new, private.person_id())
  returning id into v_av;
  perform private.consume_allowance(v_av);
  perform private.enqueue('extract', v_ws, 'extract:' || v_av::text, jsonb_build_object('artwork_version_id', v_av));
  perform private.write_audit(v_ws, 'artwork.registered', 'artwork_version', v_av::text, null,
                              jsonb_build_object('version', v_version, 'is_new_artwork', v_new, 'sha256', p_sha256));
  return v_av;
end $fn$;

revoke all on function app.register_artwork(uuid, text, text, text, text) from public, anon;
grant execute on function app.register_artwork(uuid, text, text, text, text) to authenticated, service_role;
