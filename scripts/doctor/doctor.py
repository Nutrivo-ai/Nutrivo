"""Prove every external service works with the stored keys. Run inside scripts/env/run.sh (make doctor ENV=...).
Never prints a secret. Sentry and Langfuse are proven by a round-trip: send, then read back through their APIs."""
import argparse, base64, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REQUIRED = {
    "dev": ["bedrock", "bedrock-profiles", "stripe", "sentry", "langfuse", "infisical-scope"],
    "staging": ["supabase", "supabase-management", "function-secrets", "postgres", "supabase-grants", "bedrock",
                "bedrock-profiles", "bedrock-retention", "anthropic", "ses", "stripe", "sentry", "langfuse", "posthog",
                "vercel", "render", "app"],
    "prod": ["supabase", "supabase-management", "pitr", "function-secrets", "postgres", "supabase-grants", "bedrock",
             "bedrock-profiles", "bedrock-retention", "anthropic", "ses", "stripe", "sentry", "langfuse", "posthog",
             "vercel", "render"],
}
WRITES = {"sentry", "langfuse", "posthog", "bedrock"}  # skipped with --readonly
E = os.environ.get
BEDROCK_MODEL_VARS = ("BEDROCK_MODEL_TRIAGE", "BEDROCK_MODEL_JUDGEMENT", "BEDROCK_MODEL_EXTRACTION")
# D-02: the Regions the eu. geo profile may process a request in. Every other Region fails, even one named eu-*
# (eu-central-2 is Zurich, eu-west-2 London): a new one needs a decision first.
EU_REGIONS = ("eu-central-1", "eu-north-1", "eu-south-1", "eu-south-2", "eu-west-1", "eu-west-3")
# D-17: Sentry's EU region and PostHog's EU cloud. Staging and production keep customer data in the EU (non-negotiable
# 10), so a DSN or host anywhere else fails there instead of being used.
SENTRY_EU_SUFFIX = ".de.sentry.io"
POSTHOG_EU_HOSTS = ("eu.i.posthog.com", "eu.posthog.com")
LANGFUSE_EU_HOST = "cloud.langfuse.com"  # Langfuse EU cloud (D-17); us.cloud.langfuse.com is the US region


def _read(rel):
    try:
        with open(os.path.join(ROOT, rel)) as fh:
            return fh.read()
    except OSError:
        return ""


def _secret_values():
    """Values of every canonical secret name (config/secrets.yaml), alias and INFISICAL_* variable."""
    names = set(re.findall(r"name: ([A-Z0-9_]+)", _read("config/secrets.yaml")))
    names |= set(re.findall(r"^\s*[A-Z0-9_]+\s*=\s*([A-Z0-9_]+)", _read("config/secret-aliases.env"), re.M))
    names |= {n for n in os.environ if n.startswith("INFISICAL_")}
    out = set()
    for v in (E(n, "").strip() for n in names):
        # the value, its escaped form (as a bytes repr shows it) and each part of a value with whitespace inside
        out |= {p for p in (v, v.encode("unicode_escape").decode(), *v.split()) if len(p) >= 6}
    return out


SECRETS = _secret_values()


def redact(text):
    """Exception messages can quote a credential (http.client echoes a malformed header in full): mask them all."""
    for v in sorted(SECRETS, key=len, reverse=True):
        text = text.replace(v, "***")
    return text


class Skip(Exception):
    pass


def http(method, url, headers=None, data=None, timeout=20):
    body = json.dumps(data).encode() if isinstance(data, (dict, list)) else data
    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
    if isinstance(data, (dict, list)):
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def need(*names):
    missing = [n for n in names if not E(n)]
    if missing:
        raise AssertionError("missing " + ", ".join(missing))


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def poll(fn, seconds=90, every=5):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(every)
    return False


def c_supabase(env):
    need("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY")
    url, anon = E("SUPABASE_URL").rstrip("/"), E("SUPABASE_ANON_KEY")
    s, b = http("POST", f"{url}/rest/v1/rpc/coverage_snapshot", {"apikey": anon, **bearer(anon)}, {})
    assert s not in (401, 403), f"the anon key was rejected ({s})"
    if s == 404:
        raise Skip("keys accepted; schema not deployed yet (deploy-staging, from T-010)")
    assert s == 200, f"coverage_snapshot returned {s} (are migrations applied and schemas exposed?)"
    rs = json.loads(b).get("ruleset_version")
    svc = E("SUPABASE_SERVICE_ROLE_KEY")
    s, _ = http("GET", f"{url}/rest/v1/jurisdictions?select=id&limit=1", {"apikey": svc, **bearer(svc), "Accept-Profile": "ref"})
    assert s == 200, f"ref schema not reachable with the service key ({s}); expose app and ref in API settings"
    return f"migrations live, ruleset {rs}"


