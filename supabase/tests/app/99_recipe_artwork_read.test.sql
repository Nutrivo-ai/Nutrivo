-- Incident #707 · "does this recipe (family) have an artwork?" (apps/web/src/lib/products/queries.ts, recipeHasArtwork)
-- reads the family's products by family_id, then an artwork of any of them by product_id. Both reads use an index, so
-- they cost what this family's rows cost, never a walk of every workspace's artwork_versions (the products!inner embed
-- filtered on products.family_id they replace: staging mean 1.1 s). Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(4);
set local client_min_messages = warning;

select has_index('app', 'products', 'products_family', array['family_id'], 'products is indexed by family_id');
select has_index('app', 'artwork_versions', 'artwork_versions_product_id_version_key', array['product_id', 'version'],
                 'artwork_versions is indexed by product_id first (as is artwork_versions_product_id_file_sha256_key)');

-- Fifty workspaces of forty recipes, one product and one artwork each: 2,000 artworks, so a whole-table scan is never
-- the cheaper plan.
create temp table bulk_ws as
  select ('20000000-0000-4000-8707-' || lpad(g::text, 12, '0'))::uuid as id from generate_series(1, 50) g;
insert into app.workspaces (id, name) select id, 'Workspace ' || id from bulk_ws;
create temp table bulk_pr as
  select gen_random_uuid() as id, gen_random_uuid() as fam, w.id as ws, g from bulk_ws w, generate_series(1, 40) g;
insert into app.families (id, workspace_id, name) select fam, ws, 'Recipe ' || g from bulk_pr;
insert into app.products (id, workspace_id, family_id, name) select id, ws, fam, 'Recipe ' || g from bulk_pr;
insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path, file_name, mime_type,
                                  page_count, is_new_artwork)
  select ws, id, 1, md5(id::text) || md5(fam::text), ws || '/' || id || '/a.pdf', 'a.pdf', 'application/pdf', 1, true
  from bulk_pr;
analyze app.products;
analyze app.artwork_versions;

create function pg_temp.plan_of(q text) returns text language plpgsql as $$
declare r text; out text := '';
begin
  for r in execute 'explain (costs off) ' || q loop out := out || r || E'\n'; end loop;
  return out;
end $$;

select ok(pg_temp.plan_of(format('select id from app.products where family_id = %L', (select fam from bulk_pr limit 1)))
          ~ 'products_family',
          'the family''s products are read by products_family');
create temp table artwork_plan as
  select pg_temp.plan_of(format('select id from app.artwork_versions where product_id = any(%L::uuid[]) limit 1',
                                (select array_agg(id) from (select id from bulk_pr limit 3) s))) as plan;
select ok((select plan ~ 'artwork_versions_product_id_(version|file_sha256)_key' and plan !~ 'Seq Scan' from artwork_plan),
          'an artwork of those products is read by an index that leads with product_id, never a scan of the table');

select * from finish();
rollback;
