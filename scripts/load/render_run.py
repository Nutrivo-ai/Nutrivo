#!/usr/bin/env python3
"""The nightly staging load test from Frankfurt, on Render (founder decision in session, 6 Dec 2026).

A GitHub runner sits in the US, where the network floor alone (p50 165 ms) uses most of the 300 ms budgets, so the load
runs in Render's Frankfurt region, next to staging, as a one-off job of the cron job service `nutrivo-load-staging`
(render.yaml). Two halves, stdlib only:

  emit  (in the Render job, scripts/load/render-job.sh): prints reports/LOAD.md, reports/load.xml and
        reports/load/*.json to stdout as one gzipped tar, base64 in bounded lines between markers that carry the run's
        nonce. Render keeps the job's stdout as its logs; no storage and no secret is added.
  run   (in nightly.yml's staging-load): checks the service is the Frankfurt load cron job, deploys its latest commit,
        starts a one-off job running the load, polls it to a terminal state with a bounded timeout (cancelling it on a
        timeout or a cancelled workflow), reads the job's logs back, and decodes the report into reports/ exactly where
        scripts/load/run.sh writes it on a GitHub runner. Exit 0 only when the job succeeded and the report arrived.

Render public API v1 (https://api.render.com/v1, `Authorization: Bearer <RENDER_API_KEY>`), every call as documented in
https://api-docs.render.com/openapi/render-public-api-1.json:
  GET  /services/{id}                       retrieve-service: type, ownerId, serviceDetails.region
  POST /services/{id}/deploys               create-deploy: 201 with the deploy, or 202 Queued with no body
                                            (commitId is "Not supported for cron jobs": the latest commit of the branch)
  GET  /services/{id}/deploys?limit=        list-deploys: [{deploy, cursor}], to find a queued deploy
  GET  /services/{id}/deploys/{deployId}    retrieve-deploy
  POST /services/{id}/jobs                  post-job {startCommand}: a one-off job on the service's latest build, with
                                            its environment (https://render.com/docs/one-off-jobs)
  GET  /services/{id}/jobs/{jobId}          retrieve-job: status pending | running | succeeded | failed | canceled
  POST /services/{id}/jobs/{jobId}/cancel   cancel-job
  GET  /logs?ownerId&resource&direction&startTime&endTime&limit[&type&build]
                                            list-logs: {hasMore, nextStartTime, nextEndTime, logs[{message, ...}]};
                                            type=build and build=<deploy.buildId> give a failed deploy's build log
A cron job's own run (POST /cron-jobs/{id}/runs) has no retrieve endpoint in the API, so its status could not be
polled: the one-off job can, and its logs are filtered by its id (a log resource "is the id of a server, cronjob, job").
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import secrets
import signal
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

API = "https://api.render.com/v1"
BEGIN, CHUNK, END = "NUTRIVO-LOAD-REPORT-BEGIN", "NUTRIVO-LOAD-REPORT", "NUTRIVO-LOAD-REPORT-END"
LINE = 120                      # base64 characters per log line: well inside any log line limit
MAX_PACKED = 4 * 1024 * 1024    # a report larger than this (gzipped) is refused rather than flooding the logs
NONCE = re.compile(r"^[A-Za-z0-9_.-]{8,80}$")
# What the report may contain, as paths under reports/: nothing else is ever written by `run`.
ALLOWED = re.compile(r"^(LOAD\.md|load\.xml|load/[A-Za-z0-9_.-]+\.json)$")
DEPLOY_OK = {"live"}
DEPLOY_FAILED = {"deactivated", "build_failed", "update_failed", "canceled", "pre_deploy_failed"}
JOB_DONE = {"succeeded", "failed", "canceled"}


class RenderError(RuntimeError):
    pass


class DeployFailed(RenderError):
    """A deploy that ended in a failed state, with the deploy as Render returned it (its buildId, its times)."""

    def __init__(self, message: str, deploy: dict):
        super().__init__(message)
        self.deploy = deploy


BUILD_LOG_TAIL = 200            # the last lines of a failed build's log shown in the nightly: the error is at the end


# --- emit (inside the Render job) -----------------------------------------------------------------------------------

def report_files(reports: Path) -> list[tuple[str, Path]]:
    """The report's files as (name under reports/, path), in a stable order."""
    out = []
    for name in ("LOAD.md", "load.xml"):
        if (reports / name).is_file():
            out.append((name, reports / name))
    for p in sorted((reports / "load").glob("*.json")) if (reports / "load").is_dir() else []:
        if p.is_file():
            out.append((f"load/{p.name}", p))
    return [(n, p) for n, p in out if ALLOWED.match(n)]


