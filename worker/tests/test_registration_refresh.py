"""Audit finding 1 (founder decision on #38, 8 Dec 2026): the daily registration_refresh job marks expired
registrations inside the Sentry cron check-in 'registration-refresh' (docs/17); a failure reports the check-in as an
error and the job retries."""
from typing import Any

import pytest

from nutrivo_worker import observability as obs
from nutrivo_worker.config import Settings
from nutrivo_worker.handlers import maintenance
from nutrivo_worker.jobs import KINDS, Job, JobContext, registry


class _Store:
    def __init__(self, fail=False):
        self.fail = fail
        self.refs: list[str] = []
        self.progress: dict[str, Any] = {}

    def refresh_expired_registrations(self, ref):
        if self.fail:
            raise RuntimeError("database said no")
        self.refs.append(ref)
        return {"expired": 3}

    def heartbeat(self, job_id, progress):
        self.progress.update(progress or {})


@pytest.fixture
def checkins(monkeypatch):
    seen: list[tuple[str, str, Any]] = []
    monkeypatch.setattr(obs.crons, "capture_checkin",
                        lambda monitor_slug, status, monitor_config=None, check_in_id=None:
                        seen.append((monitor_slug, status, monitor_config)) or "ci-1")
    return seen


def _run(store):
    job = Job("job-1", "registration_refresh", None, {}, 1)
    return maintenance.registration_refresh(job, JobContext(job, store, Settings()), store)


def test_the_daily_registration_refresh_runs_inside_its_cron_check_in(checkins):
    store = _Store()
    assert _run(store) == {"expired": 3}
    assert store.refs == ["job-1"] and store.progress == {"expired": 3}
    assert [(c[0], c[1]) for c in checkins] == [("registration-refresh", "in_progress"), ("registration-refresh", "ok")]
    assert checkins[0][2]["schedule"] == {"type": "crontab", "value": "47 5 * * *"}   # the pg_cron schedule


def test_a_failed_refresh_reports_the_check_in_as_an_error_and_raises_so_the_job_retries(checkins):
    with pytest.raises(RuntimeError):
        _run(_Store(fail=True))
    assert [(c[0], c[1]) for c in checkins] == [("registration-refresh", "in_progress"),
                                                ("registration-refresh", "error")]


def test_the_refresh_kind_is_known_and_has_a_handler():
    assert "registration_refresh" in KINDS
    assert registry.get("registration_refresh") is not None
