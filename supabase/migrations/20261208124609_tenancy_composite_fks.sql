-- Incident #8, X1 (non-negotiable 1). Through the service-role (worker) path a child row could carry
-- workspace_id = A while pointing at a parent (product, check, artwork version, ...) in workspace B, and B's
-- parent then surfaced under A's RLS. Every single-column foreign key from one workspace-scoped app table to
-- another now has a composite twin (workspace_id, <col>) -> parent (workspace_id, id), so the parent must live in
-- the child's workspace. Each composite key is added NOT VALID and validated first: if any existing row violates,
-- this migration fails and deploy stops, rather than deleting data. Only then is the single-column key it
-- subsumes dropped and the composite renamed to the old name, so PostgREST sees one relationship per pair (embeds
-- such as products!inner and hints such as artwork_panels!checks_panel_id_fkey keep working) and no row is
-- rewritten. The exception is app.jobs, whose workspace_id is nullable (jobs_scope fills it): MATCH SIMPLE skips
-- a null workspace_id, so jobs keeps its single-column key beside the composite. reports.check_ids is an array, so it gets a guard trigger (22023).
-- Covered: app.alerts.product_id, app.allowance_consumptions.artwork_version_id, app.artwork_panels.artwork_version_id, app.artwork_panels.extraction_run_id, app.artwork_panels.product_id, app.artwork_versions.product_id, app.certificates.grant_id, app.certificates.product_id, app.certificates.report_id, app.check_findings.check_id, app.check_findings.panel_id, app.check_findings.product_id, app.check_findings.text_object_id, app.checks.artwork_version_id, app.checks.classification_id, app.checks.job_id, app.checks.panel_id, app.checks.product_id, app.classifications.product_id, app.document_requests.document_id, app.document_requests.product_id, app.document_requests.supplier_id, app.envelope_items.envelope_id, app.envelope_items.product_id, app.envelope_nodes.envelope_id, app.envelope_nodes.product_id, app.envelopes.job_id, app.envelopes.product_id, app.extraction_runs.artwork_version_id, app.extraction_runs.product_id, app.formula_lines.product_id, app.intended_claims.product_id, app.jobs.product_id, app.product_nodes.product_id, app.products.family_id, app.registration_packs.product_id, app.registrations.product_id, app.reports.job_id, app.reports.product_id, app.share_access_log.share_id, app.shares.product_id, app.shares.report_id, app.supersessions.product_id, app.supplier_documents.product_id, app.supplier_documents.promoted_from, app.supplier_documents.request_id, app.supplier_documents.supplier_id, app.text_objects.panel_id, app.text_objects.product_id.

-- The parents' (workspace_id, id) targets. id is already the primary key, so each is unique by construction.
alter table app.artwork_panels add constraint artwork_panels_workspace_id_id_key unique (workspace_id, id);
alter table app.artwork_versions add constraint artwork_versions_workspace_id_id_key unique (workspace_id, id);
alter table app.checks add constraint checks_workspace_id_id_key unique (workspace_id, id);
alter table app.classifications add constraint classifications_workspace_id_id_key unique (workspace_id, id);
alter table app.document_requests add constraint document_requests_workspace_id_id_key unique (workspace_id, id);
alter table app.envelopes add constraint envelopes_workspace_id_id_key unique (workspace_id, id);
alter table app.extraction_runs add constraint extraction_runs_workspace_id_id_key unique (workspace_id, id);
alter table app.families add constraint families_workspace_id_id_key unique (workspace_id, id);
alter table app.jobs add constraint jobs_workspace_id_id_key unique (workspace_id, id);
alter table app.products add constraint products_workspace_id_id_key unique (workspace_id, id);
alter table app.reports add constraint reports_workspace_id_id_key unique (workspace_id, id);
alter table app.shares add constraint shares_workspace_id_id_key unique (workspace_id, id);
alter table app.signing_grants add constraint signing_grants_workspace_id_id_key unique (workspace_id, id);
alter table app.supplier_documents add constraint supplier_documents_workspace_id_id_key unique (workspace_id, id);
alter table app.suppliers add constraint suppliers_workspace_id_id_key unique (workspace_id, id);
alter table app.text_objects add constraint text_objects_workspace_id_id_key unique (workspace_id, id);

