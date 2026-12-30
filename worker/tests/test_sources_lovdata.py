"""T-1129 (K06, D-50): the Lovdata fetcher, offline against responses recorded from api.lovdata.no/v1/publicData
(tests/recordings/lovdata/README.md). Nothing here reaches the network."""
import dataclasses
import gzip
import hashlib
import io
import json
import tarfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from nutrivo_worker import cli
from nutrivo_worker.sources import fetch as fetch_mod
from nutrivo_worker.sources import lovdata
from nutrivo_worker.sources.http import (
    BodyTooLarge,
    PoliteClient,
    ReplayTransport,
    Response,
    TransportError,
    UrllibTransport,
)
from nutrivo_worker.sources.store import national_path

REC = Path(__file__).parent / "recordings" / "lovdata"
SOURCES = Path(__file__).resolve().parents[2] / "content" / "sources.yaml"
NOW = datetime(2026, 12, 21, 14, 30, tzinfo=UTC)
ARCHIVE_URL = "https://api.lovdata.no/v1/publicData/get/gjeldende-sentrale-forskrifter.tar.bz2"
# The members as served (the README's table): the stored bytes must hash to these.
SERVED = {
    "FOR-2011-04-02-360": "43bd57318a3fcb4e5ae7c4b893a8509550d445c22dd0181c2d21ce1173dbf76f",
    "FOR-2005-04-12-319": "c32a6738fb63aadfeb2ac10bc1737c3a0bb7b98eeb867e815706e233d1349ffb",
    "FOR-2002-11-07-1290": "674244ff4a35bda386723ec8b4a0b0c10d84bf6d96294482dcaed6c5f9717055",
    "FOR-2010-01-14-39": "703403492b8592f28543e22419a77d1bac85ab453c153db277eee1edeb3bf5f1",
    "FOR-2021-06-16-2130": "e4e5bde01b03dd69cb267aa379c8d8347ba3bb8a784f3ab91bb285d1be78ca9e",
}


def channel(**kw):
    """The sources file's Lovdata channel, open whether or not the shipped file pauses it."""
    (c,) = lovdata.load_channels(SOURCES)
    return dataclasses.replace(c, paused=None, **kw)


def sources(tmp_path, paused):
    """The sources file with every national channel paused for that reason, or open (None)."""
    data = yaml.safe_load(SOURCES.read_text())
    for e in data["national"]:
        e["paused"] = paused
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True))
    return path


def client(transport=None, **kw):
    return PoliteClient(transport or ReplayTransport(REC), min_interval_s=0.0, sleep=lambda s: None, **kw)


def recorded(url):
    for meta_path in REC.glob("*.json"):
        meta = json.loads(meta_path.read_text())
        if meta["url"] == url:
            return meta, gzip.decompress(meta_path.with_suffix("").with_suffix(".body.gz").read_bytes())
    raise AssertionError(url)


class FakeStore:
    """ref.sources semantics in memory: one national_gazette row per (url, language, sha256)."""

    def __init__(self):
        self.rows, self.objects = {}, {}

    def save_national(self, doc, meta, retrieved_at):
        key = (doc.url, doc.language, doc.sha256)
        if key in self.rows:
            return "unchanged", self.rows[key]["id"]
        self.objects[national_path(doc)] = doc.body
        self.rows[key] = {"id": f"row-{len(self.rows) + 1}", "kind": "national_gazette", "title": meta.title,
                          "licence": meta.licence, "publisher": meta.publisher, "notice": meta.notice,
                          "language": doc.language, "retrieved_at": retrieved_at, "path": national_path(doc)}
        return "stored", self.rows[key]["id"]


class Scripted:
    def __init__(self, *answers):
        self.answers, self.calls, self.caps = list(answers), [], []

    def send(self, method, url, headers, body=None, *, max_bytes=None):
        self.calls.append(url)
        self.caps.append(max_bytes)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def _with_member(name, body):
    """The recorded archive with one member's bytes replaced (an upstream text we must refuse)."""
    _, archive = recorded(ARCHIVE_URL)
    out = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as src, tarfile.open(fileobj=out, mode="w:bz2") as dst:
        for info in src.getmembers():
            data = src.extractfile(info).read() if info.isfile() else None
            if info.name == name:
                data, info.size = body, len(body)
            dst.addfile(info, io.BytesIO(data) if data is not None else None)
    return out.getvalue()


