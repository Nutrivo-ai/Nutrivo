-- T-1136 (#601) · The register of feed additives by jurisdiction, expand step (D-43, D-48; docs/14 question 4).
--
-- ref.feed_additives held the EU register only, keyed by the identification number. Great Britain has its own register
-- (FSA and FSS) that uses the same numbers, so a row is now (jurisdiction, id): the same number in two registers is two
-- rows. A panel reads the register of its node or its region in its own tree (private.jurisdiction_tree, as T-1154),
-- never another one: an EU row never serves UK-GB, a UK-GB row never serves the EU, and UK-NI, NO-NO and CH-CH read
-- none until their own is imported (the additive is then unknown: withheld, never Clear).
--
-- A formula line keeps the identification number the person picked (additive_ref) and gains the register it was picked
-- from (additive_jurisdiction), which only keeps the reference whole. The worker looks the number up in the register of
-- each market it judges, so one formula serves a product sold in the EU and in Great Britain. The formula digest is
-- unchanged, so no pending check is invalidated.
--
-- This step is additive and works with the previous worker and web release: existing rows are EU, the old key and its
-- foreign key stay, and a row that names no register is EU. Until the contract step, which ships in a later release, the
-- database holds the EU register only (feed_additives_eu_until_contract): the previous worker looks a number up in every
-- register, so a GB row must not exist while a deploy or a rollback can still run it. RLS, policies and grants on both
-- tables are unchanged.

-- ─── 1. Columns ─────────────────────────────────────────────────────────────────────────────────
-- Every row so far came from the EU register (T-202). Stop rather than label a row that did not.
do $$
begin
  if exists (select 1 from ref.feed_additives a left join ref.sources s on s.id = a.source_id
             where s.id is null or s.kind <> 'register' or s.licence <> 'eu_reuse') then
    raise exception 'T-1136: a feed additive was not imported from the EU register; a person must say which '
      'jurisdiction it belongs to before this migration runs' using errcode = '22023';
  end if;
end $$;
alter table ref.feed_additives
  add column jurisdiction text not null default 'EU' references ref.jurisdictions(id);
-- D-48: nothing is held on the umbrella UK; its two markets have different registers.
alter table ref.feed_additives add constraint feed_additives_never_on_uk check (jurisdiction <> 'UK');
alter table ref.feed_additives add constraint feed_additives_jurisdiction_id_key unique (jurisdiction, id);
alter table ref.feed_additives add constraint feed_additives_eu_until_contract check (jurisdiction = 'EU');
comment on column ref.feed_additives.jurisdiction is
  'T-1136: the node whose register this row was imported from (EU, UK-GB). A panel reads its node or its region only.';

alter table app.formula_lines add column additive_jurisdiction text;
update app.formula_lines set additive_jurisdiction = 'EU' where additive_ref is not null;
comment on column app.formula_lines.additive_jurisdiction is
  'T-1136: the register additive_ref was picked from. The worker reads additive_ref in the register of each market.';

-- ─── 2. The registers a product's formula may name ─────────────────────────────────────────────────
-- Those of its markets, each with its region. A product with no market yet reads the EU register, as before T-1136.
create function private.product_additive_registers(p_product uuid) returns text[]
language sql stable security definer set search_path = '' as $$
  select coalesce(array_agg(distinct t.node), array['EU'])
  from app.product_nodes pn cross join lateral unnest(private.jurisdiction_tree(pn.node_id)) as t(node)
  where pn.product_id = p_product
$$;
revoke all on function private.product_additive_registers(uuid) from public, anon, authenticated;

-- ─── 3. app.set_formula_lines (20261108121337), restated ──────────────────────────────────────────
-- Same signature, grants and refusals. An additive is accepted only when a register of the product's markets holds it,
-- and the line records which one (the first by id when two do: the number is the same in both).
create or replace function app.set_formula_lines(p_product uuid, p_lines jsonb) returns int
language plpgsql security definer set search_path = '' as $$
declare v_ws uuid; v_person uuid := private.person_id(); v_old jsonb; v_new jsonb; v_n int;
        v_line jsonb; v_i bigint; v_ingredient text; v_fm text; v_add text; v_unit text;
        v_registers text[];
begin
  if v_person is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  -- One formula write per product at a time. request_check takes no lock: it reads the committed formula, and the
  -- worker re-reads the digest with the lines, so a job is never judged on a formula other than its own.
  select pr.workspace_id into v_ws from app.products pr where pr.id = p_product for update;

  -- T-1136: the registers of the product's markets, read under the lock.
  v_registers := private.product_additive_registers(p_product);

  if p_lines is null or jsonb_typeof(p_lines) <> 'array' then
    raise exception 'the formula must be a list of lines' using errcode = '22023';
  end if;
  if jsonb_array_length(p_lines) > 300 then
    raise exception 'a formula holds at most 300 lines' using errcode = '22023';
  end if;
  for v_line, v_i in select e.value, e.ordinality from jsonb_array_elements(p_lines) with ordinality e loop
    if jsonb_typeof(v_line) <> 'object' then
      raise exception 'line %: not a formula line', v_i using errcode = '22023';
    end if;
    v_ingredient := btrim(v_line ->> 'ingredient');
    if v_ingredient is null or v_ingredient = '' or length(v_ingredient) > 300 then
      raise exception 'line %: the ingredient as entered is required (at most 300 characters)', v_i using errcode = '22023';
    end if;
    if coalesce(jsonb_typeof(v_line -> 'percent'), 'null') not in ('null','number')
       or coalesce(jsonb_typeof(v_line -> 'amount'), 'null') not in ('null','number') then
      raise exception 'line %: percent and amount are numbers', v_i using errcode = '22023';
    end if;
    if (v_line ->> 'percent')::numeric not between 0 and 100 then
      raise exception 'line %: percent is between 0 and 100', v_i using errcode = '22023';
    end if;
    if (v_line ->> 'amount')::numeric < 0 then
      raise exception 'line %: amount is not negative', v_i using errcode = '22023';
    end if;
    v_unit := nullif(btrim(v_line ->> 'unit'), '');
    if (v_line ->> 'amount') is not null and v_unit is null or length(v_unit) > 20 then
      raise exception 'line %: an amount needs its unit (at most 20 characters)', v_i using errcode = '22023';
    end if;
    v_fm := nullif(btrim(v_line ->> 'feed_material_ref'), '');
    v_add := nullif(btrim(v_line ->> 'additive_ref'), '');
    if v_fm is not null and v_add is not null then
      raise exception 'line %: a line is a feed material or an additive, not both', v_i using errcode = '22023';
    end if;
    if v_fm is not null and not exists (select 1 from ref.feed_materials m where m.number = v_fm)
       or v_add is not null and not exists (select 1 from ref.feed_additives a
                                            where a.id = v_add and a.jurisdiction = any(v_registers)) then
      raise exception 'line %: the register holds no such entry', v_i using errcode = '22023';
    end if;
  end loop;

  select coalesce(jsonb_agg(to_jsonb(f) - 'workspace_id' - 'product_id' - 'created_at' order by f.position, f.id),
                  '[]'::jsonb)
    into v_old from app.formula_lines f where f.product_id = p_product;
  delete from app.formula_lines f where f.product_id = p_product;
  insert into app.formula_lines (workspace_id, product_id, position, ingredient, percent, feed_material_ref,
                                 additive_jurisdiction, additive_ref, amount, unit, applied_by)
  select v_ws, p_product, e.ordinality::int, btrim(e.value ->> 'ingredient'), (e.value ->> 'percent')::numeric,
         nullif(btrim(e.value ->> 'feed_material_ref'), ''),
         (select min(a.jurisdiction) from ref.feed_additives a
           where a.id = nullif(btrim(e.value ->> 'additive_ref'), '') and a.jurisdiction = any(v_registers)),
         nullif(btrim(e.value ->> 'additive_ref'), ''),
         (e.value ->> 'amount')::numeric, nullif(btrim(e.value ->> 'unit'), ''), v_person
  from jsonb_array_elements(p_lines) with ordinality e;
  get diagnostics v_n = row_count;
  select coalesce(jsonb_agg(to_jsonb(f) - 'workspace_id' - 'product_id' - 'created_at' order by f.position, f.id),
                  '[]'::jsonb)
    into v_new from app.formula_lines f where f.product_id = p_product;

  perform private.write_audit(v_ws, 'formula.set', 'product', p_product::text,
                              jsonb_build_object('lines', v_old),
                              jsonb_build_object('lines', v_new, 'digest', private.formula_digest(p_product)));
  return v_n;
end $$;