def c_supabase_management(env):
    need("SUPABASE_ACCESS_TOKEN", "SUPABASE_PROJECT_REF")
    s, b = http("GET", f"https://api.supabase.com/v1/projects/{E('SUPABASE_PROJECT_REF')}", bearer(E("SUPABASE_ACCESS_TOKEN")))
    assert s == 200, f"management API returned {s}"
    region = json.loads(b).get("region")
    assert region == "eu-central-1", f"project region is {region}; decision D-02 says eu-central-1"
    return f"project in {region}"


def c_pitr(env):
    """T-1101, gate G7: point-in-time recovery is on (docs/18 Backups). Read-only; required for prod only, so a
    release cannot pass its doctor step while prod has no PITR."""
    need("SUPABASE_ACCESS_TOKEN", "SUPABASE_PROJECT_REF")
    s, b = http("GET", f"https://api.supabase.com/v1/projects/{E('SUPABASE_PROJECT_REF')}/database/backups",
                bearer(E("SUPABASE_ACCESS_TOKEN")))
    assert s == 200, f"management API returned {s} for the project's backups"
    body = json.loads(b)
    assert body.get("pitr_enabled") is True, ("point-in-time recovery is off: turn on the PITR add-on "
                                              "(docs/runbooks/restore-drill.md)")
    assert body.get("walg_enabled") is True, "PITR is on but WAL archiving (walg_enabled) is off"
    return "point-in-time recovery on"


# What scripts/deploy/function-secrets.sh puts in each Supabase project before the Edge Functions deploy.
FUNCTION_SECRETS = ("STRIPE_WEBHOOK_SECRET", "SENTRY_DSN_FUNCTIONS", "VISITOR_KEY_SECRET", "NUTRIVO_ENV",
                    "NUTRIVO_RELEASE")


def c_function_secrets(env):
    """The Edge Functions' secrets exist in the Supabase project (names only: the Management API never returns a
    value), and the stored DSN is in Sentry's EU region. stripe-webhook refuses every event without its secret;
    without VISITOR_KEY_SECRET every web visitor shares the web server's rate limit at verify, share and supplier-upload."""
    need("SUPABASE_ACCESS_TOKEN", "SUPABASE_PROJECT_REF", "STRIPE_WEBHOOK_SECRET", "SENTRY_DSN_FUNCTIONS",
         "VISITOR_KEY_SECRET")
    host = urllib.parse.urlparse(E("SENTRY_DSN_FUNCTIONS")).hostname or ""
    assert host.endswith(SENTRY_EU_SUFFIX), f"SENTRY_DSN_FUNCTIONS is not in Sentry's EU region (*{SENTRY_EU_SUFFIX}, D-17)"
    assert E("STRIPE_WEBHOOK_SECRET").startswith("whsec_"), "STRIPE_WEBHOOK_SECRET is not a Stripe signing secret"
    assert len(E("VISITOR_KEY_SECRET")) >= 32, "VISITOR_KEY_SECRET is shorter than 32 characters"
    s, b = http("GET", f"https://api.supabase.com/v1/projects/{E('SUPABASE_PROJECT_REF')}/secrets",
                bearer(E("SUPABASE_ACCESS_TOKEN")))
    assert s == 200, f"management API returned {s} for the project's secrets"
    names = {row.get("name") for row in json.loads(b)}
    missing = [n for n in FUNCTION_SECRETS if n not in names]
    if missing and not any(n in names for n in FUNCTION_SECRETS):
        raise Skip("no function secrets yet: deploy-staging sets them before the functions deploy")
    assert not missing, f"missing in the Supabase project: {', '.join(missing)} (scripts/deploy/function-secrets.sh)"
    return f"{len(FUNCTION_SECRETS)} function secrets set"


