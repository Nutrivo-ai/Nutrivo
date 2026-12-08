"""Tests of scripts/load/render_run.py (the nightly load from Render Frankfurt) with a stubbed Render API, and of
run.sh's refusal to run the staging profile anywhere but GitHub Actions or the Render job. Run by make verify-fast."""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_run as rr  # noqa: E402

HERE = Path(__file__).resolve().parent
SID, OWNER, JOB, DEP = "crn-load", "tea-owner", "job-abcdefghij0123456789", "dep-1"
NONCE = "gh-123-1"


def reports(root: Path) -> Path:
    (root / "load").mkdir(parents=True, exist_ok=True)
    (root / "LOAD.md").write_text("# Load\n| budget | met |\n")
    (root / "load.xml").write_text("<testsuites/>\n")
    (root / "load" / "rpc_p95_ms.json").write_text(json.dumps({"p95": 120, "samples": list(range(500))}))
    (root / "load" / "summary.json").write_text("[]\n")
    (root / "load" / "web.log").write_text("not part of the report\n")
    return root


class FakeRender:
    """Answers the Render API calls render_run makes, from a script of job statuses, and records every call."""

    def __init__(self, job_statuses, log_messages, service=None, deploy_answer=201, deploy_statuses=("build_in_progress", "live"),
                 log_page=3, logs_late=0, build_log=None, build_log_status=200):
        self.calls: list[tuple[str, str, dict | None]] = []
        self.job_statuses = list(job_statuses)
        self.deploy_statuses = list(deploy_statuses)
        self.messages = log_messages
        self.service = service or {"id": SID, "type": "cron_job", "name": "nutrivo-load-staging", "ownerId": OWNER,
                                   "suspended": "not_suspended", "serviceDetails": {"region": "frankfurt"}}
        self.deploy_answer, self.log_page, self.logs_late = deploy_answer, log_page, logs_late
        self.build_log = build_log if build_log is not None else []
        self.build_log_status = build_log_status

    def __call__(self, method, url, body):
        u = urllib.parse.urlparse(url)
        path, q = u.path.removeprefix("/v1"), urllib.parse.parse_qs(u.query)
        self.calls.append((method, path, body))
        if (method, path) == ("GET", f"/services/{SID}"):
            return 200, self.service
        if (method, path) == ("POST", f"/services/{SID}/deploys"):
            return (201, {"id": DEP, "status": "created"}) if self.deploy_answer == 201 else (202, None)
        if (method, path) == ("GET", f"/services/{SID}/deploys"):
            return 200, [{"deploy": {"id": DEP, "status": "created"}, "cursor": "c"}]
        if (method, path) == ("GET", f"/services/{SID}/deploys/{DEP}"):
            st = self.deploy_statuses.pop(0) if len(self.deploy_statuses) > 1 else self.deploy_statuses[0]
            return 200, {"id": DEP, "status": st, "commit": {"id": "abc"}, "buildId": "bld-1",
                         "createdAt": "2026-12-07T11:02:03Z", "finishedAt": "2026-12-07T11:02:40Z"}
        if (method, path) == ("POST", f"/services/{SID}/jobs"):
            return 201, {"id": JOB, "serviceId": SID, "startCommand": body["startCommand"], "planId": "plan-crn-007",
                         "status": "pending", "createdAt": "2026-12-06T02:30:00Z"}
        if (method, path) == ("GET", f"/services/{SID}/jobs/{JOB}"):
            st = self.job_statuses.pop(0) if len(self.job_statuses) > 1 else self.job_statuses[0]
            return 200, {"id": JOB, "status": st, "createdAt": "2026-12-06T02:30:00Z", "startedAt": "2026-12-06T02:31:00Z"}
        if (method, path) == ("POST", f"/services/{SID}/jobs/{JOB}/cancel"):
            return 200, {"id": JOB, "status": "canceled"}
        if (method, path) == ("GET", "/logs") and q.get("type") == ["build"]:
            assert q["ownerId"] == [OWNER] and q["resource"] == [SID] and q["build"] == ["bld-1"], q
            assert q["startTime"] == ["2026-12-07T11:01:03Z"] and q["endTime"] == ["2026-12-07T11:03:40Z"], q
            if self.build_log_status != 200:
                return self.build_log_status, {"message": "logs unavailable"}
            return 200, {"hasMore": False, "logs": [{"id": str(i), "message": m} for i, m in enumerate(self.build_log)]}
        if (method, path) == ("GET", "/logs"):
            assert q["ownerId"] == [OWNER] and q["resource"] == [JOB] and q["direction"] == ["forward"], q
            if self.logs_late:
                self.logs_late -= 1
                return 200, {"hasMore": False, "nextStartTime": "", "nextEndTime": "", "logs": []}
            page = int(q.get("startTime", ["0"])[0]) if q["startTime"][0].isdigit() else 0
            chunk = self.messages[page:page + self.log_page]
            more = page + self.log_page < len(self.messages)
            return 200, {"hasMore": more, "nextStartTime": str(page + self.log_page), "nextEndTime": "end",
                         "logs": [{"id": str(i), "message": m, "timestamp": "t", "labels": []} for i, m in enumerate(chunk)]}
        return 404, {"message": f"no route {method} {path}"}


