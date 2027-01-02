# 05 · Rules engine

Classification first, then deterministic evaluation with citations, model judgement marked as such, and the
applied-rule set written onto every check event. The refusal is structural: no rule, no verdict.

## Rules are data
A rule is `ref.rules` (stable `rule_key`, `shape`, `domain`, `node_id`) plus accepted `ref.rule_versions` (`params`,
`applicability`, `article_ref`, verbatim `source_excerpt`, dates). A released `ref.ruleset_versions` row pins exactly
one version of each member rule. **A rule of an existing shape needs no code. A new shape is a new evaluator**
(BE-20; skill `new-rule-shape`).

## Shapes and their params (validated by JSON Schema at acceptance)
| Shape | Params (values always come from an extraction of a stored source) | Fails when |
|---|---|---|
| mandatory_particular | `particular`, `conditions` (extraction); `detect.term_keys` and/or `detect.detector_keys` (D-46), `scope` (each panel in a node language, or any panel) (links) | The particular is absent from the panel; never when it links a detector (a miss is withheld `not_detected`) or is conditional (`conditions` not empty) |
| prescribed_wording | `wordings`, `alternatives`, `applicability` (each one's printed species, feed-type and replaced-designation conditions, T-231; extraction, source text only, for the reviewer); `term_key`, `alternative_term_keys`, `match` (exact, case-folded) (links) | The printed wording differs from the term register entry for that language |
| threshold | `quantity`, `operator`, `value`, `unit`, `then` (what becomes required), `conditions` (the case and any proviso, verbatim source text, never read against a panel) | The condition holds and the consequence is missing |
| character_height | `target`, `height_definition` (x_height, cap_height or figure_height), `bands` (quantity range to minimum mm) | Measured height below the band minimum |
| additive_condition | `check` (authorised_for_species, within_max_content, declaration_required), register fields | The additive breaks its register conditions |
| claim_judgement | `question`, `criteria` (extracted); labelled `examples` (each `{lang, text, label}`) and `min_confidence` (entered by the accepting person, T-217) | The model judges the claim not permitted with confidence ≥ min_confidence |

### Extraction params and term links (D-31)
A rule's params come from two places:
- **The extraction.** What the official text says, verbatim and in the source's language. It is kept as the rule's
  source text and is never matched against a panel.
- **The links.** Keys of accepted `ref.term_entries` (`detect.term_keys`, `term_key`, `alternative_term_keys`) and the
  `scope` and `match` modes. The accepting person adds them when accepting a candidate, or later as a new `editorial`
  version. Neither an extraction nor a model ever supplies a link.

**Whole words (audit finding 5, founder decision on #38, 8 Dec 2026).** A wording counts as printed only as whole
words: the character before it and after it, where there is one, is not a letter or a digit, so a term inside a longer
word (`futtermittel` in `Ergänzungsfuttermittel`) is not printed, while spaces, punctuation and hyphens are boundaries
(`Ergänzungs-Futtermittel` prints `Futtermittel`). A wording is looked for in one text object, then across the panel's
lines joined by one space; a word hyphenated across a line end is not re-joined, so it reads as not printed (the
cautious side). This holds for `find_printed` and for the quantitative shapes' targets.

**Terms are frozen at release (audit finding 4, founder decision on #38, 8 Dec 2026).** Releasing a ruleset snapshots
every accepted term entry pinned to no ruleset into `ref.ruleset_terms` (marker `ref.ruleset_term_snapshots`, both
insert-only), in the release's own transaction. A released ruleset reads the entries pinned to it, else its snapshot,
never the live register, so an unpinned entry accepted later never changes what it matches (an entry pinned to a
released ruleset is still read live; nothing creates pinned candidates today); drafts read the live accepted entries
pinned to none (what their fixture run judges). A ruleset released before snapshots existed reads as before. Only the
release's trigger writes the snapshot (no role holds insert), in one statement that reads the register once.

Printed text is judged only through the linked register entries for the panel's own language. The engine does not
read a flat `alternatives` list. A rule without its links is withheld `data_missing`. A node × domain cannot be
Complete while a member's linked key has no accepted entry in one of the node's languages (P0048). The engine (T-210)
and the database (T-209: `app.accept_candidate` with `p_links`, `app.relink_rule`) are built; the console (T-211)
follows. The draft digest also covers the accepted entries of every linked key, so a term changed after a fixture run
makes the run stale.

## Structured detectors (D-46, T-218)
Four Art. 17 particulars of Reg. 767/2009 print no term (T-214, #418). A detector is accepted reference data in
`ref.particular_detectors`, never a code path or model output: its `kind` picks one fixed matcher in
`nutrivo_worker.engine.detectors`, and its `params` only parameterise it, with values copied verbatim from a stored
official source by K01/K02 (docs/12). No param is a pattern or code. Matching is on NFC text with whitespace
collapsed, one text object first (its pin), then the panel's lines joined by one space, as for terms.

| Kind | Params | Matches |
|---|---|---|
| quantity_with_unit | `units`: [strings] | A number (ASCII digits, optionally one `,` or `.` decimal part), an optional space, then one of the units exactly, as whole words; a panel matches only when exactly one such quantity is printed on it (counted over its lines joined), two or more are withheld `detector_ambiguous` |
| identifier_pattern | `segments`: [`{"literal": s}` · `{"letters": [min, max]}` · `{"digits": [min, max]}` · `{"alnum": [min, max]}`], 1 ≤ min ≤ max ≤ 64 | The segments in order as one whole token |
| presence_of_code | `prefixes`: [strings] | A prefix (case-folded, whole words), an optional `:` or `.`, then a token of letters, digits, `-` or `/` holding at least one digit |

A detector has a `language`: null serves every panel language; otherwise only panels in its language, and it comes
only from the stored official text in that language (BE-11). Operator name and address keep no detector.

**Outcomes.** A rule links detectors as `detect.detector_keys`, added by the accepting person (D-31 extended), with
or without `detect.term_keys`. A linked term printed, or a linked detector matching, passes the rule; a detector's
match is recorded as an `info` finding with provenance `deterministic_rule`, the rule key and the matched text object.
A quantity detector needs exactly one quantity on the panel: a feeding guide or a pack claim prints quantities too,
so two or more are withheld `detector_ambiguous`, never passed (founder answer on #418, 15 Dec 2026, relayed by the
coordinator session; structural only, no wording or context is consulted).
A miss of every detector that serves the panel is withheld `not_detected` (provenance `not_assessed`), never failed:
a miss proves nothing. A rule whose linked keys serve the panel's language with no accepted detector or term is
withheld `data_missing`, as are the four particulars until a detector is accepted (#422). A conditional particular
(its extraction's `conditions` are not empty, as "if available") never fails on absence: withheld `data_missing`.
Only an unconditional particular linking terms alone fails when none is printed. Params outside the kind's form are
refused by the database and withheld `evaluator_error` by the engine.

**Coverage and pinning.** A node × domain cannot be Complete while a member's linked detector key has no accepted
detector for one of the node's languages (own language or language-neutral; P0054), on the draft and again at
release. A release snapshots every accepted detector into `ref.ruleset_detectors` (insert-only, the release's
trigger), and a released ruleset reads only its snapshot, so two checks pinned to it read the same detectors
(non-negotiable 5); drafts read the live accepted set. The draft digest covers the accepted detectors of every linked
key. A scoped re-check (J05) always evaluates a rule that links detectors again.

## Applicability
A small predicate language: `{"all": [...]}`, `{"any": [...]}`, `{"not": X}`, `{"eq": [field, value]}`,
`{"in": [field, [values]]}`, `{"has": field}`. Fields: species, life_stage, product_class, intended_use,
parnut_status, format, node_id, region, panel_language, contains_organic_substances, milk_replacer,
milk_product_content_exceeding. **A missing field
never evaluates to true or false: the rule is withheld with `data_missing`.**

The last three are confirmed classification facts (T-220, T-225, docs/03), compared with `eq` or `in` against `true` or
`false` only: any other value (`"true"`, `1`, null) is outside the language, refused by `private.valid_applicability`
and withheld `evaluator_error` by the engine. `false` is an answer, as in "containing no organic substances"; only a
null fact is unknown. `milk_product_content` (a percentage) is stored but is not a field: the language has no numeric
comparison, and D-47 item 1 states the milk tier's case on the yes/no `milk_product_content_exceeding` instead (T-225). The same list
is in `private.valid_applicability`, `engine/applicability.py` `FIELDS` and the fact loaders (`engine/store.py`
`CLASSIFICATION_FIELDS`, `fixtures_draft.py`).

## Evaluating one check (node × panel)
1. Load the ruleset pinned on the job and the node's coverage rows at that ruleset.
2. For each domain whose coverage is not complete, emit a not_assessed finding with the domain's gap_id. A node has six
   domains (mandatory_particulars, composition, claims_wording, type_geometry, language, registration); a domain with no
   coverage row is not encoded: it makes the check not_assessed but gets no finding, since there is no gap_id to name
   and none is invented (#179 DB-1).
3. Select member rules held on the node or its legal region (`ref.jurisdictions.parent_id`: EU for EU-DE, NO for NO-NO, never EU for NO-NO or CH-CH, D-49) whose applicability is true for the confirmed classification,
   the product and this panel.
4. If the panel is not assessable, withhold every rule that reads panel text, using the panel's failure code.
5. Run each remaining rule's evaluator: passed (no finding), failed (finding `action`, provenance deterministic_rule
   or model_judgement), or withheld (finding `not_assessed` with a reason code).
6. label_state = action if anything failed; otherwise not_assessed if anything was withheld or any of the six domains
   is incomplete or missing; otherwise clear. The database refuses clear unless all six are complete
   (`private.node_fully_encoded` in `private.verdict_guard`, P0021).
7. Insert the `app.checks` row (applied, passed and withheld rule keys) and all findings in one transaction; then
   update `app.product_nodes` (label state, ruleset version, open actions).

### The engine (T-403)
`nutrivo_worker.engine` runs the steps above for the `check` job (docs/04 §Worker jobs). The choices below were made
while the questions on #45 are open; each is the conservative option.
- **Applicability** is three-valued (Kleene logic):
  - `all` is false as soon as one part is false, and `any` is true as soon as one part is true;
  - a comparison on a missing field is unknown, and an unknown predicate withholds the rule with `data_missing`;
  - an unconfirmed classification counts as missing;
  - a predicate outside the language withholds the rule with `evaluator_error`.
- **Panels.**
  - Each market is checked on every panel of the latest finished extraction, one `app.checks` row per panel.
  - A panel where nothing applied is not_assessed, never clear.
  - A market's label state is the state of its worst panel.
- **mandatory_particular** reads `detect.term_keys` and `scope`: `each_panel_in_node_language` (the default) or
  `any_panel`.
- **prescribed_wording** reads `term_key`, `alternative_term_keys` (register keys of wordings also permitted) and
  `match`: `case_folded` (the default) or `exact`. It is judged only on panels printed in one of the node's languages,
  against the register entries of both kinds of key in the panel's language (D-31, T-210). The extraction's
  `alternatives`, a list or a map, is never read, so a wording in another language cannot pass a panel.
- **Matching** compares NFC text with whitespace collapsed.
- **Terms** are the accepted `ref.term_entries` in the panel's language that are pinned to the ruleset; when none
  are pinned to it, the ones pinned to no ruleset.
- **Own tree only (T-1154).** An entry or detector is keyed to the node a person accepted it for. A panel reads
  entries and detectors of its node and that node's region only (BE-07 trees are two levels), never another tree's,
  and there is no fallback: an EU entry never serves CH-CH, so a CH-CH rule without its own accepted entry is
  withheld. The same scoping holds in check evaluation, envelopes, re-check planning, fixture drafting, the
  release-gate fixture run (a fixture without a node reads nothing) and Fix mode's copyable wording. In the
  database, P0048, P0054, the rule-term link check and the draft digest read the same tree. A detector key keeps one
  kind across trees (an insert of another kind is refused), so a national detector of a different kind needs its
  own key.
- **Missing params.** The K02 extraction stores only `particular` and `conditions`, or `wordings` and
  `alternatives`. A rule without the params above, or with no term in the panel's language, is withheld with
  `data_missing`. It is never matched on other wording.
- **character_height, threshold, additive_condition (T-502, D05).** Asked on #52; each choice below is the
  conservative option.
  - **character_height** reads `height_definition`, `bands` and `detect.term_keys`. `detect.term_keys` are the
    register terms whose printed text is the target, in the panel's language.
    - The rule is judged on panels in one of the node's languages, and every target text object is measured.
    - The band is the one whose range holds the product's quantity, among the bands in the quantity's own unit.
      A range is `[quantity_from, quantity_to)` unless the band says otherwise: `from_inclusive` (default true) and
      `to_inclusive` (default false) state each end, as the official text words it (#325). Only an absent or null
      end is open. A present end that is not a number (a string such as `"100"`, a bool) is a params fault: the
      rule is withheld `evaluator_error`, never read as open (D04.must.1, audit 30 Nov 2026).
    - A band has one `quantity_unit`. A text that bounds each band in two units (a mass or a volume) is stored as
      one band per unit, so a product declared in volume is judged on the volume bands. A unit with no band is
      never converted: the rule is withheld `data_missing`. So is a quantity that falls in no band or in two.
    - A single band open at both ends needs no quantity.
    - It fails when a target is below the band minimum. The finding carries `text_object_id`, `bbox_mm`,
      `measured_mm` (the lowest), `required_mm` and `height_definition`.
    - A `no_true_scale` or `outlined_text` panel is withheld with that code, by step 4.
    - A target read by OCR has no physical scale and is withheld `no_true_scale`.
    - `figure_height` has no stored measurement (`app.text_objects` holds x-height and cap height only), so it is
      withheld `data_missing`; it is never taken from cap height.
    - Each of these is withheld `data_missing`, never guessed: a K02 rule without `height_definition` or
      `detect`, a target not printed, a missing measurement, a missing quantity, a unit no band is in, or no single
      band.
  - **threshold** reads `quantity`, `operator`, `value`, `unit` and `detect.term_keys` (what the consequence prints
    as).
    - The quantity is the product's `{value, unit}` under that name. A unit is never converted.
    - Units are compared exactly, case included (`mg` is not `Mg`). Only the spellings listed in
      `engine/quantitative.py` `UNIT_SPELLINGS` (l/L/ℓ, ml/mL, cl/cL, dl/dL, µg/μg) count as one unit; any other
      mismatch is withheld (audit finding 6, founder decision on #38, 8 Dec 2026).
    - A condition that does not hold makes the rule not applicable.
    - When it holds, the rule passes if the consequence is printed on the panel and fails if not.
    - **Tiers (T-215).** A text that sets one level per case (Reg. 767/2009 Annex I point 6) is one rule key per
      tier. Each tier's case is its version's `applicability`, written by the accepting person, so it is judged only
      on confirmed facts: an unknown or unconfirmed case is withheld `data_missing`, never another tier. The
      extraction's `conditions` (the case and the proviso) are source text only. A case the predicate fields cannot
      state (organic substances, milk replacer, milk-product content) is not accepted until they can (decided on #419,
      1 Dec 2026). T-220 adds them as confirmed classification facts. `contains_organic_substances` and `milk_replacer`
      are predicate fields, so the two mineral cases can be stated. The milk tier's case names both milk replacer
      feeds and "other compound feed with a milk-product content exceeding" a level; T-225 (D-47 item 1) states the
      second part as the yes/no fact `milk_product_content_exceeding`, which a person confirms, so the accepting
      person can write the tier as `{"any": [{"eq": ["milk_replacer", true]}, {"eq":
      ["milk_product_content_exceeding", true]}]}` and the other-feed tier can exclude it with both `false`. The level
      stays source text and no percentage is compared. A fact set back to Not determined is unknown again. Only a person sets the facts: the model's
      suggestion leaves them unknown, so every tier that turns on one is withheld `data_missing` until a person
      states it (worker/tests/test_classification_facts_t220.py, test_classification_facts_t225.py). The Annex V / Catalogue proviso is held as source
      text only, also decided on #419.
      A residual tier ("other feed") is defined by excluding every other case, so it is accepted only once every
      other tier's case can be stated; it is never written as a partial exclusion, which would judge a product on
      another tier's level.
  - **additive_condition** reads `check`, `additives` (identification numbers; absent means every additive of the
    formula) and `species_wordings`. It judges the formula lines whose `additive_ref` it names; with none, it is not
    applicable. A product with no formula lines at all has no formula yet, which is missing data: every additive rule
    is withheld `data_missing`, never not applicable (#172). So is a formula with any line matched to neither a feed
    material nor an additive of the register: that line may be an additive, so the formula cannot be read as
    additive-free (#76, T-1001). The formula is pinned like the artwork: a check job carries the formula digest it was
    requested for, and when the formula has changed since, its additive rules are withheld `data_missing`. Each market
    reads the register of its own node or region (`engine.core.additives_at`, T-1136): EU-DE the EU register, UK-GB the
    GB one. A line's number that register does not hold, or a market with no register yet (UK-NI, NO-NO, CH-CH), is
    withheld `data_missing`, never read from another register. `additives` names a line however each register prints
    the number (`5 1 772`, `51772`), so such a rule is withheld, never not applicable.
    A feed-material line is read the same way (T-1148): a market whose own catalogue does not hold its number treats
    the line as matched to nothing, so the additive rules of that market are withheld `data_missing`. Each check:
    - `authorised_for_species` fails on an expired register row. It passes only when a register species string equals
      one of `species_wordings[species]`; the register's strings are unsplit, so a miss proves nothing.
      `species_wordings` is extracted from the stored register's own strings and accepted by a person (T-212,
      docs/12): a string left out of it leaves its additives withheld, never Clear.
    - `within_max_content` compares the line's amount with `max_content` in the same unit.
    - `declaration_required` has no per-language declaration source yet.
    - Anything else, including a `max_content` never imported (docs/12), is withheld `data_missing`.
  - **Not stored yet.** No source gives the product's quantity or declared quantities, so in a real check
    character_height rules with several bands, and every threshold rule, are withheld `data_missing` until one does.
- **claim_judgement (T-503, BE-22).** Asked on #53; the open decisions (Q1–Q6) are carried on #209. Each choice below is the conservative option.
  - **The harness threshold comes first.** The rule is judged only for a (rule_key, version, panel language) with a
    harness threshold record (docs/07 §The harness). Without one it is withheld `claim_not_evaluated` and no model is
    called. Where records come from is open (#209 Q1). The check job has no source yet, so in a real check every claim
    rule is withheld `claim_not_evaluated`.
  - It is judged on panels in one of the node's languages; other panels are not applicable. A panel whose language
    is unknown, or with no printed text, is withheld `data_missing`.
  - Each text object is judged as printed, in the panel's language and never translated. The call goes through
    `nutrivo_worker.models` with `claim_judgement.v1` and the rule version's `question`, `criteria`, `examples` (in
    that language) and `min_confidence`: exactly what the harness measured. A string printed twice is judged once.
    A panel language the rule has no example in is withheld `claim_not_evaluated`, never shown another language's
    examples (T-217).
  - `prohibited` or `needs_evidence` at confidence ≥ `min_confidence` fails the rule. The `action` finding has
    provenance `model_judgement`, its `confidence` and `model_call_id`, and is pinned to the text object.
  - An abstention or a lower confidence withholds `model_abstained`, and a model error keeps its own reason. Withheld
    is never passed, but a failure on another text object still fails the rule.
  - It passes only when every text object is judged `permitted` at ≥ `min_confidence`.
  - Judgements are shared across the job: the same (rule version, language, printed string) is one model call for
    every panel and market. The check job heartbeats after each panel. A withheld abstention keeps its `confidence`
    and `model_call_id`.
  - Invalid params, or a failure without an `app.model_calls` id, give `evaluator_error`.
  - **A cap per job (#209 Q5, T-227).** A check job (and a recheck job) makes at most 200 claim judgements, counted
    after de-duplication (`engine.claims.MAX_MODEL_CALLS_PER_CHECK_JOB`). Each further distinct string is withheld
    `model_budget_exceeded` with no model call, never passed; a failure judged within the cap still fails the rule.
    The job sends one Sentry warning (counts only, no printed text) and logs `model_calls` and
    `model_budget_exceeded`.
  - **Fixtures (#209 Q4, T-227).** The fixtures runner judges claim_judgement fixtures with this evaluator on
    recorded judgements: `nutrivo_worker.models` in replay mode, reading `worker/tests/cassettes/claim_judgement/`,
    whatever `MODELS_MODE` says except `record` (a person recording on dev). A fixture run never calls a live model.
    A fixture any of whose judgements has no cassette stays withheld `evaluator_missing` by the runner and never
    matches, even a fixture that expects that withhold. The check-time harness threshold (#209 Q1) is not asked in a
    fixture run; a real check still withholds the rule `claim_not_evaluated` until a threshold record exists.
- **Withholds.**
  - A shape with no evaluator yet gives `evaluator_missing`.
  - An evaluator fault gives `evaluator_error` and is reported to Sentry.
  - A model error from `nutrivo_worker.models` keeps its own reason: `model_unavailable`, `model_refused` or
    `model_output_invalid`.
- **Fixtures.**
  - Importing the engine registers every evaluator in `fixtures_runner.EVALUATORS`.
  - A rule fixture's `input` is `{panel, panels?, node: {id, languages, region}, classification, product: {format}}`.
    A panel is `{index, language, status, failure_code, text_objects: [{text, x_height_mm?, cap_height_mm?, is_ocr?}]}`.
    `product` may also carry `quantity`, `quantities` and `additives` (T-502).
  - Params, applicability and terms come from the pinned rule version and the register, never from the input.
  - A rule that does not apply to the input is reported withheld with `not_applicable`.
  - `LABEL_EVALUATOR` stays unset, because synthetic wording is never in the register (#36, #45).

## The envelope (E02, T-1002)
A brief's compliance envelope (`nutrivo_worker.engine.envelope`): what the product must carry, may say and must stay
within, per market and language, from the accepted members of the pinned ruleset only. A brief has no artwork, so no
printed text is judged; the formula is judged deterministically. Requested with `app.request_envelope` (docs/04);
cached by `inputs_hash`. The choices not written down are the defaults on #77, each the conservative one.
- **Facts.** The latest classification when a person confirmed it; otherwise the species, life stage and format a
  person entered for the product (C01). Anything else is missing, so a rule needing it is withheld `data_missing`.
- **Coverage first.** Every domain of the market that is not complete is a `not_assessed` item with its gap_id and
  reason. A domain with no coverage row keeps the market not_assessed, with no invented gap.
- **Applicability** is the check's three-valued predicate, with `panel_language` the item's language; unknown is
  withheld `data_missing`.
- **Items by shape** (`app.envelope_items.kind`), each in each of the market's languages unless noted:
  - mandatory_particular → `requirement` with the register entries of `detect.term_keys` in that language;
  - prescribed_wording → `permitted` with the entries of `term_key` and `alternative_term_keys`;
  - threshold → `obligation` (`quantity`, `operator`, `value`, `unit`, `then`, the consequence's wording);
  - character_height → `requirement` (`height_definition`, `bands`, the target's wording);
  - additive_condition → once per market, per formula additive line it names: `limit` (`within_max_content`: the
    register's `max_content` against the brief's amount, `within` or `exceeds`), `permitted` or `prohibited`
    (`authorised_for_species`), or `not_assessed` `data_missing` when unknown. No formula, or a line matched to
    neither register, withholds the rule, as in a check;
  - claim_judgement → withheld `claim_not_evaluated`; no model is called (#209 Q1);
  - any other shape → withheld `evaluator_missing`; a fault → `evaluator_error`.
- **No other wording.** A rule without its links or with no register term in the language is withheld
  `data_missing`. Nothing is translated, and the extraction's source text is never offered as wording.
- **Market state.** `action` when an additive exceeds its ceiling or is not authorised; else `not_assessed` when anything
  is withheld, a domain is incomplete or missing, or nothing was answered; else `clear`.
  `private.envelope_verdict_guard` refuses `clear` unless the market is fully encoded and nothing for it was withheld
  (P0021).
- **Out of scope.** Nutrient adequacy is never assessed until FEDIAF is licensed (E02.must.2, D-10): every envelope
  records `nutrient_adequacy` in `out_of_scope` (a check constraint), and no item reads a formula percentage.
- **Insert-only.** Envelopes, items and markets are never updated; new inputs are a new envelope.

## Claims (BE-22)
Judged on the printed target-language string of that panel, never translated. Each claim rule ships with an
evaluation set per language (docs/07-ai.md). Below `min_confidence`, or when the model abstains, the result is
withheld (`model_abstained`), never passed.

## Fixtures
`ref.rule_fixtures`: input (panel text objects, classification, formula), expected outcome (passed, failed, withheld)
and expected findings. `nutrivo fixtures run --ruleset <id>` must pass for every member before a release (K05).
Golden labels (`fixtures/golden/`) gate releases once there are 30 of them.

### Proposed and confirmed (incident #360)
A fixture is `proposed`, `confirmed` or `rejected` (`status`, with `proposed_by` and `proposed_at`, and `decided_by`,
`decided_at` and `decision_note` for a decision). Only **confirmed** fixtures count:
- for a version being tested (`private.version_tested`), so for complete coverage (BE-10, P0010) and the release
  (P0039);
- for the fixture count a run must reach (`private.ruleset_draft_fixture_count`);
- for the draft digest (`private.ruleset_draft_digest`). Confirming a fixture therefore makes an earlier run stale;
- for `nutrivo fixtures run`, where a member whose fixtures are all still proposed is withheld `no_fixtures`.

Rows written before #360 were written by hand and count as confirmed. A trigger holds every writer to the review,
the service role included (P0051 otherwise):
- every new row is inserted proposed;
- a proposed row keeps the content it was proposed with, so the person confirms exactly what they read;
- it leaves proposed only for confirmed or rejected, naming the person and the time;
- a decided row, confirmed or rejected, is never changed or deleted. A correction is a new row, proposed and decided
  again, and a rejection stays on record, so the same fixture is not proposed again. Only a proposed row can be
  withdrawn (deleted). Authenticated users read
confirmed fixtures and staff read all of them (RLS, as `ref.rule_versions`). Clients have no write grant.

**Drafting.** `nutrivo fixtures draft [--rule <key>] [--dry-run]` (`nutrivo_worker.fixtures_draft`) proposes the
missing outcomes for every accepted version that lacks a confirmed fixture for passed, failed or withheld. The input
comes only from the version's own params and applicability, its node's labelling languages, and the accepted register
entries its params link to (pinned to no ruleset, as a draft run reads them). Nothing comes from memory (CLAUDE.md 7).
- **Node.** The rule's own node when it has languages, else its child nodes in id order. The first node and
  language with a linked term, under which the rule applies, is used.
- **Facts.** Classification facts are only values the applicability predicate names: the fewest that make it apply.
  A field the predicate only asks about with `has`, or only excludes, is never filled in, so such a version is
  skipped `applicability_unsatisfied`.
- **passed.** A panel in that language printing the linked term verbatim. character_height measures it exactly at
  the first band's minimum, with a quantity from that band's own bounds. threshold sets the quantity to the rule's
  own value (gt: twice it, lt: half it, or ±1 at 0 and below).
- **failed.** The same panel with nothing printed. character_height prints the term at half the band minimum. It
  expects a finding under the rule key.
- **withheld.** The passed panel with its language undetermined (`und`). It expects `data_missing`.
- **Skipped.** claim_judgement and additive_condition (`shape_not_drafted`: they need a model or the additive
  register, which are not params or terms), versions without links (`params_incomplete`), with no linked term in a
  language of the node (`no_linked_term`), or whose params cannot be read (`params_incomplete`).
- **The engine first.** Each proposal is run as `nutrivo fixtures run` runs it (`run_rule_fixtures`). It is stored
  only when it matches; otherwise it is skipped `engine_disagreed:<outcome>`.
- **Idempotent.** Each version is one transaction under an advisory lock. An outcome with a proposed or confirmed
  fixture is `unchanged`, and a proposal identical to a rejected fixture is skipped `rejected`.
- **Output.** One JSON line per fixture (`stored`, `drafted` on a dry run, `unchanged`, `skipped`, `failed`, with
  rule key, version, outcome, node, language and reason), then a summary. A version that fails is reported to Sentry
  with ids only, and the run exits 1.

**Confirming.** Staff confirm or reject each proposed fixture in `/admin/rules`, under *Accepted rules: proposed
fixtures*, through `app.decide_rule_fixture` (docs/04). The RPC needs staff and `aal2` (42501). It decides only a
proposed fixture of an accepted version, and audits `rule_fixture.confirmed` or `rule_fixture.rejected`.

### The release gate (T-204)
A release is prepared as a draft (`ref.ruleset_drafts`, with members and coverage). The fixture runner records each
run against a draft in `ref.fixture_runs` (insert-only, service role only; the latest is the last inserted) with
`passed`, `rule_fixtures_ran` and the draft's digest, `private.ruleset_draft_digest(draft)`: every member's version and the content of its fixtures. A run
that judged no fixture cannot be recorded as passed. `app.release_ruleset` refuses (P0039) unless every member has
passed, failed and withheld confirmed fixtures and the draft's latest run passed, judged every one of them and still
matches the digest, so a fixture or member changed (or a fixture confirmed) after the run
needs a new run. What a release run judges is D-32:
- `nutrivo fixtures run --draft <id>` runs a draft's member fixtures and records the run;
- synthetic labels are never part of a release run;
- golden labels count from 30.

T-210 built it (§The runner). A real rule still needs its term links (T-209; in the console from T-211) before its
fixtures can pass.

### The runner (T-206, T-210)
`nutrivo fixtures run --ruleset <id> | --draft <id> [--format text|json] [--out report.json] [--junit report.xml]
[--golden DIR]` reads, in one repeatable-read, read-only transaction:
- the confirmed rule fixtures of every member (§Proposed and confirmed), with each member's params, applicability and
  the accepted term register:
  - `--ruleset`: a released ruleset (`ref.ruleset_members`);
  - `--draft`: a draft (`ref.ruleset_draft_members`), with the register its release would carry (entries pinned to
    no ruleset), plus `private.ruleset_draft_digest` in the same snapshot;
- the golden labels (`fixtures/golden/`), once there are 30 of them (D-32).

Synthetic labels are never part of a run (D-32): their wording is invented and never in the register. They are
tested by the worker's own tests. Golden labels are counted as the top-level entries of `fixtures/golden/` other than
README and hidden files, because their file format is OPEN until the 30th. Below 30 the report gives the count and
leaves them out (`labels.golden`).

A `--ruleset` run writes nothing. A `--draft` run writes one row to `ref.fixture_runs` in its own short transaction,
whether it passed or not, because the latest run is the one the release gate reads. The row holds the snapshot's
digest, `passed`, `rule_fixtures_ran` and the summary. A draft that does not exist, or one that is already released
(frozen), exits 2 and records nothing.

It reports each item, per language panel for labels, as one of:
- `matched`: an evaluator ran and its outcome equals the expected outcome, including the reason code for a withheld
  fixture and the rule keys of the expected findings;
- `differed`: an evaluator ran and its outcome is not the expected one;
- `withheld`, with a reason:
  - `evaluator_missing`: no evaluator for the shape yet;
  - `engine_unavailable`: labels need extraction and the engine;
  - `no_fixtures`: a member has none;
  - `fixture_invalid`;
  - `evaluator_error:<type>`.
  - `fixture_reason_missing`: a fixture that expects `withheld` names no `expected.reason`.

A runner-level withhold never counts as a match, even for a fixture that expects `withheld`. A fixture that expects
`withheld` must name its `reason` and matches only that reason; a rule that does not apply (`not_applicable`) never
matches it, so a wrong applicability condition cannot pass the release gate (audit finding 3, founder decision on #38,
8 Dec 2026). Fixtures confirmed without a reason show as `fixture_reason_missing` and need a reason before release. The run passes (exit 0)
only when every item matched and at least one rule fixture was evaluated. Exit 1 means something differed or was
withheld. Exit 2 means an unknown ruleset or draft, a released draft, or missing configuration. With `--format json`, stdout carries the report
alone (logs go to stderr). The report holds `ruleset_version`, `passed`, a summary per kind and every result with
expected and actual.

Evaluators register in `nutrivo_worker.fixtures_runner.EVALUATORS` by shape, and the label path in `LABEL_EVALUATOR`.
T-403 registers mandatory_particular and prescribed_wording, and T-502 registers character_height, threshold and
additive_condition (§The engine), and T-227 registers claim_judgement on recorded cassettes (#209 Q4; a fixture with no
cassette stays `evaluator_missing`). Every label is still withheld; `LABEL_EVALUATOR` is unset, so from the 30th golden label no run passes until it is. The golden
expected-results file format stays OPEN until then; meanwhile a golden JSON file with a `panels` list is reported per
panel.