def psql(sql):
    need("DATABASE_URL")
    if not shutil.which("psql"):
        raise Skip("psql not installed")
    # A read-only transaction: the doctor never changes the database it checks.
    r = subprocess.run(["psql", E("DATABASE_URL"), "-qAt", "-v", "ON_ERROR_STOP=1",
                        "-c", "set default_transaction_read_only = on", "-c", sql],
                       capture_output=True, text=True, timeout=30)
    # psql's errors can quote parts of the URL, password included: report the exit code only.
    assert r.returncode == 0, f"connection or query failed (psql exit {r.returncode})"
    return r.stdout.strip()


def c_postgres(env):
    if psql("select to_regclass('ref.jurisdictions') is not null") != "t":
        raise Skip("connected; schema not deployed yet (deploy-staging, from T-010)")
    return f"{psql('select count(*) from ref.jurisdictions')} jurisdictions"


# D-26: anon and authenticated never write a table in app or ref, now or through default privileges on a new one, and
# Queues are never exposed through PostgREST. has_table_privilege counts grants through PUBLIC and role membership.
GRANTS_SQL = """
with r(role) as (values ('anon'), ('authenticated')),
     p(priv) as (values ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'))
select 'grant ' || p.priv || ' on ' || n.nspname || '.' || c.relname || ' to ' || r.role
  from pg_class c join pg_namespace n on n.oid = c.relnamespace cross join r cross join p
 where n.nspname in ('app', 'ref') and c.relkind in ('r', 'p', 'v', 'f')
   and to_regrole(r.role) is not null and has_table_privilege(r.role, c.oid, p.priv)
union all
select 'default privileges in ' || n.nspname || ' give ' || a.privilege_type || ' on new tables to ' || g.rolname
  from pg_default_acl d join pg_namespace n on n.oid = d.defaclnamespace
  cross join lateral aclexplode(d.defaclacl) a join pg_roles g on g.oid = a.grantee
 where d.defaclobjtype = 'r' and n.nspname in ('app', 'ref') and g.rolname in ('anon', 'authenticated')
   and a.privilege_type in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')
union all
select 'schema pgmq_public exists (Queues exposed through PostgREST)' where to_regnamespace('pgmq_public') is not null
order by 1
"""


def c_supabase_grants(env):
    """Read only: reports what differs from D-26 and never revokes it (a migration does that, after review)."""
    if psql("select to_regnamespace('app') is not null and to_regnamespace('ref') is not null") != "t":
        raise Skip("connected; schema not deployed yet (deploy-staging, from T-010)")
    found = [line for line in psql(GRANTS_SQL).splitlines() if line]
    assert not found, (f"{len(found)} difference(s) from D-26: " + "; ".join(found[:5])
                       + (f"; and {len(found) - 5} more" if len(found) > 5 else ""))
    return "no table writes for anon or authenticated in app or ref, no pgmq_public"


def c_bedrock(env):
    need("AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", *BEDROCK_MODEL_VARS)
    import boto3
    rt = boto3.client("bedrock-runtime", region_name=E("AWS_REGION"))
    for key in BEDROCK_MODEL_VARS:
        rt.converse(modelId=E(key), messages=[{"role": "user", "content": [{"text": "Reply with OK."}]}],
                    inferenceConfig={"maxTokens": 5})
    return f"3 models answer in {E('AWS_REGION')}"


def _region_of(arn):
    """arn:aws:bedrock:<region>:<account>:<resource>"""
    parts = arn.split(":")
    return parts[3] if len(parts) > 5 and parts[0] == "arn" else ""


def bedrock_regions():
    """Each configured model id → the Regions it may run in. An in-Region id (anthropic.*) runs in AWS_REGION; an
    inference profile runs wherever GetInferenceProfile lists a model (docs/14 §1: confirm with GetInferenceProfile)."""
    need("AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", *BEDROCK_MODEL_VARS)
    import boto3
    bedrock = boto3.client("bedrock", region_name=E("AWS_REGION"))
    out = {}
    for key in BEDROCK_MODEL_VARS:
        model = E(key)
        if model.startswith("anthropic."):
            out[key] = [E("AWS_REGION")]
        else:
            profile = bedrock.get_inference_profile(inferenceProfileIdentifier=model)
            out[key] = sorted({_region_of(m.get("modelArn", "")) for m in profile.get("models") or []})
            assert out[key], f"{key}: the inference profile lists no models"
    return out


