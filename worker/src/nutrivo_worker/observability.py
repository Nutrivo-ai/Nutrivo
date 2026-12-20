"""Sentry (errors, traces, cron check-ins) and Langfuse (one trace per job that calls a model) for the worker (docs/17).

Sentry never receives customer text: `DATA_COLLECTION` collects no user info, bodies, cookies, model prompts or outputs
or frame variables (sentry-sdk 3 has no `send_default_pii`), and `scrub`
redacts the message of every exception that is not a SafeError, plus emails and token-like strings anywhere.
Langfuse is reached only through its current Python SDK, which exports OpenTelemetry spans to
/api/public/otel/v1/traces; nothing here calls the retired v3 ingestion or trace endpoints."""
from __future__ import annotations

import contextlib
import contextvars
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import sentry_sdk
from sentry_sdk import crons
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.unraisablehook import UnraisablehookIntegration

from .config import Settings
from .errors import SafeError
from .logs import get_logger, workspace_hash

log = get_logger(__name__)

HEARTBEAT_MONITOR = "worker-heartbeat"
REAPER_MONITOR = "job-reaper"
# Incident #667: the lost-message sweep runs in the reaper pass, with its own monitor (docs/17, config/monitors.yaml).
LOST_SWEEP_MONITOR = "job-lost-sweep"
HEARTBEAT_CONFIG = {"schedule": {"type": "crontab", "value": "* * * * *"}, "checkin_margin": 1, "max_runtime": 1,
                    "failure_issue_threshold": 5, "timezone": "UTC"}   # docs/18: a person is told after 5 minutes
REAPER_CONFIG = {"schedule": {"type": "crontab", "value": "*/5 * * * *"}, "checkin_margin": 5, "max_runtime": 5,
                 "timezone": "UTC"}
LOST_SWEEP_CONFIG = {"schedule": {"type": "crontab", "value": "*/5 * * * *"}, "checkin_margin": 5, "max_runtime": 5,
                     "timezone": "UTC"}
