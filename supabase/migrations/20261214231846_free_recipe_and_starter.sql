-- T-1117 · D-34, decisions on #371 (abnutrivo, 1 Dec 2026): Free is one recipe, Starter is up to five recipes.
-- docs/08 §Plans. Additive (expand): two allowance columns, one plan value, three helpers (private.require_free_recipe,
-- private.recipes_with_artwork, private.free_recipes_waiting); six functions replaced with their signatures unchanged
-- (app.register_artwork, app.create_product_from_artwork, private.consume_allowance, private.require_recipe_room,
-- app.apply_subscription, app.live_billable_counts).
--
-- BE-32 as changed by decision 5: on Free, artworks for one recipe (family) are allowed, any pack variants of it; an
-- artwork that would start a second recipe is refused with P0032, whose hint names Starter. Re-checks, extra markets
-- and revisions never count (they were never new artworks). A recipe counts once, on its first artwork, in
-- app.allowances.recipes_used, and Free holds recipes_allowed (1). labels_used keeps counting new artworks as before,
-- for the record only: nothing enforces it any more (contract later).
-- Decision 2: recipes_used is backfilled from the recipes that already have an artwork, so a Free workspace with two or
-- three artworks keeps every one, may add artworks to those recipes, and cannot start another. Nothing is deleted.
-- Decisions 3 and 4: Starter's five recipes come from Stripe like every plan's (recipes_included); Starter has no
-- overage (no overage_cap), so a sixth recipe is P0034 with next_plan 'basic'. After a downgrade every recipe stays
-- readable; only a new one is refused, which is how require_recipe_room already works.
-- Nothing here touches public.verify_reference (non-negotiable 9).

-- ─── Starter is a plan ───────────────────────────────────────────────────────────────────────────────────────────
alter table app.workspaces drop constraint workspaces_plan_check;
alter table app.workspaces add constraint workspaces_plan_check
  check (plan in ('free','starter','basic','standard','advanced','partner')) not valid;
alter table app.workspaces validate constraint workspaces_plan_check;

-- ─── The free recipe (expand) ────────────────────────────────────────────────────────────────────────────────────
alter table app.allowances
  add column recipes_allowed int not null default 1 check (recipes_allowed >= 0),
  add column recipes_used    int not null default 0 check (recipes_used >= 0);
comment on column app.allowances.recipes_allowed is 'BE-32 (D-34): recipes (families) the free plan holds';
comment on column app.allowances.recipes_used is 'BE-32 (D-34): recipes that have had an artwork, counted once on the first';
comment on column app.allowances.labels_used is 'New artworks counted once each; a record only since T-1117 (D-34)';
comment on column app.allowances.labels_allowed is 'Superseded by recipes_allowed (D-34, T-1117); not enforced';

-- The recipes a workspace has had artworks for: what recipes_used counts. The backfill below uses it once, and
-- pgTAP calls it to prove the backfill (99_free_recipe_starter).
create function private.recipes_with_artwork(ws uuid) returns int
language sql stable security definer set search_path = '' as $$
  select count(distinct pr.family_id)::int
  from app.artwork_versions av join app.products pr on pr.id = av.product_id
  where av.workspace_id = ws
$$;
revoke all on function private.recipes_with_artwork(uuid) from public, anon, authenticated;
grant execute on function private.recipes_with_artwork(uuid) to service_role;

update app.allowances a set recipes_used = private.recipes_with_artwork(a.workspace_id);

-- Recipes a product made from an artwork (C02) is still waiting to start: families other than p_family whose
-- from-artwork product has no artwork yet anywhere in the family. Both app.create_product_from_artwork and
-- app.register_artwork count them against what Free has left, so a waiting product's upload is never refused after
-- its product was made (T-1117 review, bug 3). A discontinued product holds nothing, so an abandoned drop is released
-- by discontinuing it (third review, B1).
create function private.free_recipes_waiting(ws uuid, p_family uuid) returns int
language sql stable security definer set search_path = '' as $$
  select count(distinct pr.family_id)::int from app.products pr
  where pr.workspace_id = ws
    and pr.family_id is distinct from p_family
    and pr.stage <> 'discontinued'
    and not exists (select 1 from app.artwork_versions av join app.products p2 on p2.id = av.product_id
                    where p2.family_id = pr.family_id)
    and exists (select 1 from app.audit_events e where e.workspace_id = ws and e.kind = 'product.created'
                and e.object_id = pr.id::text and e.after ->> 'source' = 'artwork')
