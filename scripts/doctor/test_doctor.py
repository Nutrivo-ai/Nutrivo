"""Tests for the doctor's Langfuse round-trip (T-003), with the HTTP calls stubbed: no keys, no network.
Run: python3 -m unittest discover -s scripts/doctor -p 'test_*.py'"""
import json, os, unittest
from unittest import mock

import doctor

KEYS = {"LANGFUSE_PUBLIC_KEY": "pk-lf-test", "LANGFUSE_SECRET_KEY": "sk-lf-test",
        "LANGFUSE_BASE_URL": "https://cloud.langfuse.com/"}


class FakeLangfuse:
    """Records the OTLP span the doctor sends and answers the v2 observations read like Langfuse Cloud."""

    def __init__(self, ingest_status=200, ingest_body=b"{}", visible=True, retention=None):
        self.ingest_status, self.ingest_body, self.visible = ingest_status, ingest_body, visible
        self.retention = retention
        self.calls, self.span = [], None

    def __call__(self, method, url, headers=None, data=None, timeout=20):
        self.calls.append((method, url, headers))
        if method == "POST":
            self.span = data["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
            return self.ingest_status, self.ingest_body
        if url.endswith("/api/public/projects"):
            return 200, json.dumps({"data": [{"id": "p", "retentionDays": self.retention}]}).encode()
        rows = [{"id": self.span["spanId"], "traceId": self.span["traceId"]}] if self.visible else []
        return 200, json.dumps({"data": rows, "meta": {}}).encode()


def run(fake, env="dev", **keys):
    with mock.patch.dict(os.environ, {**KEYS, **keys}), mock.patch.object(doctor, "http", fake), \
            mock.patch.object(doctor, "poll", lambda fn, seconds=90, every=5: fn()):
        return doctor.c_langfuse(env)


class LangfuseRoundTrip(unittest.TestCase):
    def test_writes_otlp_and_reads_v2_observations(self):
        fake = FakeLangfuse()
        self.assertIn("round-trip ok", run(fake))
        (post, post_url, headers), (get, get_url, _), _ = fake.calls
        self.assertEqual((post, post_url), ("POST", "https://cloud.langfuse.com/api/public/otel/v1/traces"))
        self.assertEqual(get, "GET")
        self.assertTrue(get_url.startswith("https://cloud.langfuse.com/api/public/v2/observations?"))
        self.assertIn(f"traceId={fake.span['traceId']}", get_url)
        self.assertIn("fromStartTime=", get_url)
        self.assertIn("toStartTime=", get_url)
        self.assertEqual(headers["x-langfuse-ingestion-version"], "4")
        self.assertTrue(headers["Authorization"].startswith("Basic "))

    def test_span_is_valid_otlp_json(self):
        fake = FakeLangfuse()
        run(fake)
        span = fake.span
        self.assertRegex(span["traceId"], r"^[0-9a-f]{32}$")
        self.assertRegex(span["spanId"], r"^[0-9a-f]{16}$")
        self.assertLess(int(span["startTimeUnixNano"]), int(span["endTimeUnixNano"]))

    def test_never_uses_the_retired_v3_endpoints(self):
        fake = FakeLangfuse()
        run(fake)
        for _, url, _ in fake.calls:
            self.assertNotIn("/api/public/ingestion", url)
            self.assertNotIn("/api/public/traces", url)

    def test_rejected_span_fails(self):
        body = json.dumps({"partialSuccess": {"rejectedSpans": "1", "errorMessage": "bad"}}).encode()
        with self.assertRaisesRegex(AssertionError, "rejected"):
            run(FakeLangfuse(ingest_body=body))

    def test_ingestion_error_fails(self):
        with self.assertRaisesRegex(AssertionError, "returned 401"):
            run(FakeLangfuse(ingest_status=401))

    def test_span_not_readable_fails(self):
        with self.assertRaisesRegex(AssertionError, "not readable"):
            run(FakeLangfuse(visible=False))

    def test_reports_the_retention_setting(self):
        self.assertIn("retention not set (kept indefinitely)", run(FakeLangfuse()))
        self.assertIn("retention 30 days", run(FakeLangfuse(retention=30)))

    def test_staging_and_prod_refuse_a_host_other_than_the_eu_cloud(self):
        for env in ("staging", "prod"):
            with self.assertRaisesRegex(AssertionError, "not Langfuse's EU cloud"):
                run(FakeLangfuse(), env=env, LANGFUSE_BASE_URL="https://us.cloud.langfuse.com")
        self.assertIn("EU cloud", run(FakeLangfuse(), env="prod"))

    def test_missing_keys_fail_by_name(self):
        with mock.patch.dict(os.environ, {k: "" for k in KEYS}):
            with self.assertRaisesRegex(AssertionError, "missing LANGFUSE_PUBLIC_KEY"):
                doctor.c_langfuse("dev")


class QuotaIdentity(unittest.TestCase):
    """bedrock-quota names the IAM identity whose policy lacks servicequotas:ListServiceQuotas, never the account id."""

    def name_for(self, arn):
        sts = mock.Mock(get_caller_identity=mock.Mock(return_value={"Arn": arn}))
        with mock.patch.dict("sys.modules", {"boto3": mock.Mock(client=mock.Mock(return_value=sts))}):
            return doctor._iam_name()

    def test_names_a_user_or_role_without_the_account(self):
        self.assertEqual(self.name_for("arn:aws:iam::123456789012:user/nutrivo-worker-staging"),
                         "IAM user 'nutrivo-worker-staging'")
        self.assertEqual(self.name_for("arn:aws:sts::123456789012:assumed-role/nutrivo-prod/s1"), "IAM role 'nutrivo-prod'")
        self.assertNotIn("123456789012", self.name_for("arn:aws:iam::123456789012:user/a/b/bob"))
        self.assertEqual(self.name_for("arn:aws:iam::123456789012:root"), "this identity")

    def test_falls_back_when_sts_fails(self):
        boom = mock.Mock(client=mock.Mock(side_effect=RuntimeError("no network")))
        with mock.patch.dict("sys.modules", {"boto3": boom}):
            self.assertEqual(doctor._iam_name(), "this identity")


if __name__ == "__main__":
    unittest.main()
