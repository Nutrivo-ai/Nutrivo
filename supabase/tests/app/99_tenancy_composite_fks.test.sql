-- Incident #8, X1 (non-negotiable 1) · Even through the service-role (worker) path, a row in one workspace can no
-- longer point at a product, check or other parent of another workspace (migration 20261208124609): every
-- single-column key between workspace-scoped app tables has a composite (workspace_id, col) twin, and a report's
-- check_ids must be checks of its own workspace and product. Normal same-workspace inserts still work.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(13);
set local client_min_messages = warning;

-- Structural: no single-column key between workspace-scoped app tables lacks its composite twin.
select is(array(
  select c.conrelid::regclass::text || '.' || a.attname
  from pg_constraint c
  join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1]
  where c.connamespace = 'app'::regnamespace and c.contype = 'f' and array_length(c.conkey, 1) = 1
    and c.confrelid <> 'app.workspaces'::regclass
    and exists (select 1 from pg_attribute x where x.attrelid = c.conrelid and x.attname = 'workspace_id' and not x.attisdropped)
    and exists (select 1 from pg_attribute x where x.attrelid = c.confrelid and x.attname = 'workspace_id' and not x.attisdropped)
    and not exists (
      select 1 from pg_constraint t
      where t.conrelid = c.conrelid and t.confrelid = c.confrelid and t.contype = 'f' and t.convalidated
        and (select array_agg(attname order by attname) from pg_attribute where attrelid = t.conrelid and attnum = any (t.conkey))
            = (select array_agg(n order by n) from unnest(array['workspace_id', a.attname]) n))
  order by 1), '{}'::text[], '[X1] every key between workspace-scoped app tables has a validated (workspace_id, col) twin');

insert into app.workspaces (id, name) values
  ('20000000-0000-4000-8008-00000000000a', 'Workspace A'), ('20000000-0000-4000-8008-00000000000b', 'Workspace B');
insert into app.families (id, workspace_id, name) values
  ('30000000-0000-4000-8008-00000000000a', '20000000-0000-4000-8008-00000000000a', 'Family A'),
  ('30000000-0000-4000-8008-00000000000b', '20000000-0000-4000-8008-00000000000b', 'Family B');
insert into app.products (id, workspace_id, family_id, name) values
  ('40000000-0000-4000-8008-00000000000a', '20000000-0000-4000-8008-00000000000a', '30000000-0000-4000-8008-00000000000a', 'PA'),
  ('40000000-0000-4000-8008-00000000000b', '20000000-0000-4000-8008-00000000000b', '30000000-0000-4000-8008-00000000000b', 'PB');

set local role service_role;

select throws_ok($$insert into app.products (workspace_id, family_id, name)
                   values ('20000000-0000-4000-8008-00000000000a', '30000000-0000-4000-8008-00000000000b', 'X')$$,
                 '23503', null, '[X1] a product in A cannot sit in B''s family');

-- product_nodes
select throws_ok($$insert into app.product_nodes (product_id, node_id, workspace_id)
                   values ('40000000-0000-4000-8008-00000000000b', 'EU-DE', '20000000-0000-4000-8008-00000000000a')$$,
                 '23503', null, '[X1] a product_node in A for B''s product is refused');
select lives_ok($$insert into app.product_nodes (product_id, node_id, workspace_id)
                  values ('40000000-0000-4000-8008-00000000000a', 'EU-DE', '20000000-0000-4000-8008-00000000000a')$$,
                '[X1] a product_node in A for A''s product is accepted');

-- checks
select throws_ok($$insert into app.checks (workspace_id, product_id, node_id, ruleset_version, label_state)
                   values ('20000000-0000-4000-8008-00000000000a', '40000000-0000-4000-8008-00000000000b', 'EU-DE',
                           '0000.00-empty', 'not_assessed')$$,
                 '23503', null, '[X1] a check in A for B''s product is refused');
select lives_ok($$insert into app.checks (id, workspace_id, product_id, node_id, ruleset_version, label_state) values
                  ('50000000-0000-4000-8008-00000000000a', '20000000-0000-4000-8008-00000000000a',
                   '40000000-0000-4000-8008-00000000000a', 'EU-DE', '0000.00-empty', 'not_assessed'),
                  ('50000000-0000-4000-8008-00000000000b', '20000000-0000-4000-8008-00000000000b',
                   '40000000-0000-4000-8008-00000000000b', 'EU-DE', '0000.00-empty', 'not_assessed')$$,
                '[X1] checks in their own product''s workspace are accepted');

-- check_findings
select throws_ok($$insert into app.check_findings (workspace_id, check_id, product_id, node_id, state, provenance,
                                                    message, rule_key)
                   values ('20000000-0000-4000-8008-00000000000a', '50000000-0000-4000-8008-00000000000b',
                           '40000000-0000-4000-8008-00000000000a', 'EU-DE', 'info', 'authored_definition', 'm',
                           'x1.test')$$,
                 'P0046', null, '[X1] a finding in A on B''s check is refused (finding_scope_guard, then the composite key)');
select lives_ok($$insert into app.check_findings (workspace_id, check_id, product_id, node_id, state, provenance,
                                                   message, rule_key)
                  values ('20000000-0000-4000-8008-00000000000a', '50000000-0000-4000-8008-00000000000a',
                          '40000000-0000-4000-8008-00000000000a', 'EU-DE', 'info', 'authored_definition', 'm',
                          'x1.test')$$,
                '[X1] a finding in A on A''s check is accepted');

-- reports
select throws_ok($$insert into app.reports (workspace_id, product_id, node_id, ref, check_ids, ruleset_version,
                                             artwork_sha, has_not_assessed)
                   values ('20000000-0000-4000-8008-00000000000a', '40000000-0000-4000-8008-00000000000b', 'EU-DE',
                           'nv-x1-reference-000000000001', '{}', '0000.00-empty', 'sha-x1', true)$$,
                 '23503', null, '[X1] a report in A for B''s product is refused');
select throws_ok($$insert into app.reports (workspace_id, product_id, node_id, ref, check_ids, ruleset_version,
                                             artwork_sha, has_not_assessed)
                   values ('20000000-0000-4000-8008-00000000000a', '40000000-0000-4000-8008-00000000000a', 'EU-DE',
                           'nv-x1-reference-000000000002', '{50000000-0000-4000-8008-00000000000b}', '0000.00-empty',
                           'sha-x1', true)$$,
                 '22023', null, '[X1] a report in A citing B''s check is refused');
select lives_ok($$insert into app.reports (workspace_id, product_id, node_id, ref, check_ids, ruleset_version,
                                            artwork_sha, has_not_assessed)
                  values ('20000000-0000-4000-8008-00000000000a', '40000000-0000-4000-8008-00000000000a', 'EU-DE',
                          'nv-x1-reference-000000000003', '{50000000-0000-4000-8008-00000000000a}', '0000.00-empty',
                          'sha-x1', true)$$,
                '[X1] a report in A on A''s product citing A''s check is accepted');

reset role;

-- What survived the refused inserts is consistent: nothing filed outside its product's workspace.
select is((select count(*)::int from app.reports where workspace_id = '20000000-0000-4000-8008-00000000000a'
             and product_id <> '40000000-0000-4000-8008-00000000000a'), 0,
          '[X1] no report in A names a product outside A');
select is((select count(*)::int from app.product_nodes pn join app.products p on p.id = pn.product_id
            where pn.workspace_id <> p.workspace_id), 0,
          '[X1] no product_node anywhere is filed outside its product''s workspace');

select * from finish();
rollback;