# J01's watch has no scheduler yet (a db or infra task): its check-ins carry no monitor_config, so Sentry never
# expects a weekly run that nothing makes. The task that adds the schedule adds the config with it (docs/17).
SOURCE_WATCH_MONITOR = "source-watch"
# T-702: pg_cron queues one billing_reconcile job a day at 03:17 UTC; a missed or failed day alerts (docs/17).
BILLING_RECONCILE_MONITOR = "stripe-reconcile"
BILLING_RECONCILE_CONFIG = {"schedule": {"type": "crontab", "value": "17 3 * * *"}, "checkin_margin": 60,
                            "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

# T-704: pg_cron queues one dunning job a day at 07:41 UTC (BE-36); a missed or failed day alerts (docs/17).
DUNNING_MONITOR = "dunning"
DUNNING_CONFIG = {"schedule": {"type": "crontab", "value": "41 7 * * *"}, "checkin_margin": 60,
                  "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

# T-803: pg_cron queues one expiry_reminders job a day at 06:23 UTC (H04); a missed or failed day alerts (docs/17).
EXPIRY_REMINDERS_MONITOR = "expiry-reminders"
EXPIRY_REMINDERS_CONFIG = {"schedule": {"type": "crontab", "value": "23 6 * * *"}, "checkin_margin": 60,
                           "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

# T-1103: pg_cron queues one rate_purge job a day at 02:53 UTC (the RPC rate counters); a missed or failed day alerts.
RATE_PURGE_MONITOR = "rate-counter-purge"
RATE_PURGE_CONFIG = {"schedule": {"type": "crontab", "value": "53 2 * * *"}, "checkin_margin": 60,
                     "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

# Audit finding 1 (#38): pg_cron queues one registration_refresh job a day at 05:47 UTC, so an expired registration
# never stays registered (non-negotiable 8); a missed or failed day alerts (docs/17).
REGISTRATION_REFRESH_MONITOR = "registration-refresh"
REGISTRATION_REFRESH_CONFIG = {"schedule": {"type": "crontab", "value": "47 5 * * *"}, "checkin_margin": 60,
                               "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

# T-901: pg_cron queues one diff_fanout sweep a day at 07:23 UTC (J03); a missed or failed day alerts (docs/17).
ALERT_SWEEP_MONITOR = "alert-sweep"
ALERT_SWEEP_CONFIG = {"schedule": {"type": "crontab", "value": "23 7 * * *"}, "checkin_margin": 60,
                      "max_runtime": 60, "failure_issue_threshold": 1, "timezone": "UTC"}

REDACTED = "[redacted]"
_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),                # emails
    re.compile(r"(?i)\b(bearer|basic|token|apikey|api_key|secret|password)\b[\s:=]+\S+"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),  # JWTs
    re.compile(r"\b(sk|pk|rk|whsec|sk-ant|sk-lf|pk-lf)[-_][A-Za-z0-9_-]{8,}\b"),    # provider keys
    re.compile(r"\b[A-Za-z0-9_-]{40,}={0,2}"),                                    # long opaque tokens (not UUIDs)
]
_UNSCRUBBED = {"release", "environment", "event_id", "timestamp", "start_timestamp", "platform", "sdk", "contexts"}
# 3.x puts sys.argv on every root span; 2.x put it in `extra`, which scrub drops. CLI arguments can name files.
_SPAN_DROPPED = {"process.command_args"}
_SAFE_EXTRA = {"job_id", "job_kind", "attempt", "workspace", "request_id", "ruleset_version", "reason"}


def scrub_text(value: str) -> str:
    for pattern in _PATTERNS:
        value = pattern.sub(REDACTED, value)
    return value


def _scrub(obj: Any) -> Any:
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    return obj


def _exception_chain(exc: BaseException | None) -> list[BaseException]:
    seen: list[BaseException] = []
    while exc is not None and exc not in seen:
        seen.append(exc)
        exc = exc.__cause__ or exc.__context__
    return seen


def scrub(event: dict[str, Any], hint: dict[str, Any] | None) -> dict[str, Any]:
    """Sentry before_send: ids and types survive; anything that could be customer text does not."""
    exc_info = (hint or {}).get("exc_info")
    safe_types = {(type(e).__module__, type(e).__name__)
                  for e in _exception_chain(exc_info[1] if exc_info else None) if isinstance(e, SafeError)}
    for value in (event.get("exception") or {}).get("values") or []:
        if (value.get("module"), value.get("type")) not in safe_types:
            value["value"] = REDACTED
        for frame in (value.get("stacktrace") or {}).get("frames") or []:
            frame.pop("vars", None)
    for key in ("request", "user"):
        event.pop(key, None)
    event["extra"] = {k: v for k, v in (event.get("extra") or {}).items() if k in _SAFE_EXTRA}
    crumbs = event.get("breadcrumbs")
    if isinstance(crumbs, dict):
        for crumb in crumbs.get("values") or []:
            crumb.pop("data", None)
    return {k: (v if k in _UNSCRUBBED else _scrub(v)) for k, v in event.items()}


def scrub_span(span: dict[str, Any], hint: dict[str, Any] | None) -> dict[str, Any]:
    """Sentry before_send_span (3.x streams spans; it replaces before_send_transaction): the span name and every
    string attribute pass through scrub_text, as the transaction's strings did. A span cannot be dropped here."""
    span["name"] = scrub_text(span.get("name") or "")
    span["attributes"] = {k: _scrub(v) for k, v in (span.get("attributes") or {}).items() if k not in _SPAN_DROPPED}
    return span


def scrub_check_in(event: dict[str, Any], hint: dict[str, Any] | None) -> dict[str, Any]:
    """Sentry before_send_check_in: check-ins carry slugs, statuses and schedules only; strings are still scrubbed."""
    return {k: (v if k in _UNSCRUBBED else _scrub(v)) for k, v in event.items()}


# sentry-sdk 3 replaced send_default_pii and include_local_variables with data_collection, whose defaults collect
# more (user identity, HTTP bodies, cookies, model prompts and outputs, frame variables). This collects no more than
# 2.x did with send_default_pii=False and no local variables: cookies and query params off, not a denylist
# (docs/09, docs/17). tests/test_observability.py proves it on a real Anthropic call.
DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "http_bodies": [],
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "http_headers": {"request": {"mode": "denylist", "terms": ["forwarded", "-ip", "remote-", "via", "-user"]}},
    "cookies": {"mode": "off"},             # 2.x sent no cookies with send_default_pii=False
    "url_query_params": {"mode": "off"},
    "stack_frame_variables": False,
}


def init_sentry(settings: Settings, **overrides: Any) -> bool:
    if not settings.sentry_dsn:
        log.info("sentry disabled: SENTRY_DSN_WORKER not set")
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn.get_secret_value(),
        environment=settings.env,
        release=settings.release,
        traces_sample_rate=settings.traces_sample_rate,
        data_collection=DATA_COLLECTION,
        attach_stacktrace=False,          # 3.x default is True; 2.x sent messages without a stack
        max_request_body_size="never",
        # 2.x enabled logging by default: INFO breadcrumbs, ERROR events, no Sentry logs. 3.x does not.
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR, breadcrumb_level=logging.INFO)],
        disabled_integrations=[UnraisablehookIntegration],   # new default in 3.x; 2.x did not report unraisable errors
        before_send=scrub,
        before_send_span=scrub_span,
        before_send_check_in=scrub_check_in,
        **overrides,
    )
    return True