alter table app.alerts add constraint alerts_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.allowance_consumptions add constraint allowance_consumptions_artwork_version_id_ws_fkey
  foreign key (workspace_id, artwork_version_id) references app.artwork_versions (workspace_id, id) not valid;
alter table app.artwork_panels add constraint artwork_panels_artwork_version_id_ws_fkey
  foreign key (workspace_id, artwork_version_id) references app.artwork_versions (workspace_id, id) not valid;
alter table app.artwork_panels add constraint artwork_panels_extraction_run_id_ws_fkey
  foreign key (workspace_id, extraction_run_id) references app.extraction_runs (workspace_id, id) not valid;
alter table app.artwork_panels add constraint artwork_panels_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.artwork_versions add constraint artwork_versions_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.certificates add constraint certificates_grant_id_ws_fkey
  foreign key (workspace_id, grant_id) references app.signing_grants (workspace_id, id) not valid;
alter table app.certificates add constraint certificates_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.certificates add constraint certificates_report_id_ws_fkey
  foreign key (workspace_id, report_id) references app.reports (workspace_id, id) not valid;
alter table app.check_findings add constraint check_findings_check_id_ws_fkey
  foreign key (workspace_id, check_id) references app.checks (workspace_id, id) not valid;
alter table app.check_findings add constraint check_findings_panel_id_ws_fkey
  foreign key (workspace_id, panel_id) references app.artwork_panels (workspace_id, id) not valid;
alter table app.check_findings add constraint check_findings_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.check_findings add constraint check_findings_text_object_id_ws_fkey
  foreign key (workspace_id, text_object_id) references app.text_objects (workspace_id, id) not valid;
alter table app.checks add constraint checks_artwork_version_id_ws_fkey
  foreign key (workspace_id, artwork_version_id) references app.artwork_versions (workspace_id, id) not valid;
alter table app.checks add constraint checks_classification_id_ws_fkey
  foreign key (workspace_id, classification_id) references app.classifications (workspace_id, id) not valid;
alter table app.checks add constraint checks_job_id_ws_fkey
  foreign key (workspace_id, job_id) references app.jobs (workspace_id, id) not valid;
alter table app.checks add constraint checks_panel_id_ws_fkey
  foreign key (workspace_id, panel_id) references app.artwork_panels (workspace_id, id) not valid;
alter table app.checks add constraint checks_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.classifications add constraint classifications_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.document_requests add constraint document_requests_document_id_ws_fkey
  foreign key (workspace_id, document_id) references app.supplier_documents (workspace_id, id) not valid;
alter table app.document_requests add constraint document_requests_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.document_requests add constraint document_requests_supplier_id_ws_fkey
  foreign key (workspace_id, supplier_id) references app.suppliers (workspace_id, id) not valid;
alter table app.envelope_items add constraint envelope_items_envelope_id_ws_fkey
  foreign key (workspace_id, envelope_id) references app.envelopes (workspace_id, id) not valid;
alter table app.envelope_items add constraint envelope_items_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.envelope_nodes add constraint envelope_nodes_envelope_id_ws_fkey
  foreign key (workspace_id, envelope_id) references app.envelopes (workspace_id, id) not valid;
alter table app.envelope_nodes add constraint envelope_nodes_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.envelopes add constraint envelopes_job_id_ws_fkey
  foreign key (workspace_id, job_id) references app.jobs (workspace_id, id) not valid;
alter table app.envelopes add constraint envelopes_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.extraction_runs add constraint extraction_runs_artwork_version_id_ws_fkey
  foreign key (workspace_id, artwork_version_id) references app.artwork_versions (workspace_id, id) not valid;
