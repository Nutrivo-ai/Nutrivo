-- T-1148 (#684) · The Catalogue of feed materials by jurisdiction, expand step (D-48, D-49; the pattern of T-1136).
--
-- ref.feed_materials holds the EU catalogue only (Reg. (EU) No 68/2013 as EUR-Lex consolidates it), keyed by the
-- catalogue number. Great Britain keeps its own amended version under the same numbers, so a row is now
-- (jurisdiction, number). A panel reads the catalogue of its node or its region, never another one: for a market whose
-- catalogue does not hold a line's material, that line is matched to nothing, so the additive rules of that market are
-- withheld, never Clear (#76).
--
-- A formula line keeps the number the person picked (feed_material_ref) and gains the catalogue it was picked from
-- (feed_material_jurisdiction), which only keeps the reference whole. The formula digest is unchanged, so no pending
-- check is invalidated.
--
-- This step is additive and works with the previous worker and web release (docs/18): existing rows are EU, the old key
-- and its foreign key stay, and a row that names no catalogue is EU. Until the contract step, in a later release, the
-- database holds the EU catalogue only. RLS, policies and grants on both tables are unchanged.

-- ─── 1. Columns ─────────────────────────────────────────────────────────────────────────────────
-- Every row so far came from a EUR-Lex text (T-202). Stop rather than label a row that did not.
do $$
begin
  if exists (select 1 from ref.feed_materials m left join ref.sources s on s.id = m.source_id
             where s.id is null or s.celex is null or s.licence <> 'eu_reuse') then
    raise exception 'T-1148: a feed material was not imported from the EU catalogue; a person must say which '
      'jurisdiction it belongs to before this migration runs' using errcode = '22023';
  end if;
end $$;
alter table ref.feed_materials
  add column jurisdiction text not null default 'EU' references ref.jurisdictions(id);
alter table ref.feed_materials add constraint feed_materials_never_on_uk check (jurisdiction <> 'UK');
alter table ref.feed_materials add constraint feed_materials_jurisdiction_number_key unique (jurisdiction, number);
alter table ref.feed_materials add constraint feed_materials_eu_until_contract check (jurisdiction = 'EU');
comment on column ref.feed_materials.jurisdiction is
  'T-1148: the node whose catalogue this row was imported from (EU, UK-GB). A panel reads its node or its region only.';

alter table app.formula_lines add column feed_material_jurisdiction text;
update app.formula_lines set feed_material_jurisdiction = 'EU' where feed_material_ref is not null;
comment on column app.formula_lines.feed_material_jurisdiction is
  'T-1148: the catalogue feed_material_ref was picked from. The worker reads the number in the catalogue of each market.';

-- ─── 2. app.set_formula_lines (20270102130000), restated ──────────────────────────────────────────
-- Same signature, grants and refusals: only the line now records which catalogue holds its feed material.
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
  insert into app.formula_lines (workspace_id, product_id, position, ingredient, percent, feed_material_jurisdiction,
                                 feed_material_ref, additive_jurisdiction, additive_ref, amount, unit, applied_by)
  select v_ws, p_product, e.ordinality::int, btrim(e.value ->> 'ingredient'), (e.value ->> 'percent')::numeric,
         (select min(m.jurisdiction) from ref.feed_materials m
           where m.number = nullif(btrim(e.value ->> 'feed_material_ref'), '')),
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
