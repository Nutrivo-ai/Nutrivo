"""Sentry alert routing as code (T-1102, docs/17 "Alerts"), from config/sentry-alerts.yaml, on Sentry's Monitors API.

  alerts.py check     read-only: list each alert or monitor that is missing or differs; exit 1 when any does
  alerts.py apply     create or update each one by name; alerts and monitors the file does not name are left alone
  alerts.py plan      print the payloads that would be sent, with placeholder ids; needs no keys or network

Sentry moved the organisation from alert rules (projects/{org}/{p}/rules/, organizations/{org}/alert-rules/, both 404
now) to monitors (detectors) and alerts (workflows):
  https://docs.sentry.io/api/monitors/fetch-an-organizations-monitors/   GET  organizations/{org}/detectors/
  https://docs.sentry.io/api/monitors/create-a-monitor-for-a-project/    POST organizations/{org}/projects/{p}/detectors/
  https://docs.sentry.io/api/monitors/update-a-monitor-by-id/            PUT  organizations/{org}/detectors/{id}/
  https://docs.sentry.io/api/monitors/fetch-alerts/                      GET  organizations/{org}/workflows/
  https://docs.sentry.io/api/monitors/create-an-alert-for-an-organization/  POST organizations/{org}/workflows/
  https://docs.sentry.io/api/monitors/update-an-alert-by-id/             PUT  organizations/{org}/workflows/{id}/
An issue alert becomes one alert (workflow) connected to each named project's Issue Stream monitor, which Sentry keeps
per project. A metric alert becomes a metric_issue monitor (the threshold) plus an alert of the same name (who is told).

Runs only in GitHub Actions (sentry-alerts.yml, production environment), with SENTRY_AUTH_TOKEN (scopes alerts:write,
project:read, team:read, org:read), SENTRY_ORG, SENTRY_PROJECT_WEB, SENTRY_PROJECT_WORKER and optionally
SENTRY_PROJECT_FUNCTIONS, SENTRY_ALERT_TEAM and SENTRY_URL. Prints names and outcomes, never a token."""
import argparse, json, os, sys, urllib.error, urllib.parse, urllib.request

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(ROOT, "config/sentry-alerts.yaml")
E = os.environ.get

# Issue categories of the alert filter `issue_category` (create-an-alert-for-an-organization). Sentry files missed
# and failed check-ins, and uptime failures, under Outage (10); the old Cron category (4) is gone.
CATEGORIES = {"error": 1, "cron": 10}
FREQUENCIES = {0, 5, 10, 30, 60, 180, 720, 1440}       # the minutes `config.frequency` takes
HIGH, RESOLVED = 75, 0                                  # conditionResult: the priority the monitor's issue opens at
DEFAULT_PROJECTS = {"SENTRY_PROJECT_FUNCTIONS": "nutrivo-functions"}
PAGE = 100                                              # the listing endpoints' largest page

# Metric monitors read the spans dataset (EAP): Sentry refuses the transactions dataset through its API since
# 3 Dec 2026, and sentry-sdk 3 (worker) streams spans. A transaction is a segment span (`is_transaction:true`); its
# duration is `span.duration` (#494).
SPANS_DATASET = "events_analytics_platform"
PERFORMANCE = 1            # SnubaQuery.Type.PERFORMANCE: the only query type the spans dataset takes
SPAN_SEGMENTS = "is_transaction:true"


def load(path=CONFIG):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def project_slug(cfg, role, env=E):
    var = cfg["projects"][role]
    slug = env(var) or DEFAULT_PROJECTS.get(var)
    if not slug:
        raise SystemExit(f"{var} is not set (the Sentry project for {role})")
    return slug


def email_team(team_id):
    return {"type": "email", "integrationId": None, "data": {},
            "config": {"targetType": "team", "targetIdentifier": str(team_id)}}


def frequency(rule):
    minutes = int(rule["frequency_min"])
    if minutes not in FREQUENCIES:
        raise ValueError(f"{rule['name']}: frequency_min must be one of {sorted(FREQUENCIES)}")
    return minutes


