# T-223 check sheet: T-222 pointers against Nutrivo's stored text (D-45)

> **This file is not content.** It locates each pointer in T-222's "Proposed targets" table
> (content/candidates/research/nutrion-targets.md) in Nutrivo's own stored consolidated source, so that a person can
> confirm or reject it. Nothing here is a rule, a term, a value, a statement or an excerpt, and nothing marks coverage
> or acceptance. Nutrion's text was not read for this sheet; only the act and locus T-222 lists were taken from it.
>
> **The founder ticks "founder: confirmed" on each row they confirm against the stored text.** A follow-up commit then
> adds exactly the ticked rows to content/candidates/eu-core.yaml (and eu-core-terms.yaml if a ticked row names a
> term; neither row below does). From there each target goes through K01/K02 in every node language and K03 like
> any other target.

Prepared 14 Dec 2026 for T-223 (#557). Only the two rows of T-222's "Proposed targets" table are in scope; the
PARNUT, out-of-scope, format, non-claim judgement and dropped lists are not.

## Stored source

Fetched with `nutrivo sources fetch --celex 32009R0767` (worker/src/nutrivo_worker/sources) on 14 Dec 2026. Act
32009R0767 as listed in content/sources.yaml; content/sources.yaml names acts, not consolidated versions or source
ids, so the version and the stored bodies are identified by the consolidated CELEX id and sha256 below. The fetcher
picked the latest consolidated version dated on or before the run date and reported no later version.

| Language | Consolidated version | sha256 of the stored body | Art. 13 heading as printed |
|---|---|---|---|
| en | 02009R0767-20181226 | `da76a11aad7e584f7cdb4c7ef89142e767b30b5e0fc0881e9402e9440eb45567` | Article 13 (title line: Claims) |
| sv | 02009R0767-20181226 | `a250159a0e8496b3db0be6e5f5f54ddf53213e65939d33dd2741b2b4c24de59b` | Artikel 13 (title line: Påståenden) |
| da | 02009R0767-20181226 | `bacf828805efd43ff19348e32a07027260204c909b5c8d298444599eba7ca4ad` | Artikel 13 (title line: Anprisninger) |
| fi | 02009R0767-20181226 | `af28e88422f740c738d4edd976faccbac55f885b9b8e99eba2d68e4fec1d3c8e` | 13 artikla (title line: Väittämät) |
| de | 02009R0767-20181226 | `2ad420c18761bb31adccaa79260bd9eb3df7e69372a783f1ff2a9b8837cb5418` | Artikel 13 (title line: Angaben) |

Storage path of each body: `eurlex/02009R0767-20181226/<lang>/<sha256>.xhtml` in the `sources` bucket.

**Where the bodies were stored.** A session holds only the dev identity, whose database is the session's local
Supabase stack: `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` exist for staging and prod only
(config/secrets.yaml), so `scripts/env/run.sh dev` ends with `DATABASE_URL is not set` and the fetch stored into the
local stack. There is no shared dev database to hold these rows. The shared store is staging, filled by the
founder-started `content-staging` workflow (docs/12, "Running the pipeline on staging"), whose `sources fetch` step
stores the same consolidated version. The sha256 values above are what that fetch must reproduce, and the ref.sources
ids it records are the ones K01 pins; the local ids are not recorded here because they exist only in this session.

**How offsets are counted.** Characters (Unicode code points, not bytes), 0-based, end exclusive, in the text of the
`Art. 13` unit that `nutrivo_worker.content.articles.split_units(body)` returns for that stored body: the unit K01
gives the extraction keys. Offset 0 is the first character of the article heading. "Heading in body" is the character
offset in the UTF-8-decoded stored body of the `<p class="title-article-norm">` element that opens Art. 13, as an
anchor for reading the XHTML directly.

## Pointers

| # | T-222 pointer (Nutrion uid) | Locus in the stored text | Exists in 02009R0767-20181226? | Offsets in the Art. 13 unit (en · sv · da · fi · de) | Heading in body (en · sv · da · fi · de) | Proposed eu-core.yaml line | founder: confirmed |
|---|---|---|---|---|---|---|---|
| 1 | Reg. 767/2009, Art. 13(1) (`EU-767-2009-ART13-CLAIM-SUBSTANTIATION`) | Article 13, paragraph 1 including its points (a) and (b), up to paragraph 2 | Yes, in all five languages, same numbering; no amendment marker (▼) inside paragraph 1 in any language | en 18–1429 · sv 22–1343 · da 24–1412 · fi 21–1349 · de 19–1504 | 56600 · 39176 · 35602 · 38111 · 44706 | see line 1 below | [x] confirmed (founder, 15 Dec 2026, relayed; see Outcome) |
| 2 | Reg. 767/2009, Art. 13(3)(b) (`EU-767-2009-ART13-PARNUT-CLAIM`) | Article 13, paragraph 3, point (b), up to paragraph 4 (the lead-in of paragraph 3 is en 1659–1753 · sv 1551–1642 · da 1624–1728 · fi 1608–1689 · de 1736–1864) | Yes, in all five languages, same numbering; no amendment marker inside point (b). de only: a `▼C2` corrigendum marker sits on point (a) of paragraph 3 and a `▼B` marker follows point (b) | en 2044–2218 · sv 1941–2106 · da 2076–2237 · fi 2008–2177 · de 2176–2367 | 56600 · 39176 · 35602 · 38111 · 44706 | see line 2 below | [ ] dropped: PARNUT-specific, not in 1.0 (founder, 15 Dec 2026, relayed; see Outcome) |

### Proposed lines

In the format of the existing eu-core.yaml targets: key, shape, domain and candidate_source as a pointer only. The
keys are proposals for the founder to keep or rename. The shape and domain are T-222's mechanical mapping and match
the existing claims target EU.767.CLAIMS_GENERAL (Art. 11(1) and Art. 13(3)(a)); the note is copied from that
target. No parenthetical gloss is added after the locus, so that the line carries no statement of what the
paragraph says; the founder may add one when confirming.

Line 1:

```yaml
  - key: EU.767.CLAIMS_SUBSTANTIATION
    shape: claim_judgement
    domain: claims_wording
    candidate_source: Reg. 767/2009, Art. 13(1)
    note: Needs the claims evaluation harness (docs/07-ai.md) before it can join a ruleset
```

Line 2:

```yaml
  - key: EU.767.CLAIMS_PARTICULAR_NUTRITIONAL_PURPOSE
    shape: claim_judgement
    domain: claims_wording
    candidate_source: Reg. 767/2009, Art. 13(3)(b)
    note: Needs the claims evaluation harness (docs/07-ai.md) before it can join a ruleset
```

No eu-core-terms.yaml line is proposed: neither locus is a term target in T-222's table.

## Outcome

On 15 Dec 2026 the deciding founder (ar835) answered this sheet in the coordinator session
(session_01BC9a9fYL8TZP8UaFb9zrsN) with "all as recommended". The coordinator relayed that answer to the session that
wrote this sheet as:

- **Row 1, Reg. 767/2009 Art. 13(1): confirmed.** Line 1 is added to content/candidates/eu-core.yaml as written above.
- **Row 2, Reg. 767/2009 Art. 13(3)(b): dropped.** It is PARNUT-specific and so out of 1.0 under D-45. No line is
  added.

This records a relayed in-session answer, not a signature, and it does not accept anything. The ticks above were
written from that relay, not by the founder's own hand. If the founder ticks or comments on PR #592, that is the
primary record. EU.767.CLAIMS_SUBSTANTIATION is a candidate target only. Like every target, it is extracted by
K01/K02 from the stored text in every node language and accepted, if at all, by a person under docs/12 (K03).
No eu-core-terms.yaml line is added, because neither row named a term.

### K01/K02 for the confirmed target

**Dry run, this session, 15 Dec 2026.** `nutrivo content extract --target EU.767.CLAIMS_SUBSTANTIATION --dry-run` ran
against the five stored bodies above, using the local stack and dev models. It wrote no candidate. The target
resolved to the stored 02009R0767-20181226 in every language, and both keys ran:

| Language | Status | Keys agree | Disagreements | Decision |
|---|---|---|---|---|
| en | extracted | yes | none | needs_review |
| sv | extracted | no | params.criteria | needs_review |
| da | extracted | yes | none | needs_review |
| fi | extracted | yes | none | needs_review |
| de | extracted | no | params.criteria | needs_review |

The dry run shows that the pointer resolves and is extractable. It is not the recorded run. Sessions hold only the
dev identity, so the run that stores candidates is the founder-started `content-staging` workflow on `main` after this
PR merges (docs/12, "Running the pipeline on staging"), for example with step `extract` and target
EU.767.CLAIMS_SUBSTANTIATION. Its candidates then wait for a person under K03, and the target's note still holds:
it needs the claims evaluation harness before it can join a ruleset.

## Questions put to the founder (answered under Outcome)

- **Row 2 and the 1.0 scope.** D-45 keeps "PARNUT-specific labelling rules" out of 1.0, and T-222 lists Art. 18 and
  Reg. 2020/354 under that heading while putting Art. 13(3)(b) under "Proposed targets". The Nutrion uid of row 2
  names PARNUT. Whether Art. 13(3)(b) is a PARNUT-specific rule under D-45 is your call, not this sheet's: leave
  row 2 unticked if it is out of 1.0.
- **One key per locus, or one key for both.** The two rows are proposed as two keys. If you prefer them folded into
  EU.767.CLAIMS_GENERAL (as Art. 11(1) and Art. 13(3)(a) are), say so when ticking and the follow-up commit will
  widen that target's candidate_source instead of adding new keys.

## Reproducing the offsets

From worker/, with the stored body of one language saved to `<lang>.xhtml`:

```python
from nutrivo_worker.content import articles
unit = articles.split_units(open("<lang>.xhtml", "rb").read())["Art. 13"]
unit.text[18:1429]   # en, row 1
```

Each paragraph span runs from its number line ("1.", "1. …", "(1) …") to the end of its last point's line; a point
span runs from its letter line ("(b)", "b) …") to the end of the point's text.
