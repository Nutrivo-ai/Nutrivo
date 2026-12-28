"""#735: every `nutrivo` command of .github/workflows/content-staging.yml parses against the worker's CLI, so a new
required argument fails here and not on staging. Each step's own script runs in bash with a stub `uv` that records its
arguments, so quoting, $DRY and the second extraction pass are read as the runner reads them; no command itself runs."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from nutrivo_worker.cli import build_parser

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "content-staging.yml"
COMMAND = re.compile(r"\bnutrivo (?:sources|content|fixtures)\b")
STEPS = [s for s in yaml.safe_load(WORKFLOW.read_text())["jobs"]["content"]["steps"] if COMMAND.search(s.get("run", ""))]
CASES = [(s, dry) for s in STEPS for dry in ("", "--dry-run") if not dry or "$DRY" in s["run"]]
TERMS = "Extract candidate terms (K01/K02 for terms)"


def recorded(script: str, tmp_path: Path, dry: str, exit_code: int) -> list[list[str]]:
    """The arguments of each `nutrivo` call `script` makes when every call exits with `exit_code`."""
    calls, stub, cwd = tmp_path / "calls.jsonl", tmp_path / "bin" / "uv", tmp_path / "worker"
    stub.parent.mkdir(exist_ok=True)
    cwd.mkdir(exist_ok=True)
    calls.write_text("")
    record = "import json, sys; print(json.dumps(sys.argv[1:]))"     # the interpreter's path may hold spaces: no shebang
    stub.write_text(f"#!/bin/sh\n'{sys.executable}' -c '{record}' \"$@\" >> \"$STUB_CALLS\"\nexit \"$STUB_EXIT\"\n")
    stub.chmod(0o755)
    env = {"PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}", "DRY": dry, "DRAFT_ID": "2026.12-a",
           "STUB_CALLS": str(calls), "STUB_EXIT": str(exit_code)}
    subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=cwd, env=env, check=False,
                   capture_output=True, timeout=30)
    argvs = [json.loads(line) for line in calls.read_text().splitlines()]
    assert all(a[:3] == ["run", "--frozen", "nutrivo"] for a in argvs), argvs
    return [a[3:] for a in argvs]


def test_the_workflow_still_runs_nutrivo_commands():
    assert TERMS in [s["name"] for s in STEPS]


@pytest.mark.parametrize(("step", "dry"), CASES, ids=[f"{s['name']} {dry}".strip() for s, dry in CASES])
def test_every_command_parses_against_the_cli(step, dry, tmp_path):
    # A step whose calls succeed runs all of them; one whose first call fails may run a second pass.
    ok, failed = (recorded(step["run"], tmp_path, dry, code) for code in (0, 1))
    written = len(COMMAND.findall(step["run"]))
    assert max(len(ok), len(failed)) >= (1 if dry else written), "a command of this step was never reached"
    for argv in ok + failed:
        try:
            build_parser().parse_args(argv)
        except SystemExit:
            pytest.fail(f"content-staging.yml runs `nutrivo {' '.join(argv)}`, which the CLI refuses")


def test_terms_are_extracted_for_the_eu_node(tmp_path):
    (step,) = (s for s in STEPS if s["name"] == TERMS)
    (argv,) = recorded(step["run"], tmp_path, "", 0)
    assert build_parser().parse_args(argv).node == "EU"