alter table app.extraction_runs add constraint extraction_runs_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.formula_lines add constraint formula_lines_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.intended_claims add constraint intended_claims_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.jobs add constraint jobs_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.product_nodes add constraint product_nodes_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.products add constraint products_family_id_ws_fkey
  foreign key (workspace_id, family_id) references app.families (workspace_id, id) not valid;
alter table app.registration_packs add constraint registration_packs_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.registrations add constraint registrations_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.reports add constraint reports_job_id_ws_fkey
  foreign key (workspace_id, job_id) references app.jobs (workspace_id, id) not valid;
alter table app.reports add constraint reports_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.share_access_log add constraint share_access_log_share_id_ws_fkey
  foreign key (workspace_id, share_id) references app.shares (workspace_id, id) not valid;
alter table app.shares add constraint shares_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.shares add constraint shares_report_id_ws_fkey
  foreign key (workspace_id, report_id) references app.reports (workspace_id, id) not valid;
alter table app.supersessions add constraint supersessions_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.supplier_documents add constraint supplier_documents_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;
alter table app.supplier_documents add constraint supplier_documents_promoted_from_ws_fkey
  foreign key (workspace_id, promoted_from) references app.supplier_documents (workspace_id, id) not valid;
alter table app.supplier_documents add constraint supplier_documents_request_id_ws_fkey
  foreign key (workspace_id, request_id) references app.document_requests (workspace_id, id) not valid;
alter table app.supplier_documents add constraint supplier_documents_supplier_id_ws_fkey
  foreign key (workspace_id, supplier_id) references app.suppliers (workspace_id, id) not valid;
alter table app.text_objects add constraint text_objects_panel_id_ws_fkey
  foreign key (workspace_id, panel_id) references app.artwork_panels (workspace_id, id) not valid;
alter table app.text_objects add constraint text_objects_product_id_ws_fkey
  foreign key (workspace_id, product_id) references app.products (workspace_id, id) not valid;

alter table app.alerts validate constraint alerts_product_id_ws_fkey;
alter table app.allowance_consumptions validate constraint allowance_consumptions_artwork_version_id_ws_fkey;
alter table app.artwork_panels validate constraint artwork_panels_artwork_version_id_ws_fkey;
alter table app.artwork_panels validate constraint artwork_panels_extraction_run_id_ws_fkey;
alter table app.artwork_panels validate constraint artwork_panels_product_id_ws_fkey;
alter table app.artwork_versions validate constraint artwork_versions_product_id_ws_fkey;
alter table app.certificates validate constraint certificates_grant_id_ws_fkey;
alter table app.certificates validate constraint certificates_product_id_ws_fkey;
alter table app.certificates validate constraint certificates_report_id_ws_fkey;
alter table app.check_findings validate constraint check_findings_check_id_ws_fkey;
alter table app.check_findings validate constraint check_findings_panel_id_ws_fkey;
alter table app.check_findings validate constraint check_findings_product_id_ws_fkey;
alter table app.check_findings validate constraint check_findings_text_object_id_ws_fkey;
alter table app.checks validate constraint checks_artwork_version_id_ws_fkey;
alter table app.checks validate constraint checks_classification_id_ws_fkey;
alter table app.checks validate constraint checks_job_id_ws_fkey;
alter table app.checks validate constraint checks_panel_id_ws_fkey;
alter table app.checks validate constraint checks_product_id_ws_fkey;
alter table app.classifications validate constraint classifications_product_id_ws_fkey;
alter table app.document_requests validate constraint document_requests_document_id_ws_fkey;
alter table app.document_requests validate constraint document_requests_product_id_ws_fkey;
alter table app.document_requests validate constraint document_requests_supplier_id_ws_fkey;
alter table app.envelope_items validate constraint envelope_items_envelope_id_ws_fkey;
alter table app.envelope_items validate constraint envelope_items_product_id_ws_fkey;
alter table app.envelope_nodes validate constraint envelope_nodes_envelope_id_ws_fkey;
alter table app.envelope_nodes validate constraint envelope_nodes_product_id_ws_fkey;
alter table app.envelopes validate constraint envelopes_job_id_ws_fkey;
alter table app.envelopes validate constraint envelopes_product_id_ws_fkey;
alter table app.extraction_runs validate constraint extraction_runs_artwork_version_id_ws_fkey;
alter table app.extraction_runs validate constraint extraction_runs_product_id_ws_fkey;
alter table app.formula_lines validate constraint formula_lines_product_id_ws_fkey;
alter table app.intended_claims validate constraint intended_claims_product_id_ws_fkey;
alter table app.jobs validate constraint jobs_product_id_ws_fkey;
alter table app.product_nodes validate constraint product_nodes_product_id_ws_fkey;
alter table app.products validate constraint products_family_id_ws_fkey;
alter table app.registration_packs validate constraint registration_packs_product_id_ws_fkey;
alter table app.registrations validate constraint registrations_product_id_ws_fkey;
alter table app.reports validate constraint reports_job_id_ws_fkey;
alter table app.reports validate constraint reports_product_id_ws_fkey;
alter table app.share_access_log validate constraint share_access_log_share_id_ws_fkey;
alter table app.shares validate constraint shares_product_id_ws_fkey;
alter table app.shares validate constraint shares_report_id_ws_fkey;
alter table app.supersessions validate constraint supersessions_product_id_ws_fkey;
alter table app.supplier_documents validate constraint supplier_documents_product_id_ws_fkey;
alter table app.supplier_documents validate constraint supplier_documents_promoted_from_ws_fkey;
alter table app.supplier_documents validate constraint supplier_documents_request_id_ws_fkey;
alter table app.supplier_documents validate constraint supplier_documents_supplier_id_ws_fkey;
alter table app.text_objects validate constraint text_objects_panel_id_ws_fkey;
alter table app.text_objects validate constraint text_objects_product_id_ws_fkey;