def _replay_with_archive(archive_body):
    meta, list_body = recorded(lovdata.LIST_URL)
    return Scripted(Response(200, meta["headers"], list_body, lovdata.LIST_URL),
                    Response(200, {"content-type": "application/x-bzip2"}, archive_body, ARCHIVE_URL))


def test_K06_main_fetch_stores_each_listed_forskrift_byte_for_byte_with_sha256_date_and_attribution():
    store = FakeStore()
    results = lovdata.run([channel()], client(), store, now=lambda: NOW)
    assert [(r.act, r.language, r.status) for r in results] == [(i, "nb", "stored") for i in SERVED]
    for r in results:
        assert r.sha256 == SERVED[r.act] and r.publisher == "Stiftelsen Lovdata"
        assert r.url == f"{ARCHIVE_URL}#{lovdata.member_name(r.act)}"
        assert r.archive_last_modified == "2026-12-19T02:31:00Z"
    for (url, _, sha), row in store.rows.items():
        body = store.objects[row["path"]]
        assert hashlib.sha256(body).hexdigest() == sha          # stored as served, not re-encoded
        text_id = row["title"].split(" ", 1)[0]
        assert url == f"{ARCHIVE_URL}#{lovdata.member_name(text_id)}"
        assert row["path"] == f"national/lovdata/{text_id}/nb/{sha}.html"
        assert row["retrieved_at"] == NOW and row["language"] == "nb" and row["kind"] == "national_gazette"
    assert len(store.objects) == 5                                # the unrelated member is never stored


def test_K06_main_each_title_names_the_text_and_its_last_change_in_force_as_printed():
    store = FakeStore()
    results = {r.act: r for r in lovdata.run([channel()], client(), store, now=lambda: NOW)}
    assert results["FOR-2011-04-02-360"].consolidated_on == "2025-03-19"
    assert results["FOR-2021-06-16-2130"].consolidated_on is None   # its header prints no change in force
    titles = sorted(row["title"] for row in store.rows.values())
    assert ("FOR-2011-04-02-360 Forskrift om merking og omsetning av fôrvarer · Stiftelsen Lovdata consolidation, "
            "not official (last change in force 2025-03-19)") in titles
    assert ("FOR-2021-06-16-2130 Forskrift om krav til nettoinnhold i ferdigpakninger · Stiftelsen Lovdata "
            "consolidation, not official (no change in force)") in titles


def test_K06_main_a_second_fetch_of_the_same_snapshot_is_unchanged_and_adds_no_row():
    store = FakeStore()
    lovdata.run([channel()], client(), store, now=lambda: NOW)
    again = lovdata.run([channel()], client(), store, now=lambda: NOW)
    assert {r.status for r in again} == {"unchanged"} and len(store.rows) == 5


def test_K06_main_a_changed_text_on_a_later_night_is_a_new_dated_snapshot_next_to_the_old():
    store = FakeStore()
    lovdata.run([channel()], client(), store, now=lambda: NOW)
    member = "sf/sf-20210616-2130.xml"
    _, archive = recorded(ARCHIVE_URL)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tf:
        old = tf.extractfile(member).read()
    later = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
    changed = old.replace(b"</body>", b"<!-- next night -->\n</body>")
    results = lovdata.run([channel(texts=(lovdata.Text("FOR-2021-06-16-2130",
                                                       "Forskrift om krav til nettoinnhold i ferdigpakninger", "nb"),))],
                          client(_replay_with_archive(_with_member(member, changed))), store, now=lambda: later)
    assert [r.status for r in results] == ["stored"]
    dates = sorted(row["retrieved_at"] for (url, _, _), row in store.rows.items() if url.endswith(member))
    assert dates == [NOW, later]


def test_K06_main_dry_run_hashes_and_writes_nothing():
    results = lovdata.run([channel()], client(), None, now=lambda: NOW)
    assert {r.status for r in results} == {"fetched"} and {r.act: r.sha256 for r in results} == SERVED


def test_K06_must_4_each_stored_text_keeps_its_publisher_licence_and_the_nlod_notice():
    store = FakeStore()
    lovdata.run([channel()], client(), store, now=lambda: NOW)
    for row in store.rows.values():
        assert row["publisher"] == "Stiftelsen Lovdata" and row["licence"] == "nlod_2_0"
        assert row["notice"].startswith(
            "Inneholder data under Norsk lisens for offentlige data (NLOD) 2.0 tilgjengeliggjort av Stiftelsen Lovdata.")
        assert "https://data.norge.no/nlod/no/2.0" in row["notice"] and ARCHIVE_URL in row["notice"]


