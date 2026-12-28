"""Sentry and Langfuse wiring, observed through an in-process transport and an in-memory span exporter."""
import uuid

import pytest
import sentry_sdk
from fakes import FakeStore, fake_jwt, fake_secret
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sentry_sdk.transport import Transport

from nutrivo_worker import observability as obs
from nutrivo_worker.config import Settings
from nutrivo_worker.errors import PermanentJobError
from nutrivo_worker.jobs import Registry, process_message


class Capture(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)

    def items(self, kind):
        return [i.payload.json for e in self.envelopes for i in e.items if i.type == kind]

    def spans(self):
        """sentry-sdk 3 streams spans in `span` container items; there are no transaction events any more."""
        return [s for c in self.items("span") for s in c["items"]]


@pytest.fixture
def sentry():
    transport = Capture()
    settings = Settings(env="staging", release="abc123", sentry_dsn="https://key@o1.ingest.de.sentry.io/1")
    assert obs.init_sentry(settings, transport=transport)
    yield transport
    sentry_sdk.init()          # back to a disabled client


def test_scrub_redacts_customer_text_and_keeps_ids():
    try:
        raise ValueError("Claim 'grain free' on panel sv for anna@example.com")
    except ValueError as exc:
        event = {"exception": {"values": [{"type": "ValueError", "module": "builtins", "value": str(exc),
                                           "stacktrace": {"frames": [{"function": "f", "vars": {"text": "x"}}]}}]},
                 "message": "job 0b6c1f3e-0000-4000-8000-000000000001 " + "tok" + "en=" + fake_secret(),
                 "extra": {"job_id": "j1", "label_text": "Ingredients"}, "request": {"data": "x"},
                 "release": "a" * 40, "breadcrumbs": {"values": [{"message": "mail bob@example.com", "data": {"q": 1}}]}}
        out = obs.scrub(event, {"exc_info": (type(exc), exc, exc.__traceback__)})
    value = out["exception"]["values"][0]
    assert value["value"] == obs.REDACTED and "vars" not in value["stacktrace"]["frames"][0]
    assert out["message"] == f"job 0b6c1f3e-0000-4000-8000-000000000001 {obs.REDACTED}"
    assert out["extra"] == {"job_id": "j1"} and "request" not in out and out["release"] == "a" * 40
    assert out["breadcrumbs"]["values"][0] == {"message": f"mail {obs.REDACTED}"}


def test_scrub_keeps_safe_error_messages():
    exc = PermanentJobError("payload has no artwork_version_id")
    event = {"exception": {"values": [{"type": "PermanentJobError", "module": "nutrivo_worker.errors",
                                       "value": str(exc)}]}}
    assert obs.scrub(event, {"exc_info": (type(exc), exc, None)})["exception"]["values"][0]["value"] == str(exc)


@pytest.mark.parametrize("text", ["Bearer " + fake_jwt(), "key " + fake_secret("sk-ant-api03-") + "x" * 8,
                                  "pw=" + "Z" * 48])
def test_scrub_text_removes_tokens(text):
    assert "eyJ" not in obs.scrub_text(text) and "sk-ant" not in obs.scrub_text(text)
    assert "Z" * 48 not in obs.scrub_text(text)


def test_a_failing_job_reaches_sentry_tagged_and_scrubbed(sentry):
    store = FakeStore()
    msg = store.add("j1", workspace_id="ws-1", payload={"request_id": "req-9", "ruleset_version": "eu-2026.1"})
    reg = Registry()

    @reg.register("notify")
    def boom(job, ctx):
        raise RuntimeError("Ingredients: chicken")

    assert process_message(store, reg, msg, Settings(max_attempts=5)) == "retry"
    sentry_sdk.flush()
    event = next(e for e in sentry.items("event") if e.get("exception"))
    assert event["exception"]["values"][-1]["value"] == obs.REDACTED
    assert {k: event["tags"][k] for k in ("job_kind", "job_id", "request_id", "ruleset_version", "attempt")} == \
        {"job_kind": "notify", "job_id": "j1", "request_id": "req-9", "ruleset_version": "eu-2026.1", "attempt": "1"}
    assert event["tags"]["workspace"] != "ws-1" and event["environment"] == "staging" and event["release"] == "abc123"
    assert "chicken" not in str(sentry.envelopes[0].serialize())
    [root] = [s for s in sentry.spans() if s["is_segment"]]
    assert root["name"] == "job:notify" and root["attributes"]["sentry.op"]["value"] == "job"
    assert {k: root["attributes"][k]["value"] for k in ("job_kind", "job_id", "request_id", "attempt")} == \
        {"job_kind": "notify", "job_id": "j1", "request_id": "req-9", "attempt": "1"}
    assert "process.command_args" not in root["attributes"]


