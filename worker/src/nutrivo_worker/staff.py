"""Staff access (`app_metadata.nutrivo_staff`, docs/09, docs/12 §Staff access): grant, revoke and list through the
Supabase Auth admin API with the service role, never raw SQL (founder request, 18 Dec 2026).

The admin API merges `app_metadata` key by key and deletes a key sent as null (GoTrue `UpdateAppMetaData`), so a
grant sends `{"nutrivo_staff": true}`, a revoke sends `{"nutrivo_staff": null}`, and no other key is ever sent. The
change is then read back and reported as `unexpected_change` (exit 2) unless the flag is as asked and every other
key is as it was. Exactly one user must match the email (case-insensitive); none or several is refused and nothing changes.

Staff access is not a workspace event and the command runs with no person behind it (private.person_id() is null for
the service role), so it writes no row to app.audit_events: no staff audit path exists there (docs/12). The record is
the Actions run of `staff-access` (who started it, when, and this command's before and after lines)."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

from .sources.http import Transport, TransportError, UrllibTransport

FLAG = "nutrivo_staff"
PER_PAGE = 200
MAX_PAGES = 500                      # 100 000 users: a guard against a server that never returns a short page
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class StaffRefused(Exception):
    """Refused before anything changed; `reason` is a stable code."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


class UnexpectedChange(Exception):
    """The change was sent, but the read-back app_metadata is not what it should give. Carries both for a person."""

    def __init__(self, result: dict[str, Any]):
        super().__init__("the read-back app_metadata is not what the change should give; check the user by hand")
        self.result = result


class AdminApiError(Exception):
    """The admin API did not answer as expected (HTTP status or transport). Nothing is assumed changed or unchanged."""


def check_email(email: str) -> str:
    email = (email or "").strip()
    if len(email) > 254 or not EMAIL.match(email):
        raise StaffRefused("not an email address", "bad_email")
    return email


@dataclass
class AuthAdmin:
    """The parts of the Supabase Auth admin API this command uses. GETs and the PUT (an idempotent merge) retry
    network errors and 5xx with backoff, `attempts` times in all."""

    url: str
    service_key: str
    transport: Transport = field(default_factory=lambda: UrllibTransport(timeout_s=30))
    attempts: int = 3
    sleep: Callable[[float], None] = time.sleep

    def _call(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self.service_key}", "apikey": self.service_key,
                   "Content-Type": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        last = "no attempt"
        for attempt in range(self.attempts):
            if attempt:
                self.sleep(2.0 ** (attempt - 1))
            try:
                resp = self.transport.send(method, f"{self.url.rstrip('/')}/auth/v1{path}", headers, data)
            except TransportError as exc:
                last = str(exc)
                continue
            if resp.status == 200:
                try:
                    return json.loads(resp.body or b"null")
                except ValueError:
                    raise AdminApiError(f"auth admin {method} {path.split('?')[0]} answered a body that is not JSON") \
                        from None
            last = f"HTTP {resp.status}"
            if resp.status < 500:
                break
        raise AdminApiError(f"auth admin {method} {path.split('?')[0]} failed ({last})")

    def users(self) -> list[dict[str, Any]]:
        """Every user, read page by page until a page comes back empty: a server may cap per_page below what was asked,
        so a short page is not the end. A user seen twice (offset paging shifts when someone signs up meanwhile) is
        kept once, by id. A user without an id is an unexpected answer, not a user to match."""
        seen: dict[str, dict[str, Any]] = {}
        for page in range(1, MAX_PAGES + 1):
            body = self._call("GET", "/admin/users?" + urlencode({"page": page, "per_page": PER_PAGE}))
            batch = body.get("users") if isinstance(body, dict) else None
            if not isinstance(batch, list):
                raise AdminApiError("auth admin user listing answered without a users list")
            if not batch:
                return list(seen.values())
            for u in batch:
                if not isinstance(u, dict) or not isinstance(u.get("id"), str) or not u["id"]:
                    raise AdminApiError("auth admin user listing answered a user without an id")
                seen.setdefault(u["id"], u)
        raise AdminApiError(f"auth admin user listing did not end after {MAX_PAGES} pages")

    def user(self, user_id: str) -> dict[str, Any]:
        body = self._call("GET", f"/admin/users/{quote(user_id, safe='')}")
        if not isinstance(body, dict) or body.get("id") != user_id:
            raise AdminApiError("auth admin user read answered another shape")
        return body

    def merge_app_metadata(self, user_id: str, patch: Mapping[str, Any]) -> dict[str, Any]:
        return self._call("PUT", f"/admin/users/{quote(user_id, safe='')}",  # type: ignore[no-any-return]
                          {"app_metadata": dict(patch)})


def _meta(user: Mapping[str, Any]) -> dict[str, Any]:
    meta = user.get("app_metadata") or {}
    if not isinstance(meta, dict):
        raise AdminApiError("auth admin answered app_metadata that is not an object")
    return dict(meta)


def find_one(admin: AuthAdmin, email: str) -> dict[str, Any]:
    wanted = check_email(email).casefold()
    matches = [u for u in admin.users() if (u.get("email") or "").casefold() == wanted]
    if not matches:
        raise StaffRefused("no user has this email", "no_match")
    if len(matches) > 1:
        raise StaffRefused(f"{len(matches)} users have this email; refusing to choose", "several_matches")
    return matches[0]


def change(admin: AuthAdmin, action: str, email: str, *, dry_run: bool) -> dict[str, Any]:
    """Grant or revoke for exactly one user. The result holds the user's id, email and app_metadata before and after
    (or, in a dry run, what it would be), and `rows`: 1 when matched, whether or not anything changed."""
    if action not in ("grant", "revoke"):
        raise StaffRefused(f"unknown action {action!r}", "bad_action")
    user = find_one(admin, email)
    before = _meta(user)
    expected = dict(before)
    if action == "grant":
        expected[FLAG] = True
    else:
        expected.pop(FLAG, None)
    result: dict[str, Any] = {"action": action, "user_id": user["id"], "email": user.get("email"),
                              "rows": 1, "dry_run": dry_run, "before": before}
    if expected == before:
        return {**result, "status": "unchanged", "after": before}
    if dry_run:
        return {**result, "status": "would_change", "after": expected}
    admin.merge_app_metadata(user["id"], {FLAG: True if action == "grant" else None})
    after = _meta(admin.user(user["id"]))
    if after != expected:
        raise UnexpectedChange({**result, "status": "unexpected_change", "expected": expected, "after": after})
    return {**result, "status": "changed", "after": after}


def listing(admin: AuthAdmin) -> dict[str, Any]:
    """Emails whose flag is exactly true (what /admin accepts, apps/web/src/lib/admin/staff.ts). `false` is not staff
    anywhere and is not listed. Any other value is listed apart as `irregular`: the database's private.is_staff casts
    it to boolean, so a string "true" passes there although /admin refuses it. A person revokes it, then grants it
    only if that person should be staff."""
    staff, irregular = [], []
    for u in admin.users():
        meta = _meta(u)
        if FLAG not in meta or meta[FLAG] is False:
            continue
        if meta[FLAG] is True:
            staff.append(u.get("email") or f"(no email) {u.get('id')}")
        else:
            irregular.append({"email": u.get("email") or f"(no email) {u.get('id')}", FLAG: meta[FLAG]})
    return {"action": "list", "staff": sorted(staff), "irregular": sorted(irregular, key=lambda x: x["email"]),
            "count": len(staff)}