def pack(files: list[tuple[str, Path]]) -> bytes:
    """A gzipped tar of the files, with fixed metadata so the same reports always pack to the same bytes."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, path in files:
            data = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), 0o644, 0
            tar.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), mtime=0)


def emit_lines(packed: bytes, nonce: str) -> list[str]:
    if not NONCE.match(nonce):
        raise ValueError(f"nonce {nonce!r} must match {NONCE.pattern}")
    if len(packed) > MAX_PACKED:
        raise ValueError(f"the packed report is {len(packed)} bytes, over the {MAX_PACKED} limit")
    text = base64.b64encode(packed).decode()
    chunks = [text[i:i + LINE] for i in range(0, len(text), LINE)]
    digest = hashlib.sha256(packed).hexdigest()
    return ([f"{BEGIN} {nonce} {digest} {len(chunks)}"]
            + [f"{CHUNK} {nonce} {i} {c}" for i, c in enumerate(chunks)]
            + [f"{END} {nonce}"])


# --- decode (in the nightly) ----------------------------------------------------------------------------------------

def decode(messages: list[str], nonce: str) -> bytes:
    """The packed report from the job's log messages, in any order and with repeats; checked against its digest."""
    begin = None
    chunks: dict[int, str] = {}
    ended = False
    for message in messages:
        parts = message.strip().split(" ")
        if len(parts) == 4 and parts[0] == BEGIN and parts[1] == nonce:
            begin = (parts[2], int(parts[3]))
        elif len(parts) == 4 and parts[0] == CHUNK and parts[1] == nonce and parts[2].isdigit():
            chunks[int(parts[2])] = parts[3]
        elif len(parts) == 2 and parts[0] == END and parts[1] == nonce:
            ended = True
    if begin is None or not ended:
        raise RenderError("the job's logs hold no complete report (no begin or end marker for this run)")
    digest, total = begin
    missing = [i for i in range(total) if i not in chunks]
    if missing:
        raise RenderError(f"the report is missing {len(missing)} of {total} lines (first: {missing[0]})")
    packed = base64.b64decode("".join(chunks[i] for i in range(total)), validate=True)
    if hashlib.sha256(packed).hexdigest() != digest:
        raise RenderError("the report's digest does not match: the logs were cut or altered")
    return packed


def unpack(packed: bytes, reports: Path) -> list[str]:
    """Writes each allowed regular file of the packed report under reports/; anything else is refused."""
    written = []
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(packed)), mode="r:") as tar:
        members = tar.getmembers()
        for m in members:
            if not m.isfile() or not ALLOWED.match(m.name):
                raise RenderError(f"the report holds an unexpected entry {m.name!r}")
        for m in members:
            target = reports / m.name
            target.parent.mkdir(parents=True, exist_ok=True)
            fh = tar.extractfile(m)
            assert fh is not None
            target.write_bytes(fh.read())
            written.append(m.name)
    return written


# --- the Render API -------------------------------------------------------------------------------------------------

Transport = Callable[[str, str, "dict | None"], "tuple[int, object]"]


def urllib_transport(token: str) -> Transport:
    def call(method: str, url: str, body: dict | None) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw.strip() else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw) if raw.strip() else None
            except ValueError:
                return e.code, None
    return call


