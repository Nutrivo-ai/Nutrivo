"""HTTP for official sources: one request every `min_interval_s`, at most `window[0]` requests in any `window[1]`
seconds when a publisher sets such a cap (legislation.gov.uk: 1,500 in 5 minutes), bounded retries with backoff for
network errors, 429 and 5xx (honouring Retry-After), and redirects followed by hand so every hop is rate limited and
recorded. Every attempt counts against both limits, retries and redirects included.

A bot challenge (the AWS WAF answer EUR-Lex gives automated clients) is never retried or worked around: it fails
at once as `source_blocked`. Record mode keeps each exchange under a directory; replay mode serves them back so tests
never reach the live site."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlsplit

from ..errors import SafeError

USER_AGENT = "Nutrivo-source-fetcher/1 (+https://nutrivo.ai)"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
# Headers worth keeping in a recording; nothing else (cookies, CDN request ids) is stored.
KEPT_HEADERS = ("content-type", "location", "retry-after", "x-amzn-waf-action", "etag", "last-modified")
# Request headers that select a representation, so they are part of a recording's key.
KEY_HEADERS = ("accept", "accept-language")


class SourceError(SafeError):
    """A source document could not be fetched. The message holds ids and a reason code only."""

    reason = "source_error"

    def __init__(self, message: str, reason: str | None = None):
        super().__init__(message)
        if reason:
            self.reason = reason


class SourceBlocked(SourceError):
    reason = "source_blocked"


class TransportError(Exception):
    """The request did not complete (DNS, connection, timeout)."""


class RecordingMissing(SourceError):
    reason = "recording_missing"


class BodyTooLarge(SourceError):
    """The answer is larger than the caller's `max_bytes`: refused at once, never retried, nothing kept."""

    reason = "too_large"


CHUNK_TERMINATOR = b"\r\n0\r\n\r\n"


def chunk_framed(body: bytes) -> bool:
    """True when `body` ends with the last-chunk line of HTTP chunked framing: a decoded answer never does (an XHTML text
    ends with `</html>`, a JSON answer with `]` or `}`), a body read raw off a chunked socket always does (#720)."""
    return body.endswith(CHUNK_TERMINATOR)


def _capped(read: Callable[..., bytes], length: str | None, max_bytes: int | None, url: str) -> bytes:
    """Reads at most max_bytes + 1 bytes; refuses a declared Content-Length over the cap before reading any.

    Without a cap the body is read with `read()` (amt None, the documented whole-body read, decoded on every CPython
    version), never `read(-1)`: on CPython 3.12 (the GitHub runner's 3.12.3) `HTTPResponse.read(-1)` on a chunked
    answer reads the first chunk and then the rest of the socket raw, chunk-size lines and CRLFs included (incident
    #720). With a cap it is one positive read, which http.client reads through the chunk decoder."""
    if max_bytes is None:
        return read()
    if length is not None and length.strip().isdigit() and int(length) > max_bytes:
        raise BodyTooLarge(f"{_host(url)} declares {int(length)} bytes, over the {max_bytes} byte limit")
    data = read(max_bytes + 1)          # one positive read: http.client reads it through the chunk decoder
    if len(data) > max_bytes:
        raise BodyTooLarge(f"{_host(url)} sent more than the {max_bytes} byte limit")
    return data


def _unframed(resp: Response) -> Response:
    """Fails closed when a chunked answer's body still carries its framing: never stored, never retried (#720). Applied
    to source fetches only (`PoliteClient`): a Storage read of a stored body goes on to the content readers, whose
    `check_body` refuses a framed one by name (`source_chunk_framed`)."""
    if "chunked" in (resp.header("transfer-encoding") or "").lower() and chunk_framed(resp.body):
        raise SourceError(f"{_host(resp.url)} answer was read with its chunk framing", "chunk_framing")
    return resp


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]          # lower-case names
    body: bytes
    url: str

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())


class Transport(Protocol):
    """`max_bytes` (optional) caps the answer's body: over it, the send raises BodyTooLarge."""

    def send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
             max_bytes: int | None = None) -> Response: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None


class UrllibTransport:
    """The standard library, through HTTPS_PROXY when one is set. Redirects are returned, not followed."""

    def __init__(self, timeout_s: float = 120.0):
        self.timeout_s = timeout_s
        self._opener = urllib.request.build_opener(_NoRedirect)

    def send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
             max_bytes: int | None = None) -> Response:
        req = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        try:
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return Response(resp.status, hdrs, _capped(resp.read, hdrs.get("content-length"), max_bytes, url),
                                url)
        except urllib.error.HTTPError as exc:      # 3xx (not followed), 4xx and 5xx all come back as responses
            hdrs = {k.lower(): v for k, v in exc.headers.items()}
            return Response(exc.code, hdrs, _capped(exc.read, hdrs.get("content-length"), max_bytes, url) or b"",
                            url)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise TransportError(type(exc).__name__) from exc


