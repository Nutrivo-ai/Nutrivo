# 03 · Data model

The migrations in `supabase/migrations/` are the canonical model; this page is the map. Never edit an applied
migration.

## Schemas
| Schema | Holds | Access |
|---|---|---|
| `app` | Tenant data (43 tables) | RLS on every table; authenticated may SELECT under policy; writes only through RPCs or the worker (service role); anon has nothing |
| `ref` | Jurisdictions, rules and versions, rulesets, coverage and gaps, terms, glossary, obligations, document requirements, horizon, candidates, fixtures, additive register, feed-material catalogue | Authenticated read (unaccepted rule versions and terms, and fixtures not confirmed, visible to staff only, #360); staff tables (`rule_candidates`, `sources`, `term_decisions`, `ruleset_drafts`, `ruleset_draft_members`, `ruleset_draft_coverage`, `fixture_runs`) service-role only; staff write through the T-204 RPCs |
| `private` | Helpers and guard triggers; `consumer_email_domains` and `before_user_created_hook` (D-27, T-109); `rate_limits` and `rate_counters`, the RPC rate limiter (T-1103, service role only) | The read helpers RLS and storage policies call (`is_member`, `has_role`, `can_see_product`, `node_in_scope`, `can_edit_product`, `can_upload_artwork` and the like) are executable by authenticated; the write helpers (`enqueue`, `write_audit`, `consume_allowance`) and `require_*` by service_role only (#179 X2); never exposed through the API. The free-mail list and its hook are for `supabase_auth_admin` only (service_role may read the list), versioned by `list_version` and extended only by a new migration |
| `public` | `verify_reference(ref)`, `coverage_snapshot()` | anon may execute these two functions only |

Parents share their child's workspace (incident #8 X1): every key from one workspace-scoped `app` table to another
is composite, `(workspace_id, <col>) → parent (workspace_id, id)`, keeping the single-column key's name, so even the
service role cannot file a row in workspace A against B's product, check, artwork or other parent (23503). `app.jobs`
keeps its single-column `product_id` key beside the composite because its `workspace_id` may be null. A report's
`check_ids` must be checks of its own workspace and product (`private.report_checks_guard`, 22023). Tested in
`supabase/tests/app/99_tenancy_composite_fks.test.sql`, which also fails when a new key lacks its composite twin.

## Table groups (app)
Tenancy: people, workspaces, memberships, invitations, signing_grants · Products: families, products, product_nodes,
formula_lines, intended_claims · Artwork: artwork_versions, extraction_runs, artwork_panels, text_objects,
classifications, copy_decks, copy_deck_reads, copy_deck_texts, copy_deck_confirmations, copy_deck_mappings, copy_deck_comparisons, copy_deck_comparison_notes · Checks: checks, check_findings, envelopes, envelope_items, envelope_nodes · Artefacts: reports, certificates,
shares, share_access_log, supersessions · Registration and documents: registrations, registration_packs, suppliers,
supplier_documents, document_requests · Money: subscriptions, allowances, allowance_consumptions, billing_details,
payment_events, dunning_steps · Ops: jobs, notifications, notification_prefs, alerts, alert_reads, saved_views, model_calls,
audit_events.

**Insert-only:** checks, check_findings, reports, certificates, supersessions, supplier_documents, audit_events,
payment_events, dunning_steps, allowance_consumptions, classifications, model_calls, share_access_log, ref.ruleset_versions,
ref.ruleset_members, ref.term_decisions, ref.term_evidence, ref.fixture_runs, ref.ruleset_seals, ref.ruleset_term_snapshots,
ref.particular_detectors, ref.particular_detector_decisions, ref.ruleset_detectors,
ref.ruleset_terms, envelopes, envelope_items,
envelope_nodes, private.alert_sweeps, copy_decks, copy_deck_reads, copy_deck_texts, copy_deck_confirmations,
copy_deck_mappings, copy_deck_comparisons, copy_deck_comparison_notes. Privileges are revoked and a trigger rejects UPDATE, DELETE and TRUNCATE,
including for the table owner (BE-05). Accepted `ref.rule_versions` rows are permanent (BE-08). Products have no
delete (BE-13).

**Envelopes (T-1002, E02).** `app.envelope_items` and `app.envelope_nodes` name their market and are read by product
and market scope (`can_see_product` and `node_in_scope`). `app.envelopes.node_ids`, the product's markets, is readable
with the product (only an editor whose market scope holds every one of them may request it, #274), as job payloads are (open decision DB-5 Q2, #8). An envelope belongs to its product's workspace. A market's
`envelope_nodes` row seals it: no item is added for that market afterwards (P0021). Its `withheld` and `open_items`
equal its items' counts (23514), and `clear` needs the market fully encoded with nothing withheld
(`private.envelope_verdict_guard`, P0021).

**Alerts (T-901, J03).** `app.alerts` rows are written only by the worker through `app.fan_out_rule_diff` (one per diff × product × market from contract 5, BE-24) and `app.run_alert_sweep` (the `in_force` row when a `coming` alert's date arrives: a new row, never an update; unique per diff × product × market × phase). Each sweep evaluates only the `coming` alerts whose `effective_from` newly arrived: after the latest day recorded in `private.alert_sweeps` (one insert-only row per completed sweep, written in the sweep's transaction) on or before the sweep day, and on or before that day (T-904, #232). A stale `coming` alert is evaluated once; a missed day is caught up; repeating a day evaluates nothing. Read state is `app.alert_reads`, one row per alert and person, written only by `app.mark_alerts_read` for the caller (BE-39); a person reads only their own rows.

**Supersession and scoped re-check (T-903, I05, J05).** `app.supersessions` rows are written by the worker through `app.supersede_for_rule_diff`, after a material diff's alerts: one per report whose checks applied or withheld the diff's rule under an earlier ruleset, and one per certificate of such a report. A report or certificate issued later, whose pinned checks applied or withheld a rule that a material diff released after its ruleset changed, is superseded when it is inserted (`private.supersede_on_issue`, an after-insert trigger). Each row is written once per artefact × diff (unique `supersessions_once`). A guard trigger refuses a row whose diff is editorial, or whose rule or ruleset is not its diff's (23514, BE-30). Superseded is a status of its own and never `invalid`. Staff start a scoped re-check with `app.request_scoped_recheck`, which queues one `recheck` job per recipe from contract 5 (BE-42). Its checks carry `trigger` `rule_diff` and are complete snapshots: only the changed rules are evaluated, and every other outcome is carried forward from the latest check (BE-25). The re-evaluated rules read the formula the base was judged on: a check job's `formula_digest`, or the `formula_digests` a re-check records per market in its `check.completed` audit event. If neither can be found (including a check job from before T-1001, which pins no digest), additive facts are missing (withheld), never read from the live formula. Every check write locks its product markets first and stamps its checks with `clock_timestamp()` after that lock, so the latest check follows write order, and a re-check whose base is no longer a market's latest check by the time it writes skips that market (`superseded`). Re-checks name recipes through contract 5, as alerts do (the latest check, products not discontinued). Supersession reads each issued report's own pinned checks, because the report relied on the rule when it was issued. A brand-new rule key that no earlier check applied or withheld names nothing in either (default pending a founder answer on #75).

**Supplier links (T-802, H02, H03).** `app.document_requests` holds only the SHA-256 of a link (`token_hash`, set by the worker's notify job), the editor's `title`, `consumed_at` (the upload that used the link: single use) and `document_id` (the promoted document). A guard trigger keeps a request's workspace, supplier, product, type, title and expiry fixed, sets `consumed_at`, `fulfilled_at` and `document_id` once from null, and lets `token_hash` change only while the request is open. Promotion is a new row (founder decision, #69): the quarantine row (`storage_path` `quarantine/...`) stays, and the scan result is a new `app.supplier_documents` row with `promoted_from` = the quarantine row and `request_id`; one upload per request and one result per quarantine row (partial unique indexes). Readers list a document by its latest row. The quarantine bucket has no client policy (service role only), a 25 MiB limit and PDF, DOCX and XLSX types.

**Copy decks (T-308, #194 build order 2; answers on #584, 15 Dec 2026).** A customer uploads their own copy deck (.docx, .xlsx or PDF) for an artwork version; nothing here is ever a verdict. All five tables are insert-only, carry `workspace_id` and `product_id` with composite keys to their parents, and are read by `private.can_see_product`.
- `app.copy_decks`: one upload (`file_sha256`, `storage_path` `<ws>/<product>/<artwork_version>/<sha256>.<ext>` in the private `copy_decks` bucket: 25 MiB, PDF, DOCX and XLSX; uploads by an editor of the product, reads through a registered deck). A new upload for the same artwork version is a new row whose `supersedes` names the deck it replaces; the current deck is the one nothing supersedes (`private.copy_deck_is_current`). One first deck per artwork version and one successor per deck (unique indexes).
- `app.copy_deck_reads`: the read, one per deck. `read` holds 1 to 2,000 texts, `unplaced_count` and `languages` (the languages at least one text was placed in: "read, N languages" is their number); `failed` holds a `reason_code` (below) and no text. The counts are checked at commit against the texts, after every read and text insert, so nothing is added to a read once written.
- `app.copy_deck_texts`: each text in file order (`ordinal`), its `location` (paragraph, table cell, sheet cell or PDF line, with the column header and row label where there are any), and the model's `language` and `section` with its `confidence`, or neither with an `unplaced_reason`. Provenance is always `model_judgement`. A placed text has confidence 0.7 or more and a language from `ref.jurisdictions.languages`.
- `app.copy_deck_confirmations` and `app.copy_deck_mappings`: a person's confirmation, once per deck, written only by `app.confirm_copy_deck` (never by the service role): one mapping row per text of the read, in a language and a section or neither (left out), `corrected` where it differs from the model's placement. A confirmed deck is read-only; a change is a new upload. The current deck's confirmed mapping is the only copy deck anything may compare with (T-309).
- `app.copy_deck_comparisons` and `app.copy_deck_comparison_notes` (T-309, answers on #585): a confirmed deck compared with an extraction run of its artwork version, one comparison per (confirmation, run), written only by the worker's `copy_deck_compare` job. A comparison records `comparator_version` (`copy_deck_compare.v1`), `threshold` (0.8), `languages` (those compared: in the confirmed deck and on a read panel with a detected language), `deck_only_languages` (the deck's languages no read panel carries; never compared) and the count of `matched` texts and of each note kind, checked against its notes at commit. A note is a quality note, never a finding and never a verdict: `missing_on_artwork` (in the copy deck, missing on the artwork: the deck text and its section), `not_in_copy_deck` (on the artwork, not in the copy deck: one printed line, its panel and text object) or `changed` (same field, different text: both strings, the printed lines and their `similarity`, at least the threshold and below 1). A note's deck text is one its confirmation placed in that language and section, its printed text comes from read panels of the comparison's run in the note's language, and a changed note's similarity reaches the threshold (checked on insert); the compared and deck-only languages are the confirmation's own (checked at commit). Nothing references `app.checks` or `app.check_findings`, so a comparison never changes Clear or Action required, and copy-deck text is never judged (non-negotiable 4).

**Shares (T-601).** `app.shares.product_id` is the report's product, denormalised (filled by a trigger when a
writer leaves it out, refused when it disagrees) so the read policy stays single-table: a member reads a share where
they can see the product. `revoked_at` and the worker's `token_hash` replacement are the only updates; the access log
is insert-only.

**Lost job messages (incident #667).** `app.jobs.resends` counts the lost-message sweep's re-sends of a job (`private.resend_lost_jobs`, service role only, docs/18); it is reset to 0 when a finished job is queued again, and a job lost after 3 re-sends is `failed` with `last_error` `job_lost: …`, audited `job.lost` (each re-send `job.resent`).

**Jobs, shares and supersessions are scoped (T-409, #8 DB-5 decision 2).** `app.jobs.product_id` and `node_ids` are set by a before-insert trigger from the ids the payload carries (`private.job_scope`: `product_id`/`node_ids`, then `check_id`, `artwork_version_id`, `share_id` (the market of the share's report), `document_request_id`, `document_id`), so every producer through `private.enqueue` is scoped without naming it. An id that is missing or of another workspace gives no scope and sets `scope_unresolved`; the worker refuses such a job. A member reads a job with a product where they see the product and every one of its markets (requesting a job grants nothing more). A job with no product is read by every member only when its kind can be product-less (`export`, `notify`, `scan`, `session_revoke`, `billing_sync`, `billing_reconcile`, `recipe_overage`, `dunning`, `diff_fanout`) and it is not `scope_unresolved`, so a workspace document's supplier email and scan stay workspace-wide, as the document is; any other job without a product is read by no member. `app.shares.node_id` is the report's market (the share trigger), and `app.create_share` / `app.revoke_share` also need the report's market in scope. `app.supersessions.product_id` and `node_id` are the report's or certificate's, set on insert (an artefact of another workspace or none is refused, 23514); a row written before T-409 is insert-only and stays without them, scoped through its artefact (`private.supersession_visible`).

**Released coverage is sealed (#197, #8 DB-3).** A deferred constraint trigger on `ref.ruleset_versions` writes a
`ref.ruleset_seals` row when the releasing transaction commits, after everything the release wrote; seals for every
earlier release were backfilled. For a sealed ruleset, P0047 refuses INSERT, UPDATE, DELETE and TRUNCATE on its
`ref.coverage_nodes` rows, INSERT into its `ref.ruleset_members`, UPDATE, DELETE and TRUNCATE of `ref.rules` (and
TRUNCATE of `ref.rule_versions`) it pins, and for `ref.coverage_gaps` its coverage names: DELETE, TRUNCATE and any
change to gap_id, node_id, domain or reason_code. `opened_in` and `closed_in` may each be set once, from null, to a
ruleset not yet sealed (the K05 bookkeeping of the release in progress); the service role may update only a gap's description, so only `app.release_ruleset` sets them. Changes go into the next draft. A release run
under `set constraints all immediate` seals its own version at its first statement and refuses itself, so never set it.

**No rule, no verdict in the schema (#179).** `private.node_fully_encoded(ruleset, node)` is true only when all six
domains (mandatory_particulars, composition, claims_wording, type_geometry, language, registration) have a complete
`ref.coverage_nodes` row; a missing row counts as not encoded. `app.checks` refuses clear otherwise (P0021). A
`check_findings` row must carry its check's workspace, product and node (P0046); an action with provenance
deterministic_rule or model_judgement needs a rule_key (23514); a clear check takes no action or not_assessed finding
(P0021), only info.

## Vocabularies
| Field | Values |
|---|---|
| memberships.role | admin · portfolio_manager · editor · viewer |
| workspaces.default_operator | `{name, address, country (ISO 3166-1 alpha-2), approval_number?}`, exactly as printed; set by `app.set_default_operator` |
| products.stage | brief · in_development · active · discontinued |
| jurisdictions.node_type | region · country · state · federal (87 nodes: EU + 27, UK + GB + NI, US + federal + 50, NO + NO-NO, CH + CH-CH). NO and CH are legal regions with one market each (D-49, T-1130): `NO-NO` (nb) and `CH-CH` (de, fr, it), named Norway and Switzerland; their rules are held on the market node, never on the region (P0060), so a rule held on EU is never read for their panels. Their coverage gaps (`GAP-NO-NO-*`, `GAP-CH-CH-*`) are open and not encoded; a draft covers them only once a person adds them with `app.add_draft_coverage_node`, so nothing public names them before a release that does |
| product_nodes.label_state | clear · action · not_assessed |
| product_nodes.registration_state | not_required · registered · not_registered · expired · unknown |
| product_nodes.display_state (generated) | blocked if not_registered or expired; not_assessed if clear but registration unknown; else label_state |
| product_nodes.label_state = clear | stored only when `ruleset_version` is set and `private.node_fully_encoded` holds for it; otherwise a write of clear is stored as not_assessed (trigger `product_node_verdict_guard`, #179 DB-2) |
| check_findings.provenance | deterministic_rule · model_judgement · authored_definition · not_assessed |
| check_findings.state | action · not_assessed · info |
| classifications.species · life_stage · intended_use · parnut_status | **Provisional** (T-402; decided on #44 to keep until the founders accept the first ruleset, T-208): species `dog` · `cat`; life_stage `growth` · `adult` · `senior`; intended_use none yet (always empty); parnut_status `parnut` only (no value says "not PARNUT"). The model may suggest only these and `app.confirm_classification` accepts only these (22023); a person's confirmation is the classification |
| classifications.product_class | complete · complementary · treat · mineral · dietetic · other (check constraint) |
| classifications.contains_organic_substances · milk_replacer · milk_product_content | T-220 (#419 Q2, founder decision of 1 Dec 2026): the facts the moisture tiers of Reg. 767/2009 Annex I point 6 turn on, named after the act's own words ("mineral feed containing (no) organic substances"; "milk replacer feeds", defined in Art. 3(2)(l); "compound feed with a milk-product content exceeding …"). Two booleans and a numeric percentage, 0 to 100 (check constraint; 22023 in the RPC); null is unknown, never false or 0. Only the product's own content is stored, never the act's level. Only a person sets them through `app.confirm_classification`: the model's suggestion leaves them null (#429 D1). The two booleans are applicability fields (docs/05); `milk_product_content` is not one: D-47 item 1 states the milk tier on `milk_product_content_exceeding` instead, with no numeric comparison (T-225) |
| classifications.milk_product_content_exceeding | T-225 (D-47 item 1, #605): the second part of the milk moisture tier's case in Reg. 767/2009 Annex I point 6, "other compound feed with a milk-product content exceeding" the level the tier prints (stored consolidation 02009R0767-20181226), as a yes/no fact. Boolean, null is unknown, never false; no level is stored, it stays source text. Only a person sets it through the 11-argument `app.confirm_classification`; the model's suggestion leaves it null. An applicability field (docs/05); `milk_product_content` stays stored beside it, unchanged |
| classifications.citation (model suggestion) | JSON text: `{basis: "label_text", artwork_version_id, extraction_run_id, prompt_version, fields: {<field>: {quote, panel_index, language, confidence}}, empty: {<field>: reason}}`. The quote is the printed string a value rests on, never a legal reference; `empty` reasons: abstained · low_confidence · no_evidence · quote_not_on_label · value_not_allowed · no_label_text (T-402) |
| classifications.citation (person's confirmation) | JSON text: `{basis: "person", basis_classification_id, fields: {<field>: <the basis's label evidence>}, edited: [<field>]}`: the label evidence is kept for each value confirmed as it was; an edited value rests on the person (`app.confirm_classification`). The three facts of T-220 are fields here too; a value is compared as a JSON value, so 40 and 40.0 are the same content |
| rules.shape | threshold · mandatory_particular · prescribed_wording · character_height · additive_condition · claim_judgement |
| coverage domain | mandatory_particulars · composition · claims_wording · type_geometry · language · registration |
| coverage state | complete · partial · not_encoded (anything but complete needs a gap_id) |
| rule effect_type | new_obligation · tightened_threshold · withdrawn_authorisation · prescribed_wording · editorial |
| panel failure_code | outlined_text · rasterised · missing_font · colour_space · no_true_scale · unreadable |
| audit_events.kind (access) | `session.started` (one row per active membership at every sign-in, `after` = `{aal}`) · `access.password_changed` (no before or after: never the secret). Written by triggers on `auth.sessions` and `auth.users`, so no client can skip or forge them; the actor is always the account holder, also when the hash changes through the admin API (T-103) |
| audit_events.channel | `ui` (default; every row before T-1204, and rows written directly such as the access events above) · `assistant` (a confirmed proposal only, T-1208: it sets the transaction-local `nutrivo.audit_channel` before the same RPC the UI calls) · `mcp` reserved, refused by `private.write_audit` until MCP is specified. Set by `private.write_audit` with no caller change (T-1204, D-44); shown in the audit log's Who column as "· via assistant" |
| copy_deck_texts.section · copy_deck_mappings.section | **Provisional** (T-308, Q1 on #584): product_name · species_and_use · composition · analytical_constituents · additives · feeding_instructions · claims · net_quantity · operator · batch_and_dates · storage · other (`private.copy_deck_sections`, check constraint; `nutrivo_worker.copydeck.SECTIONS` is kept equal by a test). Anything else is unplaced |
| copy_deck_texts.unplaced_reason | abstained · low_confidence (below 0.7) · language_not_allowed (not a labelling language of a market) · section_not_allowed · not_answered (no answer for the text, or more than one) |
| copy_deck_reads.reason_code | Q4 on #584: unsupported_format · too_large (over 25 MiB, a package expanding past 200 MiB, a workbook spanning over 1,000,000 cells, or a text over 20,000 characters: never cut) · encrypted · no_text (no OCR in 1.0) · corrupt · too_many_texts (over 2,000: never read in part) · model_unavailable (any model failure: unavailable after the last attempt, refused, or an unusable output) |
| withheld reason_code | coverage: not_encoded · partially_encoded · out_of_scope · pending_acceptance (need gap_id); extraction: the failure codes (need panel_id); data_missing · model_abstained · model_unavailable · model_refused · model_output_invalid; engine (T-403, #45): evaluator_missing (no evaluator for the rule's shape yet) · evaluator_error (the rule's params or applicability cannot be evaluated) · not_detected (D-46, T-218: no accepted structured detector matched the panel; never failed) · detector_ambiguous (#418, 15 Dec 2026, D-46: a quantity detector matched two or more quantities on the panel; never passed); claims (T-503, #53): claim_not_evaluated (no claims harness threshold record for the rule version and panel language) · model_budget_exceeded (T-227, #209 Q5: the check job already made its 200 model calls, counted after de-duplication; no model call, never passed) |

## Error codes raised by the database
| Code | Meaning |
|---|---|
| 42501 | Not permitted (role, scope or authentication) |
| 22023 | Invalid argument: an unknown role or missing external flag, a scope naming another workspace's family or an unknown market, an end date in the past, a default operator without name, address or two-letter country |
| P0002 / P0003 | No artwork to check, or no extraction to retry (`app.retry_extraction`) / no released ruleset |
| P0004 | BE-04: signing grant to an external or inactive membership |
| P0005 | BE-05: insert-only table mutated |
| P0007 | BE-07: jurisdiction shape violated |
| P0008 | BE-08: accepted rule version edited or deleted |
| P0010 | BE-10: coverage set complete where no accepted, tested member rule covers the node and domain |
| P0021 | BE-21: Clear where coverage is incomplete (any of the six domains not complete), or an action or not_assessed finding under a clear check |
| P0032 / P0033 / P0036 | Free allowance used: an artwork for a recipe beyond the free one (D-34; hint names `next_plan`) / no editor seat / new artworks paused by dunning |
| P0034 | BE-34: a new recipe (family) that the paid plan cannot take: its paid recipes are all live and one more would pass the 1.5x overage cap (monthly terms only; annual terms take no overage). The hint is JSON `{plan, recipes_included, overage_cap, term, next_plan}` (T-401, T-704) |
| P0038 | Ruleset member is not an accepted version |
| P0039 | K05: release refused: a member without fixtures, or no passing fixture run that matches the draft's members and fixtures |
| P0040 / P0041 / P0042 | Invitation invalid (or already accepted, so it cannot be revoked) / email mismatch / already a member |
| P0043 | The last admin cannot be removed, demoted or given an end date: one active admin with no end date must remain |
| P0044 | The membership has ended and cannot be changed |
| P0045 | D03: the classification changed since it was read (the basis is not the product's latest); reload and confirm again |
| P0046 | A finding whose workspace, product or node differ from its check's (#179 DB-6) |
| P0047 | #197: a sealed (released) ruleset's coverage, members, pinned rule metadata or named gap changed after its release; change it in the next draft |
| P0048 | D-31: a draft's node × domain set complete, or a member set under complete coverage, while a held member's linked term has no accepted entry in one of the node's languages (T-209) |
| P0291 / P0292 / P0293 / P0294 | Certificate: no signing grant, or the node is outside the signer's market scope / two-factor required / open or Not assessed findings: the report has Not assessed items, a check it cites for the market is not clear or has an action or not_assessed finding, or the market does not display Clear (unknown or blocked registration) / the report does not cite the market's latest check, or differs from it in artwork_sha or ruleset_version (a newer check, even on the same artwork and ruleset, makes a report stale), or the market has no check at all (T-1103). A product outside the signer's scope answers P0002 like an unknown report; a report that does not name the node answers 22023 |
| P0049 | T-1103: rate limited. A signed-in person or their workspace asked for more new jobs of one kind in the last hour than `private.rate_limits` allows. The hint is JSON `{kind, retry_after_s}`; nothing was queued or sent |
| P0050 | D-30 (T-604): the workspace has made 50 email shares since 00:00 UTC today (`app.create_share`, channel `email`; revoked and expired ones count, link shares never do). The hint is JSON `{limit, resets_at}` (the next 00:00 UTC); nothing was inserted, queued or sent |
| P0051 | #360: a rule fixture written outside its review. It was inserted other than proposed, its content changed, it was decided without a person and a time, or a decided (confirmed or rejected) fixture was changed or deleted. A correction is a new fixture, proposed and decided again |
| P0052 | T-221 (#419, founder decision of 1 Dec 2026): `app.accept_candidate` refuses a rule candidate that a newer row of the same source and rule key supersedes (its `first_value.supersedes` names the candidate; `private.candidate_superseded_by`), whatever that row's decision; the superseded row is not edited. It also refuses while an extraction of the same source and key holds the worker's advisory lock, which may be writing such a row; try again when it ends |
| P0053 | T-1203 (D-44): `app.request_check` refuses while the latest artwork's extraction (its `extract` job) is queued or running; `app.check_readiness` lists the same blocker. A failed extraction is not refused: the check withholds what was not read |
| P0054 | D-46 (T-218): a draft's node × domain set complete, or a member set under complete coverage, or a release carrying complete coverage, while a held member's linked detector key has no accepted detector for one of the node's languages (its own or language-neutral) |
| P0055 | T-308: `app.confirm_copy_deck` refuses a copy deck a newer upload superseded; confirm the current one |
| P0056 | T-308: `app.confirm_copy_deck` refuses a copy deck that has not been read yet, or whose read failed: nothing is confirmed before it is read |
| P0057 | T-308: `app.confirm_copy_deck` refuses a copy deck already confirmed: a confirmed deck is read-only; upload it again to change it |
| P0058 | T-317: `app.decide_term` refuses to accept a term entry without located evidence: no `ref.term_evidence` row from the entry's own source. Evidence is *located*, not an exact match: the row exists only when the term is printed (up to whitespace) in a passage of that source (`private.term_evidence_guard`); "Exact match in excerpt" on the card is a review aid, not this check. Rejecting needs no evidence, so such an entry can only be rejected, and is extracted again |
| P0059 | D-49 (T-1130): while a node's own additive and feed-material registers are not accepted (`private.node_register_scoped` false: NO, NO-NO, CH, CH-CH until T-1149 and T-1150), its `composition` coverage is only `not_encoded` (draft or release) and no `additive_condition` rule held on it joins a draft or a release, since it would read the EU register |
| P0060 | D-49 (T-1130): a rule is never held on the region `NO` or `CH`; their rules are held on the market node (`NO-NO`, `CH-CH`) |

## Naming reconciliation
| Handoff and BE register (5 Sep) | Workflow Register (25 Sep) | This repository |
|---|---|---|
| schemas app, ref | public, rules, ops | `app`, `ref` (+ `private`) |
| product_market | product_nodes | app.product_nodes |
| check_events (applied/passed/withheld arrays) | checks + applied_rules table | app.checks with three arrays (gate BE-23) |
| findings | check_findings | app.check_findings |
| documents (report or certificate), certificate_chain | reports, certificates | app.reports, app.certificates (hash chain) |
| artworks | artwork_versions, artwork_panels, text_objects | as the register, plus extraction_runs |
| coverage | coverage_nodes, coverage_gaps | ref.coverage_nodes (versioned per ruleset), ref.coverage_gaps |
| terms · glossary | term_entries, term_decisions | ref.term_entries (`jurisdiction`, T-1154: the node the entry was extracted and is accepted for, written at extraction, never inherited; its backing `source_id` is recorded separately and may be EUR-Lex. `not null`; added by expand/contract: a nullable column, an 'EU' backfill and a check refusing null, every reader moved to the node, then `not null` with the check dropped. Unique (term_key, language, ruleset_version, jurisdiction), so an entry pinned to a ruleset for EU and one for CH-CH coexist; one accepted entry per key, language and node), ref.term_decisions, ref.glossary_entries; ref.term_evidence (T-317, insert-only, staff only: one row per candidate entry, the passage of the entry's own source that located its term as printed (`passage`, `unit_label`; for an extraction of a linked term, the excerpt's whole printed line(s), T-318), the targets file's link (`replaces`, `condition_required`, `language_required`) and the printed `replaced_term`, `condition` and `language_named` where read, and `located_by` extraction or backfill; refused unless the entry is a candidate from that source and the passage prints the term and each link word. Review-only: no verdict path reads it) |
| detectors (D-46, T-218) | particular_detectors, particular_detector_decisions, ruleset_detectors | ref.particular_detectors (insert-only candidates from K01/K02: `detector_key`, `kind` quantity_with_unit · identifier_pattern · presence_of_code, `params`, `language` (null: language-neutral), `jurisdiction` (T-1154, not null: the node it was extracted and is accepted for; existing rows were 'EU', added by DDL with a default that was then dropped), `source_id`, `article_ref`, verbatim `excerpt`, `extraction_a`, `extraction_b`; refused unless both extractions agree on kind and params and the source is a stored official text in the detector's language; one kind per key), ref.particular_detector_decisions (insert-only, one per detector, `decided_by`, `jurisdiction` repeating its detector's node, refused otherwise; status is candidate until then), ref.ruleset_detectors (insert-only release snapshot). Members read accepted detectors; candidates and decisions are staff tooling only |
| rule_key, supersedes_rule_id | rules, rule_versions (supersedes) | ref.rules(rule_key), ref.rule_versions(version, supersedes_version) |
| node_type region · country · state · federal | kind region · state · node | BE-07 values |
| lifecycle brief · in_development · active · discontinued | products.stage | BE-13 values |
| documents (supplier) | documents | app.supplier_documents |
| — | check_jobs, export_jobs | app.jobs (kind) |
| — | invoices (own, with VAT treatment) | Stripe (D-18) |
| — | extraction_runs, document_requirements (used, never defined) | app.extraction_runs, ref.document_requirements |
| — | prompts (N03) | after launch |