$$;
revoke all on function private.free_recipes_waiting(uuid, uuid) from public, anon, authenticated;
grant execute on function private.free_recipes_waiting(uuid, uuid) to service_role;

-- Room for the recipe of p_family on Free. A family that already has an artwork is that recipe again and always fits;
-- otherwise the recipes used plus p_pending (recipes a product made from an artwork is still waiting to start) must
-- leave room. Locks the workspace's allowance row, so two concurrent first artworks cannot both take the last recipe.
create function private.require_free_recipe(ws uuid, p_family uuid, p_pending int) returns void
language plpgsql security definer set search_path = '' as $$
declare v_used int; v_allowed int;
begin
  select a.recipes_used, a.recipes_allowed into v_used, v_allowed from app.allowances a
  where a.workspace_id = ws for update;
  if p_family is not null and exists (
       select 1 from app.artwork_versions av join app.products pr on pr.id = av.product_id
       where pr.family_id = p_family) then
    return;
  end if;
  if coalesce(v_used, 0) + coalesce(p_pending, 0) >= coalesce(v_allowed, 1) then
    raise exception 'BE-32: the free plan holds % recipe; another recipe needs a plan', coalesce(v_allowed, 1)
      using errcode = 'P0032',
            hint = jsonb_build_object('plan', 'free', 'recipes_allowed', coalesce(v_allowed, 1),
                                      'recipes_used', coalesce(v_used, 0), 'next_plan', 'starter')::text;
  end if;
end $$;
revoke all on function private.require_free_recipe(uuid, uuid, int) from public, anon, authenticated;
grant execute on function private.require_free_recipe(uuid, uuid, int) to service_role;

