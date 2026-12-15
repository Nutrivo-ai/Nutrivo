-- T-225 · D03, D04: the milk moisture tier's case as a confirmed yes/no fact (D-47 item 1, #429 Q1; #605 Q1 and Q2).
-- Reg. 767/2009 Annex I point 6 (stored consolidation 02009R0767-20181226) names the tier "milk replacer feeds and other
-- compound feed with a milk-product content exceeding …". milk_replacer (T-220) states the first part; this fact states
-- the second, the whole phrase "compound feed with a milk-product content exceeding" the level the tier prints:
--   milk_product_content_exceeding   true, false, or null (unknown). No level is held here: the level stays source text.
-- The numeric milk_product_content (T-220) stays stored and unchanged, outside the predicate fields (expand only,
-- docs/18). A person sets the fact; the model's suggestion leaves it unknown (#605, default D1).
-- Expand: one nullable column, an 11-argument app.confirm_classification, and the 10- and 7-argument forms kept as
-- wrappers that carry the basis's fact forward, so an older client never erases it. app.classifications stays insert-only.
-- The fact joins the applicability predicate fields as a yes/no field (eq/in with JSON booleans only, as T-220).

alter table app.classifications add column milk_product_content_exceeding boolean;

create function app.confirm_classification(p_product uuid, p_basis uuid,
                                           p_species text, p_life_stage text, p_product_class text,
                                           p_intended_use text, p_parnut_status text,
                                           p_contains_organic_substances boolean, p_milk_replacer boolean,
                                           p_milk_product_content numeric,
                                           p_milk_product_content_exceeding boolean) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_ws uuid; v_person uuid := private.person_id(); v_latest app.classifications; v_basis_cite jsonb; v_fields jsonb := '{}'::jsonb;
        v_edited text[] := '{}'; v_new jsonb; v_old jsonb; v_f text; v_id uuid; v_a jsonb; v_b jsonb;
