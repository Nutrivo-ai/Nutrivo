# Claims labelling kit: sv and de

Founder decision on #427 (7 Dec 2026): the person-labelled claims evaluation sets start with Swedish and German. Claude
Code prepared the file format, these sheets and the candidate claims. **The labels are a person's.**

## What is in the sheets
`sv.csv` and `de.csv` each hold 40 **unlabelled candidate claims drafted by a model** (Claude Code). Every row says so in
`text_origin` (`model_drafted_candidate_unlabelled`). They are realistic-sounding pet-food marketing statements across
themes: health, natural, complete, grain-free, vet-recommended, comparative, nutrient content, free-from, origin, life
stage, superlatives and others.

- They are **not** taken from real products, and no brand is named.
- They carry **no** label, assessment or view on what the law allows. The `theme` column only says what a statement is
  about. It does not say how risky the statement is or how it should be judged.
- They are only a starting point. Edit a text, delete a row or add your own real or realistic claims. A new row gets
  the next free id (`sv-0041`, …), and an id is never reused for a different text.
- Set `text_origin` on every row you keep:
  - `printed_on_pack` for a claim copied from a real pack;
  - `written_by_person` for one you wrote;
  - leave `model_drafted_candidate_unlabelled` on a drafted candidate, even after you label it.

  The set records it as `model_drafted_candidate`, so a report can tell drafted texts from printed ones.

**Coverage.** The harness threshold needs **at least 50 cases per language** (docs/07). 40 candidates are not enough
on their own: add at least 10 claims per language, more if you drop some.

## How to label
Open the sheet in Google Sheets, LibreOffice or Excel, keeping UTF-8. Save it back as CSV with the same name; commas or
semicolons both work. For each row you judge, fill in **all five** of these columns:

| Column | What to write |
|---|---|
| `label` | `allowed`, `not_allowed` or `needs_evidence` |
| `reason` | Your reason, in a sentence or two, in any language |
| `labelled_by` | Your name. A person only, never a model or tool. |
| `labelled_on` | The date, `YYYY-MM-DD` |
| `source` | The source note: the stored official source or accepted content your label rests on (for example the act, article and language version) |
| `note` | Optional |

- Judge the claim **as printed in that language** (CLAUDE.md 4). Never judge an English rendering instead.
- Leave a row completely empty if you have not judged it. It is left out, never guessed.
- Labels from memory are not enough: name the source the label rests on (CLAUDE.md 7).
- Keep these claims apart from the rule's examples you enter in /admin (see `../README.md`).

## Convert
```
cd worker
uv run python evals/claims/labelling/sheet_to_jsonl.py evals/claims/labelling/sv.csv --out evals/claims/sv.jsonl
```

The converter maps `allowed → permitted`, `not_allowed → prohibited` and `needs_evidence → needs_evidence`, which are
the harness's labels. It leaves out rows that are completely empty.

It **refuses the whole sheet and writes nothing** if any row:
- is partly filled in;
- uses another label word;
- has a date that is not `YYYY-MM-DD`;
- names a model or tool as the labeller (a safeguard against slips, not proof the labeller is a person);
- has no known `text_origin`;
- is in a different language from the sheet;
- repeats a text or an id.

It also refuses a sheet where no row has been labelled yet.

The output is checked with the harness's own loader before it is written. Commit the sheet and the jsonl together.