def transaction(op: str, name: str, **attributes: Any) -> Any:
    """A root span (2.x: a transaction). Attributes replace transaction tags."""
    return sentry_sdk.start_span(name=name, attributes={"sentry.op": op, **attributes}, parent_span=None)


def span(op: str, name: str) -> Any:
    """A child of the current span (2.x: start_span(op=, name=))."""
    return sentry_sdk.start_span(name=name, attributes={"sentry.op": op})


def job_tags(job: Any) -> dict[str, str]:
    tags = {"job_kind": job.kind, "job_id": str(job.id), "workspace": workspace_hash(job.workspace_id),
            "request_id": job.request_id, "ruleset_version": job.payload.get("ruleset_version")}
    return {k: str(v) for k, v in tags.items() if v is not None}


def heartbeat() -> None:
    crons.capture_checkin(monitor_slug=HEARTBEAT_MONITOR, status="ok", monitor_config=HEARTBEAT_CONFIG)


@contextlib.contextmanager
def cron_checkin(slug: str, config: dict[str, Any] | None = None) -> Iterator[None]:
    """in_progress, then ok, or error when the body raises (a missed or failed run alerts, docs/17). Without a config
    nothing is upserted: the check-ins only reach a monitor that already exists."""
    check_in_id = crons.capture_checkin(monitor_slug=slug, status="in_progress", monitor_config=config)
    try:
        yield
    except Exception:
        crons.capture_checkin(monitor_slug=slug, check_in_id=check_in_id, status="error")
        raise
    crons.capture_checkin(monitor_slug=slug, check_in_id=check_in_id, status="ok")


def reaper_checkin() -> contextlib.AbstractContextManager[None]:
    return cron_checkin(REAPER_MONITOR, REAPER_CONFIG)


def lost_sweep_checkin() -> contextlib.AbstractContextManager[None]:
    return cron_checkin(LOST_SWEEP_MONITOR, LOST_SWEEP_CONFIG)


# ── Langfuse ────────────────────────────────────────────────────────────────────────────────────────
_langfuse: Any = None
# Founder, 8 Dec 2026 (sub-processor list): Langfuse receives ids, model, prompt version, input hash, token counts,
# latency and size, never a call's input or output. models.py sends none; this strips them again at export, so no
# span from any code path (a job, content operations, an evaluation, a future change) can carry them.
CONTENT_ATTRIBUTES = ("langfuse.observation.input", "langfuse.observation.output",
                      "langfuse.trace.input", "langfuse.trace.output")
CONTENT_PREFIXES = ("gen_ai.prompt", "gen_ai.completion", "gen_ai.input", "gen_ai.output")


def is_content_attribute(key: str) -> bool:
    return key in CONTENT_ATTRIBUTES or key.startswith(CONTENT_PREFIXES)


def strip_content(*, params: Any) -> Any:
    """The export-stage mask (`mask_otel_spans`): deletes every input and output attribute from each span."""
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

    patches = {}
    for identifier, span in params.spans.items():
        drop = tuple(k for k in (span.attributes or {}) if is_content_attribute(k))
        if drop:
            patches[identifier] = OtelSpanPatch(delete_attributes=drop, set_attributes={"nutrivo.content_stripped": True})
    return MaskOtelSpansResult(span_patches=patches)