class Render:
    def __init__(self, transport: Transport, api: str = API, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, retries: int = 4):
        self.transport, self.api, self.sleep, self.clock, self.retries = transport, api.rstrip("/"), sleep, clock, retries

    def call(self, method: str, path: str, body: dict | None = None, query: dict | None = None,
             ok: tuple[int, ...] = (200,)) -> tuple[int, object]:
        url = self.api + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
        for attempt in range(self.retries + 1):
            try:
                status, data = self.transport(method, url, body)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                status, data = 0, {"message": str(e)}
            if status in ok:
                return status, data
            # Transient answers are retried with a growing pause; a POST only when Render answered 429 (nothing done).
            transient = status == 429 or (method == "GET" and (status == 0 or status >= 500))
            if not transient or attempt == self.retries:
                message = data.get("message") if isinstance(data, dict) else ""
                raise RenderError(f"{method} {path} answered {status or 'no response'}{': ' + message if message else ''}")
            self.sleep(min(60, 5 * 2 ** attempt))
        raise AssertionError("unreachable")

    # Each step below names the API operation it uses (module docstring).
    def service(self, sid: str) -> dict:
        return self.call("GET", f"/services/{sid}")[1]  # type: ignore[return-value]

    def deploy(self, sid: str, timeout_s: float, every_s: float, log: Callable[[str], None]) -> dict:
        started = self.clock()
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        status, body = self.call("POST", f"/services/{sid}/deploys", {"clearCache": "do_not_clear"}, ok=(201, 202))
        dep_id = body.get("id") if isinstance(body, dict) else None
        while not dep_id:  # 202 Queued: no body, so find the deploy the trigger created
            _, listed = self.call("GET", f"/services/{sid}/deploys",
                                  query={"limit": 5, "createdAfter": iso(since)})
            found = [x["deploy"] for x in listed or [] if isinstance(x, dict) and "deploy" in x]  # type: ignore[union-attr]
            if found:
                dep_id = found[0]["id"]
                break
            if self.clock() - started > timeout_s:
                raise RenderError("the queued deploy never appeared")
            self.sleep(every_s)
        log(f"render: deploy {dep_id} started ({'queued' if status == 202 else 'created'})")
        while True:
            dep = self.call("GET", f"/services/{sid}/deploys/{dep_id}")[1]
            st = dep.get("status") if isinstance(dep, dict) else None  # type: ignore[union-attr]
            if st in DEPLOY_OK:
                return dep  # type: ignore[return-value]
            if st in DEPLOY_FAILED:
                raise DeployFailed(f"deploy {dep_id} ended {st}", dep)  # type: ignore[arg-type]
            if self.clock() - started > timeout_s:
                raise RenderError(f"deploy {dep_id} was not live after {int(timeout_s)} s (last status {st})")
            self.sleep(every_s)

    def start_job(self, sid: str, command: str) -> dict:
        return self.call("POST", f"/services/{sid}/jobs", {"startCommand": command}, ok=(200, 201))[1]  # type: ignore

    def job(self, sid: str, job_id: str) -> dict:
        return self.call("GET", f"/services/{sid}/jobs/{job_id}")[1]  # type: ignore[return-value]

    def cancel_job(self, sid: str, job_id: str) -> None:
        self.call("POST", f"/services/{sid}/jobs/{job_id}/cancel", ok=(200, 201, 202, 204))

    def wait_job(self, sid: str, job_id: str, timeout_s: float, every_s: float, log: Callable[[str], None]) -> dict:
        started, last = self.clock(), None
        while True:
            job = self.job(sid, job_id)
            st = job.get("status")
            if st != last:
                log(f"render: job {job_id} {st}")
                last = st
            if st in JOB_DONE:
                return job
            if self.clock() - started > timeout_s:
                raise TimeoutError(f"job {job_id} did not finish within {int(timeout_s)} s (last status {st})")
            self.sleep(every_s)

    def logs(self, owner: str, resource: str, start: str, end: str, max_pages: int = 1000,
             **filters: list[str]) -> list[str]:
        """Every log message of one resource between start and end, oldest first, following hasMore."""
        out: list[str] = []
        query = {"ownerId": owner, "resource": [resource], "direction": "forward", "startTime": start,
                 "endTime": end, "limit": 100, **filters}
        for _ in range(max_pages):
            page = self.call("GET", "/logs", query=query)[1]
            assert isinstance(page, dict)
            out += [entry.get("message", "") for entry in page.get("logs") or []]
            if not page.get("hasMore"):
                return out
            query = {**query, "startTime": page["nextStartTime"], "endTime": page["nextEndTime"]}
        raise RenderError(f"the logs ran past {max_pages} pages")


    def build_log(self, owner: str, sid: str, dep: dict, max_pages: int = 50) -> list[str]:
        """The build log of a deploy: the service's logs of type build, for the deploy's build when Render names it."""
        now = dt.datetime.now(dt.timezone.utc)
        start = (parse_time(dep.get("createdAt")) or parse_time(dep.get("startedAt")) or now - dt.timedelta(hours=1))
        end = parse_time(dep.get("finishedAt")) or now
        filters = {"type": ["build"], **({"build": [dep["buildId"]]} if dep.get("buildId") else {})}
        return self.logs(owner, sid, iso(start - dt.timedelta(minutes=1)), iso(min(now, end + dt.timedelta(minutes=1))),
                         max_pages=max_pages, **filters)


def echo(log: Callable[[str], None], lines: list[str], title: str | None = None) -> None:
    """Render log lines as printed in the nightly, between ::stop-commands::<token> and ::<token>:: with a fresh random
    token, so no line from Render (::error::, ::add-mask::, ::stop-commands:: ...) is run as a workflow command. The
    runner trims leading whitespace before it parses one, so indenting alone would not do."""
    token = secrets.token_hex(16)
    if title:
        log(f"::group::{title}")
    log(f"::stop-commands::{token}")
    for m in lines:
        log(m)
    log(f"::{token}::")
    if title:
        log("::endgroup::")