def c_bedrock_profiles(env):
    """D-02: every configured model routes only to the EU Regions, and requests leave from an EU Region."""
    regions = bedrock_regions()
    bad = [f"AWS_REGION is {E('AWS_REGION')}"] if E("AWS_REGION") not in EU_REGIONS else []
    # D-02: staging and production call Bedrock only through the eu. geo profile. Dev may still use an in-Region id.
    if env in ("staging", "prod"):
        bad += [f"{key} is {E(key)}, not an eu. profile" for key in BEDROCK_MODEL_VARS if not E(key).startswith("eu.")]
    bad += [f"{key} routes to {', '.join(r or '(unreadable ARN)' for r in rs if r not in EU_REGIONS)}"
            for key, rs in regions.items() if any(r not in EU_REGIONS for r in rs)]
    assert not bad, "outside the EU Regions of D-02: " + "; ".join(bad)
    return f"{len(regions)} models, EU Regions only ({', '.join(sorted({r for rs in regions.values() for r in rs}))})"


def c_bedrock_retention(env):
    """D-11: Bedrock data retention is `none` in every Region a configured model may run in. Read only: the doctor
    reports the mode and never calls PutAccountDataRetention (a founder sets it)."""
    import boto3
    regions = sorted({E("AWS_REGION"), *(r for rs in bedrock_regions().values() for r in rs)})
    modes = {}
    for r in regions:
        try:
            modes[r] = boto3.client("bedrock", region_name=r).get_account_data_retention().get("mode")
        except Exception as exc:  # noqa: BLE001 - botocore's ClientError; boto3 is imported here only
            if (getattr(exc, "response", None) or {}).get("Error", {}).get("Code") != "AccessDeniedException":
                raise
            raise AssertionError(f"this identity may not read retention in {r}: allow bedrock:GetAccountDataRetention "
                                 "(read only) in its IAM policy") from None
    bad = [f"{r} is {m or 'unreadable'}" for r, m in modes.items() if m != "none"]
    assert not bad, "data retention is not none: " + ", ".join(bad) + " (D-11; a founder sets it per Region)"
    return f"retention none in {len(regions)} Regions ({', '.join(regions)})"


def _quota_label(model_id):
    """eu.anthropic.claude-haiku-4-5-20251001-v1:0 → "claude haiku 4.5", the words Service Quotas names it by."""
    m = re.search(r"claude-([a-z]+)-(\d+)(?:-(\d))?(?:-\d{8}|-v\d|:|$)", model_id)
    return f"claude {m.group(1)} {m.group(2)}" + (f".{m.group(3)}" if m.group(3) else "") if m else None


def _iam_name():
    """The calling IAM user or role by name (sts:GetCallerIdentity needs no permission), never the account id or a key,
    so a founder knows which identity's policy to change."""
    import boto3
    try:
        arn = boto3.client("sts", region_name=E("AWS_REGION")).get_caller_identity()["Arn"]
    except AssertionError:
        raise   # a test fake refusing a call must still fail the test
    except Exception:  # noqa: BLE001 - botocore's errors; only a label
        return "this identity"
    kind, _, rest = arn.split(":", 5)[-1].partition("/")
    name = rest.split("/")[0] if kind == "assumed-role" else rest.split("/")[-1]
    if not name:
        return "this identity"   # root or an unexpected ARN
    return f"IAM {'role' if kind in ('role', 'assumed-role') else kind} '{name}'"


def c_bedrock_quota(env):
    """Each configured model has a non-zero tokens-per-minute quota for EU (geo) cross-Region inference in AWS_REGION.
    A new model starts at 0 until AWS approves an increase, and then every call is throttled. Advisory: never required,
    so any finding is a warning. Read only (servicequotas:ListServiceQuotas; when that is denied, sts:GetCallerIdentity,
    which needs no permission, to name the identity)."""
    need("AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", *BEDROCK_MODEL_VARS)
    import boto3
    sq = boto3.client("service-quotas", region_name=E("AWS_REGION"))
    try:
        quotas = [q for page in sq.get_paginator("list_service_quotas").paginate(ServiceCode="bedrock")
                  for q in page.get("Quotas") or []]
    except Exception as exc:  # botocore's ClientError; boto3 is imported here only
        if (getattr(exc, "response", None) or {}).get("Error", {}).get("Code") != "AccessDeniedException":
            raise
        raise AssertionError(f"{_iam_name()} may not read quotas: allow servicequotas:ListServiceQuotas (read only) "
                             "in its IAM policy") from None
    tpm = [q for q in quotas if "tokens per minute" in q.get("QuotaName", "").lower()
           and "cross-region" in q.get("QuotaName", "").lower() and "global" not in q.get("QuotaName", "").lower()]
    found, problems = [], []
    for key in BEDROCK_MODEL_VARS:
        if not E(key).startswith("eu."):
            found.append(f"{key} in-Region id, not checked")
            continue
        label = _quota_label(E(key))
        # (?![.\d]): "claude sonnet 4" must not match "Claude Sonnet 4.5"
        hits = [q for q in tpm if label and re.search(rf"\b{re.escape(label)}(?![.\d])", q["QuotaName"].lower())]
        if not hits:
            problems.append(f"{key}: no EU cross-Region tokens-per-minute quota found for {E(key)}")
        for q in hits:
            value = q.get("Value") or 0
            found.append(f"{label} {int(value):,}")
            if value <= 0:
                problems.append(f"{key}: {q['QuotaName']} is 0 in {E('AWS_REGION')}; request an increase "
                                "before switching to this model (docs/07)")
    assert not problems, "; ".join(problems)
    return "tokens per minute: " + ", ".join(dict.fromkeys(found))


