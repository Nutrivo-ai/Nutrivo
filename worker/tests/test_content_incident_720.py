"""Incident #720 (follow-up of #715): every source answer over one chunk came back corrupted on the GitHub runner.

T-1135 (ccef4033, 21 Dec 2026) made `_capped` read an uncapped body with `read(-1)`. On CPython 3.12 (the runner's
3.12.3) `HTTPResponse.read(-1)` on a `Transfer-Encoding: chunked` answer reads the first chunk and then the rest of
the socket raw, chunk-size lines and CRLFs included. So the three EU portal register pulls broke at a multiple of
8,192 bytes ("Invalid control character at byte 8192"), and every EUR-Lex text fetched without a cap was stored with
the framing inside it (both 23 Dec content-staging runs: `stored: 45` where earlier runs were `unchanged`). The agent
proxy of a cloud session de-chunks, and CPython 3.13 reads `-1` as "all", so neither showed it.

These tests send the recorded real answers (tests/recordings) through `UrllibTransport` from a local server with real
chunked framing, no proxy, and require the bytes back exactly, capped and uncapped, on 200 and on an error answer.
On CPython 3.12 they fail without the fix; the first test fails without it on any version."""
import gzip
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from nutrivo_worker.sources import http, register
from nutrivo_worker.sources.http import PoliteClient, UrllibTransport

REC = Path(__file__).parent / "recordings"
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")


def recorded_body(directory: str, url: str | None = None) -> bytes:
    for meta in sorted((REC / directory).glob("*.json")):
        if url is None or json.loads(meta.read_text())["url"] == url:
            return gzip.decompress(meta.with_suffix("").with_suffix(".body.gz").read_bytes())
    raise LookupError(url)


BODIES = {
    "policy-items": recorded_body("register", register.ENDPOINTS["policy-items"][0]),
    "legislations": recorded_body("register", register.ENDPOINTS["legislations"][0]),
    "refdata": recorded_body("register", register.ENDPOINTS["refdata"][0]),
    "eurlex": recorded_body("eurlex"),
}


@pytest.fixture
def server(monkeypatch):
    """127.0.0.1, HTTP/1.1, `Transfer-Encoding: chunked` in `chunk`-byte chunks; /<name>?status=N&chunk=N."""
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            path, _, query = self.path.partition("?")
            args = dict(p.split("=") for p in query.split("&") if p)
            body, chunk = BODIES[path.strip("/")], int(args.get("chunk", 8192))
            self.send_response(int(args.get("status", 200)))
            self.send_header("Content-Type", "application/json")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            for i in range(0, len(body), chunk):
                part = body[i:i + chunk]
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.mark.parametrize("max_bytes", [None, 10, 1 << 20])
def test_720_reads_ask_the_whole_body_or_cap_plus_one_never_a_negative_amount(max_bytes):
    body, asked = b"0123456789" * 3, []

    def read(*args):
        asked.append(args)
        n = args[0] if args else None
        return body if n is None else body[:n]

    if max_bytes == 10:
        with pytest.raises(http.BodyTooLarge):
            http._capped(read, None, max_bytes, "https://x.invalid/")
    else:
        assert http._capped(read, None, max_bytes, "https://x.invalid/") == body
    assert asked == ([()] if max_bytes is None else [(max_bytes + 1,)])   # read() or read(cap + 1), never read(-1)


@pytest.mark.parametrize("name", sorted(BODIES))
@pytest.mark.parametrize("max_bytes", [None, 64 << 20])
def test_720_chunked_answers_come_back_byte_for_byte(server, name, max_bytes):
    kw = {} if max_bytes is None else {"max_bytes": max_bytes}
    resp = UrllibTransport(timeout_s=30).send("GET", f"{server}/{name}", {"Accept": "application/json"}, **kw)
    assert resp.status == 200
    assert hashlib.sha256(resp.body).hexdigest() == hashlib.sha256(BODIES[name]).hexdigest()


@pytest.mark.parametrize("chunk", [1, 4096, 8192, 32768, 1 << 20])
def test_720_any_chunk_size_reads_the_register_exactly(server, chunk):
    resp = UrllibTransport(timeout_s=30).send("GET", f"{server}/refdata?chunk={chunk}", {})
    assert resp.body == BODIES["refdata"]


def test_720_a_chunked_error_answer_is_read_whole_too(server):
    resp = UrllibTransport(timeout_s=30).send("GET", f"{server}/refdata?status=404", {})
    assert resp.status == 404 and resp.body == BODIES["refdata"]


def test_720_the_register_fetch_over_chunked_framing_parses(server, monkeypatch):
    for name, (url, language, title) in list(register.ENDPOINTS.items()):
        monkeypatch.setitem(register.ENDPOINTS, name, (f"{server}/{name}", language, title))
    client = PoliteClient(UrllibTransport(timeout_s=30), min_interval_s=0.0, sleep=lambda s: None)
    pull = register.fetch(client, "policy-items")
    assert pull.body == BODIES["policy-items"] and len(register.parse_entries(pull)) == 2026


def test_720_a_body_with_chunk_framing_inside_is_diagnosed_as_such():
    """The bytes CPython 3.12's read(-1) returned: the first chunk's data, then the rest of the stream raw."""
    real, chunk = BODIES["refdata"], 8192
    framed = real[:chunk] + b"".join(b"\r\n%x\r\n%s" % (len(real[i:i + chunk]), real[i:i + chunk])
                                     for i in range(chunk, len(real), chunk)) + b"\r\n0\r\n\r\n"
    problem = register.json_problem(framed)
    assert problem.startswith(f"chunk_framing at byte {chunk}: {len(framed)} bytes")
    assert register.json_problem(real) is None


def test_720_a_chunked_answer_still_carrying_its_framing_fails_closed(server):
    """The transport's own guard: whatever reads the socket, a framed body is never handed on (stored or parsed)."""
    real, chunk = BODIES["refdata"], 8192
    BODIES["framed"] = real[:chunk] + b"".join(b"\r\n%x\r\n%s" % (len(real[i:i + chunk]), real[i:i + chunk])
                                               for i in range(chunk, len(real), chunk)) + b"\r\n0\r\n\r\n"
    try:
        with pytest.raises(http.SourceError) as err:
            UrllibTransport(timeout_s=30).send("GET", f"{server}/framed", {})
        assert err.value.reason == "chunk_framing"
    finally:
        del BODIES["framed"]