def issue_alert(rule, team_id, github=None, cfg=None):
    """The body of POST organizations/{org}/workflows/ for one issue alert, less detectorIds (resolved by sync)."""
    if rule.get("when") != "first_seen":
        raise ValueError(f"{rule['name']}: only `when: first_seen` is supported")
    actions = []
    for target in rule["notify"]:
        if target == "email":
            actions.append(email_team(team_id))
        elif target == "github_issue":
            if github is None:
                raise ValueError(f"{rule['name']}: Sentry's GitHub integration is not installed in the organisation")
            actions.append({"type": "github", "integrationId": str(github),
                            "data": {"additional_fields": {"integration": str(github), "repo": cfg["github_repo"],
                                                           "labels": list(cfg.get("github_labels") or [])}},
                            "config": {"targetType": "specific"}})
        else:
            raise ValueError(f"{rule['name']}: unknown target {target!r}")
    filters = []
    if rule.get("category"):
        filters.append({"type": "issue_category", "comparison": {"value": CATEGORIES[rule["category"]]},
                        "conditionResult": True})
    return {"name": rule["name"], "enabled": True, "environment": rule.get("environment"),
            "config": {"frequency": frequency(rule)},
            "triggers": {"logicType": "any-short",
                         "conditions": [{"type": "first_seen_event", "comparison": True, "conditionResult": True}]},
            "actionFilters": [{"logicType": "all", "conditions": filters, "actions": actions}]}


def metric_monitor(rule, team_id):
    """The body of POST organizations/{org}/projects/{p}/detectors/ for one metric alert (production only), less
    workflowIds (the id of its alert, resolved by sync)."""
    threshold = rule["above_ms"] if "above_ms" in rule else rule["above"]
    query = " ".join(q for q in (SPAN_SEGMENTS, rule.get("query") or "") if q)
    return {"name": rule["name"], "type": "metric_issue", "enabled": True, "owner": f"team:{team_id}",
            "dataSources": [{"dataset": SPANS_DATASET, "queryType": PERFORMANCE, "eventTypes": ["trace_item_span"],
                             "aggregate": rule["aggregate"], "query": query, "environment": "prod",
                             "timeWindow": int(rule["window_min"]) * 60}],       # seconds
            "config": {"detectionType": "static"},
            "conditionGroup": {"logicType": "any",
                               "conditions": [{"type": "gt", "comparison": threshold, "conditionResult": HIGH},
                                              {"type": "lte", "comparison": threshold,
                                               "conditionResult": RESOLVED}]}}


def metric_alert(rule, team_id):
    """The alert (workflow) that emails the team when the metric monitor of the same name opens an issue."""
    return {"name": rule["name"], "enabled": True, "environment": "prod", "config": {"frequency": 0},
            "triggers": {"logicType": "any-short", "conditions": []},
            "actionFilters": [{"logicType": "any-short", "conditions": [], "actions": [email_team(team_id)]}]}


def desired(cfg, team_id, github, env=E):
    """One entry per rule in the file: {kind, name, projects, alert, monitor (metric only)}."""
    out = []
    for rule in cfg.get("issue_alerts") or []:
        out.append({"kind": "issue", "name": rule["name"],
                    "projects": [project_slug(cfg, role, env) for role in rule["projects"]],
                    "alert": issue_alert(rule, team_id, github, cfg)})
    for rule in cfg.get("metric_alerts") or []:
        out.append({"kind": "metric", "name": rule["name"], "projects": [project_slug(cfg, rule["project"], env)],
                    "alert": metric_alert(rule, team_id), "monitor": metric_monitor(rule, team_id)})
    return out


def differs(want, have):
    """Loose comparison: every key we send must come back equal; ids and numbers are compared as text."""
    if isinstance(want, dict):
        return not isinstance(have, dict) or any(differs(v, have.get(k)) for k, v in want.items())
    if isinstance(want, list):
        return not isinstance(have, list) or len(want) != len(have) or any(differs(a, b) for a, b in zip(want, have))
    if want is None:
        return have not in (None, "")
    if isinstance(want, bool):
        return have is not want
    if isinstance(want, (int, float)):
        try:
            return float(want) != float(have)
        except (TypeError, ValueError):
            return True
    return str(want) != str(have)


def as_sent(monitor):
    """A monitor as read back, in the shape it is sent: a data source comes back as its query object's snubaQuery."""
    sources = []
    for source in monitor.get("dataSources") or []:
        query = (source.get("queryObj") or {}).get("snubaQuery") if isinstance(source, dict) else None
        sources.append({**source, **query} if query else source)
    owner = monitor.get("owner")
    if isinstance(owner, dict):        # an actor may come back as an object: compare it as `type:id`, as it is sent
        owner = f"{owner.get('type')}:{owner.get('id')}"
    return {**monitor, "dataSources": sources, "owner": owner}


def as_sent_alert(alert):
    """An alert as read back, with its monitors in the order they are sent (Sentry does not promise one)."""
    ids = alert.get("detectorIds")
    return {**alert, "detectorIds": sorted(ids, key=int)} if isinstance(ids, list) else alert


class Api:
    def __init__(self, base, org, token):
        self.base, self.org, self.token = base.rstrip("/"), org, token

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"{self.base}/api/0/{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, None

    def get(self, path):
        status, body = self.call("GET", path)
        if status != 200:
            raise SystemExit(f"GET {path.split('?')[0]} answered {status}")
        return body

    def listing(self, path):
        rows = self.get(f"{path}?per_page={PAGE}")
        if len(rows) >= PAGE:      # one page is all this organisation has; stop rather than miss a row and duplicate
            raise SystemExit(f"GET {path} returned a full page of {PAGE}; paging is not implemented")
        return rows


