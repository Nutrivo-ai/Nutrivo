-- Incident #479 (nightly load budgets; first measured on #348 and #459): the board of a 300-recipe workspace misses
-- its p95 budget (spec/nfr.yaml performance.board_300_recipes_p95_ms). After #315 flattened private.can_see_product,
-- the board's two reads still pay for their read policies row by row: app.product_nodes calls can_see_product and
-- node_in_scope (two security-definer calls, each an exists over memberships and people) for every one of 900 rows,
-- app.products calls can_see_product for every one of 300. Locally that is 30-35 ms and 7 ms single-threaded, and
-- 148 ms and 43 ms mean under the load's four concurrent boards (pg_stat_statements), the largest part of the
-- board's time in the database.
--
-- The fast path: the workspaces where the caller holds an active membership with neither a family nor a node scope,
-- computed once per query (a hashed InitPlan over private.unscoped_workspaces()), and the products of those
-- workspaces (private.unscoped_products()). Each policy becomes `fast path OR the expression it had`:
--   - products:      workspace_id in U                          implies can_see_product(id)
--   - product_nodes: workspace_id in U and product_id in P(U)   implies can_see_product(product_id) (the product's own
--                    workspace is in U) and node_in_scope(workspace_id, node_id) (the row's workspace is in U)
-- so the fast path only answers true where the old expression already did, and the old expression still decides every
-- other row (scoped, ended and expired memberships, people with no membership). The same rows are visible to everyone;
-- pgTAP (supabase/tests/app/99_board_read_fast_path.test.sql) compares both for every fixture person, including a
-- product_nodes row whose workspace differs from its product's. Measured: product_nodes 30-35 ms -> under 1 ms,
-- products 7 ms -> under 1 ms (300 recipes, single-threaded, local).
--
-- Expand only: two helpers added, two policies altered in place (same name, command and role). checks and
-- check_findings keep their policies.

create function private.unscoped_workspaces() returns setof uuid
language sql stable security definer set search_path = '' as $$
  -- The workspaces where the caller sees every product and every market: an active membership with no scope.
  select m.workspace_id from app.memberships m join app.people p on p.id = m.person_id
  where p.user_id = auth.uid() and m.ended_at is null
    and (m.access_ends_at is null or m.access_ends_at > now())
    and m.scope_family_ids is null and m.scope_node_ids is null
$$;

create function private.unscoped_products() returns setof uuid
language sql stable security definer set search_path = '' as $$
  -- The products of those workspaces, by the product's own workspace_id.
  select pr.id from app.products pr where pr.workspace_id in (select private.unscoped_workspaces())
$$;

revoke execute on function private.unscoped_workspaces() from public, anon;
revoke execute on function private.unscoped_products() from public, anon;
grant execute on function private.unscoped_workspaces() to authenticated, service_role;
grant execute on function private.unscoped_products() to authenticated, service_role;

alter policy read_scoped on app.products
  using (workspace_id in (select private.unscoped_workspaces()) or private.can_see_product(id));

alter policy read_scoped on app.product_nodes
  using ((workspace_id in (select private.unscoped_workspaces()) and product_id in (select private.unscoped_products()))
         or (private.can_see_product(product_id) and private.node_in_scope(workspace_id, node_id)));
