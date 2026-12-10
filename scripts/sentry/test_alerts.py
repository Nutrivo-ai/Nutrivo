"""Tests for Sentry alert routing (T-1102): the config against docs/17 and spec/nfr.yaml, and a fake Sentry API.
Run: uv run --no-project --with pyyaml python -m unittest discover -s scripts/sentry -p 'test_*.py'"""
import os, unittest

import yaml

import alerts

ENV = {"SENTRY_PROJECT_WEB": "nutrivo-web", "SENTRY_PROJECT_WORKER": "nutrivo-worker"}.get
CFG = alerts.load()


def nfr():
    with open(os.path.join(alerts.ROOT, "spec/nfr.yaml"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


ORG = "organizations/nutrivo/"
PROJECT_IDS = {"nutrivo-web": "11", "nutrivo-worker": "12", "nutrivo-functions": "13"}
STREAMS = [{"id": str(100 + int(pid)), "type": "issue_stream", "projectId": pid, "name": "Issue Stream"}
           for pid in PROJECT_IDS.values()]


class FakeApi(alerts.Api):
    """Sentry's Monitors API: workflows (alerts) and detectors (monitors), by listing, POST and PUT."""
    def __init__(self, alerts_=(), monitors=(), answer=201):
        super().__init__("https://de.sentry.io", "nutrivo", "token")
        self.alerts, self.monitors, self.answer, self.calls = list(alerts_), STREAMS + list(monitors), answer, []

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            if path.startswith(f"{ORG}workflows/"):
                return 200, self.alerts
            if path.startswith(f"{ORG}detectors/"):
                return 200, self.monitors
            if path.startswith("projects/nutrivo/"):
                return 200, {"id": PROJECT_IDS[path.split("/")[2]]}
            return 404, None
        return self.answer, {"id": f"new-{len(self.calls)}"}

    def writes(self):
        return [(m, p, b) for m, p, b in self.calls if m != "GET"]


class Config(unittest.TestCase):
    def test_new_production_issues_reach_email_and_github(self):
        rule = next(r for r in CFG["issue_alerts"] if r["name"] == "New issue in production")
        self.assertEqual(rule["environment"], "prod")
        self.assertEqual(set(rule["notify"]), {"email", "github_issue"})
        self.assertEqual(set(rule["projects"]), {"web", "worker", "functions"})

    def test_missed_crons_alert_in_every_project_that_has_monitors(self):
        rule = next(r for r in CFG["issue_alerts"] if r.get("category") == "cron")
        with open(os.path.join(alerts.ROOT, "config/monitors.yaml"), encoding="utf-8") as fh:
            projects = {m["project"] for m in yaml.safe_load(fh)["monitors"]}
        self.assertTrue(projects <= set(rule["projects"]), projects)
        self.assertIsNone(rule["environment"])

    def test_an_error_rate_alert_for_web_and_worker(self):
        rates = {r["project"] for r in CFG["metric_alerts"] if r["aggregate"] == "failure_rate()"}
        self.assertEqual(rates, {"web", "worker"})

    def test_nfr_every_performance_budget_has_an_alert_or_a_reason(self):
        budgets = {f"performance.{k}" for k in nfr()["performance"]}
        alerted = {r["budget"] for r in CFG["metric_alerts"] if r.get("budget")}
        reasons = set(CFG.get("not_alerted") or {})
        self.assertEqual(budgets - alerted - reasons, set())
        self.assertEqual((alerted | reasons) - budgets, set())     # nothing names a budget that is gone
        self.assertEqual(alerted & reasons, set())

    def test_nfr_latency_thresholds_equal_the_budgets(self):
        perf = nfr()["performance"]
        for rule in (r for r in CFG["metric_alerts"] if r.get("budget")):
            key = rule["budget"].split(".", 1)[1]
            budget_ms = perf[key] * 1000 if key.endswith("_s") else perf[key]
            self.assertEqual(rule["above_ms"], budget_ms, rule["name"])

    def test_docs_17_describes_the_routing(self):
        with open(os.path.join(alerts.ROOT, "docs/17-observability.md"), encoding="utf-8") as fh:
            docs = fh.read()
        for text in ("config/sentry-alerts.yaml", "SENTRY_ALERT_TEAM", "sentry-alerts.yml"):
            self.assertIn(text, docs)

    def test_names_are_unique(self):
        names = [r["name"] for r in CFG["issue_alerts"] + CFG["metric_alerts"]]     # sync matches by name
        self.assertEqual(len(names), len(set(names)))


def by_name(rules, name):
    return next(r for r in rules if r["name"] == name)


class Payloads(unittest.TestCase):
    def test_issue_alert_payload(self):
        rule = by_name(alerts.desired(CFG, "42", "7", ENV), "New issue in production")
        self.assertEqual(rule["projects"], ["nutrivo-web", "nutrivo-worker", "nutrivo-functions"])
        body = rule["alert"]
        self.assertEqual((body["environment"], body["config"]), ("prod", {"frequency": 30}))
        self.assertEqual(body["triggers"]["conditions"],
                         [{"type": "first_seen_event", "comparison": True, "conditionResult": True}])
        email, github = body["actionFilters"][0]["actions"]
        self.assertEqual(email, {"type": "email", "integrationId": None, "data": {},
                                 "config": {"targetType": "team", "targetIdentifier": "42"}})
        self.assertEqual((github["type"], github["integrationId"]), ("github", "7"))
        self.assertEqual(github["data"]["additional_fields"]["repo"], "Nutrivo-ai/Nutrivo")

    def test_cron_alert_filters_on_the_outage_category_in_every_environment(self):
        body = by_name(alerts.desired(CFG, 1, "7", ENV), "Missed or failed cron")["alert"]
        self.assertEqual(body["actionFilters"][0]["conditions"],
                         [{"type": "issue_category", "comparison": {"value": 10}, "conditionResult": True}])
        self.assertIsNone(body["environment"])

    def test_metric_alerts_are_production_only_and_email_the_team(self):
        for rule in alerts.desired(CFG, 42, "7", ENV):
            if rule["kind"] == "metric":
                self.assertEqual(rule["alert"]["environment"], "prod")
                self.assertEqual(rule["monitor"]["dataSources"][0]["environment"], "prod")
                self.assertEqual(rule["alert"]["actionFilters"][0]["actions"], [alerts.email_team(42)])
                self.assertEqual(rule["monitor"]["owner"], "team:42")

    def test_metric_monitor_opens_a_high_issue_above_the_threshold_and_resolves_at_or_below(self):
        rule = by_name(alerts.desired(CFG, 42, "7", ENV), "p95 over budget: verify page")["monitor"]
        self.assertEqual((rule["type"], rule["config"]), ("metric_issue", {"detectionType": "static"}))
        self.assertEqual(rule["conditionGroup"]["conditions"],
                         [{"type": "gt", "comparison": 300, "conditionResult": 75},
                          {"type": "lte", "comparison": 300, "conditionResult": 0}])
        self.assertEqual(rule["dataSources"][0]["timeWindow"], 3600)          # the Monitors API takes seconds

    def test_metric_alerts_read_segment_spans_not_the_retired_transactions_dataset(self):
        """#494: Sentry refuses the transactions dataset (410 since 3 Dec 2026) and sentry-sdk 3 streams spans."""
        sources = [r["monitor"]["dataSources"][0] for r in alerts.desired(CFG, 42, "7", ENV) if r["kind"] == "metric"]
        self.assertTrue(sources)
        for source in sources:
            self.assertEqual((source["dataset"], source["eventTypes"], source["queryType"]),
                             ("events_analytics_platform", ["trace_item_span"], 1))
            self.assertTrue(source["query"].startswith("is_transaction:true"), source["query"])
            self.assertNotIn("transaction.duration", source["aggregate"])
            self.assertGreaterEqual(source["timeWindow"], 300)      # the spans dataset's shortest window
        check = by_name(alerts.desired(CFG, 42, "7", ENV), "p95 over budget: check job")["monitor"]["dataSources"][0]
        self.assertEqual((check["aggregate"], check["query"]),
                         ("p95(span.duration)", 'is_transaction:true transaction:"job:check"'))

    def test_github_issue_without_the_integration_is_refused(self):
        with self.assertRaisesRegex(ValueError, "GitHub integration is not installed"):
            alerts.desired(CFG, 1, None, ENV)

    def test_a_frequency_sentry_does_not_take_is_refused(self):
        rule = {**CFG["issue_alerts"][0], "frequency_min": 7}
        with self.assertRaisesRegex(ValueError, "frequency_min"):
            alerts.issue_alert(rule, 1, "7", CFG)

    def test_a_missing_project_variable_stops(self):
        with self.assertRaises(SystemExit):
            alerts.desired(CFG, 1, "7", {}.get)


class Sync(unittest.TestCase):
    def rules(self):
        return alerts.desired(CFG, 42, "7", ENV)

    def objects(self):
        return sum(2 if r["kind"] == "metric" else 1 for r in self.rules())

    def test_check_reports_missing_alerts_and_monitors_and_writes_nothing(self):
        api, lines = FakeApi(), []
        drift = alerts.sync(api, self.rules(), apply=False, out=lines.append)
        self.assertEqual(drift, self.objects())
        self.assertEqual(api.writes(), [])
        self.assertTrue(all(l.endswith(": missing") for l in lines), lines)
        self.assertFalse(any("alert-rules" in p or p.endswith("/rules/") for _, p, _ in api.calls))

    def test_apply_creates_the_alert_first_and_connects_its_monitor(self):
        api = FakeApi()
        alerts.sync(api, self.rules(), apply=True, out=lambda _: None)
        writes = api.writes()
        self.assertEqual(len(writes), self.objects())
        self.assertTrue(all(m == "POST" for m, _, _ in writes))
        i = next(i for i, (_, _, b) in enumerate(writes) if b["name"] == "p95 over budget: check job")
        (_, alert_path, alert), (_, monitor_path, monitor) = writes[i], writes[i + 1]
        self.assertEqual(alert_path, f"{ORG}workflows/")
        self.assertEqual(monitor_path, f"{ORG}projects/nutrivo-worker/detectors/")
        self.assertEqual(monitor["workflowIds"], [f"new-{api.calls.index(writes[i]) + 1}"])

    def test_issue_alert_connects_each_named_projects_issue_stream(self):
        api = FakeApi()
        alerts.sync(api, self.rules(), apply=True, out=lambda _: None)
        body = next(b for _, _, b in api.writes() if b["name"] == "New issue in production")
        self.assertEqual(body["detectorIds"], ["111", "112", "113"])

    def test_a_project_without_an_issue_stream_stops(self):
        api = FakeApi()
        api.monitors = STREAMS[:1]
        with self.assertRaisesRegex(SystemExit, "no Issue Stream monitor"):
            alerts.sync(api, self.rules(), apply=False, out=lambda _: None)

    def test_apply_updates_by_name_and_leaves_up_to_date_ones_alone(self):
        rules = self.rules()
        issue = by_name(rules, "New issue in production")
        changed = {**issue["alert"], "id": "90", "config": {"frequency": 5}}
        metric = by_name(rules, "p95 over budget: board")
        alert = {**metric["alert"], "id": "91", "detectorIds": ["92"],
                 "actionFilters": [{**metric["alert"]["actionFilters"][0], "id": "f1"}]}
        source = metric["monitor"]["dataSources"][0]
        monitor = {**metric["monitor"], "id": "92", "projectId": "11", "workflowIds": ["91"],
                   "owner": {"type": "team", "id": "42", "name": "nutrivo"},
                   "dataSources": [{"id": "s1", "type": "snuba_query_subscription",
                                    "queryObj": {"snubaQuery": {**source, "id": "q1"}}}]}
        api, lines = FakeApi([changed, alert], [monitor]), []
        alerts.sync(api, rules, apply=True, out=lines.append)
        writes = [(m, p) for m, p, _ in api.writes()]
        self.assertIn(("PUT", f"{ORG}workflows/90/"), writes)
        self.assertNotIn(("PUT", f"{ORG}workflows/91/"), writes)
        self.assertNotIn(("PUT", f"{ORG}detectors/92/"), writes)
        self.assertEqual(len(writes), self.objects() - 2)
        self.assertIn("metric monitor 'p95 over budget: board' (nutrivo-web): up to date", lines)
        self.assertIn("metric alert 'p95 over budget: board': up to date", lines)

    def test_a_write_answered_without_an_id_stops(self):
        api = FakeApi()
        api.call = lambda m, p, b=None: (200, []) if m == "GET" and "workflows" in p else \
            (200, STREAMS) if m == "GET" and "detectors" in p else \
            (200, {"id": "11"}) if m == "GET" else (201, {})
        with self.assertRaisesRegex(SystemExit, "without an id"):
            alerts.sync(api, self.rules(), apply=True, out=lambda _: None)

    def test_monitor_order_read_back_is_not_drift(self):
        issue = by_name(self.rules(), "New issue in production")
        have = {**issue["alert"], "id": "90", "detectorIds": ["113", "111", "112"]}
        lines = []
        alerts.sync(FakeApi([have]), self.rules(), apply=False, out=lines.append)
        self.assertIn("issue alert 'New issue in production': up to date", lines)

    def test_a_refused_write_stops(self):
        with self.assertRaises(SystemExit):
            alerts.sync(FakeApi(answer=400), self.rules(), apply=True, out=lambda _: None)

    def test_a_full_page_stops_rather_than_duplicate(self):
        api = FakeApi([{"id": str(i), "name": f"x{i}"} for i in range(alerts.PAGE)])
        with self.assertRaisesRegex(SystemExit, "paging"):
            alerts.sync(api, self.rules(), apply=False, out=lambda _: None)

    def test_differs_is_loose_about_ids_and_numbers(self):
        self.assertFalse(alerts.differs({"a": 42, "b": [1]}, {"a": "42", "b": [1.0], "extra": 1}))
        self.assertTrue(alerts.differs({"a": 42}, {"a": 43}))
        self.assertTrue(alerts.differs({"a": None}, {"a": "prod"}))
        self.assertTrue(alerts.differs({"a": True}, {"a": False}))


if __name__ == "__main__":
    unittest.main()