def not_measured(out: Path, summary: str | None, reason: str, headline: str = "no report came back from Render") -> None:
    """reports/LOAD.md when the load never produced one: no budget was measured, and why (docs/18: a visible terminal
    state). The nightly's artifact and issue point at this file, so it is never left missing."""
    out.mkdir(parents=True, exist_ok=True)
    text = ("# Budgets: spec/nfr.yaml, profile `staging`\n\n"
            f"**Not measured: {headline}, so no budget was measured in this run.**\n\n"
            f"Reason: {reason}\n")
    (out / "LOAD.md").write_text(text)
    if summary:
        with open(summary, "a") as f:
            f.write(text)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def is_report_line(message: str) -> bool:
    return message.startswith((BEGIN, CHUNK, END))


def run(a: argparse.Namespace, render: Render, log: Callable[[str], None] = print) -> int:
    if not NONCE.match(a.nonce):
        raise ValueError(f"nonce {a.nonce!r} must match {NONCE.pattern}")
    svc = render.service(a.service)
    details = svc.get("serviceDetails") or {}
    # Only the Frankfurt load cron job: never the worker, never production, never another region.
    if svc.get("type") != "cron_job" or svc.get("name") != a.expect_name or details.get("region") != a.region:
        raise RenderError(f"{a.service} is {svc.get('type')} {svc.get('name')!r} in {details.get('region')}, "
                          f"not the cron job {a.expect_name!r} in {a.region}")
    if svc.get("suspended") not in (None, "not_suspended"):
        raise RenderError(f"{a.expect_name} is suspended")
    owner = svc["ownerId"]
    out = Path(a.out)
    if a.deploy:
        try:
            dep = render.deploy(a.service, a.deploy_timeout, a.poll, log)
        except DeployFailed as e:
            # The cause is in Render's build log, which the API returns: shown here, so the nightly's issue is
            # diagnosable without the Render dashboard (issue 479: the first run ended build_failed with no cause shown).
            where = "The build log could not be read; it is in the Render dashboard."
            try:
                lines = [m for m in render.build_log(owner, a.service, e.deploy) if m.strip()]
                if lines:
                    echo(log, lines[-BUILD_LOG_TAIL:], f"Render build log of {e.deploy.get('id')} "
                         f"(last {min(len(lines), BUILD_LOG_TAIL)} of {len(lines)} lines)")
                    where = "The build log is in the nightly's staging-load job log, in the group \"Render build log\"."
                else:
                    log("render: Render returned no build log for this deploy")
                    where = "Render returned no build log for it; see the Render dashboard."
            except Exception as le:  # noqa: BLE001 - never let reading the log hide the deploy's own failure
                log(f"render: the build log could not be read: {le}")
            log(f"::error::render: {e}")
            not_measured(out, a.summary, f"render: {e}. {where}", headline="the load did not run on Render")
            return 1
        commit = (dep.get("commit") or {}).get("id") or ""
        log(f"render: deploy {dep.get('id')} live at commit {commit or 'unknown'}")
        if a.expect_commit and commit and commit != a.expect_commit:
            log(f"::warning::the load image is commit {commit}, the workflow checked out {a.expect_commit} "
                "(Render deploys a cron job at its branch's latest commit)")
    command = f"{a.entry} {a.nonce}"
    job = render.start_job(a.service, command)
    job_id = job["id"]
    a.job_started = True  # from here a failure means the load ran (or may have) and its report did not come back
    log(f"render: job {job_id} started: {command}")

    def cancel(*_: object) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, cancel)
    try:
        try:
            job = render.wait_job(a.service, job_id, a.job_timeout, a.poll, log)
        except (TimeoutError, KeyboardInterrupt) as e:
            log(f"render: cancelling job {job_id}: {e or 'the workflow was cancelled'}")
            try:
                render.cancel_job(a.service, job_id)
            except RenderError as ce:
                log(f"render: job {job_id} could not be cancelled: {ce}")
            if isinstance(e, KeyboardInterrupt):
                raise
            not_measured(out, a.summary, f"render: {e}; the job was cancelled.")
            return 1
    finally:
        signal.signal(signal.SIGTERM, previous)

    status = job.get("status")
    start = parse_time(job.get("startedAt")) or parse_time(job.get("createdAt")) or dt.datetime.now(dt.timezone.utc)
    start -= dt.timedelta(minutes=1)
    deadline = render.clock() + a.logs_timeout
    while True:  # logs reach the API shortly after they are written: retry until the end marker is in
        end = dt.datetime.now(dt.timezone.utc)
        messages = render.logs(owner, job_id, iso(start), iso(end))
        try:
            packed = decode(messages, a.nonce)
            break
        except RenderError as e:
            if render.clock() > deadline:
                echo(log, [m for m in messages if not is_report_line(m)])
                log(f"::error::render: {e}")
                not_measured(out, a.summary, f"render: job {job_id} ended {status} and {e}. Its output is in the "
                             "nightly's staging-load job log.")
                return 1
            render.sleep(a.poll)
    if a.echo:
        echo(log, [m for m in messages if not is_report_line(m)], "Render job output")
    for stale in ("LOAD.md", "load.xml"):
        (out / stale).unlink(missing_ok=True)
    written = unpack(packed, out)
    log(f"render: wrote {len(written)} report files under {out}/: {', '.join(written)}")
    if a.summary and (out / "LOAD.md").is_file():
        with open(a.summary, "a") as f:
            f.write((out / "LOAD.md").read_text())
    if status != "succeeded":
        log(f"::error::render: job {job_id} ended {status}; reports/LOAD.md names each budget exceeded or not measured")
        return 1
    return 0


