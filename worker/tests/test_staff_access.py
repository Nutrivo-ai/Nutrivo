"""Staff access (`nutrivo staff`, founder request 18 Dec 2026, docs/12 §Staff access): grant, revoke and list through
the Supabase Auth admin API, exactly one user by email, other app_metadata keys untouched; and the staff-access
workflow that runs it on staging (.github/workflows/staff-access.yml)."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import yaml

from nutrivo_worker import cli, staff
from nutrivo_worker.sources.http import Response, TransportError

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "staff-access.yml"
KEY = "service-role-test-key"


class FakeAuth:
    """An in-memory Auth admin API. PUT merges app_metadata key by key and deletes a key sent as null, as GoTrue does."""

    def __init__(self, users, per_page_cap=None, fail=None):
        self.users = {u["id"]: u for u in users}
        self.calls: list[tuple[str, str, dict | None]] = []
        self.per_page_cap = per_page_cap
        self.fail = list(fail or [])

    def send(self, method, url, headers, body=None):
        assert headers["Authorization"] == f"Bearer {KEY}" and headers["apikey"] == KEY
        payload = json.loads(body) if body else None
        self.calls.append((method, url, payload))
        if self.fail:
            outcome = self.fail.pop(0)
            if outcome == "transport":
                raise TransportError("URLError")
            return Response(outcome, {}, b"{}", url)
        parsed = urlparse(url)
        assert parsed.path.startswith("/auth/v1/admin/users")
        rest = parsed.path.removeprefix("/auth/v1/admin/users").strip("/")
        if method == "GET" and not rest:
            q = parse_qs(parsed.query)
            page, per = int(q["page"][0]), min(int(q["per_page"][0]), self.per_page_cap or 10**9)
            everyone = list(self.users.values())
            return self._ok({"users": everyone[(page - 1) * per: page * per], "aud": "authenticated"}, url)
        user = self.users.get(rest)
        if user is None:
            return Response(404, {}, b"{}", url)
        if method == "PUT":
            meta = user.setdefault("app_metadata", {})
            for k, v in payload["app_metadata"].items():
                if v is None:
                    meta.pop(k, None)
                else:
                    meta[k] = v
        return self._ok(user, url)

    @staticmethod
    def _ok(obj, url):
        return Response(200, {}, json.dumps(obj).encode(), url)

    def puts(self):
        return [c for c in self.calls if c[0] == "PUT"]


def user(uid, email, **meta):
    return {"id": uid, "email": email, "app_metadata": {"provider": "email", "providers": ["email"], **meta}}


def admin(fake):
    return staff.AuthAdmin("https://example.supabase.co/", KEY, transport=fake, sleep=lambda s: None)


# ─── grant / revoke ───────────────────────────────────────────────────────────────────────────────────────────────

def test_grant_exactly_one_match_case_insensitive_merges_the_flag():
    fake = FakeAuth([user("u1", "Alex@Example.com", tenant_hint="x"), user("u2", "other@example.com")])
    out = staff.change(admin(fake), "grant", "  alex@EXAMPLE.com ", dry_run=False)
    assert out["status"] == "changed" and out["rows"] == 1 and out["user_id"] == "u1"
    assert out["before"] == {"provider": "email", "providers": ["email"], "tenant_hint": "x"}
    assert out["after"] == {**out["before"], "nutrivo_staff": True}
    # Only the flag is sent; never the whole object, never another user.
    assert [(c[1].rsplit("/", 1)[1], c[2]) for c in fake.puts()] == [("u1", {"app_metadata": {"nutrivo_staff": True}})]
    assert "nutrivo_staff" not in fake.users["u2"]["app_metadata"]


def test_no_match_is_refused_and_changes_nothing():
    fake = FakeAuth([user("u1", "alex@example.com")])
    with pytest.raises(staff.StaffRefused) as exc:
        staff.change(admin(fake), "grant", "nobody@example.com", dry_run=False)
    assert exc.value.reason == "no_match"
    assert fake.puts() == []


def test_several_matches_are_refused_and_change_nothing():
    fake = FakeAuth([user("u1", "alex@example.com"), user("u2", "ALEX@example.com")])
    with pytest.raises(staff.StaffRefused) as exc:
        staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert exc.value.reason == "several_matches"
    assert fake.puts() == []


def test_a_substring_or_phone_only_user_is_not_a_match():
    fake = FakeAuth([user("u1", "xalex@example.com"), {"id": "u2", "phone": "+46700000000", "app_metadata": {}}])
    with pytest.raises(staff.StaffRefused) as exc:
        staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert exc.value.reason == "no_match"


@pytest.mark.parametrize("bad", ["", "alex", "alex@", "@example.com", "a b@example.com", "a@b@example.com",
                                 "a@" + "b" * 260 + ".com"])
def test_a_malformed_email_is_refused_before_any_call(bad):
    fake = FakeAuth([user("u1", "alex@example.com")])
    with pytest.raises(staff.StaffRefused) as exc:
        staff.change(admin(fake), "grant", bad, dry_run=False)
    assert exc.value.reason == "bad_email" and fake.calls == []


def test_dry_run_shows_the_change_and_changes_nothing():
    fake = FakeAuth([user("u1", "alex@example.com")])
    out = staff.change(admin(fake), "grant", "alex@example.com", dry_run=True)
    assert out["status"] == "would_change" and out["dry_run"] is True and out["rows"] == 1
    assert out["after"]["nutrivo_staff"] is True
    assert fake.puts() == [] and "nutrivo_staff" not in fake.users["u1"]["app_metadata"]
    out = staff.change(admin(fake), "revoke", "alex@example.com", dry_run=True)
    assert out["status"] == "unchanged" and fake.puts() == []


def test_revoke_removes_only_the_flag_and_keeps_other_keys():
    fake = FakeAuth([user("u1", "alex@example.com", nutrivo_staff=True, roles=["a"], note={"k": 1})])
    out = staff.change(admin(fake), "revoke", "alex@example.com", dry_run=False)
    assert out["status"] == "changed"
    assert out["after"] == {"provider": "email", "providers": ["email"], "roles": ["a"], "note": {"k": 1}}
    assert fake.users["u1"]["app_metadata"] == out["after"]
    assert fake.puts()[0][2] == {"app_metadata": {"nutrivo_staff": None}}


def test_grant_twice_is_unchanged_and_sends_nothing():
    fake = FakeAuth([user("u1", "alex@example.com", nutrivo_staff=True)])
    out = staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert out["status"] == "unchanged" and out["before"] == out["after"] and fake.puts() == []


def test_grant_replaces_an_irregular_value_with_true():
    fake = FakeAuth([user("u1", "alex@example.com", nutrivo_staff="true")])
    out = staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert out["status"] == "changed" and fake.users["u1"]["app_metadata"]["nutrivo_staff"] is True


def test_a_read_back_that_differs_is_reported_not_passed():
    class Drifting(FakeAuth):
        def send(self, method, url, headers, body=None):
            resp = super().send(method, url, headers, body)
            if method == "PUT":
                self.users["u1"]["app_metadata"]["provider"] = "changed-elsewhere"
            return resp

    fake = Drifting([user("u1", "alex@example.com")])
    with pytest.raises(staff.UnexpectedChange) as exc:
        staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert exc.value.result["status"] == "unexpected_change"
    assert exc.value.result["after"]["provider"] == "changed-elsewhere"


def test_users_are_read_across_pages():
    people = [user(f"u{i}", f"p{i}@example.com") for i in range(staff.PER_PAGE * 2 + 3)]
    fake = FakeAuth(people)
    out = staff.change(admin(fake), "grant", f"p{staff.PER_PAGE * 2 + 1}@example.com", dry_run=True)
    assert out["user_id"] == f"u{staff.PER_PAGE * 2 + 1}"
    assert len([c for c in fake.calls if c[0] == "GET"]) == 4          # three pages, then an empty one


def test_a_server_that_caps_per_page_is_read_to_the_end():
    people = [user(f"u{i}", f"p{i}@example.com", nutrivo_staff=True) for i in range(120)]
    fake = FakeAuth(people, per_page_cap=50)
    out = staff.listing(admin(fake))
    assert out["count"] == 120
    assert staff.change(admin(fake), "revoke", "p119@example.com", dry_run=True)["user_id"] == "u119"


def test_a_user_seen_on_two_pages_is_one_match():
    class Shifting(FakeAuth):
        def send(self, method, url, headers, body=None):
            resp = super().send(method, url, headers, body)
            if method == "GET" and "page=1&" in url:      # a sign-up shifts offset paging after page 1 was read
                self.users = {"new": user("new", "new@example.com"), **self.users}
            return resp

    fake = Shifting([user(f"u{i}", f"p{i}@example.com") for i in range(staff.PER_PAGE)])
    out = staff.change(admin(fake), "grant", f"p{staff.PER_PAGE - 1}@example.com", dry_run=True)
    assert out["status"] == "would_change"


@pytest.mark.parametrize("body", [b"<html>", b'{"aud": "authenticated"}', b'{"users": [{"email": "a@example.com"}]}',
                                  b'{"users": [{"id": "u1", "email": "a@example.com", "app_metadata": "x"}]}'])
def test_an_unexpected_answer_is_an_api_error_not_a_crash(body):
    class Odd:
        calls = 0

        def send(self, method, url, headers, data=None):
            Odd.calls += 1
            return Response(200, {}, body if "page=1&" in url else b'{"users": []}', url)

    with pytest.raises(staff.AdminApiError) as exc:
        staff.change(admin(Odd()), "grant", "a@example.com", dry_run=True)
    assert "did not end" not in str(exc.value) and Odd.calls <= 2


def test_command_unexpected_answer_exits_2(command, capsys):
    command.fail = [200]                                   # a 200 whose body is "{}": no users list
    code, _, err = run(capsys, "list")
    assert code == 2 and "users list" in err


def test_a_listing_that_never_ends_stops_at_max_pages(monkeypatch):
    class Endless:
        calls = 0

        def send(self, method, url, headers, data=None):
            Endless.calls += 1
            return Response(200, {}, json.dumps({"users": [user(f"u{Endless.calls}", "x@example.com")]}).encode(), url)

    monkeypatch.setattr(staff, "MAX_PAGES", 5)
    with pytest.raises(staff.AdminApiError) as exc:
        staff.listing(admin(Endless()))
    assert "did not end after 5 pages" in str(exc.value) and Endless.calls == 5


def test_server_errors_retry_then_fail_without_a_change():
    fake = FakeAuth([user("u1", "alex@example.com")], fail=[503, "transport", 502])
    with pytest.raises(staff.AdminApiError):
        staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert fake.puts() == []
    fake = FakeAuth([user("u1", "alex@example.com")], fail=[503])
    assert staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)["status"] == "changed"


def test_a_client_error_is_not_retried():
    fake = FakeAuth([user("u1", "alex@example.com")], fail=[401])
    with pytest.raises(staff.AdminApiError) as exc:
        staff.change(admin(fake), "grant", "alex@example.com", dry_run=False)
    assert "HTTP 401" in str(exc.value) and len(fake.calls) == 1 and KEY not in str(exc.value)


# ─── list ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_list_prints_the_emails_that_hold_the_flag():
    fake = FakeAuth([user("u1", "b@example.com", nutrivo_staff=True), user("u2", "a@example.com", nutrivo_staff=True),
                     user("u3", "c@example.com"), user("u4", "d@example.com", nutrivo_staff=False),
                     user("u5", "e@example.com", nutrivo_staff="true")])
    out = staff.listing(admin(fake))
    assert out["staff"] == ["a@example.com", "b@example.com"] and out["count"] == 2
    assert out["irregular"] == [{"email": "e@example.com", "nutrivo_staff": "true"}]   # false is simply not staff
    assert fake.puts() == []


# ─── the command ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def command(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", KEY)
    fake = FakeAuth([user("u1", "alex@example.com", keep="me"), user("u2", "bo@example.com", nutrivo_staff=True)])
    monkeypatch.setattr(staff, "UrllibTransport", lambda **kw: fake)
    monkeypatch.setattr(staff.time, "sleep", lambda s: None)
    return fake


def run(capsys, *argv):
    code = cli.main(["staff", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_command_grant_prints_before_and_after_for_one_user_and_no_secret(command, capsys):
    code, out, err = run(capsys, "grant", "--email", "Alex@example.com")
    assert code == 0
    line = json.loads(out.strip())
    assert line["rows"] == 1 and line["status"] == "changed" and line["email"] == "alex@example.com"
    assert line["before"]["keep"] == "me" and line["after"] == {**line["before"], "nutrivo_staff": True}
    assert "bo@example.com" not in out and KEY not in out + err


def test_command_dry_run_changes_nothing(command, capsys):
    code, out, _ = run(capsys, "grant", "--email", "alex@example.com", "--dry-run")
    assert code == 0 and json.loads(out)["status"] == "would_change" and command.puts() == []


def test_command_refusal_exits_3_with_rows_0(command, capsys):
    code, out, err = run(capsys, "revoke", "--email", "nobody@example.com")
    assert code == 3 and json.loads(out) == {"action": "revoke", "status": "refused", "reason": "no_match", "rows": 0}
    assert "no_match" in err and command.puts() == []


def test_command_list(command, capsys):
    code, out, _ = run(capsys, "list")
    assert code == 0 and json.loads(out)["staff"] == ["bo@example.com"]


def test_command_without_the_service_role_is_a_configuration_error(command, monkeypatch, capsys):
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY")
    code, _, err = run(capsys, "list")
    assert code == 2 and "SUPABASE_SERVICE_ROLE_KEY" in err


def test_command_email_is_required_for_grant_and_revoke(command):
    for action in ("grant", "revoke"):
        with pytest.raises(SystemExit):
            cli.main(["staff", action])


# ─── the staff-access workflow ────────────────────────────────────────────────────────────────────────────────────

def load_workflow():
    doc = yaml.safe_load(WORKFLOW.read_text())
    on = doc.get("on", doc.get(True))      # PyYAML reads the bare key `on` as True
    return on, doc["jobs"]["staff"]


def wf_step(job, name):
    return next(s for s in job["steps"] if s.get("name") == name)


CHECK = "Check the inputs"
RUN = "Run nutrivo staff"


def guard(job, action, email, dry=""):
    env = {**os.environ, "ACTION": action, "EMAIL": email, "DRY": dry}
    return subprocess.run(["bash", "-eo", "pipefail", "-c", wf_step(job, CHECK)["run"]],
                          check=False, env=env, capture_output=True, text=True)


def test_workflow_is_manual_with_a_dry_run_by_default():
    on, _ = load_workflow()
    assert list(on) == ["workflow_dispatch"]
    inputs = on["workflow_dispatch"]["inputs"]
    assert inputs["action"]["options"] == ["list", "grant", "revoke"]
    assert inputs["dry_run"]["type"] == "boolean" and inputs["dry_run"]["default"] is True


def test_workflow_runs_on_staging_only_from_main():
    _, job = load_workflow()
    assert job["environment"] == "staging" and job["env"]["NUTRIVO_ENV"] == "staging"
    assert wf_step(job, "Only from main")["if"] == "github.ref != 'refs/heads/main'"
    infisical = next(s for s in job["steps"] if "actions/infisical" in s.get("uses", ""))
    assert infisical["with"]["env-slug"] == "staging"


def test_workflow_installs_and_checks_inputs_before_secrets_load():
    _, job = load_workflow()
    names = [s.get("name") or s.get("uses", "") for s in job["steps"]]
    infisical = next(i for i, n in enumerate(names) if "actions/infisical" in n)
    assert names.index("Only from main") < names.index(CHECK) < infisical
    assert names.index("Install the worker") < infisical < names.index(RUN)


def test_workflow_email_is_never_interpolated_into_a_script():
    _, job = load_workflow()
    assert job["env"]["EMAIL"] == "${{ inputs.email }}"
    for s in job["steps"]:
        assert "inputs." not in s.get("run", "") and "github.event.inputs" not in s.get("run", "")
    assert '--email "$EMAIL"' in wf_step(job, RUN)["run"]


def test_workflow_guard_accepts_valid_inputs():
    _, job = load_workflow()
    assert guard(job, "grant", "alex@example.com").returncode == 0
    assert guard(job, "revoke", "Alex.Name+x@sub.example.co").returncode == 0
    assert guard(job, "list", "").returncode == 0


def test_workflow_guard_refuses_bad_inputs():
    _, job = load_workflow()
    for action, email in (("grant", ""), ("revoke", "alex"), ("grant", "alex@example.com; echo x"),
                          ("grant", "$(id)@example.com"), ("grant", "a b@example.com"), ("grant", "a@b\n.com"),
                          ("grant", "a@" + "b" * 260 + ".com"), ("delete", "alex@example.com"),
                          ("list", "alex@example.com")):
        assert guard(job, action, email).returncode != 0, (action, email)