-- ─── D01, B02: a new artwork on Free must fit the free recipe ────────────────────────────────────────────────────
-- Body as 20261209210409 (T-1202: the app's own <ws>/<product>/<sha256>.<ext> path and the MIME check), with only the
-- free branch changed: one recipe instead of three labels.
create or replace function app.register_artwork(p_product uuid, p_storage_path text, p_sha256 text,
                                                 p_file_name text default null, p_mime text default null)
returns uuid language plpgsql security definer set search_path = '' as $fn$
declare v_ws uuid; v_status text; v_plan text; v_new boolean; v_version int; v_av uuid; v_family uuid;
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
    -- Serialised with create_product_from_artwork, and recipes still waiting for their file hold their place.
    perform pg_advisory_xact_lock(hashtextextended('nutrivo.allowance:' || v_ws::text, 0));
    select pr.family_id into v_family from app.products pr where pr.id = p_product;
    perform private.require_free_recipe(v_ws, v_family, private.free_recipes_waiting(v_ws, v_family));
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

-- ─── C02: a product made from an artwork refuses first what register_artwork would refuse ─────────────────────────
create or replace function app.create_product_from_artwork(p_ws uuid, p_file_name text, p_family uuid default null) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_status text; v_plan text; v_pending int; v_name text; v_family uuid; v_new_family boolean;
        v_product uuid;
begin
  if not private.can_create_product(p_ws) then raise exception 'not permitted' using errcode = '42501'; end if;
  select w.status, w.plan into v_status, v_plan from app.workspaces w where w.id = p_ws;
  if v_status in ('new_artwork_stopped','closed') then
    raise exception 'BE-36: new artworks are paused until payment is resolved; everything else keeps working'
      using errcode = 'P0036';
  end if;
  if v_plan = 'free' then
    -- Recipes that a product made from an artwork is still waiting to start count against what is left (BE-32), so
    -- concurrent drops cannot start more recipes than Free holds. A family named by the caller that already has an
    -- artwork, or such a waiting product, is that recipe again and never counts twice.
    perform pg_advisory_xact_lock(hashtextextended('nutrivo.allowance:' || p_ws::text, 0));
    if p_family is not null and not exists (select 1 from app.families f where f.id = p_family and f.workspace_id = p_ws) then
      raise exception 'that family is not in this workspace' using errcode = '22023';
    end if;
    v_pending := private.free_recipes_waiting(p_ws, p_family);
    if p_family is null or not exists (
         select 1 from app.products pr where pr.family_id = p_family
           and (exists (select 1 from app.artwork_versions av where av.product_id = pr.id)
                or (pr.stage <> 'discontinued'
                    and exists (select 1 from app.audit_events e where e.workspace_id = p_ws and e.kind = 'product.created'
                                and e.object_id = pr.id::text and e.after ->> 'source' = 'artwork')))) then
      perform private.require_free_recipe(p_ws, p_family, v_pending);
    end if;
  end if;
  -- The provisional name: the file's name without its extension, separators as spaces.
  v_name := btrim(regexp_replace(regexp_replace(coalesce(p_file_name, ''), '\.[A-Za-z0-9]{1,5}$', ''), '[_\s]+', ' ', 'g'));
  if v_name = '' then v_name := 'Untitled label'; end if;
  v_name := left(v_name, 200);

  select f.family_id, f.created into v_family, v_new_family
  from private.family_for_product(p_ws, p_family, null, v_name) f;
  insert into app.products (workspace_id, family_id, name, stage)
  values (p_ws, v_family, v_name, 'in_development') returning id into v_product;
  perform private.write_audit(p_ws, 'product.created', 'product', v_product::text, null,
    jsonb_build_object('name', v_name, 'family_id', v_family, 'new_family', v_new_family, 'stage', 'in_development',
                       'nodes', '[]'::jsonb, 'source', 'artwork', 'provisional_name', true));
  return v_product;
end $$;
revoke all on function app.create_product_from_artwork(uuid, text, uuid) from public, anon;
grant execute on function app.create_product_from_artwork(uuid, text, uuid) to authenticated, service_role;

-- ─── B02: count a new artwork once and a new recipe once; Free's recipe in use sends the one email ───────────────
create or replace function private.consume_allowance(p_artwork uuid) returns boolean
language plpgsql security definer set search_path = '' as $$
declare v_ws uuid; v_new boolean; v_family uuid; v_rows int; v_new_recipe boolean; v_used int; v_allowed int;
        v_recipes int; v_recipes_allowed int; v_plan text;
begin
  select av.workspace_id, av.is_new_artwork, pr.family_id into v_ws, v_new, v_family
  from app.artwork_versions av join app.products pr on pr.id = av.product_id where av.id = p_artwork;
  if not coalesce(v_new, false) then return false; end if;
  insert into app.allowance_consumptions (artwork_version_id, workspace_id) values (p_artwork, v_ws)
  on conflict do nothing;
  get diagnostics v_rows = row_count;
  if v_rows = 1 then
    -- The recipe's first artwork: no other artwork of any product in the family. On a paid plan no lock is taken
    -- here, so two concurrent first artworks in one family can both count: a cosmetic drift, since the counter is
    -- enforced only on Free, where any value of one or more already blocks a new recipe (T-1117 review, bug 4).
    v_new_recipe := not exists (
      select 1 from app.artwork_versions av join app.products pr on pr.id = av.product_id
      where pr.family_id = v_family and av.id <> p_artwork);
    update app.allowances
    set labels_used = labels_used + 1,
        recipes_used = recipes_used + case when v_new_recipe then 1 else 0 end,
        updated_at = now()
    where workspace_id = v_ws
    returning labels_used, labels_allowed, recipes_used, recipes_allowed
      into v_used, v_allowed, v_recipes, v_recipes_allowed;
    perform private.write_audit(v_ws, 'allowance.consumed', 'artwork_version', p_artwork::text, null,
                                jsonb_build_object('labels_used', v_used, 'recipes_used', v_recipes,
                                                   'recipes_allowed', v_recipes_allowed, 'new_recipe', v_new_recipe));
    select w.plan into v_plan from app.workspaces w where w.id = v_ws;
    if v_plan = 'free' and v_new_recipe and v_recipes >= v_recipes_allowed then
      perform private.enqueue('notify', v_ws, 'allowance:' || v_ws::text, jsonb_build_object('template', 'allowance_used'));
    end if;
  end if;
  return v_rows = 1;
end $$;
revoke execute on function private.consume_allowance(uuid) from public, anon, authenticated;
grant execute on function private.consume_allowance(uuid) to service_role;

-- ─── BE-34: Starter's sixth recipe names Basic (body as 20261105222011, next_plan widened) ──────────────────────
create or replace function private.require_recipe_room(ws uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare v_s app.subscriptions; v_live int; v_extra int; v_next text;
begin
  perform pg_advisory_xact_lock(hashtextextended('nutrivo.recipes:' || ws::text, 0));
  select * into v_s from app.subscriptions s where s.workspace_id = ws;
  if v_s.recipes_included is null then
    return;                                   -- Free, Advanced, or no live subscription: no recipe limit
  end if;
  v_live := private.live_recipes(ws);
  if v_live < v_s.recipes_included then
    return;                                   -- a recipe already paid for
  end if;
  v_extra := v_live + 1 - v_s.recipes_included;
  -- Only a paying subscription takes overage: in dunning (past_due, unpaid) the recipe would be added to an invoice
  -- nobody is paying, so it is refused like any recipe past the cap (T-704 review).
  if v_s.status in ('active', 'trialing') and v_s.term = 'monthly' and v_s.overage_cap is not null
     and v_s.recipe_unit_amount is not null
     and v_s.amount_per_period is not null
     and v_s.amount_per_period + v_extra::bigint * v_s.recipe_unit_amount <= v_s.overage_cap then
    -- Overage within the cap: the worker raises the recipe add-on in Stripe. One job per transaction; the handler is
    -- idempotent (it sets the quantity the live count needs), so two jobs never charge twice.
    perform private.enqueue('recipe_overage', ws, 'recipe_overage:' || ws::text || ':' || txid_current()::text || ':' || (v_live + 1)::text,
                            '{}'::jsonb);
    return;
  end if;
  v_next := case v_s.plan when 'starter' then 'basic' when 'basic' then 'standard' else 'advanced' end;
  raise exception 'BE-34: the % plan has no room for another recipe within its overage cap; the next plan adds more',
                  v_s.plan
    using errcode = 'P0034',
          hint = jsonb_build_object('plan', v_s.plan, 'recipes_included', v_s.recipes_included,
                                    'overage_cap', v_s.overage_cap, 'term', v_s.term,
                                    'next_plan', v_next)::text;
end $$;
revoke execute on function private.require_recipe_room(uuid) from public, anon, authenticated;
grant execute on function private.require_recipe_room(uuid) to service_role;

-- ─── The mirror accepts Starter (body as 20261105222011, plan list widened) ─────────────────────────────────────
create or replace function app.apply_subscription(p_ws uuid, p_snapshot jsonb, p_source text, p_ref text) returns text
language plpgsql security definer set search_path = '' as $$
declare
  v_sub text := p_snapshot->>'subscription_id';
  v_status text := p_snapshot->>'status';
  v_plan text := p_snapshot->>'plan';
  v_live boolean;
  v_ws app.workspaces;
  v_old app.subscriptions;
  v_new app.subscriptions;
  v_ws_plan text;
  v_ws_status text;
  v_plan_recipes bigint;
  v_amount bigint;
  v_unit bigint;
  v_cap bigint;
begin
  perform private.require_service();
  -- The same per-workspace lock as private.require_recipe_room, taken first: a cap check never reads a mirror that is
  -- changing under it (T-704 review).
  perform pg_advisory_xact_lock(hashtextextended('nutrivo.recipes:' || p_ws::text, 0));
  if p_source not in ('webhook', 'reconcile', 'overage') then
    raise exception 'unknown source %', p_source using errcode = '22023';
  end if;
  if coalesce(v_sub, '') !~ '^sub_[A-Za-z0-9_]+$' or coalesce(p_snapshot->>'customer_id', '') !~ '^cus_[A-Za-z0-9_]+$'
     or v_plan is null or v_plan not in ('starter', 'basic', 'standard', 'advanced')
     or v_status is null or v_status not in ('incomplete', 'incomplete_expired', 'trialing', 'active', 'past_due',
                                             'canceled', 'unpaid', 'paused')
     or coalesce(p_snapshot->>'term', 'monthly') not in ('monthly', 'annual') then
    raise exception 'not a Nutrivo subscription snapshot' using errcode = '22023';
  end if;
  v_plan_recipes := private.snapshot_amount(p_snapshot, 'plan_recipes');
  v_amount := private.snapshot_amount(p_snapshot, 'amount_per_period');
  v_unit := private.snapshot_amount(p_snapshot, 'recipe_unit_amount');
  v_cap := private.snapshot_amount(p_snapshot, 'overage_cap');
  if v_plan_recipes > 100000 then
    raise exception 'snapshot plan_recipes out of range' using errcode = '22023';
  end if;
  select * into v_ws from app.workspaces w where w.id = p_ws for update;
  if v_ws.id is null then raise exception 'workspace not found' using errcode = 'P0002'; end if;
  if exists (select 1 from app.subscriptions s where s.stripe_subscription_id = v_sub and s.workspace_id <> p_ws) then
    raise exception 'subscription is mirrored for another workspace' using errcode = '23505';
  end if;
  select * into v_old from app.subscriptions s where s.workspace_id = p_ws for update;
  v_live := v_status in ('active', 'trialing', 'past_due', 'unpaid');

  if v_old.stripe_subscription_id is not null and v_old.stripe_subscription_id <> v_sub
     and v_old.status in ('active', 'trialing', 'past_due', 'unpaid') then
    if not v_live then
      return 'stale';
    end if;
    raise exception 'workspace already has a different live subscription' using errcode = '23505';
  end if;

  insert into app.subscriptions as s (workspace_id, stripe_customer_id, stripe_subscription_id, plan, term, status,
                                      regions, editor_seats, recipes_included, current_period_end, updated_at,
                                      plan_recipes, amount_per_period, recipe_unit_amount, overage_cap)
  values (p_ws, p_snapshot->>'customer_id', v_sub, v_plan, p_snapshot->>'term', v_status,
          coalesce(v_old.regions, '{}'),
          -- Starter takes no add-ons (D-41; founder, 8 Dec 2026, T-1117 review item 2): whatever add-on items Stripe
          -- still holds after a switch from Basic, the mirror keeps Starter's own seats and recipes.
          case when v_live then case when v_plan = 'starter'
                                     then coalesce((p_snapshot->>'plan_editors')::int, (p_snapshot->>'editor_seats')::int)
                                     else (p_snapshot->>'editor_seats')::int end end,
          case when v_live then case when v_plan = 'starter'
                                     then coalesce(v_plan_recipes::int, (p_snapshot->>'recipes_included')::int)
                                     else (p_snapshot->>'recipes_included')::int end end,
          (p_snapshot->>'current_period_end')::timestamptz, now(),
          case when v_live then v_plan_recipes::int end,
          case when v_live then v_amount end,
          -- Starter has no overage (D-34 decision 3), whatever a price's metadata says: no unit amount, no cap.
          case when v_live and v_plan <> 'starter' then v_unit end,
          case when v_live and v_plan <> 'starter' then v_cap end)
  on conflict (workspace_id) do update
    set stripe_customer_id = excluded.stripe_customer_id, stripe_subscription_id = excluded.stripe_subscription_id,
        plan = excluded.plan, term = excluded.term, status = excluded.status,
        editor_seats = excluded.editor_seats, recipes_included = excluded.recipes_included,
        current_period_end = excluded.current_period_end,
        plan_recipes = excluded.plan_recipes, amount_per_period = excluded.amount_per_period,
        recipe_unit_amount = excluded.recipe_unit_amount, overage_cap = excluded.overage_cap,
        updated_at = case when (s.stripe_customer_id, s.stripe_subscription_id, s.plan, s.term, s.status,
                                s.editor_seats, s.recipes_included, s.current_period_end,
                                s.plan_recipes, s.amount_per_period, s.recipe_unit_amount, s.overage_cap)
                               is not distinct from
                               (excluded.stripe_customer_id, excluded.stripe_subscription_id, excluded.plan,
                                excluded.term, excluded.status, excluded.editor_seats, excluded.recipes_included,
                                excluded.current_period_end, excluded.plan_recipes, excluded.amount_per_period,
                                excluded.recipe_unit_amount, excluded.overage_cap)
                          then s.updated_at else now() end
  returning * into v_new;

  v_ws_plan := case when v_live then v_plan
                    when v_status in ('canceled', 'incomplete_expired') then 'free'
                    else v_ws.plan end;
  v_ws_status := case when v_ws.status in ('closed', 'dormant') then v_ws.status
                      when v_status in ('active', 'trialing') then 'active'
                      when v_status in ('past_due', 'unpaid') and v_ws.status = 'active' then 'dunning'
                      -- A cancelled subscription whose invoices are all settled leaves dunning, so a Free workspace is
                      -- never left stopped by a debt that no longer exists (T-704 review).
                      when v_status in ('canceled', 'incomplete_expired')
                           and v_ws.status in ('dunning', 'new_artwork_stopped')
                           and not exists (select 1 from private.dunning_failures() f where f.workspace_id = p_ws)
                        then 'active'
                      else v_ws.status end;
  if (v_ws_plan, v_ws_status) is distinct from (v_ws.plan, v_ws.status) then
    update app.workspaces set plan = v_ws_plan, status = v_ws_status where id = p_ws;
  end if;

  if (v_ws_plan, v_ws_status) is not distinct from (v_ws.plan, v_ws.status)
     and v_old.workspace_id is not null and v_new.updated_at = v_old.updated_at then
    return 'unchanged';
  end if;
  perform private.write_audit(p_ws, 'billing.subscription_synced', 'subscription', v_sub,
    jsonb_build_object('plan', v_ws.plan, 'status', v_ws.status, 'subscription_status', v_old.status,
                       'recipes_included', v_old.recipes_included, 'amount_per_period', v_old.amount_per_period),
    jsonb_build_object('plan', v_ws_plan, 'status', v_ws_status, 'subscription_status', v_status,
                       'recipes_included', v_new.recipes_included, 'amount_per_period', v_new.amount_per_period,
                       'source', p_source, 'ref', left(p_ref, 255)));
  return 'applied';
end $$;
revoke execute on function app.apply_subscription(uuid, jsonb, text, text) from public, anon, authenticated;
grant execute on function app.apply_subscription(uuid, jsonb, text, text) to service_role;

-- ─── M02: the live counts also carry the free recipe (keys added; the label keys stay for older readers) ───────────
create or replace function app.live_billable_counts(p_ws uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
  select case when not private.is_member(p_ws) then null else jsonb_build_object(
    'recipes', (select count(*) from app.families f where f.workspace_id = p_ws and f.discontinued_at is null
                and exists (select 1 from app.products p where p.family_id = f.id and p.stage <> 'discontinued')),
    'regions', (select coalesce(jsonb_agg(distinct j.parent_id), '[]'::jsonb) from app.product_nodes pn
                join ref.jurisdictions j on j.id = pn.node_id
                join app.products p on p.id = pn.product_id
                where pn.workspace_id = p_ws and p.stage <> 'discontinued'),
    'editor_seats', (select count(*) from app.memberships m where m.workspace_id = p_ws and m.ended_at is null
                     and (m.access_ends_at is null or m.access_ends_at > now())
                     and m.role in ('admin','portfolio_manager','editor')),
    'labels_used', (select a.labels_used from app.allowances a where a.workspace_id = p_ws),
    'labels_allowed', (select a.labels_allowed from app.allowances a where a.workspace_id = p_ws),
    'recipes_used', (select a.recipes_used from app.allowances a where a.workspace_id = p_ws),
    'recipes_allowed', (select a.recipes_allowed from app.allowances a where a.workspace_id = p_ws)) end
$$;