def args(out: Path, **kw) -> argparse.Namespace:
    base = dict(service=SID, nonce=NONCE, out=str(out), summary=None, expect_name="nutrivo-load-staging",
                region="frankfurt", expect_commit="abc", entry="/repo/scripts/load/render-job.sh", deploy=True, echo=True,
                deploy_timeout=100, job_timeout=100, logs_timeout=100, poll=1)
    base.update(kw)
    return argparse.Namespace(**base)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def emitted(src: Path, nonce: str = NONCE) -> list[str]:
    return rr.emit_lines(rr.pack(rr.report_files(src)), nonce)


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_round_trip_writes_the_report_where_run_sh_does(self):
        src = reports(self.tmp / "src")
        lines = emitted(src)
        self.assertTrue(lines[0].startswith(f"{rr.BEGIN} {NONCE} "))
        self.assertEqual(lines[-1], f"{rr.END} {NONCE}")
        self.assertTrue(all(len(line) < 200 for line in lines), "every log line is bounded")
        out = self.tmp / "out"
        # Shuffled, with repeats and other output between them, as a log API may return them.
        noisy = ["Running 7 tests", *reversed(lines), lines[3], "  ok 1 [nfr:performance.rpc_p95_ms]"]
        written = rr.unpack(rr.decode(noisy, NONCE), out)
        self.assertEqual(sorted(written), ["LOAD.md", "load.xml", "load/rpc_p95_ms.json", "load/summary.json"])
        for name in written:
            self.assertEqual((out / name).read_bytes(), (src / name).read_bytes())
        self.assertFalse((out / "load" / "web.log").exists())

    def test_packing_is_deterministic(self):
        src = reports(self.tmp / "src")
        self.assertEqual(rr.pack(rr.report_files(src)), rr.pack(rr.report_files(src)))

    def test_another_runs_report_is_ignored(self):
        src = reports(self.tmp / "src")
        with self.assertRaisesRegex(rr.RenderError, "no complete report"):
            rr.decode(emitted(src, "gh-999-1"), NONCE)

    def test_a_missing_line_or_altered_content_is_refused(self):
        lines = emitted(reports(self.tmp / "src"))
        with self.assertRaisesRegex(rr.RenderError, "missing 1 of"):
            rr.decode([x for x in lines if not x.startswith(f"{rr.CHUNK} {NONCE} 0 ")], NONCE)
        begin = lines[0].split(" ")
        begin[2] = "0" * 64
        with self.assertRaisesRegex(rr.RenderError, "digest"):
            rr.decode([" ".join(begin), *lines[1:]], NONCE)

    def test_an_unexpected_path_in_the_report_is_refused(self):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as tar:
            info = tarfile.TarInfo("../escape.json")
            info.size = 2
            tar.addfile(info, io.BytesIO(b"{}"))
        import gzip
        with self.assertRaisesRegex(rr.RenderError, "unexpected entry"):
            rr.unpack(gzip.compress(raw.getvalue()), self.tmp / "out")
        self.assertFalse((self.tmp / "escape.json").exists())

    def test_a_bad_nonce_or_an_oversized_report_is_refused(self):
        with self.assertRaises(ValueError):
            rr.emit_lines(b"x", "a b")
        with self.assertRaises(ValueError):
            rr.emit_lines(b"x" * (rr.MAX_PACKED + 1), NONCE)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.lines = ["Running 7 tests using 1 worker", *emitted(reports(self.tmp / "src")), "done"]
        self.out = self.tmp / "reports"
        self.log: list[str] = []

    def go(self, fake, **kw):
        clock = Clock()
        render = rr.Render(fake, "https://api.render.test/v1", sleep=clock.sleep, clock=clock)
        return rr.run(args(self.out, **kw), render, self.log.append)

    def test_a_successful_run_deploys_starts_the_job_polls_and_writes_the_report(self):
        fake = FakeRender(["pending", "running", "running", "succeeded"], self.lines)
        summary = self.tmp / "summary.md"
        self.assertEqual(self.go(fake, summary=str(summary)), 0)
        self.assertTrue((self.out / "LOAD.md").is_file() and (self.out / "load" / "rpc_p95_ms.json").is_file())
        self.assertIn("# Load", summary.read_text())
        made = [(m, p) for m, p, _ in fake.calls if m == "POST"]
        self.assertEqual(made, [("POST", f"/services/{SID}/deploys"), ("POST", f"/services/{SID}/jobs")])
        job_body = [b for m, p, b in fake.calls if p == f"/services/{SID}/jobs"][0]
        self.assertEqual(job_body, {"startCommand": f"/repo/scripts/load/render-job.sh {NONCE}"})
        deploy_body = [b for m, p, b in fake.calls if p == f"/services/{SID}/deploys" and m == "POST"][0]
        self.assertNotIn("commitId", deploy_body, "Render does not take a commit for a cron job")
        self.assertIn("Running 7 tests using 1 worker", self.log, "the job's own output is shown in the nightly")
        self.assertFalse(any(x.startswith(rr.CHUNK) for x in self.log), "the encoded report is not echoed")

    def test_a_failed_job_still_writes_its_report_and_fails(self):
        fake = FakeRender(["running", "failed"], self.lines)
        self.assertEqual(self.go(fake), 1)
        self.assertTrue((self.out / "LOAD.md").is_file())

    def test_a_queued_deploy_is_found_and_a_failed_deploy_stops_before_any_job(self):
        fake = FakeRender(["succeeded"], self.lines, deploy_answer=202)
        self.assertEqual(self.go(fake), 0)
        self.assertIn(("GET", f"/services/{SID}/deploys"), [(m, p) for m, p, _ in fake.calls])
        fake = FakeRender(["succeeded"], self.lines, deploy_statuses=("build_in_progress", "build_failed"))
        self.assertEqual(self.go(fake), 1)
        self.assertNotIn(("POST", f"/services/{SID}/jobs"), [(m, p) for m, p, _ in fake.calls])

    def test_a_failed_build_shows_its_build_log_and_writes_a_not_measured_report(self):
        # Issue 479: the first Render run ended build_failed and the nightly showed no cause and no LOAD.md.
        build = [f"#{i} step {i}" for i in range(250)] + ["", "ERROR: failed to solve: exit code: 1"]
        fake = FakeRender(["succeeded"], self.lines, deploy_statuses=("build_failed",), build_log=build)
        summary = self.tmp / "summary.md"
        self.assertEqual(self.go(fake, summary=str(summary)), 1)
        self.assertIn("ERROR: failed to solve: exit code: 1", self.log)
        self.assertNotIn("#0 step 0", self.log, "only the build log's tail is shown")
        self.assertEqual(sum(1 for x in self.log if x.startswith("#")), rr.BUILD_LOG_TAIL - 1)
        self.assertTrue(any(x.startswith("::group::Render build log of dep-1") for x in self.log))
        self.assertIn("::error::render: deploy dep-1 ended build_failed", self.log)
        report = (self.out / "LOAD.md").read_text()
        self.assertIn("Not measured", report)
        self.assertIn("deploy dep-1 ended build_failed", report)
        self.assertIn("Not measured", summary.read_text())
        self.assertNotIn(("POST", f"/services/{SID}/jobs"), [(m, p) for m, p, _ in fake.calls])

    def test_a_failed_build_whose_log_cannot_be_read_still_fails_with_its_reason(self):
        fake = FakeRender(["succeeded"], self.lines, deploy_statuses=("build_failed",), build_log_status=500)
        self.assertEqual(self.go(fake), 1)
        self.assertTrue(any(x.startswith("render: the build log could not be read") for x in self.log))
        report = (self.out / "LOAD.md").read_text()
        self.assertIn("deploy dep-1 ended build_failed", report)
        self.assertIn("could not be read", report)
        self.assertNotIn("in the group", report, "no pointer to a log group that was not printed")

    def test_any_other_render_failure_still_writes_a_not_measured_report(self):
        # The review of #486: a deploy that never goes live, or the wrong service, ends with LOAD.md too.
        clock = Clock()
        fake = FakeRender(["succeeded"], self.lines, deploy_statuses=("build_in_progress",))
        render = rr.Render(fake, "https://api.render.test/v1", sleep=clock.sleep, clock=clock)
        self.assertEqual(rr.run_reported(args(self.out, deploy_timeout=5), render, self.log.append), 1)
        self.assertTrue(any(x.startswith("::error::render: deploy dep-1 was not live") for x in self.log))
        report = (self.out / "LOAD.md").read_text()
        self.assertIn("the load did not run on Render", report)
        self.assertIn("was not live after 5 s", report)
        self.assertNotIn(("POST", f"/services/{SID}/jobs"), [(m, p) for m, p, _ in fake.calls])

    def test_render_output_never_runs_as_a_workflow_command(self):
        # The review of #486: the runner trims leading whitespace before it parses ::command::, so Render's lines are
        # printed between ::stop-commands::<token> and ::<token>::, with a fresh token each time.
        build = ["step 1", "::error::not ours", "::stop-commands::x", "::add-mask::y", "ERROR: failed"]
        fake = FakeRender(["succeeded"], self.lines, deploy_statuses=("build_failed",), build_log=build)
        self.assertEqual(self.go(fake), 1)
        stop = [i for i, x in enumerate(self.log) if x.startswith("::stop-commands::")]  # ours first, then the log's
        token = self.log[stop[0]].removeprefix("::stop-commands::")
        self.assertRegex(token, r"^[0-9a-f]{32}$")
        end = self.log.index(f"::{token}::")
        self.assertEqual(self.log[stop[0] + 1:end], build)
        self.assertGreater(self.log.index("::error::render: deploy dep-1 ended build_failed"), end,
                           "our own ::error:: comes after commands are back on")
        self.log.clear()
        self.out = self.tmp / "reports2"
        job_out = ["::error::from the job", *self.lines[1:]]
        self.assertEqual(self.go(FakeRender(["succeeded"], job_out)), 0)
        stop = [i for i, x in enumerate(self.log) if x.startswith("::stop-commands::")]
        token = self.log[stop[0]].removeprefix("::stop-commands::")
        self.assertLess(stop[0], self.log.index("::error::from the job"))
        self.assertLess(self.log.index("::error::from the job"), self.log.index(f"::{token}::"))

    def test_an_unexpected_answer_still_writes_a_not_measured_report(self):
        # The review of #486: a 200 with an odd body (no ownerId) raised a KeyError past run_reported.
        clock = Clock()
        fake = FakeRender(["succeeded"], self.lines)
        del fake.service["ownerId"]
        render = rr.Render(fake, "https://api.render.test/v1", sleep=clock.sleep, clock=clock)
        self.assertEqual(rr.run_reported(args(self.out), render, self.log.append), 1)
        self.assertTrue(any(x.startswith("::error::render: KeyError") for x in self.log))
        self.assertIn("the load did not run on Render", (self.out / "LOAD.md").read_text())
        self.assertIn("KeyError('ownerId')", (self.out / "LOAD.md").read_text())

    def test_a_step_timeout_while_the_job_runs_still_writes_a_not_measured_report_and_stops(self):
        # The third review of #486: the step's timeout-minutes signals the process (KeyboardInterrupt) and the step
        # fails, so the issue opens; LOAD.md must be there, the job is cancelled and the interrupt still propagates.
        clock = Clock()
        fake = FakeRender(["running"], self.lines)
        real = fake.__call__

        def interrupt_on_poll(method, url, body):
            if method == "GET" and url.endswith(f"/jobs/{JOB}"):
                raise KeyboardInterrupt
            return real(method, url, body)
        render = rr.Render(interrupt_on_poll, "https://api.render.test/v1", sleep=clock.sleep, clock=clock)
        with self.assertRaises(KeyboardInterrupt):
            rr.run_reported(args(self.out), render, self.log.append)
        self.assertIn(("POST", f"/services/{SID}/jobs/{JOB}/cancel"), [(m, p) for m, p, _ in fake.calls])
        report = (self.out / "LOAD.md").read_text()
        self.assertIn("no report came back from Render", report)
        self.assertIn("timed out or the workflow was cancelled", report)

    def test_a_failure_after_the_job_started_says_its_report_did_not_come_back(self):
        clock = Clock()
        fake = FakeRender(["succeeded"], self.lines)
        real = fake.__call__

        def refuse_logs(method, url, body):
            return (403, {"message": "forbidden"}) if "/logs" in url else real(method, url, body)
        render = rr.Render(refuse_logs, "https://api.render.test/v1", sleep=clock.sleep, clock=clock)
        self.assertEqual(rr.run_reported(args(self.out), render, self.log.append), 1)
        report = (self.out / "LOAD.md").read_text()
        self.assertIn("no report came back from Render", report)
        self.assertIn("answered 403", report)

    def test_a_job_past_its_timeout_is_cancelled(self):
        fake = FakeRender(["running"], self.lines)
        self.assertEqual(self.go(fake, job_timeout=5), 1)
        self.assertIn(("POST", f"/services/{SID}/jobs/{JOB}/cancel"), [(m, p) for m, p, _ in fake.calls])
        self.assertIn("Not measured", (self.out / "LOAD.md").read_text())

    def test_logs_that_arrive_late_are_waited_for_and_missing_ones_fail(self):
        fake = FakeRender(["succeeded"], self.lines, logs_late=2)
        self.assertEqual(self.go(fake), 0)
        fake = FakeRender(["succeeded"], ["the run crashed before its report"])
        self.assertEqual(self.go(fake, logs_timeout=3), 1)
        self.assertIn("the run crashed before its report", self.log)
        self.assertIn("no report came back from Render", (self.out / "LOAD.md").read_text())
        self.assertIn("Not measured", (self.out / "LOAD.md").read_text())

    def test_only_the_frankfurt_load_cron_job_is_run(self):
        for service in (
            {"type": "background_worker", "name": "nutrivo-worker-prod", "serviceDetails": {"region": "frankfurt"}},
            {"type": "cron_job", "name": "nutrivo-load-staging", "serviceDetails": {"region": "oregon"}},
            {"type": "cron_job", "name": "something-else", "serviceDetails": {"region": "frankfurt"}},
        ):
            fake = FakeRender(["succeeded"], self.lines, service={**service, "ownerId": OWNER})
            with self.assertRaises(rr.RenderError):
                self.go(fake)
            self.assertEqual([m for m, _, _ in fake.calls], ["GET"], "nothing is started")

    def test_transient_answers_are_retried_and_a_refusal_is_not(self):
        answers = iter([(503, None), (200, {"ok": 1})])
        clock = Clock()
        render = rr.Render(lambda m, u, b: next(answers), sleep=clock.sleep, clock=clock)
        self.assertEqual(render.call("GET", "/x")[1], {"ok": 1})
        render = rr.Render(lambda m, u, b: (401, {"message": "unauthorized"}), sleep=clock.sleep, clock=clock)
        with self.assertRaisesRegex(rr.RenderError, "401: unauthorized"):
            render.call("POST", "/services/x/jobs", {"startCommand": "x"}, ok=(201,))

    def test_logs_follow_has_more(self):
        fake = FakeRender(["succeeded"], [str(i) for i in range(10)], log_page=3)
        render = rr.Render(fake, "https://api.render.test/v1")
        self.assertEqual(render.logs(OWNER, JOB, "0", "end"), [str(i) for i in range(10)])