@pytest.mark.parametrize("drop", ["publisher", "notice", "licence"])
def test_K06_must_4_a_channel_without_its_attribution_is_refused_before_any_fetch(tmp_path, drop):
    data = yaml.safe_load(SOURCES.read_text())
    entry = next(e for e in data["national"] if e["channel"] == "lovdata")
    entry[drop] = "ogl" if drop == "licence" else ""
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True))
    with pytest.raises(ValueError, match="K06.must.4"):
        lovdata.load_channels(path)


def test_sources_file_lists_the_five_docs14_forskrifter_in_nb_from_the_public_data_set():
    (c,) = lovdata.load_channels(SOURCES)
    assert [t.id for t in c.texts] == list(SERVED)
    assert {t.language for t in c.texts} == {"nb"}
    assert c.url == ARCHIVE_URL and c.url.startswith("https://api.lovdata.no/v1/publicData/")


def test_a_paused_channel_requests_nothing_and_each_text_reads_paused(tmp_path):
    t = Scripted()
    (c,) = lovdata.load_channels(sources(tmp_path, "TEST pause"))
    assert c.paused == "TEST pause"
    results = lovdata.run([c], client(t), FakeStore(), now=lambda: NOW)
    assert t.calls == [] and {(r.status, r.reason) for r in results} == {("paused", "paused")}


@pytest.mark.parametrize(("bad", "reason"), [
    (b'<dd class="legacyID">FOR-1999-01-01-1</dd>', "identifier_mismatch"),
    (b'<dd class="title">Forskrift om noe annet</dd>', "title_mismatch"),
    (b'<html lang="nn">', "language_mismatch"),
])
def test_K06_fail_3_a_member_that_is_not_the_listed_text_is_refused_and_not_stored(monkeypatch, bad, reason):
    captured = []
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", captured.append)
    member = "sf/sf-20210616-2130.xml"
    _, archive = recorded(ARCHIVE_URL)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tf:
        body = tf.extractfile(member).read()
    swap = {b"legacyID": (b'<dd class="legacyID">FOR-2021-06-16-2130</dd>'),
            b"title": b'<dd class="title">Forskrift om krav til nettoinnhold i ferdigpakninger</dd>',
            b"html": b'<html lang="no">'}
    key = next(k for k in swap if k in bad)
    assert swap[key] in body
    store = FakeStore()
    results = lovdata.run([channel(texts=(lovdata.Text("FOR-2021-06-16-2130",
                                                       "Forskrift om krav til nettoinnhold i ferdigpakninger", "nb"),))],
                          client(_replay_with_archive(_with_member(member, body.replace(swap[key], bad, 1)))), store)
    assert [(r.status, r.reason) for r in results] == [("failed", reason)]
    assert store.rows == {} and len(captured) == 1


def test_K06_fail_3_upstream_failure_retries_a_bounded_number_of_times_stores_nothing_and_reaches_sentry(monkeypatch):
    captured, sleeps = [], []
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", captured.append)
    t = Scripted(*[Response(503, {}, b"", "u")] * 4)
    store = FakeStore()
    results = lovdata.run([channel()], PoliteClient(t, min_interval_s=0.0, max_attempts=4, sleep=sleeps.append),
                          store)
    assert len(t.calls) == 4 and sleeps == [5.0, 10.0, 20.0]       # bounded, with backoff
    assert [(r.status, r.reason) for r in results] == [("failed", "retries_exhausted")] * 5
    assert store.rows == {} and len(captured) == 5
    assert all("api.lovdata.no" in str(e) for e in captured)


@pytest.mark.parametrize(("answers", "reason"), [
    ([TransportError("URLError")] * 2, "retries_exhausted"),
    ([Response(404, {}, b"", "u")], "not_available"),
    ([Response(200, {}, b'[{"filename": "other.tar.bz2"}]', "u")], "not_available"),
    ([Response(200, {}, b"<html>", "u")], "unexpected_shape"),
])
def test_K06_fail_3_a_list_that_fails_or_does_not_name_the_set_fails_every_text(monkeypatch, answers, reason):
    captured = []
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", captured.append)
    store = FakeStore()
    results = lovdata.run([channel()], client(Scripted(*answers), max_attempts=2), store)
    assert {(r.status, r.reason) for r in results} == {("failed", reason)}
    assert store.rows == {} and len(captured) == 5