@pytest.mark.parametrize(("exc", "max_attempts"), [(PermanentJobError("the file is missing from storage"), 5),
                                                   (RuntimeError("Ingredients: chicken"), 1)])
def test_a_job_that_fails_for_good_is_one_sentry_event_and_one_error_log(sentry, caplog, exc, max_attempts):
    """The failure used to reach Sentry twice: as its exception, and as the ERROR log line, which grouped every kind's
    failures into one issue named after whichever job came first."""
    store, reg = FakeStore(), Registry()
    msg = store.add("j1", kind="extract")

    @reg.register("extract")
    def boom(job, ctx):
        raise exc

    assert process_message(store, reg, msg, Settings(max_attempts=max_attempts)) == "failed"
    sentry_sdk.flush()
    [event] = sentry.items("event")
    assert event["exception"]["values"][-1]["type"] == type(exc).__name__ and event["tags"]["job_kind"] == "extract"
    [line] = [r for r in caplog.records if r.getMessage() == "job failed permanently"]
    assert line.levelname == "ERROR"                       # still an error in the worker's own logs


def test_spans_are_scrubbed_before_they_leave(sentry):
    with obs.transaction("content", "sources:watch"), obs.span("model.call", "claim for anna@example.com") as span:
        span.set_attribute("note", "Bearer " + fake_jwt())
        span.set_attribute("pages", 2)
    sentry_sdk.flush()
    child = next(s for s in sentry.spans() if not s["is_segment"])
    assert child["name"] == f"claim for {obs.REDACTED}" and child["attributes"]["sentry.op"]["value"] == "model.call"
    assert child["attributes"]["note"]["value"] == obs.REDACTED and child["attributes"]["pages"]["value"] == 2
    assert "eyJ" not in str([e.serialize() for e in sentry.envelopes])


def test_sentry_collects_no_more_than_send_default_pii_off(sentry):
    """sentry-sdk 3 replaced send_default_pii=False and include_local_variables=False with data_collection, whose
    defaults collect more; the worker keeps the 2.x behaviour (docs/09, docs/17)."""
    options = sentry_sdk.get_client().options
    dc = options["data_collection"]
    assert dc["user_info"] is False and dc["http_bodies"] == [] and dc["stack_frame_variables"] is False
    assert dc["gen_ai"] == {"inputs": False, "outputs": False} and dc["database_query_data"] is False
    assert options["attach_stacktrace"] is False and options["before_send"] is obs.scrub
    assert "unraisablehook" not in sentry_sdk.get_client().integrations


def test_an_error_log_still_becomes_a_scrubbed_event(sentry):
    """2.x enabled the logging integration by default (ERROR logs are events); 3.x needs it named."""
    import logging

    logging.getLogger("nutrivo_worker.jobs").error("job failed permanently for bob@example.com")
    sentry_sdk.flush()
    [event] = sentry.items("event")
    assert event["logentry"]["message"] == f"job failed permanently for {obs.REDACTED}"
    assert "bob@example.com" not in str(event)


