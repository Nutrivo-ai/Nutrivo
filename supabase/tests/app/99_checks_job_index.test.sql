-- Incident #661 · app.checks is indexed by job_id (migration 20261220083311), so the worker's per-job idempotency guard
-- (engine/store.py, handlers/recheck.py) and the reads of one job's checks cost what that job's rows cost, not a scan
-- of every workspace's. With many other workspaces' checks present, those lookups use the index. Synthetic rows only,
-- rolled back.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(3);
set local client_min_messages = warning;

select has_index('app', 'checks', 'checks_job', array['job_id'], 'checks is indexed by job_id');

-- Fifty workspaces of forty recipes, each with one check job over two markets: 4,000 checks over 2,000 jobs, so a
-- whole-table scan is never the cheaper plan. Not-assessed checks, as verdict_guard allows without rules.
create temp table bulk_ws as
  select ('20000000-0000-4000-8661-' || lpad(g::text, 12, '0'))::uuid as id from generate_series(1, 50) g;
insert into app.workspaces (id, name) select id, 'Workspace ' || id from bulk_ws;
create temp table bulk_pr as
  select gen_random_uuid() as id, gen_random_uuid() as fam, gen_random_uuid() as job, w.id as ws, g
  from bulk_ws w, generate_series(1, 40) g;
insert into app.families (id, workspace_id, name) select fam, ws, 'Recipe ' || g from bulk_pr;
insert into app.products (id, workspace_id, family_id, name) select id, ws, fam, 'Recipe ' || g from bulk_pr;
insert into app.jobs (id, kind, workspace_id, idempotency_key, payload)
  select job, 'check', ws, 't661-' || job, '{}' from bulk_pr;
insert into app.checks (workspace_id, job_id, product_id, node_id, ruleset_version, artwork_sha, language, label_state,
                        withheld_rule_keys)
  select ws, job, id, n.node, '0000.00-empty', repeat('a', 64), n.lang, 'not_assessed', '{TEST.I661.FIXTURE}'
  from bulk_pr, (values ('EU-DE', 'de'), ('EU-FR', 'fr')) n(node, lang);
analyze app.checks;

create function pg_temp.plan_of(q text) returns text language plpgsql as $$
declare r text; out text := '';
begin
  for r in execute 'explain (costs off) ' || q loop out := out || r || E'\n'; end loop;
  return out;
end $$;

select ok(pg_temp.plan_of(format('select 1 from app.checks where job_id = %L limit 1', (select job from bulk_pr limit 1)))
          ~ 'checks_job',
          'the worker''s idempotency guard (select 1 from app.checks where job_id = $1 limit 1) uses checks_job');
select ok(pg_temp.plan_of(format('select * from app.checks c where c.job_id = %L and c.workspace_id = %L',
                                 (select job from bulk_pr limit 1), (select ws from bulk_pr limit 1))) ~ 'checks_job',
          'reading one job''s checks in a workspace uses checks_job');

select * from finish();
rollback;