begin
  if v_person is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  -- One confirmation per product at a time (as T-402): the second waits, then sees the first's row and gets P0045.
  select pr.workspace_id into v_ws from app.products pr where pr.id = p_product for update;

  select * into v_latest from app.classifications c where c.product_id = p_product
   order by c.created_at desc, c.id desc limit 1;
  if p_basis is distinct from v_latest.id then
    raise exception 'the classification changed since it was read; reload and confirm again' using errcode = 'P0045';
  end if;

  -- Provisional closed vocabularies (docs/03, Q3 on #44); the content is a percentage (also the column's check).
  if p_species is not null and p_species not in ('dog','cat')
     or p_life_stage is not null and p_life_stage not in ('growth','adult','senior')
     or p_product_class is not null and p_product_class not in ('complete','complementary','treat','mineral','dietetic','other')
     or p_intended_use is not null
     or p_parnut_status is not null and p_parnut_status not in ('parnut')
     or p_milk_product_content is not null and not (p_milk_product_content >= 0 and p_milk_product_content <= 100) then
    raise exception 'a value is not one of the recorded classification values' using errcode = '22023';
  end if;

  v_new := jsonb_build_object('species', p_species, 'life_stage', p_life_stage, 'product_class', p_product_class,
                              'intended_use', p_intended_use, 'parnut_status', p_parnut_status,
                              'contains_organic_substances', p_contains_organic_substances,
                              'milk_replacer', p_milk_replacer, 'milk_product_content', p_milk_product_content,
                              'milk_product_content_exceeding', p_milk_product_content_exceeding);
  v_old := case when v_latest.id is null then null else
           jsonb_build_object('species', v_latest.species, 'life_stage', v_latest.life_stage,
                              'product_class', v_latest.product_class, 'intended_use', v_latest.intended_use,
                              'parnut_status', v_latest.parnut_status,
                              'contains_organic_substances', v_latest.contains_organic_substances,
                              'milk_replacer', v_latest.milk_replacer,
                              'milk_product_content', v_latest.milk_product_content,
                              'milk_product_content_exceeding', v_latest.milk_product_content_exceeding) end;
  begin
    v_basis_cite := v_latest.citation::jsonb;
  exception when others then
    v_basis_cite := null;
  end;
  -- Compared as JSON values, so 40 and 40.0 are the same content; a JSON null is no value.
  foreach v_f in array array['species','life_stage','product_class','intended_use','parnut_status',
                             'contains_organic_substances','milk_replacer','milk_product_content',
                             'milk_product_content_exceeding'] loop
    v_a := nullif(v_new -> v_f, 'null'::jsonb);
    v_b := nullif(v_old -> v_f, 'null'::jsonb);
    if v_a is distinct from v_b then
      v_edited := v_edited || v_f;
    elsif v_a is not null and v_basis_cite #> array['fields', v_f] is not null then
      v_fields := v_fields || jsonb_build_object(v_f, v_basis_cite #> array['fields', v_f]);
    end if;
  end loop;

  insert into app.classifications (workspace_id, product_id, species, life_stage, product_class, intended_use,
                                   parnut_status, contains_organic_substances, milk_replacer, milk_product_content,
                                   milk_product_content_exceeding,
                                   citation, provenance, confirmed_by, confirmed_at, model_call_id, created_at)
  values (v_ws, p_product, p_species, p_life_stage, p_product_class, p_intended_use, p_parnut_status,
          p_contains_organic_substances, p_milk_replacer, p_milk_product_content, p_milk_product_content_exceeding,
          jsonb_build_object('basis', 'person', 'basis_classification_id', p_basis, 'fields', v_fields,
                             'edited', to_jsonb(v_edited))::text,
          'person', v_person, now(), v_latest.model_call_id,
          clock_timestamp())                    -- strictly after its basis, even inside one transaction
  returning id into v_id;
  perform private.write_audit(v_ws, 'classification.confirmed', 'classification', v_id::text, v_old,
                              v_new || jsonb_build_object('basis', p_basis, 'edited', to_jsonb(v_edited)));
  return v_id;
end $$;

revoke execute on function app.confirm_classification(uuid, uuid, text, text, text, text, text, boolean, boolean, numeric, boolean)
  from public, anon;
grant execute on function app.confirm_classification(uuid, uuid, text, text, text, text, text, boolean, boolean, numeric, boolean)
  to authenticated;

-- The 10-argument form (T-220 clients) keeps working: it confirms what it names and keeps the basis's
-- milk_product_content_exceeding as it is. A basis that is not the product's latest row is still refused (P0045).
create or replace function app.confirm_classification(p_product uuid, p_basis uuid,
                                                      p_species text, p_life_stage text, p_product_class text,
                                                      p_intended_use text, p_parnut_status text,
                                                      p_contains_organic_substances boolean, p_milk_replacer boolean,
                                                      p_milk_product_content numeric) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_basis app.classifications;
begin
  if private.person_id() is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  select * into v_basis from app.classifications c where c.id = p_basis and c.product_id = p_product;
  return app.confirm_classification(p_product, p_basis, p_species, p_life_stage, p_product_class, p_intended_use,
                                    p_parnut_status, p_contains_organic_substances, p_milk_replacer,
                                    p_milk_product_content, v_basis.milk_product_content_exceeding);
end $$;

-- The 7-argument form (T-402 clients) keeps the basis's four facts.
create or replace function app.confirm_classification(p_product uuid, p_basis uuid,
                                                      p_species text, p_life_stage text, p_product_class text,
                                                      p_intended_use text, p_parnut_status text) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_basis app.classifications;
begin
  if private.person_id() is null or not private.can_edit_product(p_product) then
    raise exception 'not permitted' using errcode = '42501';
  end if;
  select * into v_basis from app.classifications c where c.id = p_basis and c.product_id = p_product;
  return app.confirm_classification(p_product, p_basis, p_species, p_life_stage, p_product_class, p_intended_use,
                                    p_parnut_status, v_basis.contains_organic_substances, v_basis.milk_replacer,
                                    v_basis.milk_product_content, v_basis.milk_product_content_exceeding);
end $$;

-- docs/05 §Applicability: the predicate language, and nothing else. The three yes/no facts are compared with eq or in,
-- and only with a JSON boolean (in: an array of booleans). milk_product_content stays outside the fields (D-47 item 1).
create or replace function private.valid_applicability(p jsonb) returns boolean
language plpgsql immutable set search_path = '' as $$
declare v_key text; v_arg jsonb; v_item jsonb;
        v_fields text[] := '{species,life_stage,product_class,intended_use,parnut_status,format,node_id,region,panel_language,contains_organic_substances,milk_replacer,milk_product_content_exceeding}';
        v_boolean text[] := '{contains_organic_substances,milk_replacer,milk_product_content_exceeding}';
begin
  if p is null or jsonb_typeof(p) <> 'object' or (select count(*) from jsonb_object_keys(p)) <> 1 then
    return false;
  end if;
  select k, p -> k into v_key, v_arg from jsonb_object_keys(p) k;
  if v_key in ('all','any') then
    if jsonb_typeof(v_arg) <> 'array' then return false; end if;
    for v_item in select jsonb_array_elements(v_arg) loop
      if not private.valid_applicability(v_item) then return false; end if;
    end loop;
    return true;
  elsif v_key = 'not' then
    return private.valid_applicability(v_arg);
  elsif v_key in ('eq','in') then
    if not (jsonb_typeof(v_arg) = 'array' and jsonb_array_length(v_arg) = 2
            and (v_arg ->> 0) = any(v_fields)
            and (v_key = 'eq' or jsonb_typeof(v_arg -> 1) = 'array')) then
      return false;
    end if;
    if (v_arg ->> 0) = any(v_boolean) then
      if v_key = 'eq' then
        return jsonb_typeof(v_arg -> 1) = 'boolean';
      end if;
      return not exists (select 1 from jsonb_array_elements(v_arg -> 1) e where jsonb_typeof(e) <> 'boolean');
    end if;
    return true;
  elsif v_key = 'has' then
    return jsonb_typeof(v_arg) = 'string' and (v_arg #>> '{}') = any(v_fields);
  end if;
  return false;
end $$;