def test_label_text_in_a_model_call_never_reaches_a_sentry_span(sentry):
    """Sentry's Anthropic integration is on (auto-enabled when `anthropic` is installed) and records gen_ai spans;
    with data_collection.gen_ai off, neither the prompt nor the output text leaves the worker (docs/17)."""
    import anthropic
    import httpx2 as httpx

    assert "anthropic" in sentry_sdk.get_client().integrations
    label, answer = "Grain-free salmon feast for adult cats", "Complete feed for adult cats, Lachs 26 %"

    def reply(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-test",
            "content": [{"type": "text", "text": answer}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 9}})

    client = anthropic.Anthropic(api_key="sk-ant-test", max_retries=0,
                                 http_client=httpx.Client(transport=httpx.MockTransport(reply)))
    with obs.transaction("job", "job:check"):
        r = client.messages.create(model="claude-test", max_tokens=64, system="Judge the claim.",
                                   messages=[{"role": "user", "content": f"<label>{label}</label>"}])
    assert r.content[0].text == answer
    sentry_sdk.flush()
    spans = sentry.spans()
    gen_ai = [s for s in spans if str(s["attributes"].get("sentry.op", {}).get("value", "")).startswith("gen_ai")]
    assert gen_ai, "the Anthropic integration recorded no gen_ai span"
    sent = str([e.serialize() for e in sentry.envelopes])
    assert label not in sent and "salmon" not in sent and answer not in sent and "Lachs" not in sent
    assert "Judge the claim" not in sent
    for key in ("gen_ai.request.messages", "gen_ai.response.text", "gen_ai.system_instructions",
                "gen_ai.input.messages", "gen_ai.output.messages"):
        assert all(key not in s["attributes"] for s in gen_ai), key


def test_cookies_and_query_params_are_never_collected(sentry):
    """2.x with send_default_pii=False sent no cookies; 3.x's mode 'off' keeps that, not a denylist."""
    dc = sentry_sdk.get_client().options["data_collection"]
    assert dc["cookies"]["mode"] == "off" and dc["url_query_params"]["mode"] == "off"


def test_check_ins_pass_through_the_scrubber(sentry):
    assert sentry_sdk.get_client().options["before_send_check_in"] is obs.scrub_check_in
    with obs.cron_checkin("bob@example.com-nightly"):
        pass
    sentry_sdk.flush()
    sent = str([e.serialize() for e in sentry.envelopes])
    assert "bob@example.com" not in sent and obs.REDACTED in sent



def test_a_list_of_strings_is_a_span_attribute(sentry):
    """extraction/engine.py sets failure_codes (a list of str) on its span; 3.x attributes keep homogeneous arrays."""
    with obs.transaction("job", "job:extract"), obs.span("extraction.run", "artwork") as s:
        s.set_attribute("failure_codes", ["rasterised", "unreadable"])
    sentry_sdk.flush()
    child = next(x for x in sentry.spans() if not x["is_segment"])
    assert child["attributes"]["failure_codes"]["value"] == ["rasterised", "unreadable"]

def test_heartbeat_and_reaper_check_ins(sentry):
    obs.heartbeat()
    with obs.reaper_checkin():
        pass
    sentry_sdk.flush()
    checkins = sentry.items("check_in")
    assert [(c["monitor_slug"], c["status"]) for c in checkins] == \
        [("worker-heartbeat", "ok"), ("job-reaper", "in_progress"), ("job-reaper", "ok")]
    assert checkins[0]["monitor_config"]["schedule"] == {"type": "crontab", "value": "* * * * *"}
    assert checkins[1]["monitor_config"]["schedule"]["value"] == "*/5 * * * *"


def test_reaper_check_in_reports_errors(sentry):
    with pytest.raises(RuntimeError), obs.reaper_checkin():
        raise RuntimeError("db down")
    sentry_sdk.flush()
    assert [c["status"] for c in sentry.items("check_in")] == ["in_progress", "error"]


def test_source_watch_check_in_reports_errors_and_declares_no_schedule_yet(sentry):
    with obs.cron_checkin(obs.SOURCE_WATCH_MONITOR):
        pass
    with pytest.raises(RuntimeError), obs.cron_checkin(obs.SOURCE_WATCH_MONITOR):
        raise RuntimeError("cellar down")
    sentry_sdk.flush()
    checkins = sentry.items("check_in")
    assert [(c["monitor_slug"], c["status"]) for c in checkins] == \
        [("source-watch", "in_progress"), ("source-watch", "ok"), ("source-watch", "in_progress"),
         ("source-watch", "error")]
    assert not any("monitor_config" in c for c in checkins)   # no scheduler yet: no false missed check-ins


