"""Tests for the `fixtures-run` step of .github/workflows/content-staging.yml: the release gate's draft fixture run
(K05, docs/12 §Running the pipeline on staging) can be recorded on staging, only on demand, never as a dry run.
Run: uv run --no-project --with pyyaml python -m unittest discover -s scripts/content -p 'test_*.py'"""
import os
import re
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "content-staging.yml"
DRAFTS_MIGRATION = ROOT / "supabase" / "migrations" / "20261026090545_content_staff_rpcs.sql"


def load():
    doc = yaml.safe_load(WORKFLOW.read_text())
    on = doc.get("on", doc.get(True))      # PyYAML reads the bare key `on` as True
    return on["workflow_dispatch"]["inputs"], doc["jobs"]["content"]


def step(job, name):
    return next(s for s in job["steps"] if s.get("name") == name)


CHECK = "Check the fixtures-run inputs"
RUN = "Run a draft's confirmed fixtures for the release gate (K05, T-210)"


class FixturesRun(unittest.TestCase):
    def setUp(self):
        self.inputs, self.job = load()

    def guard(self, draft_id, dry=""):
        env = {**os.environ, "DRAFT_ID": draft_id, "DRY": dry}
        return subprocess.run(["bash", "-eo", "pipefail", "-c", step(self.job, CHECK)["run"]],
                              env=env, capture_output=True, text=True)

    def test_offered_only_on_demand(self):
        self.assertIn("fixtures-run", self.inputs["steps"]["options"])
        self.assertEqual(self.inputs["steps"]["default"], "all")
        self.assertEqual(step(self.job, RUN)["if"], "env.STEPS == 'fixtures-run'")   # never part of `all`
        self.assertEqual(self.inputs["draft_id"]["type"], "string")

    def test_inputs_checked_before_staging_secrets_load(self):
        names = [s.get("name") or s.get("uses", "") for s in self.job["steps"]]
        infisical = next(i for i, n in enumerate(names) if "actions/infisical" in n)
        self.assertLess(names.index(CHECK), infisical)
        self.assertEqual(step(self.job, CHECK)["if"], "env.STEPS == 'fixtures-run'")

    def test_draft_id_never_interpolated_into_a_script(self):
        self.assertEqual(self.job["env"]["DRAFT_ID"], "${{ inputs.draft_id }}")
        for s in self.job["steps"]:
            self.assertNotIn("inputs.draft_id", s.get("run", ""))
        self.assertIn('--draft "$DRAFT_ID"', step(self.job, RUN)["run"])

    def test_runs_the_recording_command_and_keeps_its_report(self):
        self.assertIn("nutrivo fixtures run --draft", step(self.job, RUN)["run"])
        upload = next(s for s in self.job["steps"] if s.get("uses", "").startswith("actions/upload-artifact"))
        self.assertIn("fixtures-run.json", upload["with"]["path"])

    def test_guard_accepts_a_draft_id(self):
        self.assertEqual(self.guard("2026.12-a").returncode, 0)

    def test_guard_refuses_a_missing_or_malformed_id(self):
        for bad in ("", "2026.12", "2026.12-A", "2026.12-a; echo x", "../2026.12-a", "2026.12-a\n"):
            with self.subTest(bad=bad):
                self.assertNotEqual(self.guard(bad).returncode, 0)

    def test_guard_refuses_a_dry_run(self):
        result = self.guard("2026.12-a", dry="--dry-run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no dry run", result.stdout)

    def test_guard_matches_the_database_shape_of_a_draft_id(self):
        db = re.search(r"id\s+text primary key check \(id ~ '([^']+)'\)", DRAFTS_MIGRATION.read_text()).group(1)
        self.assertIn(db, step(self.job, CHECK)["run"])


if __name__ == "__main__":
    unittest.main()
