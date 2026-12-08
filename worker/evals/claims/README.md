# Claims evaluation sets

The harness is `nutrivo evals claims` (docs/07-ai.md, "The harness"). Its threshold: before a claim rule may join a
ruleset, Cohen's kappa must be >= 0.8 on at least 50 cases, with no prohibited claim judged permitted, for every
language the rule covers.

## Human-labelled sets
One JSONL file per language, named by its two-letter code: `sv.jsonl`, `da.jsonl`, `fi.jsonl`, `de.jsonl`,
`en.jsonl`. One case per line:

```json
{"id": "sv-0001", "rule_key": "EU.767.CLAIMS_GENERAL", "lang": "sv", "text": "<the claim exactly as printed>",
 "label": "permitted" | "prohibited" | "needs_evidence", "reason": "<the person's reason>",
 "labelled_by": "<the person>", "labelled_on": "YYYY-MM-DD",
 "source": "<the stored official source or accepted content the label rests on>", "note": "<optional>"}
```

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Stable case id, `<lang>-NNNN`. |
| `rule_key` | yes | The claim rule the case measures. |
| `lang` | no | Must equal the file's language when present. |
| `text` | yes | The printed claim, in the target language. |
| `label` | yes | `permitted`, `prohibited` or `needs_evidence`, from a person. |
| `reason` | no to the harness, yes from the sheet | The person's reason for the label. |
| `labelled_by` | yes | The person who labelled it. Never a model or tool. |
| `labelled_on` | no to the harness, yes from the sheet | The date of the label, `YYYY-MM-DD`; checked when present. |
| `source` | yes | The source note: the stored official source or accepted content the label rests on. |
| `text_origin` | no to the harness, yes from the sheet | Where the text came from: `printed_on_pack`, `written_by_person` or `model_drafted_candidate`. |
| `note` | no | Anything else the labeller wants kept. |

The harness refuses any other field. It reads `reason`, `labelled_on`, `text_origin` and `note` for the record only: it never sends
them to the model and never sends the labeller's name to Langfuse (docs/17).

**Open (founder):** should cases whose text is `model_drafted_candidate` count toward the 50 cases and κ? A model scored
on texts drafted by a model may score higher than it would on real printed claims. Until a founder decides, the
harness scores them like any other case. The field is recorded so they can be told apart later.

- Labels come from people only. `labelled_by` and `source` are required, or the harness refuses the whole file.
  Never label from memory (CLAUDE.md 7).
- `text` is the printed target-language string, never a translation. `id` is stable: change a case by adding a new
  id, so earlier runs stay comparable.
- A case that repeats one of the rule's own `examples` is excluded from scoring.
- The rule's `examples` are entered by the person who accepts it in /admin (T-217), never taken from these sets.
  A language the rule has no example in is not measured: its cases are excluded with `no_examples`, the language
  fails, and the run is incomplete (exit 1).
- No set has been labelled yet.

### Kept apart from the rule's examples
These sets measure the model; they are not the rule's labelled `examples`. Since the founder decision on #427, a rule's
5–10 examples and its `min_confidence` are entered by a person in /admin when the rule is accepted (T-217), and they
never come from these files. Do not copy a case into a rule's examples or the reverse: the same claim in the prompt and
in the set would make the score look better than real performance. If one slips through anyway, the harness leaves it
out of scoring (`example_overlap`).

### The labelling kit (sv and de first, founder decision on #427)
`labelling/` holds a sheet per language (`sv.csv`, `de.csv`) that a person fills in, and `sheet_to_jsonl.py`, which turns
the person's labels into `<lang>.jsonl`. How to label: `labelling/README.md`.

## Synthetic harness cases
`synthetic/` holds `rule.json` (`HARNESS.SYNTHETIC.COLOUR`, "does the text name a colour?") and a few cases per
language, every one marked `"synthetic": true`. They test the harness itself and are not law. They never count
toward the threshold: a synthetic run always reports `synthetic_set`. Run them with
`nutrivo evals claims --synthetic --lang sv`.
