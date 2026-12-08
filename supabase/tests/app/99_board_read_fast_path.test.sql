-- Incident #479: the read policies of app.products and app.product_nodes gained a fast path for unscoped members
-- (migration 20261208025626_board_read_policies_fast_path.sql). Every person must see exactly the rows the old
-- expression lets them see: private.can_see_product(id) for products, and can_see_product(product_id) and
-- node_in_scope(workspace_id, node_id) for product_nodes. Synthetic rows only, rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(22);
set local client_min_messages = warning;

-- A: Ed (editor, unrestricted), Fay (scoped to family A2), Sid (scoped to EU-DE), Rae (scoped to the region EU),
-- Ned (ended), Xia (access expired). B: Bo (admin). Otto: no membership. Ana: unrestricted in both A and B.
insert into auth.users (id, email) values
  ('00000000-0000-4000-8479-0000000000e1','ed@a.test'), ('00000000-0000-4000-8479-0000000000e2','fay@a.test'),
  ('00000000-0000-4000-8479-0000000000e3','sid@a.test'), ('00000000-0000-4000-8479-0000000000e4','rae@a.test'),
  ('00000000-0000-4000-8479-0000000000d1','ned@a.test'), ('00000000-0000-4000-8479-0000000000d2','xia@a.test'),
  ('00000000-0000-4000-8479-0000000000b1','bo@b.test'), ('00000000-0000-4000-8479-0000000000c1','otto@c.test'),
  ('00000000-0000-4000-8479-0000000000f1','ana@ab.test');
insert into app.people (id, user_id, display_name, email)
select ('10000000' || substr(u.id::text, 9))::uuid, u.id, split_part(u.email, '@', 1), u.email
from auth.users u where u.id::text like '00000000-0000-4000-8479-%';
insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8479-00000000000a','Workspace A'), ('20000000-0000-4000-8479-00000000000b','Workspace B');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8479-00000000000a','20000000-0000-4000-8479-00000000000a','Family A'),
  ('30000000-0000-4000-8479-0000000000a2','20000000-0000-4000-8479-00000000000a','Family A2'),
  ('30000000-0000-4000-8479-00000000000b','20000000-0000-4000-8479-00000000000b','Family B');
insert into app.memberships (workspace_id, person_id, role, scope_family_ids, scope_node_ids) values
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000e1','editor',null,null),
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000e2','editor','{30000000-0000-4000-8479-0000000000a2}',null),
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000e3','viewer',null,'{EU-DE}'),
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000e4','viewer',null,'{EU}'),
  ('20000000-0000-4000-8479-00000000000b','10000000-0000-4000-8479-0000000000b1','admin',null,null),
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000f1','viewer',null,null),
  ('20000000-0000-4000-8479-00000000000b','10000000-0000-4000-8479-0000000000f1','viewer',null,null);
insert into app.memberships (workspace_id, person_id, role, ended_at, access_ends_at) values
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000d1','editor', now() - interval '1 day', null),
  ('20000000-0000-4000-8479-00000000000a','10000000-0000-4000-8479-0000000000d2','viewer', null, now() - interval '1 hour');

insert into app.products (id, workspace_id, family_id, name, stage, species, life_stage, format)
select v.id::uuid, v.ws::uuid, v.fam::uuid, v.name, 'active', 'dog', 'adult', 'dry'
from (values
  ('40000000-0000-4000-8479-0000000000a1','20000000-0000-4000-8479-00000000000a','30000000-0000-4000-8479-00000000000a','P1'),
  ('40000000-0000-4000-8479-0000000000a2','20000000-0000-4000-8479-00000000000a','30000000-0000-4000-8479-0000000000a2','P2'),
  ('40000000-0000-4000-8479-0000000000b1','20000000-0000-4000-8479-00000000000b','30000000-0000-4000-8479-00000000000b','Q')
) v(id, ws, fam, name);

-- Markets. A row whose workspace (B) is not its product's (A) is refused since incident #8 X1 (composite key
-- product_nodes_product_id_fkey), so it is asserted refused below instead of seeded.
insert into app.product_nodes (product_id, node_id, workspace_id, label_state, registration_state)
select p::uuid, n, w::uuid, 'not_assessed', 'not_required' from (values
  ('40000000-0000-4000-8479-0000000000a1','EU-DE','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000a1','EU-FR','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000a1','EU','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000a1','US-TX','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000a2','EU-DE','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000a2','UK-GB','20000000-0000-4000-8479-00000000000a'),
  ('40000000-0000-4000-8479-0000000000b1','EU-DE','20000000-0000-4000-8479-00000000000b')
) v(p, n, w);
select throws_ok($$insert into app.product_nodes (product_id, node_id, workspace_id)
                   values ('40000000-0000-4000-8479-0000000000a2', 'EU-NL', '20000000-0000-4000-8479-00000000000b')$$,
                 '23503', null, '[BE-02] a market filed under B for A''s product is refused (incident #8 X1)');

create function pg_temp.as_user(p_sub text) returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', '00000000-0000-4000-8479-0000000000' || p_sub,
                                                            'role', 'authenticated')::text, true)
$$;
-- What each person sees through the policies (as authenticated) and what the old expressions answer (as the owner,
-- with the same claims), over the fixture rows only.
create function pg_temp.seen_products() returns setof text language sql as $$
  select right(id::text, 2) from app.products where id::text like '40000000-0000-4000-8479-%' order by 1
$$;
create function pg_temp.old_products() returns setof text language sql as $$
  select right(id::text, 2) from app.products
  where id::text like '40000000-0000-4000-8479-%' and private.can_see_product(id) order by 1
