# 12 · Content operations

The product can only be as right as its ruleset. The design files rank a regulatory content owner as the first hire;
until that person exists, this is the operating model. It is the method the design already publishes: machine
extraction plus acceptance by a person, with thresholds and prescribed terms extracted twice (D-10).

## Roles
| Role | Who | Time |
|---|---|---|
| Extraction engine | Claude Code, using the M2 tools | Batch runs |
| Accepting person | A founder until the content owner is hired | 3–5 hours a week |
| Second key | The content-verifier subagent and the K02 extraction | Every candidate |
| Independent review | A feed-law expert on contract | 3–5 days before the first paid contract, then per release with material changes |

## Weekly rhythm
Monday: source watch (J01) and the extraction batch for the week's targets. Tuesday–Wednesday: the accepting person
works the review queue in /admin. Thursday: fixtures drafted for what was accepted (`nutrivo fixtures draft`, the
`fixtures` step of content-staging on staging), then confirmed or rejected one by one by the accepting person in
/admin/rules (docs/05 §Proposed and confirmed, #360). Friday: `nutrivo fixtures run --draft <id>`, and release if every
confirmed fixture passes; the coverage page updates itself.

Source watch (J01, T-207):
- `nutrivo sources watch --out watch.json` asks CELLAR, for each act in content/sources.yaml, which documents
  amend, are based on, correct or cite it. It looks back 14 days by default. It also lists consolidated versions
  dated after the run date.
- The document kind (proposal, preparatory, legal act, corrigendum, other) comes from the CELEX id.
- The model (`triage.v1`) only ranks the items high, medium or low and summarises their titles.
- A summary that gives a date is withheld (BE-37). For a document that is not a legal act, any year that is not
  part of an act number counts as a date, and so does wording such as a deadline or "next year". A summary that
  calls such a document law is withheld too, and so is an abstention or a model failure. Withheld items rank just below high, never with the low ones.
- The person reads the report and records what matters with
  `nutrivo horizon record --report watch.json --celex <id> --stage <stage> [--expected-date] [--effective-from]`.
  An effective date is refused unless the stage is adopted, published or in force. A document that is not a legal
  act is never recorded at a law stage; its kind is worked out again from the CELEX id. Recording the same item and
  stage again with other values is refused (`conflicts_with_existing`) rather than ignored.
- Items already in ref.horizon_items are skipped on the next run.

## Accepting a rule: the checklist
- The excerpt shown is from the stored official text (the sha256 matches `ref.sources`).
- Both extractions agree, or the accepting person resolved the difference against the text.
- Parameters and units are exactly what the text says; the article reference is exact to the paragraph.
- Applicability (species, product class, life stage, market) matches the text, no wider and no narrower.
- Term links (D-31): every term key the rule names is an accepted register entry for what the text requires, with an
  accepted entry in each language of the nodes it holds on. The choice of `scope` and `match` follows the text.
- Dates: effective_from and any sell-through period are set where the act gives them.
- Fixtures for passed, failed and withheld are confirmed (a proposed one counts for nothing), and pass.

## Coverage honesty
A node × domain becomes `complete` only when every rule the domain needs at launch scope is accepted and tested.
Otherwise it stays `partial` or `not_encoded` with a gap that says plainly what is missing. The public page shows
exactly this table, nothing more.

## Never
- Fetch, store or quote FEDIAF or AAFCO texts (copyrighted). If a rule needs them, record a gap.
- Translate a prescribed term. Every language's term comes from that language's official version of the act.
- Use secondary sources (blogs, consultants' summaries, competitor sites) as a rule source.
- Let anything reach `ref.rule_versions` with status accepted without a person's click.

## Launch scope (D-01)
EU core plus the language layers for Sweden, Denmark, Finland and Germany. Domains: mandatory particulars;
composition and additives (the additive register); prescribed wording and general claims; language; net-quantity
figure height; registration and establishment obligations for the four launch nodes (researched, dated, sourced).
D-43 (7 Dec 2026) adds NO and CH to the EU region and the UK as its own region with the nodes UK-GB and UK-NI (NO, then UK, then CH), from their official sources (legislation.gov.uk, Lovdata,
Fedlex) by the same method, with term layers in nb, fr and it. Each node is released once its rules are accepted.
D-48 (21 Dec 2026): UK-GB is one node whose rules cite the England, Wales and Scotland instruments, withheld with a gap
where they differ; the legislation.gov.uk fetcher identifies as `Nutrivo-source-fetcher/1 (+https://nutrivo.ai;
mailto:sources@nutrivo.ai)`; UK-NI waits for counsel (T-1147); the GB additive source is the FSA register (docs/14).
D-49 (21 Dec 2026): Norway and Switzerland are legal regions `NO` and `CH` with markets `NO-NO` (nb) and `CH-CH` (de, fr, it);
EU rules are never evaluated for their panels, and each reads its own additive and feed-material registers (T-1149, T-1150).

## Fetching the official texts (T-201)
`nutrivo sources fetch` (worker) reads `content/sources.yaml`, finds each act's latest consolidated version dated on or
before today, and fetches it in every listed language. Consolidated versions dated later are listed in the output
but not fetched. The tool goes through CELLAR, the Publications Office repository that EUR-Lex is published from: the
EUR-Lex site answers automated clients with a bot challenge (docs/14). It sends one request every 2 seconds, retries
429, 5xx and network errors up to 4 times with backoff, and fails a challenge at once.
- **Stored exactly as served.** The XHTML body goes byte for byte to the private `sources` bucket at
  `eurlex/{celex}/{lang}/{sha256}.xhtml`, with one `ref.sources` row: kind `eurlex`, `celex` the consolidated CELEX id
  (`02009R0767-20181226`: the suffix is the consolidation date; `eurlex.consolidation_date()` reads it), language,
  url of the manifestation fetched, licence from the file, `retrieved_at`, sha256 and storage_path. An act with no
  consolidated version is stored as published under its own CELEX id, and the output says so.
- **Checked.** A body that does not read as the requested language fails as `language_mismatch` and is not stored.
- **Idempotent.** The same celex, language and sha256 as the newest row of that text gives `unchanged` and no new row.
  A body that changed gives a new row; the old one stays, so an excerpt keeps matching the text it was taken from. A
  body an older row holds, behind a newer row, is stored again as a new row, so the newest row is always what was
  served last (#720).
- **Read whole.** A chunked answer that still ends with its last-chunk line fails `chunk_framing` and is not stored
  (#720, §Importing the additive register).
- **Visible.** One JSON line per document: `stored`, `unchanged`, `fetched` (dry run) or `failed` with a reason
  (`source_blocked`, `retries_exhausted`, `not_available`, `language_mismatch`, `storage_error`, ...), then a
  summary. Any failure exits 1 and goes to Sentry with ids and the reason only.
- **Running it.** `scripts/env/run.sh dev -- uv run nutrivo sources fetch` (which also fetches the national texts,
  below) needs `DATABASE_URL`, `SUPABASE_URL` and
  `SUPABASE_SERVICE_ROLE_KEY`. `--dry-run` fetches and hashes only. `--celex` and `--lang` narrow the run.
  `--record DIR` and `--replay DIR` write and serve recorded exchanges (tests use `worker/tests/recordings/eurlex`).
  Nothing in it writes rule content or sets any status.

## Importing the additive register and the feed-material catalogue (T-202)
`nutrivo sources import additives` and `nutrivo sources import materials` (worker) take the same options as the
fetcher (`--dry-run`, `--record DIR`, `--replay DIR`, `--min-interval`) and need the same three settings. Both write
reference data only: no rule, term, coverage or status. One JSON line per pull and per entry, then a summary; a failed
pull or an answer of an unexpected shape exits 1 and **writes nothing**, so a partial register or catalogue is never
imported. Tests replay `worker/tests/recordings/register` and `worker/tests/recordings/catalogue`.
- **The register.** The EU Register of Feed Additives has no editions and no download (docs/14 §6). The importer
  pulls the JSON the portal's own screen reads (`ec.europa.eu/food/food-feed-portal/backend/api`): every register
  entry, the legislation they cite and the reference labels. Each body is stored byte for byte in the `sources`
  bucket at `register/feed-additives/{endpoint}/{sha256}.json` with a `ref.sources` row (kind `register`, url,
  `retrieved_at`, sha256, licence `eu_reuse`); the same body again is `unchanged`.
- **An answer that is not JSON (incidents #715 and #720, 23 Dec 2026).** A 200 `application/json` answer whose body
  does not parse is asked again through the same polite client, at most three times in all (`register.JSON_ATTEMPTS`,
  backoff between attempts; with the client's own retries on 429 and 5xx, at most 12 requests); each such answer is
  logged with its sha256 and what is wrong with it. If none parses, the pull fails `not_json`, and the note names the
  last answer's sha256 prefix, its size and whether it was `gzip`, `markup` (an HTML or XML page), `chunk_framing`
  (HTTP chunk-size lines inside the body), `truncated` (opens an array or object and does not close it), `undecodable`
  or `invalid`, never its text; nothing is stored or written. An HTML or consent page served as `text/html` still
  fails `unexpected_content_type`. The cause on #715 and #720 was our reader, not the portal: T-1135 (21 Dec) made
  `sources/http.py` read an uncapped body with `read(-1)`, which CPython 3.12 (the GitHub runner's 3.12.3) answers
  on a chunked reply with the first chunk and then the raw stream, chunk framing included. Every uncapped source
  answer over one chunk was corrupted on the runner: the three register pulls (break at a multiple of 8,192 bytes) and
  the EUR-Lex texts of `sources fetch`, which the 23 Dec content-staging runs stored as new rows (`stored: 45`, a
  different sha256 for every text in each run). A cloud session's proxy de-chunks and CPython 3.13 reads `-1` as
  "all", so neither showed it. Fixed in #720: an uncapped body is read with `read()` (the documented whole-body read on
  every version), a capped one with one positive `read(cap + 1)`; `test_content_incident_720.py` sends the recorded
  answers through `UrllibTransport` with real chunked framing. Two guards fail closed on a body that still ends with
  the last-chunk line (`\r\n0\r\n\r\n`, which no decoded XHTML or JSON answer does): every source fetch
  (`PoliteClient`) refuses a chunked answer read that way (`chunk_framing`, nothing stored), and a stored body that
  carries it, read back from Storage (whose reads do not pass that guard), is refused by name before any model call:
  extract, terms, detectors and terms-evidence fail it `source_chunk_framed` in `extract.check_body`, and the
  reviewer hint sheet marks each quote `not_checked` with reason `source_chunk_framed` and no `checked_against`.
- **Recovery from #720, insert-only.** A EUR-Lex text is `unchanged` only when the **newest** row for its celex and
  language holds the same sha256; bytes an older row holds, behind a newer row, are stored again as a new row (the
  object under that sha256 is already in the bucket). Readers take the newest row per celex and language, so after
  the fix one `steps: fetch` run makes the true text the newest again; the 90 rows that runs 51299138571 and
  51361717490 stored on 23 Dec stay as history, are never read as current, and are refused if read by id. Founder
  steps, on `main` with the fix: (1) content-staging `steps: fetch`: every text `stored`, each with the sha256 run
  50599576422 (20 Dec) reported for that act and language (same consolidations); any other sha256 means stop;
  (2) `steps: fetch` again: every text `unchanged`; (3) then `steps: all`. The list of rows is on #720.
- **What becomes a row of `ref.feed_additives`.** Only an entry the register lets us write without guessing: its
  identification number is present and on no other entry (compared without spaces, dots or case: the register
  prints `4d3` and `4d 3`, `E 160a` and `E 160 a`), no authorisation has a deletion date, no linked act withdraws,
  repeals, denies or suspends it (a link type the importer does not know also skips the entry), every authorisation
  ends on the same date (a null expiry would read as unlimited for a species whose authorisation has ended), and the
  functional group is one the register labels. Every other entry is reported `skipped` with its reason
  (`no_identification_number`, `ambiguous_identification_number`, `deleted`, `withdrawn`, `unknown_legislation_type`,
  `unknown_legislation`, `differing_expiry`, `unknown_functional_group`, `no_name`) and stays in the stored pull.
  A row holds the name and functional group as served, each authorisation's species string unsplit, the "Primary"
  act's title as `authorising_act`, the expiry all its authorisations share, and `source_id` of the entries pull. **`max_content`, `conditions` and `category` are never written**: the register does not serve the
  first two (they are in each authorising act). A row an earlier import wrote that the current pull does not support
  is reported `stale` and left in place. On 23 Oct 2026: 2,026 entries, 1,028 rows.
- **The GB register (T-1136, D-48).** `nutrivo sources import gb-additives` pulls the FSA and FSS register in one answer
  (docs/14), stores it at `register/gb-feed-additives/authorisations/{sha256}.json` (licence `ogl`, with publisher and
  notice) and writes `ref.feed_additives` rows under `UK-GB`. The two imports never touch, or report as stale, each
  other's rows. It has one entry per authorisation, so entries sharing a number become one row only when every entry with
  it, whatever its status, names the same substance, functional group and spelling; otherwise all are
  `ambiguous_identification_number` (a formula line holds only the number, so it may mean a revoked product). An entry counts
  only with status "Authorised" or "Authorised - Article 10" in England, Scotland and Wales alike. Others are skipped:
  `revoked`, `subject_to_review`, `urgent_authorisation`, `unknown_status`, `nations_differ`, `transitional_measures`,
  `not_yet_in_force`, `no_identification_number`, `no_name`. An answer as long as the limit asked for is refused (it may
  be cut short). The register gives no expiry date, so a row the newest pull no longer supports is reported `stale`
  **and loses its species**: a revoked additive is withheld, never left authorised. On 2 Jan 2027: 1,633 entries, 775
  importable. A person runs it, and re-runs it to see a revocation; content-staging does not yet. **First import:** only
  after the contract migration (T-1155), which ships in a later release than the code. Until then the database holds
  the EU register only and the command fails before any request, because the previous worker looks a number up in every
  register (docs/18). The contract step makes (jurisdiction, id) the key.
- **Accepted additive rules whose register rows changed (T-216, #426 Q4).** After every additive import that writes
  (never on a dry run or a failed pull), the command prints one line per accepted additive rule whose register rows
  this pull changed (`"report": "accepted_additive_rules_register_changed"`: rule key, version, and each row's id
  with `added`, `changed` or `stale`), then a closing line with `status` `done`, the number of accepted additive
  rules and how many had changed rows. `ref.feed_additives` is read before and after the import, every column the
  import writes, so a row moved to the new pull counts as `changed`. A rule's rows are those whose species strings,
  before or after the pull, include a string its latest accepted version lists in `species_wordings.dog` or `.cat`.
  The report is read only (worker/src/nutrivo_worker/sources/register_review.py): no rule version, candidate or
  decision is written. A person re-runs extraction for a new rule version where a listed row needs it; marking an
  accepted version for review automatically comes later (founder decision on #426). If the report cannot be read,
  the closing line has `status` `failed` and a reason, the error goes to Sentry, and the command exits 1. The import
  itself has committed by then.
- **The catalogue.** The latest consolidated text of Regulation (EU) No 68/2013 dated on or before today, fetched and
  stored in every launch language exactly as `nutrivo sources fetch` does. Without a consolidated version the import
  fails (`no_consolidation`): it never falls back to the 2013 act, whose annex the amendments replaced. Annex Part C
  is read from each language: `names` holds each language's name from its own text and leaves a language out where
  that text has no readable entry (reported `language_missing`). A row with a name but no readable number is
  reported `unreadable_number`, never matched by position: in 02013R0068-20220724 the Danish 5.41.1 is printed with
  `(` in its number cell, so its Danish name is withheld. Footnote references and the consolidation markers (`►M1`,
  `◄`) are dropped by their markup; `description` and `compulsory_declarations` (one item per printed line) come from
  the English text, null where the English text has no such entry, and `source_id` is the English text's row.
- **The catalogue is the EU's (T-1148, D-48).** `materials` writes, and reports as stale, rows under `EU` only. Great
  Britain keeps its own version of 68/2013 under the same numbers (`eur/2013/68`, docs/14), which nothing imports yet:
  until the contract step, in a later release than the code, the database holds the EU catalogue only. Until a
  market's own catalogue is imported, no feed material is known there, so its additive rules are withheld.
- **Open (issue #32, needs-human).** Holding the register per authorisation with a status, removing stale rows,
  per-language provenance for `ref.feed_materials`, and where maximum contents and conditions come from.

## Extracting candidates (K01/K02, T-203)
`nutrivo content extract` (worker) takes each target in `content/candidates/eu-core.yaml` and its latest stored text in
every language (`ref.sources`, from T-201). It extracts the target twice and writes one `ref.rule_candidates` row per
target × source. It never writes a rule.
- **Latest text.** Per language, the newest consolidated version stored is used. The act as published is used only
  when no consolidated version is stored.
- **Sources.** The target's act is the first act its `candidate_source` names, and it must be listed in
  `content/sources.yaml`. A row is used only when it is kind `eurlex` with a sha256 and a storage path, names neither
  FEDIAF nor AAFCO, and its body read back from the `sources` bucket has that sha256. Anything else fails with a
  reason (`source_refused`, `source_kind_refused`, `source_not_stored`, `source_act_mismatch`,
  `source_hash_mismatch`) before any model is called.
- **Units.** The body is split into articles and annexes on the headings every language version shares
  (`title-article-norm`, `title-annex-1`). An annex takes its Roman label whichever numerals the language version
  prints (the Swedish 01976L0211-20190726 prints `BILAGA 1`), and an act's only annex, printed without a number, is
  `Annex`. The model sees only the units the target names (for example `Art. 15` and `Annex I`), never the whole act
  and never anything from memory. A target names that unnumbered annex as `Annex` with no numeral after it
  (`Reg. 68/2013, Annex Part C`), at the start of the units or after a comma, semicolon, colon, `with`, `and` or
  `in`. After any other word (`the Annex to …`, `the relevant Annex`), numbered or lettered otherwise (`Annex 1`,
  `Annex No 1`, `Annex (1)`, `Annex A`) or in a parenthesised aside it names no unit. A target or term group is
  extracted only when the stored text has every unit it names: if any is missing (for example `Annex` of an act whose
  annexes are numbered), the whole target is withheld as `units_not_in_source`, with the missing units listed, and
  no model is called.
- **First key (K01).** `extraction_primary.v7` runs on the extraction model class. v7 (incident #691) has the model
  write every printed quotation mark as a straight single quote (`'`), whichever mark is printed (§Quotation marks
  cut short, below); it keeps everything v6 added. v6 (T-231) adds a prescribed
  wording's `applicability` (below, §Conditions beside each wording). v5 (T-215) adds a threshold's
  `conditions`: each qualifier printed on it, verbatim (the case it applies to and any proviso letting another level
  apply), so a text printing several thresholds for different cases gives one candidate per case, each with its own
  case; the target's `extract` names the case. A threshold whose `conditions` are printed verifies only when one list item of the
  excerpt (split at a newline, dash, semicolon, `a)` or `(i)`) prints its `value_text` and at least one condition,
  and every other condition lies in that item or in the lead-in before the first marker (where a proviso is
  printed); an excerpt that starts at a marker has no lead-in, so its first item is never read as a proviso. So one tier's value does not verify with another tier's case, nor with its own case plus another's. An
  excerpt with none of those markers is a single item, and there the check only finds both printed in it: the
  reviewer still checks that the case is the tier's own. A threshold answer with no `conditions` is not paired at
  all; when the other key returns them, K02 reports `params.conditions` as a disagreement. **Stale candidates.** A candidate of any shape whose first
  extraction lacks a param its shape's current schema requires (a threshold from before v5 has no `conditions`) is
  stale, whatever its decision: an open, rejected or accepted one alike gets a new `needs_review` row (an accepted
  rule version is untouched; the new row only asks a person to read the text again). A schema that gains a required
  param therefore supersedes every candidate of that shape on the next run.
  The run writes a new candidate row, with `first_value.supersedes` naming the old row's id (run metadata beside
  the model's `extraction`, never compared by K02), and reports
  `supersedes:<old id>`. The old row is never edited and keeps its decision. An open one stays in the queue, where
  /admin/rules marks it Superseded, links the newer candidate and offers no Accept; `app.accept_candidate` refuses
  it with P0052 (T-221, decided on #419), so the reviewer has nothing to do with it and reviews the newer row.
  **A text stored again (#736, founder decision of 28 Dec 2026).** `ref.sources` is insert-only, so storing a text
  again (as #720 did) gives it a new row, and the next run writes fresh candidates that name no older one. An older
  candidate is therefore also superseded by any later candidate of the same rule key and the same text: the same kind,
  language and celex (the consolidated version's own id), or the same url for a national text, whichever source row it
  came from and whatever the later row's decision. Another language or another consolidated version supersedes nothing.
  A run reads a key's newest row by `created_at`.
  **A rejected candidate (founder decision of 28 Dec 2026).** Rejecting says why. *The extraction is wrong* needs a
  note; the next run then writes a new row for the key, and both keys read the note as part of the target's `extract`,
  a pointer the prompts never take a value from, so every value is still copied from the stored text. The new row is
  always `needs_review`, whatever the keys agree on, and counts its retries in `first_value.retries`. The note stays on
  the rejected row, because an accepted version carries its extractions and customers can read those. After two
  retries in a row the run reports `retries_spent`, calls no model, and /admin/rules lists the key under *Needs a
  person*: correct what the target asks for and give it a new rule key, as #737 did. *Not a rule, or the wrong
  article* is never extracted again from that stored text. A newly stored text of the act is read afresh either way,
  and so is a stale candidate rejected as a wrong extraction: its retries start again and its old note is not used.
  Rows rejected before this have no reason and are not extracted again. A retry that is itself withheld (nothing
  found, or not verbatim) writes no row and is tried again by each run, as any withheld target is; /admin/rules
  lists the key under *Waiting to be extracted again* until a newer candidate of the same text exists.
  It keeps everything v4 and v3 added. v4 (T-213) adds claim_judgement (below). v3 (incident #326) tells the
  model that printed quotation marks are characters of the value, never a straight `"` (under structured output
  that ends the string and cuts the answer short); and that each value is one unbroken run of the excerpt, list
  markers inside it kept, never stitched from separate items. It keeps v2's bands (#325): one per unit, each with
  its single printed unit and inclusive ends. The verbatim checks below are unchanged. The answer is the shape's params,
  the article reference to the paragraph and a verbatim excerpt. The excerpt must be printed in the units, up to
  whitespace. Every field the schema calls verbatim (`content/schemas.py`) must be printed inside the excerpt. Every
  number (a threshold's value, a band's heights and quantities) must be one of the numbers printed in its own
  verbatim field. Where the model's copy differs from the print only in the style of quotation marks or dashes (it
  returns `'` for `‘ ’` unreliably), the excerpt and those params are taken from the stored text (`articles.locate`),
  so the candidate holds the printed text, never the model's copy; `printed_fields` lists them and the model's own
  output stays in `app.model_calls`. If any check fails, the result is withheld as `excerpt_not_in_source` and
  nothing is written; an excerpt cut before a closing quotation mark is withheld as `excerpt_cut_at_quote` instead.
  The withheld line (`nutrivo content extract` prints one JSON result per pair) and the `extraction not verbatim` log
  carry `checks`/`fields`: the unverified field ids (`excerpt`, `excerpt.cut_at_quote`, `params.<path>`), never
  text. A character_height band has one unit and states each end as included or not
  (`from_inclusive`, `to_inclusive`, read from the wording); a line bounded in two units is extracted as one band per
  unit (#325, prompts v2). This
  is also what keeps a term from being translated. The comparison operator is worded differently in every language,
  so it is not checked here: the second key compares it, and thresholds always go to a person. When the
  model abstains, the result is withheld as `not_found`.
- **Second key (K02).** `extraction_secondary.v7` runs on the judgement model class with its own prompt and the same
  inputs. It never sees the first answer. `agree` is computed field by field: `found`, the article reference and
  every param, with case, whitespace and list order ignored. Excerpts are not compared. The second key's answer gets
  the same printed-text recovery as the first (quotation-mark and dash style only) before it is checked and compared. The per-field map is in
  `second_value.fields`. A prescribed wording's `applicability` is compared per wording (T-231).
- **Conditions beside each wording (T-231, staging QA 17 Dec 2026).** A `prescribed_wording` answer carries
  `applicability`: one entry for each value of `wordings` and `alternatives`, with the conditions the text prints
  beside it, each copied: `species` (the words limiting the animals it may be used for, such as "for pets other than
  cats and dogs"), `feed_types` (the words limiting the type of feed, such as "for ‘complementary feed’") and
  `replaces` (each prescribed designation it stands for or replaces, unquoted). Every copied value must be printed
  inside the excerpt, and every wording and alternative must have exactly one entry naming it, or the answer is
  withheld `excerpt_not_in_source` like any other unverified one. K02 keys the entries by wording, so a difference in
  any one of them is its own disagreement, `params.applicability.[<wording>].species` (or `.feed_types`,
  `.replaces`), and a wording only one key gives conditions for is one too. A candidate from before v6 has no
  `applicability` and is superseded by a new row on the next run (§Stale candidates); content-staging re-extracts.
- **Quotation marks cut short (incident #691, 21 Dec 2026).** German (and Czech, Slovak, Polish, Hungarian, …) prints
  „…“, closing with U+201C, the mark English opens with. Reproduced on dev with live calls on the stored German 767/2009
  text: the model typed a straight `"` for the closing `“`, which ends the JSON string, so the excerpt stopped at the
  opening mark (`die Futtermittelart: „Einzelfuttermittel`) and the rest of the answer was lost or improvised
  (`"params": null`, or JSON that does not parse). v3's instruction to copy each mark as printed did not stop it. Such a
  copy is a prefix of the print, so it passed `contains` and was stored (TYPE_OF_FEED, COMPOSITION,
  MINIMUM_STORAGE_LIFE, ADDITIVES_DECLARATION de). Two changes, the verbatim checks unchanged: prompts v7 (and
  `term_extraction_*.v3`) ask for every printed mark as `'`, which `articles.locate` already maps back to the print, so
  the candidate still holds the printed „…“; and `articles.cut_at_quote` flags an excerpt whose located passage holds an
  odd number of quotation marks (an apostrophe between letters is not one) and stops, on the same line, right before a
  printed quotation mark. That excerpt is unverified (`excerpt.cut_at_quote`) and a first key is withheld
  `excerpt_cut_at_quote`; a second key's is `second.unverified`. A dev run with v7 still cut one second-key answer,
  which this check withholds. A candidate already stored from a cut answer (its first or second excerpt cut before a
  closing mark, or found with `params` null by a K01/K02 prompt before v7) is stale (§Stale candidates): the next run
  writes a new row with `first_value.supersedes`, whatever the old row's decision, and never reports it `unchanged`; the
  old row is never edited. Only a candidate whose excerpt holds a quotation mark has its stored body read for this
  before the `unchanged` check. Content-staging re-extracts, a founder's run. Incident #701 (22 Dec 2026) applies the
  same fix to the other prompts that quote a source excerpt: `additive_extraction_*.v3` (an additive candidate found
  with `params` null by a v1 or v2 prompt, or with a cut excerpt, is stale and superseded the same way) and
  `detector_extraction_*.v2` (§Detectors below). `classification.v1` quotes label text, not a source excerpt, and is
  not changed here.
- **Contradictions (T-231).** A key's answer whose wording excludes the species or feed type it is filed under is
  withheld from acceptance with the reason stored beside it (`content/contradictions.py`): `contradictions` lists
  `{field, wording, filed_under, reason}`, the field joins `unverified_fields` and `verified` is false, so
  `app.accept_candidate` refuses that key's extraction. Unlike an unverbatim answer the candidate is still written
  (it supersedes a stale row and the reviewer sees why), goes to `needs_review`, and the run's JSON line lists
  `contradictions` as `<key>:<reason>:<field>`. The other key's answer, when it has none, stays acceptable. The
  check only ever withholds; it never decides that a wording applies. A first value of `prescribed_wording` or
  `additive_condition` stored before this check (no `contradictions` key, e.g. an additive candidate from
  `additive_extraction_*.v1`) is stale, so the next run supersedes it with a new row (§Stale candidates) whatever its
  decision, and the reviewer reviews that row. An answer that is both unverbatim and contradicted is withheld as not
  verbatim and writes nothing. A stored contradiction is logged `extraction contradicted` with its reason codes.
  Reasons:
  - prescribed_wording: `conditional_wording_filed_as_prescribed` (a value of `wordings` printed with a species or
    feed-type limit, or standing for another designation: it is an alternative), `alternative_replaces_nothing` (an
    alternative that stands for no designation) and `replaces_unknown_designation` (it stands for one the answer does
    not prescribe).
  - additive_condition, per `species_wordings` key: `excludes_species` (a part of the register string names the
    animal, or pets as a category ("pets", "pet animals"; not "pet birds"), after "except", "other than", "excluding", "apart from" or "with the exception of"),
    `species_not_named` (no `;`-separated part names the animal or opens with every species: "All animal species",
    "All animals", "All species or categories of animals"; "All avian species" does not) and `species_not_checkable`
    (a source language other than `en`; the target runs on `en` only, Q3). These words are English matching on the
    register's own strings, used only to withhold. Prompts `additive_extraction_*.v2` ask both keys to list a string
    under an animal only when it names that animal or all species and no exception names it.
- **Raw HTML (T-231).** The register serves some strings with markup (`All animal species <b>with the exception
  of</b> …`, a trailing `<br>&nbsp;`). The snapshot the keys read, the strings a candidate pins (old pins included)
  and every string of a model's answer are stored without it: tags removed, a line-break tag as one space, character
  references as their characters, whitespace left at either end trimmed, the text otherwise as served
  (`nutrivo_worker.markup.strip_markup`). The engine's `authorised_for_species` and the register review after each
  import compare the register's served strings the same way, so an accepted wording still matches its row.
- **Decision.** A candidate stays `pending`. It becomes `needs_review` when the keys disagree, when the second key is
  not verbatim, and always for `threshold`, `prescribed_wording` and `claim_judgement`. Nothing here sets `accepted`, writes
  `decided_by`, or touches `ref.rules`, `ref.rule_versions` or a ruleset. Acceptance is a person's click (K03, T-204).
  Until the second key has run, the candidate has `agree` null. The accept RPC must refuse such a candidate.
- **claim_judgement (T-213).** Both keys extract only what the act prints, from each stored language version:
  `question`, the provision's own sentence a claim is judged against, which must lie inside the excerpt; and
  `criteria`, each condition, prohibition and exception printed in the units the target names, one per value. A target
  may name two articles (EU.767.CLAIMS_GENERAL: Art. 11(1) and 13(3)(a)) that no one continuous excerpt spans, so
  each criterion is checked against the named units instead (`schemas.IN_UNITS`), still verbatim. Units are whole
  articles: a criterion copied from another paragraph of a named article (say Art. 13(3)(b)) also verifies, so the
  person reviewing checks that each criterion belongs to the paragraphs named. At least one criterion is required.
  The schema has no labelled `examples` and no `min_confidence`: the act prints neither and the model never supplies
  them. T-213 is scoped to `question` and `criteria` (founder decision on #417, 1 Dec 2026). **T-217** (founder
  decision on #427, 7 Dec 2026, option (a)): the accepting person enters the labelled `examples`, each with the
  language it is printed in, and `min_confidence` in /admin/rules; `app.accept_candidate` takes them as `p_judgement`,
  requires them for a claim_judgement rule, refuses them for any other shape, and refuses an extraction that already
  holds either. /admin prefills `min_confidence` with **0.80**, the founder-set default, which the person can change
  per rule. The examples are kept apart from the evaluation sets in `worker/evals/claims/`, so the harness score stays
  honest. A version without both (accepted before T-217) is refused (`RuleSpecInvalid`): the harness exits 2, and in a
  check the rule is withheld `claim_not_evaluated`, never Clear, with no model call (params that are present but
  malformed are a fault: withheld `evaluator_error`, reported to Sentry). A panel language
  with no example of its own is withheld `claim_not_evaluated` (and fails the harness with `no_examples`). With both, the
  rule is still withheld `claim_not_evaluated` until a harness threshold record exists (#209 Q1). Every claim candidate goes to `needs_review`.
- **Additive rules (T-212).** An `additive_condition` target is extracted from its act's named units like any other,
  with its own prompts (`additive_extraction_primary.v3`, `additive_extraction_secondary.v3` since incident #701,
  every printed quotation mark written as `'`; v2 from T-231; v1 before) and a second data block:
  the distinct species strings of the `ref.feed_additives` rows written from the newest stored register pull (rows
  only an older pull wrote are left out). `check` and the article come from the act; `species_wordings.dog` and
  `.cat` are register strings, and each must equal one of that snapshot's strings exactly, unsplit, or the
  extraction is withheld `species_not_in_register`. `additives` is never extracted (absent: every additive of the formula),
  nor is `max_content`, which the register does not serve: `within_max_content` stays withheld `data_missing`
  (docs/05). The candidate pins the pull as `first_value.register` (source_id, sha256 and every species string the
  first key read) and always goes to `needs_review`. With no register imported the target is withheld
  `register_not_imported` and no model is called. A second key resumed after a failure reads the pinned strings,
  never a newer import, so both keys always read one pull and the candidate can still complete; a first value without
  them (never written by this code) is withheld `register_not_pinned` and stays for a person to reject in K03.
  `check` is a choice among the evaluator's checks, not a printed value: only the excerpt is checked against the act,
  so the reviewer confirms `check` against the excerpt; the second key's comparison shows where the keys differ on it.
  The candidate's source is the act's stored EUR-Lex text, so `app.accept_candidate` takes it as it takes any other.
  Known limitation: the snapshot is the register source with the latest `created_at` that still has rows. A re-import
  byte-identical to an earlier pull reuses that earlier `ref.sources` row (and its older `created_at`) and moves the
  rows it supports back to it, while rows only a later pull wrote stay on that later pull as `stale`. The snapshot is
  then the later pull with only its stale rows: fewer strings and the wrong pull pinned, so more additives withheld,
  never a false Clear. Choosing the pull of the last import needs that import recorded (a migration): a follow-up.
  `EU.1831.ADDITIVE_AUTHORISED` names Art. 3(1)(a) and (b) of Reg. (EC) No 1831/2003 (T-216; founder decision on
  #426, 7 Dec 2026). Point (c) is left out, because pet-food labelling of additives is covered by Reg. 767/2009 under
  other rule keys. The unit cut from the stored text is `Art. 3`, and the target's `extract` points both keys at
  points (a) and (b) only. The reviewer confirms that `article_ref` and the excerpt fall within those points.
  The founder's other answers on #426:
  - **Species (Q2).** `species_wordings` has the keys `dog` and `cat` only. Any other species is withheld
    `data_missing`, never Clear.
  - **Language (Q3).** The target runs on the `en` source only (`languages: [en]` in the targets file), because the
    register's species strings are English. If a run's `--lang` leaves out English, the target is skipped
    `language_not_in_run`. Claims and terms stay per language.
  - **Re-import (Q4).** A new register pull does not refresh a candidate or an accepted version. A person re-runs
    extraction for a new rule version, guided by the report after each import (§Importing the additive register).
  - **Other checks (Q5).** `within_max_content` and `declaration_required` come later. Until a source for maximum
    contents is stored, `within_max_content` stays withheld `data_missing`.
- **Reviewer fixtures.** They are drafted after acceptance by `nutrivo fixtures draft` (docs/05 §Proposed and confirmed).
- **Idempotent.** There is one candidate per (source_id, rule key), under an advisory lock.
  - A candidate with both values gives `unchanged`, with no model call.
  - The first value is stored before the second key runs. A failed second key (for example `model_unavailable`) is
    therefore resumed by the next run, which gives `updated`.
  - A decided candidate is never touched.
- **Visible.** The run prints one JSON line per target × source, then a summary. The states are `stored`,
  `updated`, `unchanged`, `extracted` (dry run), `skipped`, `withheld` and `failed`, each with a reason where there
  is one. Any `failed` exits 1 and goes to Sentry with ids and the reason only.
- **Traced.** Each target × source is one Langfuse trace, `content:extract:<rule_key>:<source_id>`, with an id derived
  from that name so reruns join it. Each model call is one generation in that trace and one `app.model_calls` row
  (docs/07). The first and second values also carry the prompt version, model id, input hash and source sha256.
- **Running it.** Use `scripts/env/run.sh dev -- uv run nutrivo content extract`. It needs `DATABASE_URL`,
  `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` and model configuration. `--target KEY` and `--lang xx` narrow the run.
  `--dry-run` extracts and compares, but writes nothing to the database. Langfuse still traces the calls.

## Extracting candidate terms (K01/K02 for terms)
D-31 links a rule to term keys, and a key counts only through an accepted `ref.term_entries` row in each node
language (P0048). `nutrivo content terms` (worker) writes those rows as candidates for `/admin/terms`, from each
language's own stored text (BE-11). It never accepts, rejects or updates an entry.
- **Targets.** `content/candidates/eu-core-terms.yaml` lists groups: a kind (`prescribed_designation`, `heading`,
  `analytical_constituent`, ...), the act and units (`candidate_source`, resolved like a rule target), and per term a
  key and `find`, an English pointer to which printed term is meant. The pointers were written from the stored English
  text; they are never values.
- **Sources and units.** As for rules: a stored `eurlex` text of the group's act whose body matches its sha256, cut to
  the units the group names. Anything else fails before any model is called. Term units are read as rendered
  (`articles.split_units(rendered=True)`, T-232): a line break in the HTML source inside a paragraph is a space, and
  the EUR-Lex consolidation markers (`▼B`, `▼M3`, `►M4 … ◄`) are dropped as the publisher's notes, not words of the
  act. Read line by line, Annex II point 5 printed ‘crude fat’ over three lines (‘ / ►M4 / crude fat ◄ ’) and no term
  in it could be verified. The stored body and its sha256 are untouched; rule and detector extraction keep the
  line-by-line reading.
- **Links (T-232).** A term may name the key it `replaces` (another key of the file), and a group the `condition`
  that limits its terms and `own_language: true` when its unit lists expressions for several languages (Annex II
  point 3(b) prints every listed language's pet-food expression in every version). Both keys then also return,
  verbatim, the replaced term, the printed condition and the words naming the language; each must be printed as
  whole words on the whole printed line(s) of the unit that the excerpt locating the term runs over (T-318: the
  prompts ask for the shortest excerpt, which often stops before the condition or the replaced term at the other end
  of the act's one-line point 5 or 3(b); a word printed only on another line or unit still does not count), the
  language words right beside the term (only whitespace, quotation marks or a colon between, so on a line naming
  many languages the term ties only to its own language's words), and the two keys must read the same, or the term
  is withheld (`link_not_printed`, `keys_disagree_on_link`). The link is the targets file's; the printed words are its evidence
  and are reported with each `stored` result for the reviewer. `ref.term_entries` has no column for them, so the
  register row holds the term only, and a person links the key to a rule (D-31, `detect.term_keys`,
  `alternative_term_keys`) with the rule's applicability. Which expression is the text's own language's in an
  `own_language` group rests on the two keys and the reviewer: the code checks that the language words are printed
  beside the term, not which language they name. da, de and sv print no own-language expression in point 3(b), so
  their `pet_food` stays `not_found`: a coverage gap a founder opens through K04/K05, never the worker.
- **Two keys.** `term_extraction_primary.v3` (extraction class) and `term_extraction_secondary.v3` (judgement class,
  its own prompt, never the first answer) each return, per term key, the printed term, its article reference and an
  excerpt. A candidate entry is written only when both found it, each key's term is printed as whole words (up to
  whitespace) on one printed line of the units ('Crude fibre' is not printed in 'Crude fibres'), the two are the same string, and at least one excerpt locates it there. The excerpt is a
  locator matched within one unit up to the style of quotation marks and dashes (`articles.locate`): models return `'` for `‘ ’` or
  `„ “` unreliably, and the Swedish primary key truncated excerpts at `”`. The term itself is never matched loosely,
  and only the printed term is stored. A trailing ellipsis (‘best before …’, the act's placeholder for the date) is
  dropped. Otherwise the term is withheld (`not_found`, `first_missing` or `second_missing` when that key returned
  no term for it (T-318), `keys_disagree` with both strings shown,
  `excerpt_cut_at_quote` when either key's excerpt stops before the closing mark of a quotation it opened (#691,
  §Quotation marks cut short), `excerpt_not_in_source`, `second_not_verbatim`, `units_not_in_source`, and for a
  linked term `link_not_printed`, `keys_disagree_on_link`). A withheld result, and its `term withheld` log line, carry
  `checks`: each key's failed checks as ids (`first:excerpt_not_located`, `second:term_not_printed`,
  `…:article_ref_missing`, `…:excerpt_cut_at_quote`, `…:link_not_printed`, `…:not_found`), never text, so
  the next case is diagnosed from the job log. v3 (#691) asks for every printed quotation mark as `'` and drops v2's
  permission to write `"`, which cut the German point 5 excerpts at „Rohprotein; v2 (T-232) adds the link fields; v1
  read the same terms without them.
- **What a row holds.** `term_key`, `language`, `term`, `kind`, `article_ref` (the first key's), `source_id`; status
  `candidate` and `ruleset_version` null. The model calls are in `app.model_calls` and one Langfuse trace per group ×
  source (`content:terms:<group>:<source_id>`).
- **Its evidence (T-317).** In the same transaction, `ref.term_evidence` keeps the passage that located the term: the
  first key's located passage, else the second's, as printed (the act's quotation marks and dashes, whitespace
  collapsed; for a linked term the excerpt's whole printed line(s), one per line, T-318), its unit, the targets file's link and, for a linked term, the printed replaced term, condition and
  language words both keys read. Staff only, insert-only, review-only: no verdict path reads it. The database refuses
  evidence that is not from the entry's own source or does not print the term and each link word.
- **Re-reading withheld terms (T-318).** A term withheld under an earlier check is read again by the next
  content-staging run with steps `terms` (same stored source: withheld keys are re-read, stored keys stay
  `unchanged`), then `terms-evidence` for any candidate still without evidence. If the four German point 5 terms
  were still withheld after that (content-staging run 50801532846): the cause was the cut excerpt of incident #691,
  fixed by the v3 term prompts and `excerpt_cut_at_quote`; the next content-staging run with steps `terms` re-reads
  them.
- **Backfill (T-317).** `scripts/env/run.sh dev -- uv run nutrivo content terms-evidence [--dry-run]` locates every
  candidate with no evidence (written before T-317) again, with no model: in its own stored source, which must pass
  the same source and sha256 checks, in the units of its term group, read as rendered, the term printed as whole words
  on one printed line (T-232's rules). For a term with no link that line is the passage. With no model the printed
  condition and language words of a linked term are not known, so they stay empty, and its passage is the whole unit
  holding the located line (every printed line of it, line breaks kept), so the reviewer sees with their own eyes
  whether the condition is printed (founders' answer on #671). Its card says "Condition printed: not recorded (located
  without a model); check it in the passage above", and the gate stays on located evidence only. The replaced term is
  the replaced key's own entry from the same source, kept only if that passage prints it; a line also printing it is
  the one located. It writes
  evidence rows only, never a term, a status or a decision, and reports each candidate it cannot locate as
  `not_located` with its reason (`no_term_group`, `source_not_stored`, `source_language_differs`, a source refusal,
  `units_not_in_source`, `not_printed`); a changed body fails the run (`source_hash_mismatch`). `app.decide_term`
  accepts a term only with located evidence (P0058), so an unlocated candidate can only be rejected and extracted
  again. A rejected entry is not proposed again from the same text, so that needs a newly stored text of the act.
- **Idempotent.** An entry already read from the same source, in any status, is `unchanged`; a group whose entries
  all exist calls no model; a rejected entry is not proposed again from the same text. A new consolidated text gives
  new candidates.
- **Running it.** `scripts/env/run.sh dev -- uv run nutrivo content terms --node <node>`, with the settings
  `content extract` needs. `--node` is required (T-1154): every candidate is written for that one node, and an
  entry serves only panels of that node's own tree; `nutrivo content detectors` takes `--node` the same way. `--group`, `--lang` and `--dry-run` narrow it. On 14 Nov 2026 against the local stack: 19 terms × 5
  languages, 95 stored, 60 model calls, about 2 minutes.
- **The reviewer checks** the term against the stored text in its language. The Finnish 767/2009 prints `juottorehu`
  for both milk replacer designations, so two keys carry the same Finnish string.
- **Particulars with no term (T-214).** The stored 767/2009 (02009R0767-20181226) quotes no wording for Art. 15(b)
  operator name and address, 15(c) establishment approval number, 15(d) batch or lot reference number or 15(e) net
  quantity: it describes them. So `eu-core-terms.yaml` has no group for them, and none may be added from label
  convention (a 'Lot' or 'Net weight' prefix is not in the act). Linking a key that is not prescribed wording would
  fail a correct label, because `mandatory_particular` fails a panel that prints none of its terms. Art. 17(1)(c), the
  producer's particulars, links no term either; it is a rule key of its own (EU.767.PRODUCER_IDENTIFICATION) since #737
  split it from Art. 15(c) (EU.767.ESTABLISHMENT_APPROVAL_NUMBER; founder decision of 28 Dec 2026). The key that named
  both, EU.767.ESTABLISHMENT_NUMBER, is retired: a person rejects its open candidates. These rules
  stay withheld `data_missing` until a founder decides how they are detected (structured detectors, proposed on the
  T-214 issue; D-31 allows term entries only). `worker/tests/test_engine_t214.py` holds that.
- **Four more particulars with no term (T-226, D-47 item 3).** The same stored text quotes no wording for Art. 17(1)(a)
  and (b) (with Annex II point 4), Art. 19, Art. 17(2)(a) or Art. 14(1) in en, sv, da, fi or de
  (content/candidates/research/t226-term-groups.md, which quotes each one). So EU.767.SPECIES_AND_USE,
  PET_FOOD_CONTACT, EMPHASIS_PERCENTAGE and LANGUAGE have no group in `eu-core-terms.yaml`, and none may be added from
  label convention. Each stays withheld `data_missing`, and its node × domain partial with a gap (D-47).
- **Pet-food alternatives (T-232, staging QA 17 Dec 2026 item 3).** Annex II point 5 lets pet food use other
  expressions for crude protein, crude fat and crude ash, and point 3(b) lists expressions allowed in the designation
  of feed for pets. Before T-232 no group named Annex II, so none of the 95 staging candidates was one of them.
  `EU.767.TERMS.PET_FOOD_ANALYTICAL_ALTERNATIVES` (four keys, each `replaces` an Annex VII key) and
  `EU.767.TERMS.PET_FOOD_DESIGNATION` (`pet_food`, `own_language`) read them; the stored text gives point 3(b) an
  expression of its own only in en and fi of the five stored languages, so sv, da and de are `not_found` there.
  content/candidates/research/t232-pet-food-alternatives.md quotes the stored text and records the consolidation
  check (02009R0767-20181226 is the latest; no later consolidation or amending act in CELLAR on 18 Dec 2026).

## Running the pipeline on staging
Sessions hold only the dev identity, and staging's secrets are in the GitHub environment `staging` (docs/16), so the
pipeline runs there as the `content-staging` workflow: a founder starts it from Actions → content-staging → Run
workflow, on `main`. With `steps: all` it runs, in order, `nutrivo sources fetch`, `sources import additives` and
`materials`, `content extract` (a second pass resumes any failed second key), `content terms --node EU`,
`content terms-evidence` (T-317, no model; also run with `steps: terms`, or alone as `steps: terms-evidence`) and `fixtures draft`
(proposed fixtures for accepted versions, no model call, #360); one step can be run alone, and `dry_run` writes
nothing. `steps: fixtures-run` with `draft_id` (never part of `all`, and refused with `dry_run`) runs
`nutrivo fixtures run --draft <id>`: the draft's confirmed fixtures, recorded in `ref.fixture_runs` for the release
gate, with the JSON report kept in the artifact. The id is checked before staging's secrets load. Each command's JSON lines are kept as the run's `content-staging` artifact for
30 days, and the summaries appear on the run page. Every step is idempotent, so a rerun only adds what is missing.
Nothing in it accepts, confirms, rejects or releases: that stays a person's click in /admin. Before the first run: staging is
deployed with the migrations, and its Infisical project holds `DATABASE_URL`, `SUPABASE_URL`,
`SUPABASE_SERVICE_ROLE_KEY` and the `BEDROCK_MODEL_*` values of docs/07 (`make doctor` from the `doctor` workflow).
`worker/tests/test_content_staging_commands.py` parses every command of the workflow against the CLI, so a new required
argument fails in CI, not on staging (#735).
On the local stack on 14 Nov 2026 the whole sequence took about 11 minutes.

## National official texts (K06, D-50, T-1128)
A stored national text (legislation.gov.uk, Lovdata, Fedlex) is a `ref.sources` row of kind `national_gazette` and
backs an accepted rule, term or detector exactly as a stored `eurlex` text does. The database takes it as official
only with sha256 and storage_path set, its `publisher`, its `notice` (the attribution or notice its licence requires,
kept verbatim) and one of the licences `ogl` (OGL v3), `nlod_2_0` (NLOD 2.0) or `publv` (PublV SR 170.512.1); a
`national_gazette` row without them is refused on insert (K06.must.4). Register, authority_page, guidance and other
rows are secondary and never back anything; neither does a row whose fetch stored no file (K06.fail.1).
- A term is accepted only from the stored text in its own language: a Fedlex `de` term from the `de` version, never
  from `fr`, `it` or the EU text (K06.must.2).
- A national candidate never adds a version to, or founds, a rule held on the EU core node; a mapping to
  an EU act is confirmed in K02 and accepted from the stored EUR-Lex text (K06.must.3).
- The fetchers (T-1129, T-1135, T-1143, and T-1153 for the Norsk Lovtidend announcements, which are stored only and
  back nothing yet) write these rows. Lovdata's (T-1129) and legislation.gov.uk's (T-1135) are below.

### Lovdata (NO, T-1129)
`nutrivo sources fetch` also reads the `national` entries of `content/sources.yaml` with `channel: lovdata`: the five
forskrifter docs/14 lists, in nb. They come only from Lovdata's free public data (`api.lovdata.no/v1/publicData`),
never from the lovdata.no site: two requests a run, the `list` (the set must be listed; its `lastModified` is reported)
and the nightly set `gjeldende-sentrale-forskrifter.tar.bz2`, through the same rate-limited client with bounded
retries as EUR-Lex.
- **Stored exactly as served.** Each forskrift is the set's member `sf/sf-YYYYMMDD-NNNN.xml` (FOR-2011-04-02-360 is
  `sf/sf-20110402-0360.xml`), stored byte for byte at `national/lovdata/{id}/nb/{sha256}.html` with one `ref.sources`
  row: kind `national_gazette`, url the set's URL with the member as fragment, language `nb`, licence `nlod_2_0`,
  publisher `Stiftelsen Lovdata`, the notice from the sources file verbatim (NLOD 2.0 §5's default attribution, since
  Lovdata specifies no wording), `retrieved_at`, sha256 and storage_path. `celex` stays null; the title carries the id
  and the last change in force the member's header prints. The archive itself is never stored.
- **A dated snapshot.** The free data has no past versions. The same url, language and sha256 again is `unchanged`;
  a text that changed is a new row next to the old one, so the row's sha256 and `retrieved_at` are what a ruleset pins.
- **Checked.** A member is stored only if its header's identifier and title match the sources file and it is marked
  `lang="no"` (Lovdata's mark for Bokmål); otherwise it fails as `identifier_mismatch`, `title_mismatch` or
  `language_mismatch`. A title Lovdata changes therefore stops the fetch of that text until a person updates the file.
- **Bounded.** At most 100 MB is downloaded: a larger declared Content-Length is refused before the body is read, and
  the body is read only to 100 MB plus one byte (`too_large`, never retried). The archive is read as a stream and never
  unpacked to disk: at most 32 MB a member and 1 GB scanned (`too_large`); a truncated or corrupt set fails as
  `unreadable_archive`. The header checks cut each member at `</header>` in bytes before decoding it. Any failure of the list or
  the set fails every text of the channel, stores nothing, goes to Sentry and exits 1 (K06.fail.3).
- **Paused.** A channel with `paused` in the sources file requests nothing; each text reports `paused`, exit 0. The
  Lovdata channel stays paused until Lovdata confirms in writing that low-volume automated download of the publicData
  files is acceptable, although `api.lovdata.no/robots.txt` disallows every agent (founders on #533, 21 Dec 2026; a
  founder asks marked@lovdata.no). The written yes is recorded on #533 and in docs/14 before the line is removed;
  removing it starts the fetch in the next content-staging run.
- `--national FOR-2011-04-02-360` narrows the run to national texts (`--celex` to EUR-Lex acts; with neither, all run). Tests replay
  `worker/tests/recordings/lovdata` (its README says how the set was cut down). Norsk Lovtidend avd. I (the official
  text, docs/14 question 5) is stored by a separate fetcher, T-1153 (founders on #533, 21 Dec 2026). The NLOD 2.0 §5
  notice was accepted there.

### legislation.gov.uk (UK-GB, UK-NI; T-1135, D-48)
`nutrivo sources fetch` also fetches the `legislation_gov_uk` entry under `national:` in `content/sources.yaml`. That
entry holds the docs/14 UK-GB texts (the `eur` UK versions and the England, Wales and Scotland regulations) and the
UK-NI texts (the Windsor Framework attachment and the NI regulations). `--national eur/2009/767` narrows the run, and
`--celex` alone skips the national texts.
- **The publisher's rules** (read on 21 Dec 2026). The fetcher identifies as
  `Nutrivo-source-fetcher/1 (+https://nutrivo.ai; mailto:sources@nutrivo.ai)`, the role mailbox a founder confirmed
  on #539. It reads robots.txt at the start of every run and matches it with its `*` and `$` wildcards
  (the longest rule wins, Allow wins a tie): a disallowed URL is never requested, the Crawl-delay
  (5 s on 21 Dec) is the least gap between requests, and with no robots.txt answer nothing else is requested. It
  makes at most 1,500 requests in any 5 minutes, retries and redirects included. The fair use policy encourages
  download for re-use and points to the feeds for following updates. There is no separate terms page.
- **Point in time.** Each text is asked for as in force on the run date. The `dct:valid` of the answer names the
  version, which is then fetched and stored under its own date
  (`https://www.legislation.gov.uk/{id}/{valid}/data.xml`). The stored URL therefore names the version, and a later
  run of the same version is `unchanged`. The Withdrawal Agreement attachment has no versions (`point_in_time:
  false`) and is fetched as published.
- **Stored exactly as served.** Each CLML body goes byte for byte to
  `national/legislation_gov_uk/{id}/en/{sha256}.xml`, with one `ref.sources` row: kind `national_gazette`, celex null,
  url, `en`, licence `ogl`, publisher `The National Archives (legislation.gov.uk)`, and as notice the OGL v3 default
  attribution plus the site's EUR-Lex reuse sentence, as the sources file quotes them. The title ends with
  `· point in time {valid}`. English only: the Welsh versions of the WSIs are not fetched, because cy is not a panel
  language.
- **Checked, and refused on any doubt.** Before a body is stored it must have a CLML root, a `dc:identifier` naming
  the text asked for, `dc:language` matching the text's language, a `dct:valid` not after the run date, and no DTD.
  Failures are `not_clml`, `identifier_mismatch`, `language_mismatch`, `no_valid_date`, `valid_after_run_date`,
  `dtd_refused`, `not_xml`, `not_available`, `robots_disallowed`, `too_large` (over 64 MiB, refused
  while reading) and `source_blocked`.
- **The extent is reported, never applied** (docs/14 question 2). `RestrictExtent` is printed with each result and
  stays in the stored body. No column holds it, and nothing reads it to decide where a text applies.
- **Source watch.** `nutrivo sources watch` reads the channel's Atom feeds (`feeds:` in the sources file) and adds
  `national_updates` to its report: each entry updated since the window, with its id, title and time, and
  `followed: true` when it is a text we store, so a person re-fetches and compares. No model reads these entries and
  nothing is stored. A failing feed is a failure of the run, counted as `failed_feeds` apart from
  `failed_acts`.
- **Shipped paused; the first live run must be a recorded dry run.** On 21 Dec 2026 every content URL answered the
  cloud build container with an AWS WAF challenge, so the tests replay synthetic recordings built from the documented
  shapes (`worker/tests/recordings/legislation/README.md`). `dct:valid` and `dc:identifier` have not been verified on
  a live answer, and `ref.sources` is insert-only, so the channel is `paused` in `content/sources.yaml`. A storing
  run requests nothing and reports each text `paused`; only a dry run fetches. The order is fixed:
  1. The first live run **must** be `nutrivo sources fetch --national eur/2009/767 --dry-run --record DIR`, run from
     GitHub Actions. It writes nothing.
  2. A follow-up PR **must** replace the synthetic `data.xml` and Atom recordings with the real ones from that run
     (and a recorded `nutrivo sources watch`), adjust the fetcher where the real shape differs, and rerun the tests.
  3. Only that PR, once green, **may** remove the `paused` line. No storing run happens before then.

  If the challenge persists from GitHub Actions, a founder asks The National Archives for access, as the fair use
  policy invites. The fetcher never works around a challenge. The source watch reads the feeds while the channel is
  paused, because it stores nothing; a feed in an unexpected shape fails as `not_atom`.

## Accepting and releasing (K03–K05, J02, T-204)
Staff (`app_metadata.nutrivo_staff`) act through RPCs; each needs the caller's person record and is audited.
- **Accept a candidate** with `app.accept_candidate`, choosing the key checked against the text. The version takes
  that extraction's params, article reference and excerpt unchanged; the person adds title, shape, domain and node
  (new rule keys only), applicability, the effect of the change and its dates, and the term links (D-31, `p_links`).
  A candidate is refused until its second key has run, and a key that is not verbatim is refused, as is one that lacks
  a param its shape requires (an empty `params`, a threshold without its unit, or no `conditions` list at all). An extraction never
  carries links; each linked key must already have an accepted register entry.
- **Re-link** an accepted rule with `app.relink_rule`: a new editorial version with the new links. A rule accepted
  without links is withheld until then. The new version needs its own confirmed passed, failed and withheld
  fixtures (the next `nutrivo fixtures draft` proposes them), and it reaches checks only through the next release.
- **Terms** are accepted or rejected with `app.decide_term`, only from the stored official text (eurlex or
  national_gazette, K06) in the term's own language and only with located evidence (P0058, T-317). The candidates
  come from `nutrivo content terms` (above).
- **Detectors** (D-46, T-218) are accepted or rejected once with `app.decide_detector` (staff at aal2), only from a
  stored official text in the detector's own language (or any stored official text for a language-neutral one).
  A detector row exists only when both extraction keys agreed on its kind and params; the database refuses anything
  else, and every new row is a candidate. Detector params come only from stored official sources (D-46: units and
  number formats from Directive 80/181/EEC, identifier formats from the Reg. 183/2005 annex, a prefix only where a
  stored official text in that language prints it), never from memory or label convention. The candidates come from
  `nutrivo content detectors` (K01/K02 for detectors, `content/detectors.py`): for each target in
  content/candidates/eu-core-detectors.yaml (pointers only: act, units, kind, key) × stored source, two independent
  keys (`detector_extraction_primary.v2`, `detector_extraction_secondary.v2` since incident #701, every printed
  quotation mark written as `'`; v1 before) read the named units; a candidate is written only when both return
  identical params, every unit, prefix or identifier literal is printed as whole words in the units, and an excerpt
  locates a passage that itself prints every value and is not cut before the closing mark of a quotation it opened
  (`articles.cut_at_quote`, §Quotation marks cut short). When neither key's excerpt locates one and a key's was cut,
  the detector is withheld `excerpt_cut_at_quote`; every withheld line, and its `detector withheld` log line, carries
  `checks`, each key's failed checks as ids (`first:not_found`, `…:article_ref_missing`, `…:value_not_printed`,
  `…:excerpt_cut_at_quote`, `…:excerpt_not_located`), never text. A detector already stored for the source and key
  stays `unchanged` and is never edited; when its stored excerpt is cut before a closing mark the line says so
  (`reason: excerpt_cut_at_quote`, and a `stored detector excerpt cut at quote` log line) for a person. Detectors have
  no superseded state the database or /admin/detectors honours, and a detector in any status keeps its source and key
  `unchanged`, so no new row is written beside it; how a cut stored detector is re-read is a question on #701. The excerpt stored is that passage
  as the official text prints it, never the model's copy. Anything else is withheld with a reason and writes nothing:
  a disagreement reaches a person only as a `withheld` line in the run's output, as for terms, and is re-run after the
  targets or prompts are corrected. The two keys' article references are not compared; the stored one is shown
  beside the excerpt. A language-neutral quantity detector takes unit symbols only, never unit names (a name is a
  word of one language). An identifier's segment lengths are not printed as such: the accepting person checks them
  against the excerpt. The
  targets are net quantity units (Dir. 80/181/EEC Annex, once it is stored, #596) and the establishment identifying
  number (Reg. 183/2005 Annex V Chapter II); batch or lot has no target until a stored official text prints the word
  that introduces it. Until a person accepts a detector the four particulars stay withheld `data_missing`.
  The person decides each candidate in /admin/detectors (T-219), which shows its key, kind, params, language, stored
  source, article reference, verbatim excerpt and both keys' reads; Accept is offered only where `app.decide_detector`
  would take it (a stored official text in the detector's language, no other accepted detector for the key and
  language), and Hold writes nothing. The person then links accepted detectors on a mandatory_particular as
  `detect.detector_keys` in /admin/rules, when accepting or re-linking it, beside its term links; a candidate or
  rejected detector is never offered.
- **Coverage** is edited on a draft (`app.create_ruleset_draft`, `app.set_draft_member`, `app.set_draft_coverage`,
  gaps with `app.open_coverage_gap`). Complete needs every member rule of that node and domain tested (P0010),
  every term they link accepted in each of the node's languages (P0048), and every detector they link accepted for
  each of the node's languages (P0054). A market the latest release does not cover (NO-NO and CH-CH, D-49) enters a
  draft only through `app.add_draft_coverage_node`, all six domains not encoded on its open gaps; while its own
  additive and feed-material registers are not accepted, its composition stays not encoded and no additive rule held
  on it joins the draft (P0059).
- **Release** with `app.release_ruleset` once the fixture run for the draft passed (docs/05 §The release gate). It
  writes the diffs, and alerts follow only for non-editorial ones.
- **A release is sealed (#197).** When the releasing transaction commits, `ref.ruleset_seals` records it. From then on
  its coverage rows, its members, the rules they pin (shape, domain, node, title) and the meaning of the gaps its
  coverage names (node, domain, reason) cannot be changed, added to, deleted or truncated (P0047). Every change,
  including a correction, goes into the next draft and its own release; a gap is replaced by a new gap, never
  edited. Only the release in progress may set a gap's `opened_in` or `closed_in`, once. A gap's description stays
  editable wording.

## The /admin console (K03, K04, T-205)
Staff work the queues in `/admin`. The layout checks `app_metadata.nutrivo_staff` on the server before anything renders
or is read, and a person who is not staff sees a no-permission page and nothing else. Staff work at `aal2` only: a
session that has not proved its second factor goes to `/auth/mfa` first, and a staff action from such a session is
refused (docs/09). Candidate terms, rule candidates,
drafts and fixture runs are readable only by the service role, so the server reads them that way after the check
(`apps/web/src/lib/admin/server.ts`); the key is never sent to the browser. Every change is one of the staff RPCs above,
called under the person's own session, so the database names them as the decider.
- **`/admin/terms`** (S-NV2-029): the candidate terms, one at a time, with their stored source, its language and the
  English row of the same term key marked *reference only*. Accept and Reject call `app.decide_term`. An entry whose
  source is not the stored official text in its own language says why and cannot be accepted (BE-11). Hold for review
  writes nothing and moves to the next entry (#35). Each entry, in the list and on its card, says what it designates,
  spelled from its stored term key ("Designates: Complete milk replacer feed (complete_milk_replacer_feed)"), and an
  entry whose string another candidate of the same language also prints names that other key, so the two Finnish
  `juottorehu` entries are told apart (T-233). Nothing is translated: the key is what the register stores. T-317:
  the list entries are plain links (`?entry=<id>`), and Hold is a link to the next entry: navigating the queue writes
  nothing and sends no decision request. Each card shows its excerpt from its own stored text, in the term's
  language with the term marked, "Exact match in excerpt" yes or no (letter for letter, as whole words), and for a
  linked term whether its condition is printed (or *not recorded*, for a backfilled one, whose excerpt is its whole
  unit shown line by line) and the replaced term.
  Accept is disabled for an entry without located evidence, which says why; it can still be rejected.
- **`/admin/rules`**: each rule candidate with both extractions side by side and the checklist above.
  The queue shows 25 cards a page, with Previous and Next, and filters by rule key (contains), status (pending, needs
  review, superseded) and agreement (keys agree, disagree, second key pending); a `#c-<id>` link opens the page holding
  that card, clearing filters that hide it (T-233). Each key's stored contradictions (T-231) are listed under that key
  in plain words ("Excludes dogs: 'All species … except dogs' is filed under dog"), and that key cannot be chosen.
  A candidate of a shape the contradiction check reads whose first extraction predates the check, and which no newer
  row supersedes (its re-extraction was withheld or has not run), is marked "Stale: re-extraction withheld, review
  before accepting"; the shape is its rule's, else the one its params belong to. Accepting asks
  for the extraction checked against the text plus what the extraction does not hold; applicability has no default.
  The term links (D-31, T-211) follow the rule's shape and are chosen from the accepted register, each term showing
  the languages it has an accepted entry in. They are optional, and a rule without them is withheld. A
  claim_judgement rule also asks for its labelled examples (printed language, text exactly as printed, label) and
  `min_confidence`, prefilled with 0.80 (T-217); it is not accepted without them. Below the queue,
  **Accepted rules: term links** lists each rule's latest accepted version with its links. "Change the term links"
  saves a new editorial version through `app.relink_rule`, which then needs its own fixtures and takes effect from
  the next release. Refusals, P0048 included, show the database's reason. Below it, **Accepted rules: proposed
  fixtures** lists each version's proposed fixtures with their input (panel language, the text printed verbatim,
  market, facts) and expected outcome, and which outcomes are already confirmed. Confirm and Reject call
  `app.decide_rule_fixture` (#360). A refusal shows the database's reason, and an empty list says that nothing is
  waiting.
- **`/admin/coverage`**: start a draft (its ID defaults to the current UTC month and the first free letter,
  `2026.12-a`), put accepted versions in it, open gaps (the example gap ID follows the chosen node and domain, as the
  seed names gaps: `GAP-EU-AT-TYPE_GEOMETRY`; the chosen reason code is said in one line), and set each node × domain. Complete is
  refused (P0010) until every member rule for it is accepted and tested. The release panel lists what blocks the
  release (missing confirmed fixtures, no fixture run, a run that failed or judged too few) and shows the database's
  refusal as it is. It counts confirmed fixtures only. A draft's run is recorded by `nutrivo fixtures run --draft <id>` (T-210, docs/05 §The runner); on staging, by the `content-staging` workflow with `steps: fixtures-run`.
- **`/admin/glossary`**: the latest release's glossary, read only.
- **Internal codes** (K01–K05, BE-xx, D-xx and the withheld reason codes such as `data_missing`) carry a one-line
  tooltip on hover and keyboard focus wherever the console prints them, worded from where each is defined
  (`apps/web/src/lib/admin/codes.ts`, T-233).

## Staff access
Staff access is `app_metadata.nutrivo_staff: true` on the person's Supabase user, which only the Auth admin API can
set (docs/09). It is granted and revoked with `nutrivo staff grant|revoke --email <address> [--dry-run]`, never with
SQL in the SQL Editor (founder request, 18 Dec 2026: the editor dropped lines twice, and an UPDATE without a WHERE
once nearly flagged every user). The command uses the service role through the admin API, finds exactly one user by
email (case-insensitive) and refuses none or several (exit 3, `no_match` or `several_matches`). A grant merges
`nutrivo_staff: true` and a revoke removes the key; no other key is sent, and the read-back must show every other key
unchanged or the run fails as `unexpected_change`. It prints one JSON line with the user's id, email, `rows: 1` and
app_metadata before and after; `--dry-run` shows what would change and changes nothing. `nutrivo staff list` prints
the emails whose flag is exactly true; a flag of `false` is not staff and is not listed, and any other value (such as
the string `"true"`, which `private.is_staff` would accept though /admin does not) is listed as `irregular`: revoke
it, then grant it only if the person should be staff. Users are read with offset paging, so a user deleted between two
page reads can shift another past the listing; `grant` and `revoke` then refuse `no_match`, and `list` may miss one
email in that rare race (accepted on staging; to settle before a production workflow). On staging a founder runs
Actions → `staff-access` with `action`, `email` and `dry_run` (ticked by default): first as a dry run, then unticked.
It runs only from main, checks the email before staging's secrets load and passes it through the environment, never
into the script. Production has no such workflow yet; that is a later founder decision. **No audit row:**
`app.audit_events` is workspace data written with the caller's person record (`private.write_audit`), and a staff
change has neither a workspace nor a person behind the service role, so none is written. The Actions run is the
record: who started it, when, and the before and after line in its log and summary. **A revoke is not immediate at the
database.** /admin re-reads the user on every request, so the console closes at once, but `private.is_staff()` reads
the JWT: an access token issued before the revoke still passes staff RLS and the staff RPCs until it expires. To cut
access off at once, also end the person's sessions (a founder's step on staging); otherwise the cut-off waits for the
token to expire. The person enrols an authenticator app at their first sign-in to /admin (aal2).

## Candidate targets
`content/candidates/eu-core.yaml` lists the first targets. **Every citation there is a candidate written from
general knowledge: paragraph letters especially must be confirmed against the consolidated text before any
extraction is accepted.** The sources to store first are in `content/sources.yaml`.

## Nutrion as research input (D-45)

The Nutrion repository (Retzlik/nutrion) is a checklist, not a source. T-222 lists the articles it covers that we have
no target for (`content/candidates/research/nutrion-targets.md`); a person confirms each pointer against our stored text before it joins `content/candidates/eu-core.yaml` or
`eu-core-terms.yaml` (T-223), and from there it goes through K01/K02 and K03 like any other target. Nutrion statements, values, quotes,
verification flags and counts are never content and never coverage. Its conflict and REPORT notes reach the accepting
person only as a hint sheet after both keys have run (T-224), never in a prompt.

**The hint sheet (T-224).** `content/candidates/research/nutrion-hints.json` is written by
`nutrivo content nutrion-hints --nutrion <checkout of Retzlik/nutrion>` (worker/src/nutrivo_worker/content/hints.py) and
by nothing else: no table, no migration, no row under `ref.*`, nothing under `content/accepted/`. A *shared target* is a
target in `content/candidates/eu-core.yaml` that T-222's worklist ties to a Nutrion uid (its dropped rows, its "Also
named by" columns, and a proposed row a target now names). Term groups are left out, since their review is
/admin/terms. PARNUT and SUPPLEMENT copies (uids with a `-PARNUT-` or `-SUPPLEMENT-` part) are left out: D-45 keeps
PARNUT-specific labelling rules out of 1.0, and the per-class copies only repeat the base uid's quote. Per uid, each
tagged `hint: nutrion:<uid>`, the sheet holds Nutrion's quote (`source.cited_text`), the disagreeing field names with
the encoder's and verifier's notes from its conflict file, and the REPORT notes that name the uid: a paragraph or list
item whole, and a table row reduced to the uid and its locus. It never holds a statement, value, params, severity,
tier, check type or verification flag. A REPORT block that carries Nutrion's severity, tier or check type, or Nutrion's
own encoding, verification or adjudication narrative (its batch state, what it re-encodes, its recommendations to its
owner), is left out whole, never edited. Each quote is re-checked
against Nutrivo's stored English consolidated text of the target's act, in the `articles.normalise` form K01/K02 use:
`verbatim` (with the unit it was found in), `drift` (not found, usually a first-published wording the consolidated text
changed) or `not_checked` (no stored text, or no quote). The consolidated CELEX id and sha256 are recorded.

To regenerate it, fetch the English texts into the local stack first (`nutrivo sources fetch --celex 32009R0767
--celex 31976L0211 --lang en`). The command refuses a checkout at another Nutrion commit than the worklist's
(regenerate T-222 first). /admin/rules bundles the file into the build and shows a target's hints, collapsed, only on a
candidate both keys have read that can still be accepted (never a blocked or superseded one), and says the quotes are
checked against the English text only; the K01/K02 code never imports it.