def test_K06_fail_3_a_truncated_archive_is_unreadable_and_nothing_is_stored(monkeypatch):
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", lambda e: None)
    _, archive = recorded(ARCHIVE_URL)
    store = FakeStore()
    results = lovdata.run([channel()], client(_replay_with_archive(archive[: len(archive) // 2])), store)
    assert {(r.status, r.reason) for r in results} == {("failed", "unreadable_archive")} and store.rows == {}


def test_K06_fail_3_a_text_missing_from_the_set_fails_alone_and_the_others_are_stored(monkeypatch):
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", lambda e: None)
    c = channel()
    c = dataclasses.replace(c, texts=c.texts + (lovdata.Text("FOR-2099-01-01-1", "Finnes ikke", "nb"),))
    results = lovdata.run([c], client(), FakeStore())
    assert [r.status for r in results] == ["stored"] * 5 + ["failed"]
    assert results[-1].reason == "not_available"


def test_an_archive_over_the_bound_is_refused_before_it_is_unpacked(monkeypatch):
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", lambda e: None)
    monkeypatch.setattr(lovdata, "MAX_ARCHIVE_BYTES", 1000)
    _, archive = recorded(ARCHIVE_URL)
    results = lovdata.run([channel()], client(_replay_with_archive(archive)), FakeStore())
    assert {r.reason for r in results} == {"too_large"}


def test_member_names_follow_lovdata_ids_and_bad_ids_are_refused():
    assert lovdata.member_name("FOR-2010-01-14-39") == "sf/sf-20100114-0039.xml"
    for bad in ("FOR-2010-01-14", "LOV-2007-01-26-4", "FOR-2010-01-14-39/../x"):
        with pytest.raises(lovdata.LovdataError):
            lovdata.member_name(bad)


def test_requests_name_only_the_public_data_api():
    t = ReplayTransport(REC)
    lovdata.run([channel()], client(t), None)
    assert t.requests == [lovdata.LIST_URL, ARCHIVE_URL]


def test_cli_every_request_to_lovdata_names_us_and_gives_a_contact_address(tmp_path, monkeypatch):
    """What Lovdata was told when it was asked (docs/14, #533)."""
    sent = []
    send = ReplayTransport.send

    def spy(self, method, url, headers, **kw):
        sent.append((url, headers["User-Agent"]))
        return send(self, method, url, headers, **kw)

    monkeypatch.setattr(ReplayTransport, "send", spy)
    assert cli.main(["sources", "fetch", "--sources", str(sources(tmp_path, None)), "--dry-run",
                     "--national", "FOR-2010-01-14-39", "--replay", str(REC)]) == 0
    agent = "Nutrivo-source-fetcher/1 (+https://nutrivo.ai; mailto:sources@nutrivo.ai)"
    assert sent == [(lovdata.LIST_URL, agent), (ARCHIVE_URL, agent)]


def test_cli_national_dry_run_from_recordings_with_the_shipped_sources_file(capsys):
    """The only test that needs the shipped channel open (Lovdata's written yes of 29 Dec 2026, #533)."""
    code = cli.main(["sources", "fetch", "--dry-run", "--national", "FOR-2010-01-14-39", "--replay", str(REC)])
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert code == 0
    assert [(d["act"], d["status"], d["sha256"]) for d in lines if "act" in d] == [
        ("FOR-2010-01-14-39", "fetched", SERVED["FOR-2010-01-14-39"])]
    assert {"summary": {"fetched": 1}, "requests": 2} in lines


def test_cli_a_paused_channel_exits_zero_and_requests_nothing(tmp_path, capsys):
    code = cli.main(["sources", "fetch", "--sources", str(sources(tmp_path, "TEST pause")), "--dry-run",
                     "--national", "FOR-2010-01-14-39", "--replay", str(REC)])
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert code == 0 and {"summary": {"paused": 1}, "requests": 0} in lines


def test_cli_unknown_national_id_is_refused(capsys):
    assert cli.main(["sources", "fetch", "--dry-run", "--national", "FOR-1999-01-01-1", "--replay", str(REC)]) == 2
    assert "--national" in capsys.readouterr().err


def _member(name):
    _, archive = recorded(ARCHIVE_URL)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:bz2") as tf:
        return tf.extractfile(name).read()


def test_K06_main_a_text_whose_byte_262144_falls_mid_character_is_read_and_stored():
    """Review of #694: the header is cut in bytes at </header>, then decoded; a fixed byte offset inside a
    multibyte character of a valid text never makes it unreadable."""
    member = "sf/sf-20210616-2130.xml"
    body = _member(member)
    head, rest = body.split(b"</header>", 1)
    prefix = head + b"</header><!--"
    filler = b"a" * (262143 - len(prefix)) + "ø".encode() * 8 + b"-->"
    padded = prefix + filler + rest
    assert padded[262143:262145] == "ø".encode()                 # byte 262 144 is the second byte of ø
    with pytest.raises(UnicodeDecodeError):
        padded[:262144].decode("utf-8", errors="strict")         # what a cut at a fixed offset would meet
    store = FakeStore()
    results = lovdata.run([channel(texts=(lovdata.Text("FOR-2021-06-16-2130",
                                                       "Forskrift om krav til nettoinnhold i ferdigpakninger", "nb"),))],
                          client(_replay_with_archive(_with_member(member, padded))), store, now=lambda: NOW)
    assert [(r.status, r.sha256) for r in results] == [("stored", hashlib.sha256(padded).hexdigest())]


def test_K06_fail_3_a_header_that_is_not_utf8_is_unreadable_and_not_stored(monkeypatch):
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", lambda e: None)
    member = "sf/sf-20210616-2130.xml"
    body = _member(member).replace(b"Forskrift om krav", b"Forskrift om \xff\xfe krav", 1)
    store = FakeStore()
    results = lovdata.run([channel(texts=(lovdata.Text("FOR-2021-06-16-2130",
                                                       "Forskrift om krav til nettoinnhold i ferdigpakninger", "nb"),))],
                          client(_replay_with_archive(_with_member(member, body))), store)
    assert [(r.status, r.reason) for r in results] == [("failed", "unreadable")] and store.rows == {}


def test_the_archive_is_requested_with_the_100_mb_cap_and_the_list_without():
    t = _replay_with_archive(recorded(ARCHIVE_URL)[1])
    lovdata.run([channel()], client(t), None)
    assert t.caps == [None, lovdata.MAX_ARCHIVE_BYTES] and lovdata.MAX_ARCHIVE_BYTES == 100 * 1024 * 1024


class _FakeAnswer:
    """What urllib's opener returns, recording how much the transport asked to read."""

    def __init__(self, body, headers):
        self.status, self.headers, self._body, self.reads = 200, headers, body, []

    def read(self, n=-1):
        self.reads.append(n)
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _transport_answering(answer):
    t = UrllibTransport()
    t._opener.open = lambda req, timeout: answer          # no network: the opener is replaced
    return t


def test_K06_fail_3_a_declared_content_length_over_the_cap_is_refused_before_reading():
    answer = _FakeAnswer(b"x" * 10, {"Content-Length": str(101 * 1024 * 1024)})
    with pytest.raises(BodyTooLarge) as e:
        _transport_answering(answer).send("GET", ARCHIVE_URL, {}, max_bytes=lovdata.MAX_ARCHIVE_BYTES)
    assert e.value.reason == "too_large" and answer.reads == []


def test_K06_fail_3_a_body_over_the_cap_is_read_only_to_cap_plus_one_and_refused():
    answer = _FakeAnswer(b"x" * 2000, {})                   # no Content-Length: the read itself is capped
    with pytest.raises(BodyTooLarge):
        _transport_answering(answer).send("GET", ARCHIVE_URL, {}, max_bytes=1000)
    assert answer.reads == [1001]
    ok_answer = _FakeAnswer(b"x" * 1000, {"Content-Length": "1000"})
    assert _transport_answering(ok_answer).send("GET", ARCHIVE_URL, {}, max_bytes=1000).body == b"x" * 1000
    assert ok_answer.reads == [1001]


def test_K06_fail_3_an_oversized_set_is_not_retried_and_nothing_is_stored(monkeypatch):
    captured = []
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", captured.append)
    _, list_body = recorded(lovdata.LIST_URL)
    answers = [_FakeAnswer(list_body, {"Content-Type": "application/json"}),
               _FakeAnswer(b"", {"Content-Length": str(lovdata.MAX_ARCHIVE_BYTES + 1)})]
    t = UrllibTransport()
    t._opener.open = lambda req, timeout: answers.pop(0)
    store = FakeStore()
    results = lovdata.run([channel()], client(t), store)
    assert answers == [] and {(r.status, r.reason) for r in results} == {("failed", "too_large")}
    assert store.rows == {} and len(captured) == 5