$$;
create function pg_temp.seen_nodes() returns setof text language sql as $$
  select right(product_id::text, 2) || ':' || node_id || ':' || right(workspace_id::text, 1) from app.product_nodes
  where product_id::text like '40000000-0000-4000-8479-%' order by 1
$$;
create function pg_temp.old_nodes() returns setof text language sql as $$
  select right(product_id::text, 2) || ':' || node_id || ':' || right(workspace_id::text, 1) from app.product_nodes
  where product_id::text like '40000000-0000-4000-8479-%'
    and private.can_see_product(product_id) and private.node_in_scope(workspace_id, node_id) order by 1
$$;
grant execute on all functions in schema pg_temp to authenticated;

-- ─── Grants ─────────────────────────────────────────────────────────────────────────────────────────────────────
select ok(has_function_privilege('authenticated', 'private.unscoped_workspaces()', 'execute')
          and not has_function_privilege('anon', 'private.unscoped_workspaces()', 'execute')
          and has_function_privilege('authenticated', 'private.unscoped_products()', 'execute')
          and not has_function_privilege('anon', 'private.unscoped_products()', 'execute'),
          '[BE-02] the fast-path helpers: authenticated may execute them, anon may not');
select ok((select bool_and(p.prosecdef and p.proconfig @> array['search_path=""'] and p.provolatile = 's')
           from pg_proc p where p.oid in ('private.unscoped_workspaces()'::regprocedure, 'private.unscoped_products()'::regprocedure)),
          '[BE-02] the fast-path helpers are security definer, stable, with an empty search_path');

-- ─── For every person: the rows the policies show are the rows the old expressions allow ───────────────────────
create temp table people_under_test (sub text) on commit drop;
insert into people_under_test values ('e1'), ('e2'), ('e3'), ('e4'), ('d1'), ('d2'), ('b1'), ('c1'), ('f1');
grant select on people_under_test to authenticated;

create temp table expected (sub text, kind text, rows text[]) on commit drop;
grant select on expected to authenticated;
do $$
declare s text;
begin
  for s in select sub from people_under_test loop
    perform pg_temp.as_user(s);
    insert into expected values (s, 'products', array(select pg_temp.old_products())),
                                (s, 'nodes', array(select pg_temp.old_nodes()));
  end loop;
end $$;

select pg_temp.as_user('e1');
set local role authenticated;
select is(array(select pg_temp.seen_products()), (select rows from expected where sub = 'e1' and kind = 'products'),
          '[BE-02] unrestricted member: products as before');
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'e1' and kind = 'nodes'),
          '[BE-02] unrestricted member: markets as before');
select is(array(select pg_temp.seen_nodes()), array['a1:EU-DE:a','a1:EU-FR:a','a1:EU:a','a1:US-TX:a','a2:EU-DE:a','a2:UK-GB:a'],
          '[BE-02] unrestricted member of A: every market of A, never the row filed under workspace B');
reset role;

select pg_temp.as_user('e2');
set local role authenticated;
select is(array(select pg_temp.seen_products()), (select rows from expected where sub = 'e2' and kind = 'products'),
          '[BE-02] family-scoped member: products as before');
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'e2' and kind = 'nodes'),
          '[BE-02] family-scoped member: markets as before');
select is(array(select pg_temp.seen_products()), array['a2'], '[BE-02] family-scoped member sees only their family''s product');
reset role;

select pg_temp.as_user('e3');
set local role authenticated;
select is(array(select pg_temp.seen_products()), (select rows from expected where sub = 'e3' and kind = 'products'),
          '[BE-02] market-scoped member: products as before');
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'e3' and kind = 'nodes'),
          '[BE-02] market-scoped member: markets as before');
reset role;

select pg_temp.as_user('e4');
set local role authenticated;
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'e4' and kind = 'nodes'),
          '[BE-02] region-scoped member: markets as before');
reset role;

select pg_temp.as_user('d1');
set local role authenticated;
select is(array(select pg_temp.seen_products()), '{}'::text[], '[BE-02] ended membership: no products');
select is(array(select pg_temp.seen_nodes()), '{}'::text[], '[BE-02] ended membership: no markets');
reset role;

select pg_temp.as_user('d2');
set local role authenticated;
select is(array(select pg_temp.seen_products()), '{}'::text[], '[BE-02] expired access: no products');
select is(array(select pg_temp.seen_nodes()), '{}'::text[], '[BE-02] expired access: no markets');
reset role;

select pg_temp.as_user('b1');
set local role authenticated;
select is(array(select pg_temp.seen_products()), (select rows from expected where sub = 'b1' and kind = 'products'),
          '[BE-02] another workspace''s admin: products as before');
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'b1' and kind = 'nodes'),
          '[BE-02] another workspace''s admin: markets as before');
select is(array(select pg_temp.seen_nodes()), array['b1:EU-DE:b'],
          '[BE-02] cross-workspace: B''s admin never sees A''s product through a row filed under B');
reset role;

select pg_temp.as_user('c1');
set local role authenticated;
select is(array(select pg_temp.seen_products()) || array(select pg_temp.seen_nodes()), '{}'::text[],
          '[BE-02] a person with no membership sees nothing');
reset role;

select pg_temp.as_user('f1');
set local role authenticated;
select is(array(select pg_temp.seen_products()), (select rows from expected where sub = 'f1' and kind = 'products'),
          '[BE-02] unrestricted in two workspaces: products as before');
select is(array(select pg_temp.seen_nodes()), (select rows from expected where sub = 'f1' and kind = 'nodes'),
          '[BE-02] unrestricted in two workspaces: markets as before');
reset role;

select * from finish();
rollback;