def recording_key(method: str, url: str, headers: Mapping[str, str]) -> str:
    sel = {k.lower(): v for k, v in headers.items() if k.lower() in KEY_HEADERS}
    raw = json.dumps([method.upper(), url, sorted(sel.items())])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class RecordingTransport:
    """Passes requests to `inner` and writes each exchange to `directory` as <key>.json and <key>.body.gz."""

    def __init__(self, inner: Transport, directory: Path):
        self.inner, self.directory = inner, Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
             max_bytes: int | None = None) -> Response:
        resp = (self.inner.send(method, url, headers, body) if max_bytes is None
                else self.inner.send(method, url, headers, body, max_bytes=max_bytes))
        key = recording_key(method, url, headers)
        meta = {"method": method.upper(), "url": url,
                "request_headers": {k.lower(): v for k, v in headers.items() if k.lower() in KEY_HEADERS},
                "status": resp.status,
                "headers": {k: v for k, v in resp.headers.items() if k in KEPT_HEADERS},
                "body_sha256": hashlib.sha256(resp.body).hexdigest()}
        (self.directory / f"{key}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
        (self.directory / f"{key}.body.gz").write_bytes(gzip.compress(resp.body, mtime=0))
        return resp


class ReplayTransport:
    """Serves recorded exchanges; a request that was never recorded fails as `recording_missing`."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.requests: list[str] = []

    def send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None, *,
             max_bytes: int | None = None) -> Response:
        self.requests.append(url)
        key = recording_key(method, url, headers)
        meta_path = self.directory / f"{key}.json"
        if not meta_path.exists():
            raise RecordingMissing(f"no recording {key} for {method} {url[:200]}")
        meta = json.loads(meta_path.read_text())
        payload = gzip.decompress((self.directory / f"{key}.body.gz").read_bytes())
        if hashlib.sha256(payload).hexdigest() != meta["body_sha256"]:
            raise SourceError(f"recording {key} is corrupt", "recording_corrupt")
        payload = _capped(io.BytesIO(payload).read, None, max_bytes, url)   # the cap as a live answer would meet it
        return Response(meta["status"], meta["headers"], payload, url)


def _retry_after_s(value: str | None, now: Callable[[], float]) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - now())
    except (TypeError, ValueError):
        return None


@dataclass
class PoliteClient:
    transport: Transport
    min_interval_s: float = 2.0
    max_attempts: int = 4
    backoff_base_s: float = 5.0
    backoff_cap_s: float = 120.0
    max_redirects: int = 5
    https_hosts: tuple[str, ...] = ("publications.europa.eu", "eur-lex.europa.eu")
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    wall: Callable[[], float] = time.time
    user_agent: str = USER_AGENT
    window: tuple[int, float] | None = None     # (requests, seconds): a sliding cap over every attempt
    _last: float | None = field(default=None, init=False)
    _sent: deque[float] = field(default_factory=deque, init=False)
    requests_sent: int = field(default=0, init=False)

    def _wait_turn(self) -> None:
        if self._last is not None:
            gap = self.min_interval_s - (self.clock() - self._last)
            if gap > 0:
                self.sleep(gap)
        if self.window:
            limit, span = self.window
            while self._sent and self.clock() - self._sent[0] >= span:
                self._sent.popleft()
            if len(self._sent) >= limit:
                self.sleep(span - (self.clock() - self._sent[0]))
                while self._sent and self.clock() - self._sent[0] >= span:
                    self._sent.popleft()
        self._last = self.clock()
        if self.window:
            self._sent.append(self._last)

    def _upgrade(self, url: str) -> str:
        for host in self.https_hosts:
            if url.startswith(f"http://{host}/"):
                return "https://" + url[len("http://"):]
        return url

    def _send(self, url: str, headers: Mapping[str, str], max_bytes: int | None = None) -> Response:
        for attempt in range(1, self.max_attempts + 1):
            self._wait_turn()
            self.requests_sent += 1
            delay: float | None
            try:
                resp = (self.transport.send("GET", url, headers) if max_bytes is None    # fakes need no cap
                        else self.transport.send("GET", url, headers, max_bytes=max_bytes))
            except TransportError as exc:
                failure, delay = f"network ({exc})", None
            else:
                resp = _unframed(resp)
                if resp.header("x-amzn-waf-action"):
                    raise SourceBlocked(f"bot challenge ({resp.header('x-amzn-waf-action')}) from {_host(url)}")
                if resp.status not in RETRY_STATUSES:
                    return resp
                failure, delay = f"HTTP {resp.status}", _retry_after_s(resp.header("retry-after"), self.wall)
            if attempt == self.max_attempts:
                raise SourceError(f"{failure} after {attempt} attempts from {_host(url)}", "retries_exhausted")
            backoff = min(self.backoff_cap_s, self.backoff_base_s * 2 ** (attempt - 1))
            self.sleep(min(self.backoff_cap_s, max(backoff, delay or 0.0)))
        raise AssertionError("unreachable")

    def get(self, url: str, headers: Mapping[str, str] | None = None, *, max_bytes: int | None = None) -> Response:
        """`max_bytes` caps each answer's body (BodyTooLarge, `too_large`, never retried)."""
        hdrs = {"User-Agent": self.user_agent, **(headers or {})}
        url = self._upgrade(url)
        for _ in range(self.max_redirects + 1):
            resp = self._send(url, hdrs, max_bytes)
            if resp.status in (301, 302, 303, 307, 308) and resp.header("location"):
                url = self._upgrade(urljoin(url, resp.header("location") or ""))
                continue
            return resp
        raise SourceError(f"more than {self.max_redirects} redirects from {_host(url)}", "too_many_redirects")


def _host(url: str) -> str:
    return urlsplit(url).netloc