def init_langfuse(settings: Settings, **overrides: Any) -> Any:
    """One client per process. Tracing is off unless both keys are set (CI and local runs without secrets).

    Only the SDK's own spans are exported (`is_langfuse_span`): a span from any other OpenTelemetry instrumentation
    never reaches Langfuse or counts as a unit. `sample_rate` keeps that share of traces, decided by trace id, so a
    trace is kept or dropped whole. The SDK applies it only when it creates the process's tracer provider, so the
    process's first client decides it (the worker makes one, in cli.main). `strip_content` removes any input or
    output from every span before export."""
    global _langfuse
    from langfuse import Langfuse, is_langfuse_span

    enabled = settings.langfuse_enabled or "span_exporter" in overrides
    _langfuse = Langfuse(
        public_key=settings.langfuse_public_key.get_secret_value() if settings.langfuse_public_key else "pk-lf-off",
        secret_key=settings.langfuse_secret_key.get_secret_value() if settings.langfuse_secret_key else "sk-lf-off",
        base_url=settings.langfuse_base_url,
        environment=settings.env,
        release=settings.release,
        tracing_enabled=enabled,
        sample_rate=settings.langfuse_sample_rate,
        should_export_span=is_langfuse_span,
        mask_otel_spans=strip_content,
        additional_headers={"x-langfuse-ingestion-version": "4"},  # as the doctor: readable at once, not in 10 min
        **overrides,
    )
    if not enabled:
        log.info("langfuse disabled: LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set")
    return _langfuse


def langfuse() -> Any:
    if _langfuse is None:
        return init_langfuse(Settings())
    return _langfuse


def job_trace_id(kind: str, job_id: object) -> str:
    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=f"job:{kind}:{job_id}")


@dataclass
class _JobTrace:
    job: Any
    span: Any = None      # the job's Langfuse span, opened by its first model call


_job_trace: contextvars.ContextVar[_JobTrace | None] = contextvars.ContextVar("nutrivo_job_trace", default=None)


@contextlib.contextmanager
def job_observation(job: Any) -> Iterator[None]:
    """The Langfuse trace `job:<kind>:<id>` (docs/17), opened lazily: a job that never calls a model sends nothing to
    Langfuse. Its first model call opens the job's span (`model_observation`), every call is a generation in it, and
    the span ends with the job. A job runs in one thread, so the context variable reaches every call it makes."""
    state = _JobTrace(job)
    token = _job_trace.set(state)
    try:
        yield
    except BaseException as exc:
        if state.span is not None:
            state.span.update(level="ERROR", status_message=type(exc).__name__)   # the type only: no customer text
        raise
    finally:
        _job_trace.reset(token)
        if state.span is not None:
            state.span.end()


@contextlib.contextmanager
def model_observation(**generation: Any) -> Iterator[Any]:
    """One generation per model call (nutrivo_worker.models). Inside a job it is a child of the job's span, which the
    job's first call opens on the trace id derived from the job; elsewhere (content operations, evals) a child of the
    current observation."""
    from langfuse import propagate_attributes

    lf = langfuse()
    state = _job_trace.get()
    if state is None:
        with lf.start_as_current_observation(as_type="generation", **generation) as gen:
            yield gen
        return
    job = state.job
    name, tags = f"job:{job.kind}:{job.id}", job_tags(job)
    with propagate_attributes(trace_name=name, metadata=tags):
        if state.span is None:
            state.span = lf.start_observation(trace_context={"trace_id": job_trace_id(job.kind, job.id)}, name=name,
                                              as_type="span", metadata=tags)
        with state.span.start_as_current_observation(as_type="generation", **generation) as gen:
            yield gen


@contextlib.contextmanager
def content_observation(name: str, metadata: dict[str, str]) -> Iterator[Any]:
    """A content-operations trace (`content:extract:<rule_key>:<source_id>`), as a job trace: the id is derived from
    the name, so a rerun of the same unit of work joins its trace, and model calls inside become its generations."""
    from langfuse import Langfuse, propagate_attributes

    lf = langfuse()
    token = _job_trace.set(None)    # model calls inside belong to this trace, not to an enclosing job's
    try:
        with lf.start_as_current_observation(trace_context={"trace_id": Langfuse.create_trace_id(seed=name)},
                                             name=name, as_type="span", metadata=metadata) as span, \
                propagate_attributes(trace_name=name, metadata=metadata):
            yield span
    finally:
        _job_trace.reset(token)


def flush() -> None:
    with contextlib.suppress(Exception):
        if _langfuse is not None:
            _langfuse.flush()
    with contextlib.suppress(Exception):
        sentry_sdk.flush(timeout=5)