def resolve(api, team_slug):
    team = api.get(f"teams/{api.org}/{urllib.parse.quote(team_slug)}/")
    integrations = api.get(f"organizations/{api.org}/integrations/?provider_key=github")
    return team["id"], (integrations[0]["id"] if integrations else None)


def sync(api, rules, apply, out=print):
    """Compare (and with apply, create or update) each alert and monitor by name; returns how many were missing or
    differed. A metric rule's alert is synced first, so its monitor can name the alert's id."""
    alerts_path, monitors_path = f"organizations/{api.org}/workflows/", f"organizations/{api.org}/detectors/"
    alerts = {a["name"]: a for a in api.listing(alerts_path)}
    monitors = api.listing(monitors_path)
    metric = {m["name"]: m for m in monitors if m.get("type") == "metric_issue"}
    streams = {str(m.get("projectId")): m["id"] for m in monitors if m.get("type") == "issue_stream"}
    project_ids = {}

    def project_id(slug):
        if slug not in project_ids:
            project_ids[slug] = str(api.get(f"projects/{api.org}/{urllib.parse.quote(slug)}/")["id"])
        return project_ids[slug]

    def put(label, create_path, update_path, existing, payload):
        """Returns (drift, id); with apply, writes."""
        if existing is not None and not differs(payload, existing):
            out(f"{label}: up to date")
            return 0, existing["id"]
        state = "missing" if existing is None else "differs"
        if not apply:
            out(f"{label}: {state}")
            return 1, existing and existing["id"]
        method, target = ("POST", create_path) if existing is None else ("PUT", f"{update_path}{existing['id']}/")
        status, body = api.call(method, target, payload)
        if status not in (200, 201, 202):
            raise SystemExit(f"{label}: {method} answered {status}")
        out(f"{label}: {'created' if existing is None else 'updated'}")
        new_id = (body or {}).get("id") or (existing and existing["id"])
        if not new_id:
            raise SystemExit(f"{label}: {method} answered {status} without an id")
        return 1, new_id

    drift = 0
    for rule in rules:
        alert, existing = dict(rule["alert"]), alerts.get(rule["name"])
        existing = existing and as_sent_alert(existing)
        if rule["kind"] == "issue":
            missing = [s for s in rule["projects"] if project_id(s) not in streams]
            if missing:
                raise SystemExit(f"no Issue Stream monitor in {', '.join(missing)}")
            alert["detectorIds"] = sorted((streams[project_id(s)] for s in rule["projects"]), key=int)
        else:
            monitor = metric.get(rule["name"])
            if monitor is not None:        # an alert update keeps its monitor connected
                alert["detectorIds"] = [monitor["id"]]
        changed, alert_id = put(f"{rule['kind']} alert '{rule['name']}'", alerts_path, alerts_path, existing, alert)
        drift += changed
        if rule["kind"] == "metric":
            slug = rule["projects"][0]
            existing_monitor = metric.get(rule["name"])
            want = {**rule["monitor"], "workflowIds": [alert_id] if alert_id else ["<new alert>"]}
            changed, _ = put(f"metric monitor '{rule['name']}' ({slug})",
                             f"organizations/{api.org}/projects/{urllib.parse.quote(slug)}/detectors/", monitors_path,
                             existing_monitor and as_sent(existing_monitor), want)
            drift += changed
    return drift


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["check", "apply", "plan"])
    args = ap.parse_args(argv)
    cfg = load()
    team_slug = E("SENTRY_ALERT_TEAM") or cfg["team"]
    if args.mode == "plan":
        env = lambda n: E(n) or f"<{n}>"   # noqa: E731
        for rule in desired(cfg, 0, "<github>", env):
            print(json.dumps(rule))
        return 0
    missing = [n for n in ("SENTRY_AUTH_TOKEN", "SENTRY_ORG") if not E(n)]
    if missing:
        raise SystemExit("missing " + ", ".join(missing))
    api = Api(E("SENTRY_URL") or "https://de.sentry.io", E("SENTRY_ORG"), E("SENTRY_AUTH_TOKEN"))
    team_id, github = resolve(api, team_slug)
    drift = sync(api, desired(cfg, team_id, github), apply=args.mode == "apply")
    print(f"{drift} alert(s) or monitor(s) {'changed' if args.mode == 'apply' else 'missing or different'}; "
          f"team {team_slug}")
    return 1 if drift and args.mode == "check" else 0


if __name__ == "__main__":
    sys.exit(main())