def test_sentry_is_off_without_a_dsn():
    assert obs.init_sentry(Settings()) is False


@pytest.fixture
def spans():
    exporter = InMemorySpanExporter()
    # The SDK keeps one set of resources (and exporter) per public key, so each test's client gets its own key.
    obs.init_langfuse(Settings(env="dev", release="abc123", langfuse_public_key=f"pk-lf-test-{uuid.uuid4().hex}",
                               langfuse_secret_key="sk-lf-test"), span_exporter=exporter)
    yield exporter
    obs.init_langfuse(Settings())


def _run_job(handler, kind="notify", job_id="j7"):
    store = FakeStore()
    msg = store.add(job_id, kind=kind, payload={"request_id": "req-1"})
    reg = Registry()
    reg.register(kind)(handler)
    outcome = process_message(store, reg, msg, Settings())
    obs.langfuse().flush()
    return outcome


def _two_model_calls(job, ctx):
    for _ in range(2):
        with obs.model_observation(name="triage", input={"x": "1"}):
            pass


def test_each_job_that_calls_a_model_is_one_langfuse_trace_named_after_it(spans):
    assert _run_job(_two_model_calls, kind="check") == "succeeded"
    finished = spans.get_finished_spans()
    [span] = [s for s in finished if s.name == "job:check:j7"]
    gens = [s for s in finished if s.name == "triage"]
    assert len(finished) == 3 and len(gens) == 2      # one job span and one generation per call: nothing else
    assert format(span.context.trace_id, "032x") == obs.job_trace_id("check", "j7")
    assert span.attributes.get("langfuse.trace.name") == "job:check:j7"
    assert all(g.parent.span_id == span.context.span_id and g.context.trace_id == span.context.trace_id for g in gens)
    assert {g.attributes["langfuse.observation.type"] for g in gens} == {"generation"}
    assert all(g.attributes.get("langfuse.trace.name") == "job:check:j7" for g in gens)


def test_a_job_that_calls_no_model_sends_nothing_to_langfuse(spans):
    assert _run_job(lambda job, ctx: None) == "succeeded"
    assert spans.get_finished_spans() == ()


def test_a_failing_job_marks_its_langfuse_span_as_an_error_without_its_message(spans):
    def fails_after_a_call(job, ctx):
        with obs.model_observation(name="triage"):
            pass
        raise RuntimeError("Ingredients: chicken")

    assert _run_job(fails_after_a_call, kind="check") == "retry"
    [span] = [s for s in spans.get_finished_spans() if s.name == "job:check:j7"]
    assert span.attributes.get("langfuse.observation.level") == "ERROR"
    assert "chicken" not in str(dict(span.attributes))


def test_model_calls_in_a_content_trace_inside_a_job_belong_to_the_content_trace(spans):
    def content_inside_job(job, ctx):
        with obs.content_observation("content:extract:k:s", {"rule_key": "k"}), obs.model_observation(name="triage"):
            pass

    _run_job(content_inside_job, kind="check")
    finished = {s.name: s for s in spans.get_finished_spans()}
    assert "job:check:j7" not in finished
    assert finished["triage"].parent.span_id == finished["content:extract:k:s"].context.span_id


def test_only_langfuse_spans_are_exported(spans):
    from opentelemetry import trace

    def instrumented(job, ctx):
        tracer = trace.get_tracer("opentelemetry.instrumentation.botocore")
        with obs.model_observation(name="triage"), tracer.start_as_current_span("bedrock.invoke") as other:
            other.set_attribute("gen_ai.system", "aws.bedrock")   # the SDK's default filter would export this one

    _run_job(instrumented, kind="check")
    assert sorted(s.name for s in spans.get_finished_spans()) == ["job:check:j7", "triage"]


def test_the_sample_rate_reaches_the_langfuse_client():
    exporter = InMemorySpanExporter()
    try:
        client = obs.init_langfuse(Settings(langfuse_public_key="pk-lf-sample", langfuse_secret_key="sk-lf-sample",
                                            langfuse_sample_rate=0.1), span_exporter=exporter)
        assert client._resources.sample_rate == 0.1
    finally:
        obs.init_langfuse(Settings())