class RunShRefusesStaging(unittest.TestCase):
    """run.sh's staging profile runs only in GitHub Actions or in the Render job (CLAUDE.md 11)."""

    def run_sh(self, env):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "scripts" / "load").mkdir(parents=True)
        shutil.copy(HERE / "run.sh", root / "scripts" / "load" / "run.sh")
        clean = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "LOAD_RUNNER", "RENDER", "APP_BASE_URL")}
        return subprocess.run(["bash", str(root / "scripts" / "load" / "run.sh"), "staging"], env={**clean, **env},
                              capture_output=True, text=True, timeout=60)

    def test_refused_on_a_laptop_or_with_only_one_of_the_two_render_variables(self):
        for env in ({}, {"LOAD_RUNNER": "render"}, {"RENDER": "true"}, {"LOAD_RUNNER": "github", "RENDER": "true"}):
            r = self.run_sh(env)
            self.assertEqual(r.returncode, 2, env)
            self.assertIn("runs only in GitHub Actions or the Render job", r.stderr)

    def test_accepted_in_the_render_job(self):
        r = self.run_sh({"LOAD_RUNNER": "render", "RENDER": "true"})
        self.assertNotIn("runs only in", r.stderr)
        self.assertIn("APP_BASE_URL", r.stderr, "it went on to read the staging variables")


class RenderJob(unittest.TestCase):
    def test_the_cron_schedule_without_a_nonce_loads_nothing(self):
        r = subprocess.run(["bash", str(HERE / "render-job.sh")], capture_output=True, text=True, timeout=30,
                           env={k: v for k, v in os.environ.items() if k not in ("LOAD_RUNNER", "RENDER")})
        self.assertEqual(r.returncode, 0)
        self.assertIn("runs only when nightly.yml's staging-load starts it", r.stdout)

    def test_emit_prints_the_report_from_the_command_line(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        src = reports(tmp / "reports")
        r = subprocess.run([sys.executable, str(HERE / "render_run.py"), "emit", "--nonce", NONCE, "--reports", str(src)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        rr.unpack(rr.decode(r.stdout.splitlines(), NONCE), tmp / "out")
        self.assertEqual((tmp / "out" / "LOAD.md").read_text(), (src / "LOAD.md").read_text())


if __name__ == "__main__":
    unittest.main()