alter table app.alerts drop constraint alerts_product_id_fkey;
alter table app.alerts rename constraint alerts_product_id_ws_fkey to alerts_product_id_fkey;
alter table app.allowance_consumptions drop constraint allowance_consumptions_artwork_version_id_fkey;
alter table app.allowance_consumptions rename constraint allowance_consumptions_artwork_version_id_ws_fkey to allowance_consumptions_artwork_version_id_fkey;
alter table app.artwork_panels drop constraint artwork_panels_artwork_version_id_fkey;
alter table app.artwork_panels rename constraint artwork_panels_artwork_version_id_ws_fkey to artwork_panels_artwork_version_id_fkey;
alter table app.artwork_panels drop constraint artwork_panels_extraction_run_id_fkey;
alter table app.artwork_panels rename constraint artwork_panels_extraction_run_id_ws_fkey to artwork_panels_extraction_run_id_fkey;
alter table app.artwork_panels drop constraint artwork_panels_product_id_fkey;
alter table app.artwork_panels rename constraint artwork_panels_product_id_ws_fkey to artwork_panels_product_id_fkey;
alter table app.artwork_versions drop constraint artwork_versions_product_id_fkey;
alter table app.artwork_versions rename constraint artwork_versions_product_id_ws_fkey to artwork_versions_product_id_fkey;
alter table app.certificates drop constraint certificates_grant_id_fkey;
alter table app.certificates rename constraint certificates_grant_id_ws_fkey to certificates_grant_id_fkey;
alter table app.certificates drop constraint certificates_product_id_fkey;
alter table app.certificates rename constraint certificates_product_id_ws_fkey to certificates_product_id_fkey;
alter table app.certificates drop constraint certificates_report_id_fkey;
alter table app.certificates rename constraint certificates_report_id_ws_fkey to certificates_report_id_fkey;
alter table app.check_findings drop constraint check_findings_check_id_fkey;
alter table app.check_findings rename constraint check_findings_check_id_ws_fkey to check_findings_check_id_fkey;
alter table app.check_findings drop constraint check_findings_panel_id_fkey;
alter table app.check_findings rename constraint check_findings_panel_id_ws_fkey to check_findings_panel_id_fkey;
alter table app.check_findings drop constraint check_findings_product_id_fkey;
alter table app.check_findings rename constraint check_findings_product_id_ws_fkey to check_findings_product_id_fkey;
alter table app.check_findings drop constraint check_findings_text_object_id_fkey;
alter table app.check_findings rename constraint check_findings_text_object_id_ws_fkey to check_findings_text_object_id_fkey;
alter table app.checks drop constraint checks_artwork_version_id_fkey;
alter table app.checks rename constraint checks_artwork_version_id_ws_fkey to checks_artwork_version_id_fkey;
alter table app.checks drop constraint checks_classification_id_fkey;
alter table app.checks rename constraint checks_classification_id_ws_fkey to checks_classification_id_fkey;
alter table app.checks drop constraint checks_job_id_fkey;
alter table app.checks rename constraint checks_job_id_ws_fkey to checks_job_id_fkey;
alter table app.checks drop constraint checks_panel_id_fkey;
alter table app.checks rename constraint checks_panel_id_ws_fkey to checks_panel_id_fkey;
alter table app.checks drop constraint checks_product_id_fkey;
alter table app.checks rename constraint checks_product_id_ws_fkey to checks_product_id_fkey;
alter table app.classifications drop constraint classifications_product_id_fkey;
alter table app.classifications rename constraint classifications_product_id_ws_fkey to classifications_product_id_fkey;
alter table app.document_requests drop constraint document_requests_document_id_fkey;
alter table app.document_requests rename constraint document_requests_document_id_ws_fkey to document_requests_document_id_fkey;
alter table app.document_requests drop constraint document_requests_product_id_fkey;
alter table app.document_requests rename constraint document_requests_product_id_ws_fkey to document_requests_product_id_fkey;
alter table app.document_requests drop constraint document_requests_supplier_id_fkey;
alter table app.document_requests rename constraint document_requests_supplier_id_ws_fkey to document_requests_supplier_id_fkey;
alter table app.envelope_items drop constraint envelope_items_envelope_id_fkey;
alter table app.envelope_items rename constraint envelope_items_envelope_id_ws_fkey to envelope_items_envelope_id_fkey;
alter table app.envelope_items drop constraint envelope_items_product_id_fkey;
alter table app.envelope_items rename constraint envelope_items_product_id_ws_fkey to envelope_items_product_id_fkey;
alter table app.envelope_nodes drop constraint envelope_nodes_envelope_id_fkey;
alter table app.envelope_nodes rename constraint envelope_nodes_envelope_id_ws_fkey to envelope_nodes_envelope_id_fkey;
alter table app.envelope_nodes drop constraint envelope_nodes_product_id_fkey;
alter table app.envelope_nodes rename constraint envelope_nodes_product_id_ws_fkey to envelope_nodes_product_id_fkey;
alter table app.envelopes drop constraint envelopes_job_id_fkey;
alter table app.envelopes rename constraint envelopes_job_id_ws_fkey to envelopes_job_id_fkey;
alter table app.envelopes drop constraint envelopes_product_id_fkey;
alter table app.envelopes rename constraint envelopes_product_id_ws_fkey to envelopes_product_id_fkey;
alter table app.extraction_runs drop constraint extraction_runs_artwork_version_id_fkey;
alter table app.extraction_runs rename constraint extraction_runs_artwork_version_id_ws_fkey to extraction_runs_artwork_version_id_fkey;
alter table app.extraction_runs drop constraint extraction_runs_product_id_fkey;
alter table app.extraction_runs rename constraint extraction_runs_product_id_ws_fkey to extraction_runs_product_id_fkey;
alter table app.formula_lines drop constraint formula_lines_product_id_fkey;
alter table app.formula_lines rename constraint formula_lines_product_id_ws_fkey to formula_lines_product_id_fkey;
alter table app.intended_claims drop constraint intended_claims_product_id_fkey;
alter table app.intended_claims rename constraint intended_claims_product_id_ws_fkey to intended_claims_product_id_fkey;
alter table app.product_nodes drop constraint product_nodes_product_id_fkey;
alter table app.product_nodes rename constraint product_nodes_product_id_ws_fkey to product_nodes_product_id_fkey;
alter table app.products drop constraint products_family_id_fkey;
alter table app.products rename constraint products_family_id_ws_fkey to products_family_id_fkey;
alter table app.registration_packs drop constraint registration_packs_product_id_fkey;
alter table app.registration_packs rename constraint registration_packs_product_id_ws_fkey to registration_packs_product_id_fkey;
alter table app.registrations drop constraint registrations_product_id_fkey;
alter table app.registrations rename constraint registrations_product_id_ws_fkey to registrations_product_id_fkey;
alter table app.reports drop constraint reports_job_id_fkey;
alter table app.reports rename constraint reports_job_id_ws_fkey to reports_job_id_fkey;
alter table app.reports drop constraint reports_product_id_fkey;
alter table app.reports rename constraint reports_product_id_ws_fkey to reports_product_id_fkey;
alter table app.share_access_log drop constraint share_access_log_share_id_fkey;
alter table app.share_access_log rename constraint share_access_log_share_id_ws_fkey to share_access_log_share_id_fkey;
alter table app.shares drop constraint shares_product_id_fkey;
alter table app.shares rename constraint shares_product_id_ws_fkey to shares_product_id_fkey;
alter table app.shares drop constraint shares_report_id_fkey;
alter table app.shares rename constraint shares_report_id_ws_fkey to shares_report_id_fkey;
alter table app.supersessions drop constraint supersessions_product_id_fkey;
alter table app.supersessions rename constraint supersessions_product_id_ws_fkey to supersessions_product_id_fkey;
alter table app.supplier_documents drop constraint supplier_documents_product_id_fkey;
alter table app.supplier_documents rename constraint supplier_documents_product_id_ws_fkey to supplier_documents_product_id_fkey;
alter table app.supplier_documents drop constraint supplier_documents_promoted_from_fkey;
alter table app.supplier_documents rename constraint supplier_documents_promoted_from_ws_fkey to supplier_documents_promoted_from_fkey;
alter table app.supplier_documents drop constraint supplier_documents_request_id_fkey;
alter table app.supplier_documents rename constraint supplier_documents_request_id_ws_fkey to supplier_documents_request_id_fkey;
alter table app.supplier_documents drop constraint supplier_documents_supplier_id_fkey;
alter table app.supplier_documents rename constraint supplier_documents_supplier_id_ws_fkey to supplier_documents_supplier_id_fkey;
alter table app.text_objects drop constraint text_objects_panel_id_fkey;
alter table app.text_objects rename constraint text_objects_panel_id_ws_fkey to text_objects_panel_id_fkey;
alter table app.text_objects drop constraint text_objects_product_id_fkey;
alter table app.text_objects rename constraint text_objects_product_id_ws_fkey to text_objects_product_id_fkey;
-- A report's check_ids must all be checks of the report's own workspace and product.
create function private.report_checks_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if exists (select 1 from unnest(new.check_ids) as x(id)
             where not exists (select 1 from app.checks k
                               where k.id = x.id and k.workspace_id = new.workspace_id
                                 and k.product_id = new.product_id)) then
    raise exception 'report check_ids must be checks of the report''s workspace and product'
      using errcode = '22023';
  end if;
  return new;
end $$;
revoke all on function private.report_checks_guard() from public, anon, authenticated;

create trigger report_checks_guard before insert or update of check_ids, workspace_id, product_id on app.reports
  for each row execute function private.report_checks_guard();

do $$
begin
  if exists (select 1 from app.reports r, unnest(r.check_ids) as x(id)
             where not exists (select 1 from app.checks k where k.id = x.id
                               and k.workspace_id = r.workspace_id and k.product_id = r.product_id)) then
    raise exception 'existing reports cite checks outside their workspace or product: see incident #8, X1';
  end if;
end $$;
