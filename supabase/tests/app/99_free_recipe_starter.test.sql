-- T-1117 · D-34 and the decisions on #371 (abnutrivo, 1 Dec 2026): Free holds one recipe, Starter up to five.
-- Decision 2: a Free workspace that already has artworks for several recipes keeps them and starts no more.
-- Decision 3: Starter at its limit is refused with the next plan named (Basic), with no overage.
-- Decision 4: after a downgrade every recipe stays readable; only a new one is refused.
-- Decision 5: on Free, artworks for one recipe are allowed (any pack variants); a second recipe is P0032.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(42);
set local client_min_messages = warning;

-- ─── G: Free with artworks for three recipes before D-34 (Gina, admin). E: Free and empty (Elle, admin).
-- S: Starter, five recipes, no overage (Sam, admin). ─────────────────────────────────────────────────────────────
insert into auth.users (id, email) values
  ('00000000-0000-4000-8117-0000000000a1','gina@g.test'), ('00000000-0000-4000-8117-0000000000e1','elle@e.test'),
  ('00000000-0000-4000-8117-0000000000b1','sam@s.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8117-%';
insert into app.workspaces (id, name, plan, status, entitled_regions) values
  ('20000000-0000-4000-8117-00000000000a','Workspace G','free','active','{EU}'),
  ('20000000-0000-4000-8117-00000000000e','Workspace E','free','active','{EU}'),
  ('20000000-0000-4000-8117-00000000000b','Workspace S','starter','active','{EU}');
insert into app.allowances (workspace_id)
select id from app.workspaces where id::text like '20000000-0000-4000-8117-%';
insert into app.memberships (workspace_id, person_id, role) values
  ('20000000-0000-4000-8117-00000000000a','10000000-0000-4000-8117-0000000000a1','admin'),
  ('20000000-0000-4000-8117-00000000000e','10000000-0000-4000-8117-0000000000e1','admin'),
  ('20000000-0000-4000-8117-00000000000b','10000000-0000-4000-8117-0000000000b1','admin');
insert into app.subscriptions (workspace_id, stripe_customer_id, stripe_subscription_id, plan, term, status,
                               recipes_included, editor_seats, plan_recipes, amount_per_period, recipe_unit_amount,
                               overage_cap) values
  ('20000000-0000-4000-8117-00000000000b','cus_S','sub_S','starter','monthly','active',5,1,5,9900,null,null);

-- G: three recipes, each with a first artwork registered under the three-label allowance (D-03), and a fourth
-- recipe with a product and no artwork yet. The migration's backfill counted recipes_used = 3 for such a workspace.
insert into app.families (id, workspace_id, name)
select ('30000000-0000-4000-8117-00000000000' || n)::uuid, '20000000-0000-4000-8117-00000000000a', 'G recipe ' || n
from generate_series(1, 4) n;
insert into app.products (id, workspace_id, family_id, name)
select ('40000000-0000-4000-8117-00000000000' || n)::uuid, '20000000-0000-4000-8117-00000000000a',
       ('30000000-0000-4000-8117-00000000000' || n)::uuid, 'G product ' || n
from generate_series(1, 4) n;
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8117-000000000011','20000000-0000-4000-8117-00000000000a','30000000-0000-4000-8117-000000000001','G product 1, 3 kg');
insert into app.artwork_versions (workspace_id, product_id, version, file_sha256, storage_path, is_new_artwork)
select '20000000-0000-4000-8117-00000000000a', ('40000000-0000-4000-8117-00000000000' || n)::uuid, 1,
       repeat(n::text, 64), 'g/' || n || '.pdf', true
from generate_series(1, 3) n;
-- The migration's backfill statement, run again over this workspace: it sets recipes_used from the recipes with an
-- artwork, here three, whatever the counter held before.
update app.allowances set labels_used = 3, recipes_used = 0
where workspace_id = '20000000-0000-4000-8117-00000000000a';
update app.allowances a set recipes_used = private.recipes_with_artwork(a.workspace_id)
where a.workspace_id = '20000000-0000-4000-8117-00000000000a';

create function pg_temp.as_user(p text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', p, 'role', 'authenticated')::text, true) $$;
create function pg_temp.as_service() returns void language sql as $$
  select set_config('request.jwt.claims', '{"role":"service_role"}', true) $$;
create function pg_temp.err_hint(p_sql text) returns jsonb language plpgsql as $$
declare v text;
begin
  execute p_sql;
  return null;
exception when others then
  get stacked diagnostics v = pg_exception_hint;
  return nullif(v, '')::jsonb;
end $$;
grant execute on all functions in schema pg_temp to service_role, authenticated;

-- ─── Grants and shape ───────────────────────────────────────────────────────────────────────────────────────────
select ok(not has_function_privilege('authenticated', 'private.require_free_recipe(uuid,uuid,int)', 'execute')
          and not has_function_privilege('anon', 'private.require_free_recipe(uuid,uuid,int)', 'execute')
          and not has_function_privilege('authenticated', 'private.free_recipes_waiting(uuid,uuid)', 'execute')
          and not has_function_privilege('authenticated', 'private.recipes_with_artwork(uuid)', 'execute'),
          '[T-1117] the free-recipe check runs only inside the RPCs');
select is((select recipes_allowed from app.allowances where workspace_id = '20000000-0000-4000-8117-00000000000e'), 1,
          '[T-1117][B02.main] a new workspace''s free allowance is one recipe');
select lives_ok($$update app.workspaces set plan = 'starter' where id = '20000000-0000-4000-8117-00000000000b'$$,
                '[T-1117] starter is a plan a workspace can hold');

select is((select recipes_used from app.allowances where workspace_id = '20000000-0000-4000-8117-00000000000a'), 3,
          '[T-1117][B02.main] the backfill counts each recipe with an artwork once (three recipes, four products)');
select is(private.recipes_with_artwork('20000000-0000-4000-8117-00000000000e'), 0,
          '[T-1117][B02.must.2] and a workspace with no artwork counts none');

-- ─── Decision 2: a Free workspace with several recipes keeps them ────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8117-0000000000a1');
set local role authenticated;
select lives_ok($$select app.register_artwork('40000000-0000-4000-8117-000000000001', 'g/1b.pdf', repeat('a', 64))$$,
                '[T-1117][B02.must.1] a revision of an existing recipe''s artwork is accepted');
select lives_ok($$select app.register_artwork('40000000-0000-4000-8117-000000000011', 'g/11.pdf', repeat('b', 64))$$,
                '[T-1117][B02.main] a pack variant of a recipe that already has an artwork is accepted');
select throws_ok($$select app.register_artwork('40000000-0000-4000-8117-000000000004', 'g/4.pdf', repeat('c', 64))$$,
                 'P0032', null, '[T-1117][B02.fail.1] a workspace already past one recipe starts no other');
select is((select count(*)::int from app.artwork_versions where workspace_id = '20000000-0000-4000-8117-00000000000a'), 5,
          '[T-1117][B02.fail.1] nothing it had is deleted or blocked');
reset role;
select is((select (labels_used, recipes_used) from app.allowances where workspace_id = '20000000-0000-4000-8117-00000000000a'),
          (4, 3), '[T-1117][B02.must.1] the variant counts as a label, never as a recipe');
select is((select count(*)::int from app.jobs where kind = 'notify' and workspace_id = '20000000-0000-4000-8117-00000000000a'), 0,
          '[T-1117][B02.main] no email for a recipe that was already in use');

-- ─── C02: a product made from an artwork holds the free recipe while it waits for its file ───────────────────────
select pg_temp.as_user('00000000-0000-4000-8117-0000000000e1');
set local role authenticated;
create temp table t_e (k text primary key, id uuid);
insert into t_e values ('p1', app.create_product_from_artwork('20000000-0000-4000-8117-00000000000e', 'first.pdf'));
insert into t_e values ('fam', (select family_id from app.products where id = (select id from t_e where k = 'p1')));
select throws_ok($$select app.create_product_from_artwork('20000000-0000-4000-8117-00000000000e', 'other.pdf')$$,
                 'P0032', null, '[T-1117][C02.must.1] a waiting product holds the one free recipe');
select lives_ok($$select app.create_product_from_artwork('20000000-0000-4000-8117-00000000000e', 'variant.pdf',
                                                          (select id from t_e where k = 'fam'))$$,
                '[T-1117][C02.must.1] a variant of the waiting recipe is still made');
-- Review bug 3: a product made in a form, in another recipe, cannot take the recipe the waiting product holds.
insert into t_e values ('form', app.create_product('20000000-0000-4000-8117-00000000000e', 'E form', null, 'E other recipe'));
select throws_ok($$select app.register_artwork((select id from t_e where k = 'form'), 'e/f.pdf', repeat('f', 64))$$,
                 'P0032', null, '[T-1117][C02.must.1] a first artwork for another recipe is refused while a recipe waits for its file');
select is((select count(*)::int from app.artwork_versions where product_id = (select id from t_e where k = 'form')), 0,
          '[T-1117][C02.must.1] and nothing of it is registered');
select lives_ok($$select app.register_artwork((select id from t_e where k = 'p1'), 'e/1.pdf', repeat('d', 64))$$,
                '[T-1117][B02.main] the first artwork of the free recipe is accepted');
reset role;
select is((select recipes_used from app.allowances where workspace_id = '20000000-0000-4000-8117-00000000000e'), 1,
          '[T-1117][B02.main] and uses the one free recipe');
select is((select count(*)::int from app.jobs where kind = 'notify' and workspace_id = '20000000-0000-4000-8117-00000000000e'
           and idempotency_key = 'allowance:20000000-0000-4000-8117-00000000000e'), 1,
          '[T-1117][B02.main] the free recipe in use queues the one allowance_used email');

-- ─── Third review, B1: an abandoned drop is released by discontinuing it ─────────────────────────────────────────
insert into auth.users (id, email) values ('00000000-0000-4000-8117-0000000000f1','fay@f.test');
insert into app.people (id, user_id, display_name, email)
values ('10000000-0000-4000-8117-0000000000f1','00000000-0000-4000-8117-0000000000f1','fay','fay@f.test');
insert into app.workspaces (id, name, plan, status, entitled_regions)
values ('20000000-0000-4000-8117-00000000000f','Workspace F','free','active','{EU}');
insert into app.allowances (workspace_id) values ('20000000-0000-4000-8117-00000000000f');
insert into app.memberships (workspace_id, person_id, role)
values ('20000000-0000-4000-8117-00000000000f','10000000-0000-4000-8117-0000000000f1','admin');
select pg_temp.as_user('00000000-0000-4000-8117-0000000000f1');
set local role authenticated;
-- The drop whose upload never arrived, then a product made in a form in another recipe.
insert into t_e values ('stray', app.create_product_from_artwork('20000000-0000-4000-8117-00000000000f', 'stray.pdf'));
insert into t_e values ('fform', app.create_product('20000000-0000-4000-8117-00000000000f', 'F form', null, 'F recipe'));
select throws_ok($$select app.register_artwork((select id from t_e where k = 'fform'), 'f/1.pdf', repeat('1', 64))$$,
                 'P0032', null, '[T-1117][C02.must.1] while the abandoned drop waits, it holds the free recipe');
select lives_ok($$select app.set_product_stage((select id from t_e where k = 'stray'), 'discontinued', 'abandoned drop')$$,
                '[T-1117][C02.must.1] the abandoned drop is discontinued');
select lives_ok($$select app.register_artwork((select id from t_e where k = 'fform'), 'f/1.pdf', repeat('1', 64))$$,
                '[T-1117][B02.main] then the form-made product''s first artwork takes the free recipe');
select throws_ok($$select app.create_product_from_artwork('20000000-0000-4000-8117-00000000000f', 'again.pdf',
                     (select family_id from app.products where id = (select id from t_e where k = 'stray')))$$,
                 'P0032', null, '[T-1117][C02.must.1] and a discontinued drop''s family counts as a new recipe again');
reset role;
select is((select recipes_used from app.allowances where workspace_id = '20000000-0000-4000-8117-00000000000f'), 1,
          '[T-1117][B02.main] one recipe used, the one that has an artwork');

-- ─── Decision 3: Starter holds five recipes, then names Basic ────────────────────────────────────────────────────
select pg_temp.as_user('00000000-0000-4000-8117-0000000000b1');
set local role authenticated;
select lives_ok($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S ' || n, null, 'S recipe ' || n)
                  from generate_series(1, 5) n$$,
                '[T-1117] Starter takes five recipes');
select throws_ok($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S 6', null, 'S recipe 6')$$,
                 'P0034', null, '[T-1117] a sixth recipe on Starter is refused');
select is(pg_temp.err_hint($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S 6', null, 'S recipe 6')$$)
            ->> 'next_plan', 'basic', '[T-1117] and the refusal names Basic');
select lives_ok($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S 1, 3 kg',
                    (select id from app.families where name = 'S recipe 1'))$$,
                '[T-1117] a pack variant of a Starter recipe is never a sixth recipe');
reset role;
select is((select count(*)::int from app.jobs where kind = 'recipe_overage' and workspace_id = '20000000-0000-4000-8117-00000000000b'), 0,
          '[T-1117] Starter has no overage: nothing is queued');

-- ─── Decision 4: a downgrade keeps every recipe readable; only new ones are refused ─────────────────────────────
-- Basic with eight recipes moves to Starter: the mirror takes Starter's five.
update app.workspaces set plan = 'basic' where id = '20000000-0000-4000-8117-00000000000b';
select pg_temp.as_service();
set local role service_role;
select is(app.apply_subscription('20000000-0000-4000-8117-00000000000b',
            '{"customer_id":"cus_S","subscription_id":"sub_S","plan":"starter","term":"annual","status":"active",
              "editor_seats":1,"recipes_included":5,"plan_recipes":5,"amount_per_period":99000,
              "current_period_end":"2027-12-01T00:00:00Z"}', 'webhook', 'evt_t1117'),
          'applied', '[T-1117] the mirror applies a Starter subscription');
reset role;
select is((select plan from app.workspaces where id = '20000000-0000-4000-8117-00000000000b'), 'starter',
          '[T-1117] and the workspace is on Starter');
-- Review item 2 (founder, 8 Dec 2026): Starter takes no add-ons. A Basic subscription switched to Starter in the portal
-- can still carry add-on items in Stripe; the mirror keeps Starter's own five recipes and one seat all the same.
select pg_temp.as_service();
set local role service_role;
select is(app.apply_subscription('20000000-0000-4000-8117-00000000000b',
            '{"customer_id":"cus_S","subscription_id":"sub_S","plan":"starter","term":"monthly","status":"active",
              "editor_seats":2,"recipes_included":7,"plan_recipes":5,"plan_editors":1,"amount_per_period":24900,
              "current_period_end":"2027-01-01T00:00:00Z"}', 'webhook', 'evt_t1117_addons') in ('applied', 'unchanged'),
          true, '[T-1117] a Starter subscription that still carries Basic add-ons is applied');
reset role;
select is((select (recipes_included, editor_seats, plan_recipes, overage_cap)::text from app.subscriptions
           where workspace_id = '20000000-0000-4000-8117-00000000000b'), '(5,1,5,)',
          '[T-1117] capped at Starter''s five recipes and one seat, whatever add-ons Stripe holds, with no overage cap');
select pg_temp.as_service();
set local role service_role;
select is(app.apply_subscription('20000000-0000-4000-8117-00000000000b',
            '{"customer_id":"cus_S","subscription_id":"sub_S","plan":"basic","term":"monthly","status":"active",
              "editor_seats":4,"recipes_included":12,"plan_recipes":10,"plan_editors":3,"amount_per_period":34900,
              "current_period_end":"2027-01-01T00:00:00Z"}', 'webhook', 'evt_t1117_basic') in ('applied', 'unchanged'),
          true, '[T-1117] a Basic subscription with add-ons is applied');
reset role;
select is((select (recipes_included, editor_seats)::text from app.subscriptions
           where workspace_id = '20000000-0000-4000-8117-00000000000b'), '(12,4)',
          '[T-1117] and on Basic the add-ons count, as before');
select pg_temp.as_service();
set local role service_role;
select is(app.apply_subscription('20000000-0000-4000-8117-00000000000b',
            '{"customer_id":"cus_S","subscription_id":"sub_S","plan":"starter","term":"annual","status":"active",
              "editor_seats":1,"recipes_included":5,"plan_recipes":5,"plan_editors":1,"amount_per_period":99000,
              "current_period_end":"2027-12-01T00:00:00Z"}', 'webhook', 'evt_t1117_plain') in ('applied', 'unchanged'),
          true, '[T-1117] and back to Starter');
reset role;
select is((select (recipes_included, editor_seats)::text from app.subscriptions
           where workspace_id = '20000000-0000-4000-8117-00000000000b'), '(5,1)',
          '[T-1117] with its five recipes and one seat');
-- Review finding 4: Starter has no overage, whatever a price's metadata says. A monthly Starter snapshot that carries a
-- recipe price and an overage cap mirrors neither, so the sixth recipe is refused and no overage is queued.
select pg_temp.as_service();
set local role service_role;
select is(app.apply_subscription('20000000-0000-4000-8117-00000000000b',
            '{"customer_id":"cus_S","subscription_id":"sub_S","plan":"starter","term":"monthly","status":"active",
              "editor_seats":1,"recipes_included":5,"plan_recipes":5,"plan_editors":1,"amount_per_period":9900,
              "recipe_unit_amount":1500,"overage_cap":14850,
              "current_period_end":"2027-01-01T00:00:00Z"}', 'webhook', 'evt_t1117_meta') in ('applied', 'unchanged'),
          true, '[T-1117] a Starter snapshot carrying overage metadata is applied');
reset role;
select is((select (recipe_unit_amount, overage_cap)::text from app.subscriptions
           where workspace_id = '20000000-0000-4000-8117-00000000000b'), '(,)',
          '[T-1117] and mirrors no recipe price and no overage cap for Starter');
select pg_temp.as_user('00000000-0000-4000-8117-0000000000b1');
set local role authenticated;
select is(pg_temp.err_hint($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S 6', null, 'S recipe 6')$$)
            ->> 'next_plan', 'basic', '[T-1117] so the sixth recipe is refused with Basic named');
reset role;
select is((select count(*)::int from app.jobs where kind = 'recipe_overage' and workspace_id = '20000000-0000-4000-8117-00000000000b'), 0,
          '[T-1117] and no recipe overage is ever queued on Starter');
update app.workspaces set plan = 'starter' where id = '20000000-0000-4000-8117-00000000000b';
-- Three more recipes made while the workspace was on Basic.
insert into app.families (id, workspace_id, name)
select ('30000000-0000-4000-8117-0000000000b' || n)::uuid, '20000000-0000-4000-8117-00000000000b', 'S old ' || n
from generate_series(1, 3) n;
insert into app.products (workspace_id, family_id, name)
select '20000000-0000-4000-8117-00000000000b', ('30000000-0000-4000-8117-0000000000b' || n)::uuid, 'S old ' || n
from generate_series(1, 3) n;
select pg_temp.as_user('00000000-0000-4000-8117-0000000000b1');
set local role authenticated;
select is((select count(distinct family_id)::int from app.products where workspace_id = '20000000-0000-4000-8117-00000000000b'), 8,
          '[T-1117] after the downgrade all eight recipes stay readable');
select throws_ok($$select app.create_product('20000000-0000-4000-8117-00000000000b', 'S 9', null, 'S recipe 9')$$,
                 'P0034', null, '[T-1117] and only a new recipe is refused');
reset role;

select * from finish();
rollback;
