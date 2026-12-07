"""Tests for wait-for-earlier-runs.sh (the nightly and staging deploys never overlap), with gh replaced by a fake on PATH
that answers from JSON files through jq: no token, no network. Run:
python3 -m unittest discover -s scripts/deploy -p 'test_*.py'"""
import json, os, stat, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "wait-for-earlier-runs.sh")

# gh api <path> --jq <expr>: this run's record, or the workflow's in-progress runs (the next file in runs-*.json each
# call, the last one repeating), filtered by the script's own jq expression.
FAKE_GH = r"""#!/usr/bin/env bash
[ "$1" = api ] || { echo "unexpected gh $*" >&2; exit 2; }
path="$2"; expr="$4"
echo "$path" >> "$FAKE_DIR/calls.log"
case "$path" in
  */actions/runs/*)
    m=$(grep -c '/actions/runs/' "$FAKE_DIR/calls.log")
    [ -f "$FAKE_DIR/fail-me-$m" ] && { echo "HTTP 502" >&2; exit 1; }
    file="$FAKE_DIR/me.json";;
  */actions/workflows/*/runs\?*)
    n=$(grep -c 'workflows/' "$FAKE_DIR/calls.log"); file="$FAKE_DIR/runs-$n.json"
    [ -f "$FAKE_DIR/fail-$n" ] && { echo "HTTP 502" >&2; exit 1; }
    [ -f "$file" ] || file="$(ls "$FAKE_DIR"/runs-*.json | sort -V | tail -1)";;
  *) echo "unexpected path $path" >&2; exit 2;;
esac
jq -r "$expr" "$file"
"""

# A re-run: created at 02:00, its current attempt started at 15:00.
ME = {"id": 500, "created_at": "2026-12-07T02:00:10Z", "run_started_at": "2026-12-07T15:00:00Z"}


def run_entry(run_id, started_at, status="in_progress", created_at=None):
    return {"id": run_id, "status": status, "run_started_at": started_at, "created_at": created_at or started_at,
            "html_url": f"https://github.com/o/r/actions/runs/{run_id}"}