def run_reported(a: argparse.Namespace, render: Render, log: Callable[[str], None] = print) -> int:
    """run(), and on any other Render failure (a deploy never live, a queued deploy never found, an API refusal, the
    wrong service) an ::error:: and still a LOAD.md that says so: the nightly never ends with an empty reports/."""
    a.job_started = False

    def report(err: BaseException) -> None:
        if not (Path(a.out) / "LOAD.md").exists():
            headline = "no report came back from Render" if a.job_started else "the load did not run on Render"
            not_measured(Path(a.out), a.summary, f"render: {what(err)}", headline=headline)

    try:
        return run(a, render, log)
    except KeyboardInterrupt as err:
        # The step's own timeout signals the process and the step then fails, so the nightly opens its issue: LOAD.md
        # must exist then too. On a real cancel it is harmless (a cancelled run opens no issue).
        report(err if str(err) else KeyboardInterrupt("interrupted: the step timed out or the workflow was cancelled"))
        raise
    except Exception as err:  # noqa: BLE001 - an unexpected answer must still end in a visible LOAD.md
        log(f"::error::render: {what(err)}")
        report(err)
        return 1


def what(err: BaseException) -> str:
    """A RenderError's own message; any other exception with its type (KeyError('ownerId'), not just 'ownerId')."""
    return str(err) if isinstance(err, RenderError) else repr(err)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("emit", help="print the report between markers (inside the Render job)")
    e.add_argument("--nonce", required=True)
    e.add_argument("--reports", default="reports")
    r = sub.add_parser("run", help="deploy, run and collect the load job (in nightly.yml)")
    r.add_argument("--service", required=True, help="the cron job's id (crn-...), repo variable RENDER_LOAD_SERVICE_ID")
    r.add_argument("--nonce", required=True)
    r.add_argument("--out", default="reports")
    r.add_argument("--summary")
    r.add_argument("--expect-name", default="nutrivo-load-staging")
    r.add_argument("--region", default="frankfurt")
    r.add_argument("--expect-commit", default=os.environ.get("GITHUB_SHA", ""))
    r.add_argument("--entry", default="/repo/scripts/load/render-job.sh")
    r.add_argument("--no-deploy", dest="deploy", action="store_false")
    r.add_argument("--no-echo", dest="echo", action="store_false")
    r.add_argument("--deploy-timeout", type=float, default=30 * 60)
    r.add_argument("--job-timeout", type=float, default=100 * 60)
    r.add_argument("--logs-timeout", type=float, default=10 * 60)
    r.add_argument("--poll", type=float, default=20)
    a = ap.parse_args(argv)
    if a.cmd == "emit":
        files = report_files(Path(a.reports))
        if not files:
            print(f"render-job: no report under {a.reports}/ to send", file=sys.stderr)
            return 1
        for line in emit_lines(pack(files), a.nonce):
            print(line, flush=True)
        return 0
    token = os.environ.get("RENDER_API_KEY")
    if not token:
        print("RENDER_API_KEY is not set (staging Infisical)", file=sys.stderr)
        return 2
    return run_reported(a, Render(urllib_transport(token), os.environ.get("RENDER_API", API)),
                        lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main())