SAMPLED_PROCESS = """
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from nutrivo_worker import observability as obs
from nutrivo_worker.config import Settings

class Job:
    kind, workspace_id, request_id, payload = "check", None, None, {}
    def __init__(self, id): self.id = id

exporter = InMemorySpanExporter()
obs.init_langfuse(Settings(langfuse_public_key="pk-lf-s", langfuse_secret_key="sk-lf-s", langfuse_sample_rate=0.5),
                  span_exporter=exporter)
for job_id in [f"j{i}" for i in range(40)] * 2:       # every job twice, as a retry
    with obs.job_observation(Job(job_id)), obs.model_observation(name="triage"):
        pass
obs.langfuse().flush()
kept = [s.name for s in exporter.get_finished_spans() if s.name.startswith("job:")]
print(len(kept), len(set(kept)))
"""


def test_sampling_keeps_or_drops_a_job_trace_whole_and_the_same_on_retry():
    """The sampler is fixed when the SDK creates the process's tracer provider, so this runs in a fresh process."""
    import subprocess
    import sys

    out = subprocess.run([sys.executable, "-c", SAMPLED_PROCESS], capture_output=True, text=True, check=True)
    kept, distinct = map(int, out.stdout.split())
    assert 0 < distinct < 40 and kept == 2 * distinct      # some dropped; a kept job is kept on its retry too


@pytest.mark.parametrize(("command", "expected"), [("work", 0.1), ("content", 1.0), ("sources", 1.0), ("evals", 1.0),
                                                   ("fixtures", 1.0), ("reap", 1.0), (None, 1.0)])
def test_only_the_job_loop_samples_langfuse_traces(monkeypatch, command, expected):
    """Content extraction runs against staging too, and the accepting person's score needs its generation: only the
    job loop (`work`) applies LANGFUSE_SAMPLE_RATE; every other command keeps every trace."""
    from nutrivo_worker import cli

    seen: list[float] = []
    monkeypatch.setattr(cli, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(cli.observability, "init_sentry", lambda s: None)
    monkeypatch.setattr(cli.observability, "init_langfuse", lambda s, **k: seen.append(s.langfuse_sample_rate))
    monkeypatch.setattr(cli.models, "configure", lambda s: None)
    cli._start(Settings(langfuse_sample_rate=0.1), command=command)
    assert seen == [expected]


def test_667_lost_sweep_checks_in_and_reports_every_resend_and_give_up(sentry):
    from nutrivo_worker.jobs import sweep_lost

    store = FakeStore()
    for job_id in ("resent", "given-up"):
        store.queue.pop(store.add(job_id).msg_id)
    store.jobs["given-up"].resends = 3
    settings = Settings(max_resends=3)
    swept = {r.job_id: r.status for r in sweep_lost(store, settings)}
    sentry_sdk.flush()
    assert swept == {"resent": "queued", "given-up": "failed"}
    checkins = sentry.items("check_in")
    assert [(c["monitor_slug"], c["status"]) for c in checkins] == \
        [("job-lost-sweep", "in_progress"), ("job-lost-sweep", "ok")]
    assert checkins[0]["monitor_config"]["schedule"]["value"] == "*/5 * * * *"
    events = {e["tags"]["job_id"]: e for e in sentry.items("event")}
    assert events["resent"]["level"] == "warning" and events["resent"]["fingerprint"] == ["job-lost-resent", "notify"]
    assert "re-sent (1 of 3)" in events["resent"]["message"]
    assert events["given-up"]["level"] == "error" and "job_lost" in events["given-up"]["message"]


def test_667_lost_sweep_check_in_reports_errors(sentry):
    from nutrivo_worker.jobs import sweep_lost

    class Down(FakeStore):
        def resend_lost(self, lost_after_s, max_resends):
            raise RuntimeError("db down")

    with pytest.raises(RuntimeError):
        sweep_lost(Down(), Settings())
    sentry_sdk.flush()
    assert [(c["monitor_slug"], c["status"]) for c in sentry.items("check_in")] == \
        [("job-lost-sweep", "in_progress"), ("job-lost-sweep", "error")]
