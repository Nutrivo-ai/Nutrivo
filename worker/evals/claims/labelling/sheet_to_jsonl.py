"""Convert a filled-in claims labelling sheet (CSV) into a human-labelled evaluation set (JSONL) for the harness.

    cd worker && uv run python evals/claims/labelling/sheet_to_jsonl.py evals/claims/labelling/sv.csv \\
        --out evals/claims/sv.jsonl

Labels come from a person only (CLAUDE.md 6 and 7, founder decision on #427). This script never writes a label: it
copies the label a person typed into the sheet and refuses anything that is not plainly a person's label.

- A row whose label, reason, labelled_by, labelled_on and source are all empty is not labelled yet. It is left out and
  counted, never guessed.
- A row that is partly filled in, has a label outside the allowed words, an invalid date, or a labeller that names a
  model or a tool instead of a person refuses the whole sheet, so a set is never half-converted.
- The sheet's words map one to one to the harness's labels: allowed -> permitted, not_allowed -> prohibited,
  needs_evidence -> needs_evidence.
- The output is read back with the harness's own loader (`nutrivo_worker.evals.claims.load_cases`) before it replaces
  the target file, so whatever this writes, the harness accepts.

Exit codes: 0 written; 1 refused (the reasons are printed, nothing is written); 2 the sheet cannot be read.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from nutrivo_worker.evals.claims import EvalSetInvalid, load_cases

SHEET_LABELS = {"allowed": "permitted", "not_allowed": "prohibited", "needs_evidence": "needs_evidence"}
COLUMNS = ("id", "rule_key", "lang", "theme", "text", "text_origin", "label", "reason", "labelled_by", "labelled_on",
           "source", "note")
REQUIRED_COLUMNS = ("id", "rule_key", "lang", "text", "text_origin", "label", "reason", "labelled_by", "labelled_on", "source")
# Where a case's text came from, carried into the set so a report can tell drafted texts from printed ones. A
# shipped candidate says "_unlabelled" until a person labels it; the set records only that it was model-drafted.
TEXT_ORIGINS = {"model_drafted_candidate_unlabelled": "model_drafted_candidate",
                "model_drafted_candidate": "model_drafted_candidate",
                "printed_on_pack": "printed_on_pack", "written_by_person": "written_by_person"}
# What a person fills in. All empty: not labelled yet. Some empty: refused.
PERSON_FIELDS = ("label", "reason", "labelled_by", "labelled_on", "source")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# A labeller is a person. Names of models, assistants or tools are refused (CLAUDE.md 6: the model never labels).
_NOT_A_PERSON = re.compile(
    r"\b(claude|anthropic|gpt|chatgpt|openai|gemini|llama|mistral|copilot|bedrock|model|llm|ai|bot|assistant|"
    r"automated|auto|script|nutrivo[_ -]?worker)\b", re.IGNORECASE)


@dataclass
class Result:
    rows: list[dict] = field(default_factory=list)
    unlabelled: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def read_sheet(text: str) -> list[dict[str, str]]:
    """The sheet as saved by Excel, LibreOffice or Google Sheets: comma or semicolon separated, BOM or not."""
    text = text.lstrip("﻿")
    first = text.split("\n", 1)[0]
    delimiter = ";" if first.count(";") > first.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"the sheet has no column {', '.join(missing)}")
    return [{k: (v or "").strip() for k, v in row.items() if k is not None} for row in reader]


def convert(rows: list[dict[str, str]], lang: str) -> Result:
    out = Result()
    for n, row in enumerate(rows, start=2):  # line 1 is the header
        where = f"line {n} ({row.get('id') or 'no id'})"
        if not any(row.values()):
            continue
        filled = [k for k in PERSON_FIELDS if row.get(k)]
        if not filled:
            out.unlabelled.append(row.get("id") or where)
            continue
        if missing := [k for k in PERSON_FIELDS if not row.get(k)]:
            out.errors.append(f"{where}: partly labelled, missing {', '.join(missing)}")
            continue
        if row["label"] not in SHEET_LABELS:
            out.errors.append(f"{where}: label must be one of {', '.join(SHEET_LABELS)}, not '{row['label']}'")
            continue
        if _NOT_A_PERSON.search(row["labelled_by"]):
            out.errors.append(f"{where}: labelled_by must name the person who labelled it, not '{row['labelled_by']}'")
            continue
        if not _ISO_DATE.match(row["labelled_on"]):
            out.errors.append(f"{where}: labelled_on must be a date, YYYY-MM-DD")
            continue
        if row.get("lang") and row["lang"] != lang:
            out.errors.append(f"{where}: lang '{row['lang']}' differs from the sheet's language '{lang}'")
            continue
        if row.get("text_origin") not in TEXT_ORIGINS:
            out.errors.append(f"{where}: text_origin must be one of {', '.join(TEXT_ORIGINS)}")
            continue
        for key in ("id", "rule_key", "text"):
            if not row.get(key):
                out.errors.append(f"{where}: {key} is required")
                break
        else:
            case = {"id": row["id"], "rule_key": row["rule_key"], "lang": lang, "text": row["text"],
                    "text_origin": TEXT_ORIGINS[row["text_origin"]], "label": SHEET_LABELS[row["label"]], "reason": row["reason"],
                    "labelled_by": row["labelled_by"], "labelled_on": row["labelled_on"], "source": row["source"]}
            if row.get("note"):
                case["note"] = row["note"]
            out.rows.append(case)
    return out


def write_checked(rows: list[dict], out: Path) -> None:
    """Write to a temporary file beside the target, read it back with the harness's loader, then replace the target
    atomically, so an interrupted run leaves the earlier set intact."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp) / out.name
        staged.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        load_cases(staged, synthetic=False)  # raises EvalSetInvalid; nothing is moved
        os.replace(staged, out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sheet", type=Path, help="the filled-in sheet, named <lang>.csv")
    ap.add_argument("--out", type=Path, required=True, help="the evaluation set to write, named <lang>.jsonl")
    args = ap.parse_args(argv)
    lang = args.sheet.stem
    if not re.fullmatch(r"[a-z]{2}", lang) or args.out.stem != lang or args.out.suffix != ".jsonl":
        print("refused: the sheet must be <lang>.csv and --out <lang>.jsonl for the same language", file=sys.stderr)
        return 2
    try:
        rows = read_sheet(args.sheet.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, csv.Error) as exc:
        print(f"cannot read {args.sheet}: {exc}", file=sys.stderr)
        return 2
    result = convert(rows, lang)
    if not result.errors and not result.rows:
        result.errors.append("no row is labelled by a person yet")
    if result.errors:
        print(f"refused, nothing written ({len(result.errors)} problem(s)):", file=sys.stderr)
        for e in result.errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    try:
        write_checked(result.rows, args.out)
    except EvalSetInvalid as exc:
        print(f"refused, nothing written: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {len(result.rows)} labelled case(s) to {args.out}; {len(result.unlabelled)} row(s) not labelled "
          f"yet and left out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