def c_ses(env):
    need("AWS_REGION", "SES_FROM_ADDRESS")
    import boto3
    ses = boto3.client("sesv2", region_name=E("AWS_REGION"))
    acct = ses.get_account()
    assert acct.get("SendingEnabled"), "sending is disabled"
    domain = E("SES_FROM_ADDRESS").split("@")[-1]
    ident = ses.get_email_identity(EmailIdentity=domain)
    assert ident.get("VerifiedForSendingStatus"), f"{domain} is not verified"
    return f"{domain} verified" + ("" if acct.get("ProductionAccessEnabled") else ", SANDBOX: request production access")


# The cheapest model, for a one-token probe of the dev key; the workflows run Opus on the same account.
ANTHROPIC_PROBE_MODEL = "claude-haiku-5-5"


def c_anthropic(env):
    if env in ("staging", "prod"):
        # D-11: no Anthropic API for customer data. Names only, never values.
        found = sorted(n for n in os.environ if (n == "ANTHROPIC_API_KEY" or n.startswith("ANTHROPIC_MODEL_"))
                       and E(n, "").strip())
        assert not found, f"{', '.join(found)} set in {env}; the Anthropic API stays in dev (D-11)"
        return "not configured, as D-11 requires"
    need("ANTHROPIC_API_KEY")
    # A one-token message, not GET /v1/models: listing models succeeds with no credits left, while claude-review and
    # claude-autopilot (which read this key from dev) then fail at once with "Credit balance is too low" (#284).
    s, body = http("POST", "https://api.anthropic.com/v1/messages",
                   {"x-api-key": E("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"},
                   {"model": ANTHROPIC_PROBE_MODEL, "max_tokens": 1, "messages": [{"role": "user", "content": "ok"}]})
    if s != 200:
        try:
            err = json.loads(body or b"{}").get("error") or {}
        except ValueError:
            err = {}
        if err.get("type") == "billing_error" or "credit balance" in str(err.get("message", "")).lower():
            raise AssertionError("the key's credit balance is too low (claude-review and claude-autopilot fail until it is topped up)")
        raise AssertionError(f"messages endpoint returned {s} {err.get('type', '')}".rstrip())
    return "key valid, credits available"


def c_stripe(env):
    need("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY")
    sk, pk = E("STRIPE_SECRET_KEY"), E("STRIPE_PUBLISHABLE_KEY")
    s, _ = http("GET", "https://api.stripe.com/v1/balance", bearer(sk))
    assert s == 200, f"balance returned {s}"
    live = sk.startswith(("sk_live", "rk_live"))
    assert live == pk.startswith("pk_live"), "secret and publishable keys are in different modes"
    if env in ("dev", "staging"):
        assert not live, "live keys in a non-production environment"
    return "live mode" if live else "test mode"


SENTRY_READ_SECONDS = 180


def _sentry_roundtrip(env, dsn_var, project_var):
    dsn = urllib.parse.urlparse(E(dsn_var))
    key, host, project_id = dsn.username, dsn.hostname, dsn.path.strip("/")
    event_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    items = [{"event_id": event_id, "sent_at": now, "dsn": E(dsn_var)}, {"type": "event"},
             {"event_id": event_id, "timestamp": time.time(), "platform": "other", "level": "info", "environment": env,
              "message": {"formatted": f"nutrivo doctor round-trip ({env})"}, "tags": {"source": "doctor"}}]
    s, _ = http("POST", f"https://{host}/api/{project_id}/envelope/",
                {"Content-Type": "application/x-sentry-envelope",
                 "X-Sentry-Auth": f"Sentry sentry_version=7, sentry_key={key}, sentry_client=nutrivo-doctor/1.0"},
                "\n".join(json.dumps(i) for i in items).encode())
    assert s == 200, f"{dsn_var}: ingest returned {s}"
    api = E("SENTRY_URL") or ("https://de.sentry.io" if ".de.sentry.io" in host else "https://sentry.io")
    url = f"{api}/api/0/projects/{E('SENTRY_ORG')}/{E(project_var)}/events/{event_id}/"
    last = []

    def readable():
        last.append(http("GET", url, bearer(E("SENTRY_AUTH_TOKEN")))[0])
        return last[-1] == 200

    # Sentry accepts the envelope at once but can take well over 90 s to make the event readable under ingestion
    # load (#461: the worker project missed 90 s while the web project passed): wait longer, and say what the last read returned.
    assert poll(readable, seconds=SENTRY_READ_SECONDS), (
        f"{dsn_var}: event not readable within {SENTRY_READ_SECONDS} s (last read returned {last[-1] if last else 'nothing'})")
    return E(project_var)


def c_sentry(env):
    need("SENTRY_DSN_WEB", "SENTRY_DSN_WORKER", "SENTRY_AUTH_TOKEN", "SENTRY_ORG", "SENTRY_PROJECT_WEB", "SENTRY_PROJECT_WORKER")
    if env in ("staging", "prod"):
        for var in ("SENTRY_DSN_WEB", "SENTRY_DSN_WORKER"):
            host = urllib.parse.urlparse(E(var)).hostname or ""
            assert host.endswith(SENTRY_EU_SUFFIX), f"{var} is not in Sentry's EU region (*{SENTRY_EU_SUFFIX}, D-17)"
    a = _sentry_roundtrip(env, "SENTRY_DSN_WEB", "SENTRY_PROJECT_WEB")
    b = _sentry_roundtrip(env, "SENTRY_DSN_WORKER", "SENTRY_PROJECT_WORKER")
    return f"round-trip ok: {a}, {b}"


def _otlp_span(trace_id, span_id, start_ns, env):
    """One finished OTLP/JSON span (ids in hex, times as decimal nanosecond strings, as OTLP/JSON requires)."""
    attr = lambda k, v: {"key": k, "value": {"stringValue": v}}  # noqa: E731
    span = {"traceId": trace_id, "spanId": span_id, "name": "nutrivo-doctor", "kind": 1,
            "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(start_ns + 1_000_000),
            "attributes": [attr("env", env), attr("source", "doctor")]}
    return {"resourceSpans": [{"resource": {"attributes": [attr("service.name", "nutrivo-doctor")]},
                               "scopeSpans": [{"scope": {"name": "nutrivo-doctor"}, "spans": [span]}]}]}


def c_langfuse(env):
    # Langfuse Cloud retires the v3 ingestion API on 2026-11-16 and already answers 410 to GET /api/public/traces/{id}
    # for new projects (#13): write through its OpenTelemetry endpoint, read back through v2 observations.
    need("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")
    base = E("LANGFUSE_BASE_URL").rstrip("/")
    if env in ("staging", "prod"):
        assert urllib.parse.urlparse(base).hostname == LANGFUSE_EU_HOST, \
            f"LANGFUSE_BASE_URL is not Langfuse's EU cloud ({LANGFUSE_EU_HOST}, D-17)"
    auth = {"Authorization": "Basic " + base64.b64encode(f"{E('LANGFUSE_PUBLIC_KEY')}:{E('LANGFUSE_SECRET_KEY')}".encode()).decode(),
            "x-langfuse-ingestion-version": "4"}  # without it, OTLP data can take up to 10 minutes to become readable
    trace_id, span_id, start = uuid.uuid4().hex, uuid.uuid4().hex[:16], time.time_ns()
    s, b = http("POST", f"{base}/api/public/otel/v1/traces", auth, _otlp_span(trace_id, span_id, start, env))
    assert s == 200, f"OTLP ingestion returned {s}"
    rejected = int((json.loads(b or b"{}").get("partialSuccess") or {}).get("rejectedSpans") or 0)
    assert not rejected, "OTLP ingestion rejected the span"
    iso = lambda ns: datetime.fromtimestamp(ns / 1e9, timezone.utc).isoformat(timespec="milliseconds")  # noqa: E731
    query = urllib.parse.urlencode({"traceId": trace_id, "fromStartTime": iso(start - 60 * 10**9),
                                    "toStartTime": iso(start + 600 * 10**9), "limit": 10})

    def readable():
        s, b = http("GET", f"{base}/api/public/v2/observations?{query}", auth)
        return s == 200 and any(o.get("id") == span_id for o in json.loads(b).get("data") or [])

    assert poll(readable, seconds=120), "span not readable through /api/public/v2/observations within 120 s"
    # docs/17: the project's data retention, reported so the setting is visible (no value means kept indefinitely).
    s, b = http("GET", f"{base}/api/public/projects", auth)
    days = [p.get("retentionDays") for p in (json.loads(b or b"{}").get("data") or [])] if s == 200 else []
    retention = f"{days[0]} days" if days and days[0] else "not set (kept indefinitely)" if days else "unreadable"
    return f"round-trip ok (OTLP write, v2 observations read); EU cloud; retention {retention}"


def c_posthog(env):
    need("POSTHOG_KEY", "POSTHOG_HOST")
    if env in ("staging", "prod"):
        host = urllib.parse.urlparse(E("POSTHOG_HOST")).hostname or ""
        assert host in POSTHOG_EU_HOSTS, f"POSTHOG_HOST is not PostHog's EU cloud ({', '.join(POSTHOG_EU_HOSTS)}, D-17)"
    s, _ = http("POST", f"{E('POSTHOG_HOST').rstrip('/')}/capture/",
                data={"api_key": E("POSTHOG_KEY"), "event": "nutrivo_doctor_ping", "distinct_id": "nutrivo-doctor",
                      "properties": {"env": env}})
    assert s == 200, f"capture returned {s}"
    return "capture accepted"


def c_vercel(env):
    need("VERCEL_TOKEN")
    if not E("VERCEL_PROJECT_ID"):
        raise Skip("no Vercel project yet (T-010)")
    team = f"?teamId={E('VERCEL_ORG_ID')}" if E("VERCEL_ORG_ID") else ""
    s, _ = http("GET", f"https://api.vercel.com/v9/projects/{E('VERCEL_PROJECT_ID')}{team}", bearer(E("VERCEL_TOKEN")))
    assert s == 200, f"project lookup returned {s}"
    return "project reachable"


def c_render(env):
    need("RENDER_API_KEY")
    if not E("RENDER_WORKER_SERVICE_ID"):
        raise Skip("no worker service yet (T-010)")
    s, b = http("GET", f"https://api.render.com/v1/services/{E('RENDER_WORKER_SERVICE_ID')}", bearer(E("RENDER_API_KEY")))
    assert s == 200, f"service lookup returned {s}"
    region = (json.loads(b).get("serviceDetails") or {}).get("region")
    return f"worker service found ({region or 'region unknown'})"


def c_app(env):
    if not E("APP_BASE_URL"):
        raise Skip("no APP_BASE_URL yet (T-010)")
    s, _ = http("GET", f"{E('APP_BASE_URL').rstrip('/')}/api/health")
    if s == 404:
        raise Skip("no /api/health yet (added in T-007, deployed in T-010)")
    assert s == 200, f"/api/health returned {s}"
    return "healthy"


def c_github(env):
    if not shutil.which("gh"):
        raise Skip("gh not installed")
    assert subprocess.run(["gh", "auth", "status"], capture_output=True).returncode == 0, "gh is not authenticated"
    return "authenticated"


def _count_names(body):
    try:
        return len(json.loads(body).get("secrets") or [])
    except (ValueError, AttributeError):
        return -1  # an answer that cannot be read counts as a leak


def c_infisical_scope(env):
    """A dev identity (the session's token, and the client id and secret Infisical dev holds) must read dev and must
    not read staging or prod (docs/22 §3). Prints statuses and name counts only: viewSecretValue=false keeps values out
    of the answers. An environment that answers with no names (the unused staging and prod of a dev-only project when
    there is one project per environment) exposes nothing."""
    if env != "dev":
        raise Skip("dev only")
    if not (E("INFISICAL_TOKEN") or E("INFISICAL_CLIENT_ID")):
        raise Skip("no Infisical machine identity in this environment")
    cfg = json.loads(_read(".infisical.json") or "{}")
    pid = E("INFISICAL_PROJECT_ID") or cfg.get("workspaceId", "")
    if not pid or pid.startswith("<"):
        raise Skip("no Infisical project id (.infisical.json)")
    domain = E("INFISICAL_DOMAIN") or cfg.get("domain") or "https://app.infisical.com"
    api = domain.rstrip("/").removesuffix("/api") + "/api"
    tokens = {"token": E("INFISICAL_TOKEN")} if E("INFISICAL_TOKEN") else {}
    if E("INFISICAL_CLIENT_ID"):
        need("INFISICAL_CLIENT_SECRET")
        form = urllib.parse.urlencode({"clientId": E("INFISICAL_CLIENT_ID"),
                                       "clientSecret": E("INFISICAL_CLIENT_SECRET")})
        s, b = http("POST", f"{api}/v1/auth/universal-auth/login",
                    {"Content-Type": "application/x-www-form-urlencoded"}, form.encode())
        assert s == 200, f"universal-auth login with INFISICAL_CLIENT_ID returned {s}"
        tokens["client id"] = json.loads(b)["accessToken"]
        SECRETS.add(tokens["client id"])
    report, leaks = [], []
    for who, tok in tokens.items():
        st, names = {}, {}
        for e in ("dev", "staging", "prod"):
            st[e], b = http("GET", f"{api}/v4/secrets?" + urllib.parse.urlencode(
                {"projectId": pid, "environment": e, "secretPath": "/", "viewSecretValue": "false"}), bearer(tok))
            if e != "dev" and 200 <= st[e] < 300:
                names[e] = _count_names(b)
        report.append(f"{who}: " + ", ".join(f"{e} {s}" + (f" (names: {names[e]})" if e in names else "")
                                             for e, s in st.items()))
        assert st["dev"] == 200, f"{report[-1]}: this identity cannot read dev, so the check proves nothing"
        leaks += [f"{who} reads {e}" for e, n in names.items() if n != 0]
    assert not leaks, (f"{', '.join(leaks)} ({'; '.join(report)}): "
                       "a dev identity must not read staging or prod (docs/22 §3)")
    return "; ".join(report)


CHECKS = {"supabase": c_supabase, "supabase-management": c_supabase_management, "pitr": c_pitr,
          "function-secrets": c_function_secrets, "postgres": c_postgres,
          "supabase-grants": c_supabase_grants, "bedrock": c_bedrock, "bedrock-profiles": c_bedrock_profiles,
          "bedrock-retention": c_bedrock_retention, "bedrock-quota": c_bedrock_quota, "ses": c_ses, "anthropic": c_anthropic, "stripe": c_stripe,
          "sentry": c_sentry, "langfuse": c_langfuse, "posthog": c_posthog, "vercel": c_vercel, "render": c_render, "app": c_app,
          "github": c_github, "infisical-scope": c_infisical_scope}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True, choices=list(REQUIRED))
    ap.add_argument("--readonly", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--json")
    # T-010: once staging is deployed, a required check that skips (no schema, no Vercel project, no worker service,
    # no /api/health) proves nothing, so it fails. deploy-staging and the doctor workflow's "all" run pass this.
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    results, failed = [], False
    for name, fn in CHECKS.items():
        if a.only and name not in a.only:
            continue
        required = name in REQUIRED[a.env]
        t0 = time.time()
        if a.readonly and name in WRITES:
            status, detail = "skip", "read-only run"
        else:
            try:
                status, detail = "ok", fn(a.env)
            except Skip as e:
                status, detail = ("fail" if a.strict and required else "skip"), redact(str(e))
            except AssertionError as e:
                status, detail = ("fail" if required else "warn"), redact(str(e))
            except Exception as e:  # noqa: BLE001 - report, never crash the doctor
                # redact before truncating: a cut could leave part of a secret that no longer matches
                status, detail = ("fail" if required else "warn"), f"{type(e).__name__}: {redact(str(e))[:160]}"
        failed |= status == "fail"
        mark = {"ok": "✓", "fail": "✗", "warn": "!", "skip": "·"}[status]
        print(f"  {mark} {name:<20} {int((time.time() - t0) * 1000):>6} ms  {detail}")
        results.append({"check": name, "status": status, "detail": detail, "required": required})
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"env": a.env, "results": results}, fh, indent=1)
    print(f"doctor {a.env}: {'FAILED' if failed else 'all required checks green'}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