class WaitForEarlierRuns(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        bin_dir = os.path.join(self.dir, "bin")
        os.mkdir(bin_dir)
        gh = os.path.join(bin_dir, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        self.write("me.json", ME)
        self.env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_DIR": self.dir, "GH_TOKEN": "x",
                    "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "500", "WAIT_INTERVAL_SECONDS": "0"}

    def write(self, name, data):
        with open(os.path.join(self.dir, name), "w") as fh:
            json.dump(data, fh)

    def runs(self, *polls):
        for i, entries in enumerate(polls, start=1):
            self.write(f"runs-{i}.json", {"workflow_runs": entries})

    def wait(self, max_minutes="5"):
        return subprocess.run(["bash", SCRIPT, "deploy-staging.yml", max_minutes], env=self.env, capture_output=True,
                              text=True, timeout=30)

    def polls(self):
        with open(os.path.join(self.dir, "calls.log")) as fh:
            return [line for line in fh if "workflows/" in line]

    def test_nothing_in_progress_goes_at_once(self):
        self.runs([])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("no earlier deploy-staging.yml run queued or in progress", out.stdout)
        self.assertIn("/actions/workflows/deploy-staging.yml/runs?per_page=50", self.polls()[0])

    def test_waits_for_an_earlier_run_until_it_ends(self):
        earlier = run_entry(400, "2026-12-07T14:58:00Z")
        self.runs([earlier], [earlier], [])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.count("waiting for https://github.com/o/r/actions/runs/400"), 2)
        self.assertEqual(len(self.polls()), 3)

    def test_two_earlier_runs_in_turn_are_both_waited_for(self):
        running = run_entry(400, "2026-12-07T14:50:00Z")
        pending = run_entry(401, "2026-12-07T14:55:00Z", "pending")
        self.runs([running, pending], [pending], [])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("waiting for https://github.com/o/r/actions/runs/400 https://github.com/o/r/actions/runs/401",
                      out.stdout)
        self.assertIn("waiting for https://github.com/o/r/actions/runs/401\n", out.stdout)
        self.assertIn("no earlier deploy-staging.yml run queued or in progress", out.stdout)
        self.assertEqual(len(self.polls()), 3)

    def test_a_failed_lookup_while_waiting_is_retried(self):
        earlier = run_entry(400, "2026-12-07T14:58:00Z")
        self.runs([earlier], [earlier], [earlier], [])
        open(os.path.join(self.dir, "fail-2"), "w").close()
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::lookup of deploy-staging.yml runs failed (1)", out.stdout)
        self.assertIn("no earlier deploy-staging.yml run queued or in progress", out.stdout)
        self.assertEqual(len(self.polls()), 4)

    def test_five_failed_lookups_in_a_row_carry_on_with_a_warning(self):
        self.runs([run_entry(400, "2026-12-07T14:58:00Z")])
        for n in range(1, 6):
            open(os.path.join(self.dir, f"fail-{n}"), "w").close()
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::giving up after 5 failed lookups, carrying on", out.stdout)
        self.assertEqual(len(self.polls()), 5)

    def test_a_later_run_is_not_waited_for_so_two_runs_never_wait_for_each_other(self):
        self.runs([run_entry(600, "2026-12-07T15:05:00Z")])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("waiting", out.stdout)
        self.assertEqual(len(self.polls()), 1)

    def test_queued_pending_and_waiting_runs_are_waited_for_and_completed_ones_are_not(self):
        for status in ("queued", "pending", "waiting", "requested"):
            with self.subTest(status=status):
                self.runs([run_entry(400, "2026-12-07T14:58:00Z", status)], [])
                self.assertIn("waiting for https://github.com/o/r/actions/runs/400", self.wait().stdout)
                os.remove(os.path.join(self.dir, "calls.log"))
        self.runs([run_entry(400, "2026-12-07T14:58:00Z", "completed")])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_a_rerun_compares_attempt_start_times_not_creation(self):
        # A deploy created at 14:30 is still running when this nightly, created at 02:00, is re-run at 15:00: it
        # started first, so the re-run waits for it. By created_at it would look later and slip through.
        self.runs([run_entry(400, "2026-12-07T14:30:00Z")], [])
        self.assertIn("waiting for https://github.com/o/r/actions/runs/400", self.wait().stdout)
        # And a run created before this one's first attempt but re-run after this attempt started is not waited for.
        os.remove(os.path.join(self.dir, "calls.log"))
        self.runs([run_entry(401, "2026-12-07T15:10:00Z", created_at="2026-12-07T01:00:00Z")])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_a_tie_in_start_time_goes_to_the_lower_run_id(self):
        same = ME["run_started_at"]
        self.runs([run_entry(400, same)], [])
        self.assertIn("waiting for https://github.com/o/r/actions/runs/400", self.wait().stdout)
        os.remove(os.path.join(self.dir, "calls.log"))
        self.runs([run_entry(600, same)])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_a_run_with_no_start_time_yet_counts_from_its_creation(self):
        self.runs([run_entry(400, None, "queued", created_at="2026-12-07T14:00:00Z")], [])
        self.assertIn("waiting for https://github.com/o/r/actions/runs/400", self.wait().stdout)
        # Created after this attempt started: later, so not waited for (no null-is-earliest loop).
        os.remove(os.path.join(self.dir, "calls.log"))
        self.runs([run_entry(401, None, "pending", created_at="2026-12-07T15:30:00Z")])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_a_failed_lookup_of_this_run_is_retried(self):
        self.runs([run_entry(400, "2026-12-07T14:58:00Z")], [])
        open(os.path.join(self.dir, "fail-me-1"), "w").close()
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::lookup of this run failed (1)", out.stdout)
        self.assertIn("waiting for https://github.com/o/r/actions/runs/400", out.stdout)

    def test_five_failed_lookups_of_this_run_carry_on_with_a_warning(self):
        self.runs([run_entry(400, "2026-12-07T14:58:00Z")])
        for n in range(1, 6):
            open(os.path.join(self.dir, f"fail-me-{n}"), "w").close()
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::giving up after 5 failed lookups of this run, carrying on", out.stdout)

    def test_its_own_run_is_ignored(self):
        self.runs([run_entry(500, "2026-12-07T14:00:00Z")])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_after_the_limit_it_carries_on_with_a_warning_never_a_failure(self):
        self.runs([run_entry(400, "2026-12-07T14:58:00Z")])
        out = self.wait(max_minutes="0")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::still in progress after 0 min, carrying on: https://github.com/o/r/actions/runs/400",
                      out.stdout)


if __name__ == "__main__":
    unittest.main()
