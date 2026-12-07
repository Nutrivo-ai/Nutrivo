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
  */actions/runs/*) file="$FAKE_DIR/me.json";;
  */actions/workflows/*/runs\?status=in_progress*)
    n=$(grep -c 'workflows/' "$FAKE_DIR/calls.log"); file="$FAKE_DIR/runs-$n.json"
    [ -f "$file" ] || file="$(ls "$FAKE_DIR"/runs-*.json | sort -V | tail -1)";;
  *) echo "unexpected path $path" >&2; exit 2;;
esac
jq -r "$expr" "$file"
"""

ME = {"id": 500, "created_at": "2026-12-07T02:00:10Z"}


def run_entry(run_id, created_at):
    return {"id": run_id, "created_at": created_at, "html_url": f"https://github.com/o/r/actions/runs/{run_id}"}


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
        self.assertIn("no earlier deploy-staging.yml run in progress", out.stdout)
        self.assertIn("/actions/workflows/deploy-staging.yml/runs?status=in_progress", self.polls()[0])

    def test_waits_for_an_earlier_run_until_it_ends(self):
        earlier = run_entry(400, "2026-12-07T01:58:00Z")
        self.runs([earlier], [earlier], [])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.count("waiting for https://github.com/o/r/actions/runs/400"), 2)
        self.assertEqual(len(self.polls()), 3)

    def test_a_later_run_is_not_waited_for_so_two_runs_never_wait_for_each_other(self):
        self.runs([run_entry(600, "2026-12-07T02:05:00Z")])
        out = self.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("waiting", out.stdout)
        self.assertEqual(len(self.polls()), 1)

    def test_its_own_run_is_ignored(self):
        self.runs([run_entry(500, "2026-12-07T01:00:00Z")])
        self.assertNotIn("waiting", self.wait().stdout)

    def test_after_the_limit_it_carries_on_with_a_warning_never_a_failure(self):
        self.runs([run_entry(400, "2026-12-07T01:58:00Z")])
        out = self.wait(max_minutes="0")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("::warning::still in progress after 0 min, carrying on: https://github.com/o/r/actions/runs/400",
                      out.stdout)


if __name__ == "__main__":
    unittest.main()
