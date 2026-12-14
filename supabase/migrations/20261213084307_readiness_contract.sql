-- T-1203 (D-44): one shared read and readiness contract for the UI and the assistant (founder: "yes" to the proposal
-- on #503). Four read RPCs, security invoker so RLS, market scope and the plan gate apply exactly as on the web's own
-- reads; and app.request_check refuses an artwork whose extraction is not finished (P0053).
--
-- app.check_readiness(product) → {ready, blockers: [{code, detail}]}: every blocker at once, in request_check's order:
--   P0002 no artwork · P0003 no released ruleset · 22023 no markets · P0053 the latest artwork's extraction is queued
--   or running. A failed extraction is not a blocker: the check withholds what was not read.
-- app.market_verdict(product, node) → jsonb: the states from app.product_nodes and app.rollup_state, never
--   recomputed; clear only where every market under the node has a latest check and every one of them is clear, and
--   its counts hold each market to the same proof (private.latest_job_clear).
-- app.report_findings(product, node): every finding of each market's latest check job, per language panel.
-- app.fix_items(product): the action-needed findings of each market's latest check job, as the Fix screen lists them.
-- A market whose region is not in the workspace's plan (app.workspaces.entitled_regions) returns nothing (J04.must.1).

-- ─── The plan gate, as apps/web/src/lib/plan/regions.ts applies it: a market's region is its parent, or itself ──
create function private.node_in_plan(p_ws uuid, p_node text) returns boolean
language sql stable set search_path = '' as $fn$
  select exists (select 1 from ref.jurisdictions j join app.workspaces w on w.id = p_ws
                 where j.id = p_node and coalesce(j.parent_id, j.id) = any(w.entitled_regions))
$fn$;
revoke all on function private.node_in_plan(uuid, text) from public, anon;
grant execute on function private.node_in_plan(uuid, text) to authenticated, service_role;

-- ─── Each market's latest check job: the checks of app.product_nodes.last_check_job_id, nothing older ───────────
create function private.latest_checks(p_product uuid, p_node text default null)
returns setof app.checks language sql stable set search_path = '' as $fn$
  select c.* from app.product_nodes pn
  join ref.jurisdictions j on j.id = pn.node_id
  join app.checks c on c.product_id = pn.product_id and c.node_id = pn.node_id and c.job_id = pn.last_check_job_id
  where pn.product_id = p_product
    and (p_node is null or j.id = p_node or j.parent_id = p_node)
    and private.node_in_plan(pn.workspace_id, pn.node_id)
$fn$;
revoke all on function private.latest_checks(uuid, text) from public, anon;
grant execute on function private.latest_checks(uuid, text) to authenticated, service_role;

-- ─── The proof Clear needs, per market: a latest check job, and every check of it clear ─────────────────────────
-- One helper for market_verdict's states and its counts, so a count never says Clear where the verdict withholds it.
create function private.latest_job_clear(p_product uuid, p_node text) returns boolean
language sql stable set search_path = '' as $fn$
  select exists (select 1 from app.product_nodes pn
                 join app.checks c on c.product_id = pn.product_id and c.node_id = pn.node_id
                                  and c.job_id = pn.last_check_job_id
                 where pn.product_id = p_product and pn.node_id = p_node)
     and not exists (select 1 from app.product_nodes pn
                     join app.checks c on c.product_id = pn.product_id and c.node_id = pn.node_id
                                      and c.job_id = pn.last_check_job_id
                     where pn.product_id = p_product and pn.node_id = p_node and c.label_state <> 'clear')
$fn$;
revoke all on function private.latest_job_clear(uuid, text) from public, anon;
grant execute on function private.latest_job_clear(uuid, text) to authenticated, service_role;

-- ─── Readiness ─────────────────────────────────────────────────────────────────────────────────────────────────────
create function app.check_readiness(p_product uuid) returns jsonb
language plpgsql stable security invoker set search_path = '' as $fn$
declare v_av uuid; v_ruleset text; v_job text; v_blockers jsonb := '[]'::jsonb;
begin
  if private.person_id() is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  select av.id into v_av from app.artwork_versions av where av.product_id = p_product order by av.version desc limit 1;
  if v_av is null then
    v_blockers := v_blockers || jsonb_build_object('code', 'P0002', 'detail', 'this product has no artwork to check yet');
  end if;
  -- The same ruleset app.request_check pins.
  select rv.id into v_ruleset from ref.ruleset_versions rv order by rv.released_at desc limit 1;
  if v_ruleset is null then
    v_blockers := v_blockers || jsonb_build_object('code', 'P0003', 'detail', 'no ruleset has been released');
  end if;
  -- Under the person's own session: the markets RLS shows them are the ones they may check.
  if not exists (select 1 from app.product_nodes pn where pn.product_id = p_product) then
    v_blockers := v_blockers || jsonb_build_object('code', '22023', 'detail', 'this product has no markets you can check');
  end if;
  if v_av is not null then
    select j.status into v_job from app.jobs j
    where j.kind = 'extract' and j.product_id = p_product and j.payload->>'artwork_version_id' = v_av::text
      and j.status in ('queued', 'running')
    order by j.created_at desc limit 1;
    if v_job is not null then
      v_blockers := v_blockers || jsonb_build_object('code', 'P0053',
        'detail', format('the artwork''s extraction is %s; check it once it has finished', v_job));
    end if;
  end if;
  return jsonb_build_object('ready', jsonb_array_length(v_blockers) = 0, 'blockers', v_blockers);
end $fn$;
revoke all on function app.check_readiness(uuid) from public, anon;
grant execute on function app.check_readiness(uuid) to authenticated, service_role;

-- ─── request_check: same signature and body as the live one, plus P0053 after P0003 ──────────────────────────────
create or replace function app.request_check(p_product uuid, p_nodes text[] default null)
returns uuid language plpgsql security definer set search_path = '' as $fn$
declare v_ws uuid; v_av uuid; v_sha text; v_ruleset text; v_class uuid; v_nodes text[]; v_formula text; v_job uuid;
        v_extract text;
begin
  if private.person_id() is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  v_nodes := private.request_markets(p_product, p_nodes);
  select pr.workspace_id into v_ws from app.products pr where pr.id = p_product;
  select av.id, av.file_sha256 into v_av, v_sha from app.artwork_versions av
  where av.product_id = p_product order by av.version desc limit 1;
  if v_av is null then raise exception 'this product has no artwork to check yet' using errcode = 'P0002'; end if;
  select rv.id into v_ruleset from ref.ruleset_versions rv order by rv.released_at desc limit 1;
  if v_ruleset is null then raise exception 'no ruleset has been released' using errcode = 'P0003'; end if;
  -- T-1203: the check reads the extraction, so it waits for it rather than retrying in the worker until it fails.
  select j.status into v_extract from app.jobs j
  where j.kind = 'extract' and j.product_id = p_product and j.payload->>'artwork_version_id' = v_av::text
    and j.status in ('queued', 'running')
  order by j.created_at desc limit 1;
  if v_extract is not null then
    raise exception 'the artwork''s extraction is %; check it once it has finished', v_extract using errcode = 'P0053';
  end if;
  select c.id into v_class from app.classifications c where c.product_id = p_product order by c.created_at desc limit 1;
  v_formula := private.formula_digest(p_product);
  v_job := private.enqueue('check', v_ws,
    format('check:%s:%s:%s:%s:%s:%s', p_product, v_sha, v_ruleset, coalesce(v_class::text, '-'),
           array_to_string(v_nodes, ','), v_formula),
    jsonb_build_object('product_id', p_product, 'artwork_version_id', v_av, 'ruleset_version', v_ruleset,
                       'classification_id', v_class, 'node_ids', to_jsonb(v_nodes), 'formula_digest', v_formula));
  perform private.write_audit(v_ws, 'check.requested', 'product', p_product::text, null,
                              jsonb_build_object('job_id', v_job, 'node_ids', to_jsonb(v_nodes)), v_ruleset);
  return v_job;
end $fn$;

-- ─── The verdict of one market (or a region over its markets) ─────────────────────────────────────────────────────
create function app.market_verdict(p_product uuid, p_node text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $fn$
declare v_ws uuid; v_pn app.product_nodes; v_last app.checks; v_display text; v_label text; v_unproven boolean;
        v_counts jsonb;
begin
  select pr.workspace_id into v_ws from app.products pr where pr.id = p_product;
  if v_ws is null or not private.node_in_plan(v_ws, p_node) then return null; end if;
  if not exists (select 1 from app.product_nodes pn join ref.jurisdictions j on j.id = pn.node_id
                 where pn.product_id = p_product and (j.id = p_node or j.parent_id = p_node)) then
    return null;
  end if;
  select * into v_pn from app.product_nodes pn where pn.product_id = p_product and pn.node_id = p_node;
  select * into v_last from private.latest_checks(p_product, p_node) c order by c.at desc limit 1;
  -- Non-negotiables 3 and 8: clear only where every market under the node has a latest check job, and every check
  -- of it is clear (private.latest_job_clear). The state is the database's; this only ever withholds it, never raises it.
  v_unproven := exists (
    select 1 from app.product_nodes pn join ref.jurisdictions j on j.id = pn.node_id
    where pn.product_id = p_product and (j.id = p_node or j.parent_id = p_node)
      and not private.latest_job_clear(p_product, pn.node_id));
  v_display := app.rollup_state(p_product, p_node);
  if v_display = 'clear' and v_unproven then v_display := 'not_assessed'; end if;
  v_label := v_pn.label_state;
  if v_label = 'clear' and not private.latest_job_clear(p_product, p_node) then v_label := 'not_assessed'; end if;
  -- Each market counted by the state its own verdict shows: Clear only with the same proof.
  with m as (
    select case when pn.display_state = 'clear' and not private.latest_job_clear(p_product, pn.node_id)
                then 'not_assessed' else pn.display_state end as s
    from app.product_nodes pn join ref.jurisdictions j on j.id = pn.node_id
    where pn.product_id = p_product and (j.id = p_node or j.parent_id = p_node))
  select jsonb_build_object(
           'clear', count(*) filter (where m.s = 'clear'),
           'action_needed', count(*) filter (where m.s = 'action'),
           'not_assessed', count(*) filter (where m.s = 'not_assessed'),
           'blocked', count(*) filter (where m.s = 'blocked'))
    into v_counts
  from m;
  return jsonb_build_object(
    'product_id', p_product, 'node_id', p_node,
    'label_state', v_label, 'registration_state', v_pn.registration_state, 'display_state', v_display,
    'ruleset_version', v_last.ruleset_version, 'check_id', v_last.id, 'checked_at', v_last.at,
    'artwork_sha', v_last.artwork_sha, 'counts', v_counts);
end $fn$;
revoke all on function app.market_verdict(uuid, text) from public, anon;
grant execute on function app.market_verdict(uuid, text) to authenticated, service_role;

-- ─── Every finding of the latest check job, per language panel ───────────────────────────────────────────────────
-- The proposal's columns (check_id, panel_language, state, provenance, rule_key, gap_id, reason_code, citation,
-- confidence) and the ones the verdict screen shows (id, node_id, kind, message, recommended_action).
create function app.report_findings(p_product uuid, p_node text)
returns table (check_id uuid, panel_language text, state text, provenance text, rule_key text, gap_id text,
               reason_code text, citation text, confidence numeric, id uuid, node_id text, kind text, message text,
               recommended_action text)
language sql stable security invoker set search_path = '' as $fn$
  select f.check_id, coalesce(f.language, c.language), f.state, f.provenance, f.rule_key, f.gap_id, f.reason_code,
         f.citation, f.confidence, f.id, f.node_id, f.kind, f.message, f.recommended_action
  from private.latest_checks(p_product, p_node) c
  join app.check_findings f on f.check_id = c.id and f.workspace_id = c.workspace_id
  where f.rule_key is not null or f.gap_id is not null
  order by f.node_id, coalesce(f.language, c.language), f.created_at, f.id
$fn$;
revoke all on function app.report_findings(uuid, text) from public, anon;
grant execute on function app.report_findings(uuid, text) to authenticated, service_role;

-- ─── The Fix screen's action-needed findings: each market's latest check job ─────────────────────────────────────
-- The proposal's columns (node_id, panel_language, rule_key, gap_id, reason_code, state, provenance, text_object_id,
-- bbox_mm) and the ones the Fix screen places and words them with.
create function app.fix_items(p_product uuid)
returns table (node_id text, panel_language text, rule_key text, gap_id text, reason_code text, state text,
               provenance text, text_object_id uuid, bbox_mm numeric[], id uuid, check_id uuid, rule_version integer,
               citation text, message text, recommended_action text, panel_id uuid, language text,
               measured_mm numeric, required_mm numeric, confidence numeric, created_at timestamptz)
language sql stable security invoker set search_path = '' as $fn$
  select f.node_id, coalesce(f.language, c.language), f.rule_key, f.gap_id, f.reason_code, f.state, f.provenance,
         f.text_object_id, f.bbox_mm, f.id, f.check_id, f.rule_version, f.citation, f.message, f.recommended_action,
         f.panel_id, f.language, f.measured_mm, f.required_mm, f.confidence, f.created_at
  from private.latest_checks(p_product) c
  join app.check_findings f on f.check_id = c.id and f.workspace_id = c.workspace_id
  where f.state = 'action' and (f.rule_key is not null or f.gap_id is not null)
  order by f.node_id, coalesce(f.language, c.language), f.created_at, f.id
$fn$;
revoke all on function app.fix_items(uuid) from public, anon;
grant execute on function app.fix_items(uuid) to authenticated, service_role;
