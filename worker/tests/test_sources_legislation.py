"""T-1135: the legislation.gov.uk fetcher (K06, D-48), offline. The main path replays the synthetic recordings in
tests/recordings/legislation (README.md: the host challenged this container); failure cases use scripted answers.
Nothing here reaches the network."""
import dataclasses
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from nutrivo_worker import cli
from nutrivo_worker.sources import fetch as fetch_mod
from nutrivo_worker.sources import http
from nutrivo_worker.sources import legislation as lg
from nutrivo_worker.sources import watch as watch_mod
from nutrivo_worker.sources.http import PoliteClient, ReplayTransport, Response, TransportError
from nutrivo_worker.sources.legislation import Channel, Text
from nutrivo_worker.sources.store import StorageError, national_path

REC = Path(__file__).parent / "recordings" / "legislation"
SOURCES = Path(__file__).resolve().parents[2] / "content" / "sources.yaml"
TODAY = date(2026, 12, 21)
NOW = datetime(2026, 12, 21, 4, 0, tzinfo=UTC)
ROBOTS = (REC / "robots.txt").read_bytes()
T767 = Text("eur/2009/767", "Regulation (EC) No 767/2009 (UK version)")
T659 = Text("uksi/2006/659", "The Weights and Measures (Packaged Goods) Regulations 2006")
TEUT = Text("eut/withdrawal-agreement/attachment/1", "Protocol on Ireland/Northern Ireland", point_in_time=False)
CH = Channel("The National Archives (legislation.gov.uk)", "ogl", "Contains public sector information licensed under "
             "the Open Government Licence v3.0.", (T767, T659, TEUT), ("/uksi/data.feed?title=Feed",))


class FakeStore:
    """ref.sources semantics for national texts in memory: one row per (url, language, sha256)."""

    def __init__(self, fail=False):
        self.rows, self.objects, self.fail = {}, {}, fail

    def save_national(self, doc, meta, retrieved_at):
        if self.fail:
            raise StorageError("storage upload to sources answered HTTP 500")
        key = (doc.url, doc.language, doc.sha256)
        if key in self.rows:
            return "unchanged", self.rows[key]["id"]
        self.objects[national_path(doc)] = doc.body
        self.rows[key] = {"id": f"row-{len(self.rows) + 1}", "kind": "national_gazette", "title": meta.title,
                          "licence": meta.licence, "publisher": meta.publisher, "notice": meta.notice,
                          "language": doc.language, "retrieved_at": retrieved_at}
        return "stored", self.rows[key]["id"]


class Scripted:
    """Answers by URL: a list per URL is served in order; anything else falls back to the recordings."""

    def __init__(self, answers=None):
        self.answers = {k: list(v) for k, v in (answers or {}).items()}
        self.calls = []
        self.replay = ReplayTransport(REC)

    def send(self, method, url, headers, body=None, *, max_bytes=None):
        self.calls.append((url, dict(headers)))
        if self.answers.get(url):
            a = self.answers[url].pop(0)
            if isinstance(a, Exception):
                raise a
            return dataclasses.replace(a, body=http._capped(io.BytesIO(a.body).read, None, max_bytes, url))
        return self.replay.send(method, url, headers, body, max_bytes=max_bytes)


def client(transport=None, **kw):
    return lg.client_for(transport or ReplayTransport(REC), 0.0, sleep=lambda s: None, **kw)


def run(channels=(CH,), transport=None, store=None, **kw):
    return lg.run(list(channels), client(transport, **kw.pop("client_kw", {})), store, today=TODAY,
                  now=lambda: NOW, **kw)


def xml(body: bytes) -> Response:
    return Response(200, {"content-type": "application/xml"}, body, "u")


def B(path):
    return f"{lg.BASE}/{path}"


# ── main path ──────────────────────────────────────────────────────────────────────────────────────
def test_K06_main_point_in_time_clml_is_stored_byte_for_byte_with_sha256_as_national_gazette():
    """[K06.main] `nutrivo sources fetch` stores each listed UK text as the point-in-time CLML in force on the run
    date, byte for byte, with its sha256, under the URL of the version that answered."""
    store = FakeStore()
    results = run(store=store)
    assert [(r.act, r.status) for r in results] == [
        ("eur/2009/767", "stored"), ("uksi/2006/659", "stored"), ("eut/withdrawal-agreement/attachment/1", "stored")]
    r767 = results[0]
    assert r767.url == B("eur/2009/767/2025-11-13/data.xml") and r767.valid_from == "2025-11-13"
    replayed = ReplayTransport(REC).send("GET", r767.url, {"Accept": "application/xml"}).body
    import hashlib
    assert r767.sha256 == hashlib.sha256(replayed).hexdigest()
    assert store.objects[f"national/legislation_gov_uk/eur/2009/767/en/{r767.sha256}.xml"] == replayed
    row = store.rows[(r767.url, "en", r767.sha256)]
    assert row["kind"] == "national_gazette" and row["language"] == "en" and row["retrieved_at"] == NOW
    assert row["title"] == "Regulation (EC) No 767/2009 (UK version) · point in time 2025-11-13"
    eut = results[2]
    assert eut.url == B("eut/withdrawal-agreement/attachment/1/data.xml") and eut.valid_from is None
    assert store.rows[(eut.url, "en", eut.sha256)]["title"].endswith("· as published")


def test_K06_main_same_version_again_is_unchanged_and_adds_no_row():
    """[K06.main] Idempotent: a second run over the same versions stores nothing new."""
    store = FakeStore()
    run(store=store)
    again = run(store=store)
    assert {r.status for r in again} == {"unchanged"} and len(store.rows) == 3


def test_K06_main_dry_run_fetches_and_hashes_but_stores_nothing():
    """[K06.main] --dry-run: fetched and hashed, nothing written."""
    results = run(store=None)
    assert {r.status for r in results} == {"fetched"} and all(r.sha256 for r in results)


def test_K06_must_4_every_stored_text_keeps_publisher_ogl_v3_and_its_notice():
    """[K06.must.4] Each stored text keeps its publisher's attribution and notice (OGL v3)."""
    store = FakeStore()
    run(store=store)
    for row in store.rows.values():
        assert (row["publisher"], row["licence"]) == ("The National Archives (legislation.gov.uk)", "ogl")
        assert "Open Government Licence v3.0" in row["notice"]


def test_K06_must_4_the_sources_file_channel_names_publisher_ogl_notice_and_the_docs14_texts(tmp_path):
    """[K06.must.4] content/sources.yaml: the UK channel carries its attribution; every docs/14 UK-GB and UK-NI text
    is listed, in English, and a channel without its notice is refused before anything is fetched."""
    (ch,) = lg.load_channels(SOURCES)
    assert ch.licence == "ogl" and ch.publisher and "Open Government Licence v3.0" in ch.notice
    ids = {t.id for t in ch.texts}
    assert {"eur/2009/767", "eur/2017/2279", "eur/2003/1831", "eur/2013/68", "eur/2020/354", "eur/2005/183",
            "uksi/2015/255", "uksi/2015/454", "wsi/2016/386", "wsi/2016/387", "ssi/2010/373", "ssi/2005/608",
            "uksi/2006/659", "eut/withdrawal-agreement/attachment/1", "nisr/2016/4", "nisr/2016/5",
            "nisr/2011/331"} == ids
    assert {t.language for t in ch.texts} == {"en"}
    assert [t.id for t in ch.texts if not t.point_in_time] == ["eut/withdrawal-agreement/attachment/1"]
    bad = SOURCES.read_text().replace("    notice: >-\n      Contains public sector", "    unused: >-\n      Contains")
    p = tmp_path / "sources_no_notice.yaml"
    p.write_text(bad)
    with pytest.raises(ValueError, match="K06.must.4"):
        lg.load_channels(p)


def test_extent_metadata_is_reported_and_never_decides_applicability():
    """docs/14 question 2: RestrictExtent is read and reported as served (E+W+S+N.I. on SI 2006/659, which its own
    reg 1(3) says does not extend to NI), and no stored field or title is derived from it."""
    store = FakeStore()
    results = run(store=store)
    assert results[1].extent == "E+W+S+N.I." and results[2].extent is None
    for row in store.rows.values():
        assert "N.I." not in row["title"] and not {"extent", "jurisdiction", "node_id"} & set(row)
    assert "extent" not in [f.name for f in dataclasses.fields(lg.Text)]


# ── the publisher's rules ──────────────────────────────────────────────────────────────────────────
def test_identifies_with_the_d48_user_agent_and_keeps_robots_crawl_delay():
    """D-48 User-Agent on every request; robots.txt is read first and its Crawl-delay (5 s) becomes the gap."""
    t = Scripted()
    c = lg.client_for(t, 0.0, sleep=lambda s: None)
    lg.run([CH], c, FakeStore(), today=TODAY, now=lambda: NOW)
    assert t.calls[0][0] == lg.ROBOTS_URL
    assert {h["User-Agent"] for _, h in t.calls} == {
        "Nutrivo-source-fetcher/1 (+https://nutrivo.ai; mailto:sources@nutrivo.ai)"}
    assert c.min_interval_s == 5.0


def test_never_more_than_1500_requests_in_any_five_minutes_retries_included():
    clock, sleeps = [0.0], []

    def sleep(s):
        sleeps.append(s)
        clock[0] += s

    t = Scripted({"https://www.legislation.gov.uk/x": [Response(200, {}, b"", "u")] * 7})
    c = PoliteClient(t, min_interval_s=0.0, window=(3, 300.0), sleep=sleep, clock=lambda: clock[0])
    sent_at = []
    for _ in range(7):
        c.get("https://www.legislation.gov.uk/x")
        sent_at.append(clock[0])
        clock[0] += 1.0
    for i in range(len(sent_at)):
        assert sum(1 for s in sent_at if sent_at[i] <= s < sent_at[i] + 300.0) <= 3
    assert lg.RATE_WINDOW == (1500, 300.0) and client().window == lg.RATE_WINDOW


def test_a_url_robots_disallows_is_never_requested():
    t = Scripted({lg.ROBOTS_URL: [Response(200, {}, b"User-agent: *\nDisallow: /eur/\n", "u")]})
    results = run(transport=t, store=FakeStore())
    assert (results[0].status, results[0].reason) == ("failed", "robots_disallowed")
    assert not any("/eur/" in u for u, _ in t.calls)


def test_without_robots_txt_nothing_is_requested_and_every_text_fails_visibly():
    t = Scripted({lg.ROBOTS_URL: [Response(503, {}, b"", "u")] * 4})
    results = run(transport=t, store=FakeStore())
    assert {(r.status, r.reason) for r in results} == {("failed", "retries_exhausted")}
    assert {u for u, _ in t.calls} == {lg.ROBOTS_URL}


# ── K06.fail.3 ─────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def sentry(monkeypatch):
    captured = []
    monkeypatch.setattr(fetch_mod.sentry_sdk, "capture_exception", captured.append)
    monkeypatch.setattr(lg.sentry_sdk, "capture_exception", captured.append)
    return captured


def test_K06_fail_3_a_bot_challenge_fails_at_once_stores_nothing_and_reaches_sentry(sentry):
    """[K06.fail.3] The AWS WAF challenge this container got on 21 Dec 2026: source_blocked, no retry, nothing
    stored, the error in Sentry with ids and the reason; the run goes on."""
    probe = B(f"eur/2009/767/{TODAY.isoformat()}/data.xml")
    challenge = Response(202, {"x-amzn-waf-action": "challenge", "content-type": "text/html"}, b"", probe)
    t, store = Scripted({probe: [challenge]}), FakeStore()
    results = run(transport=t, store=store)
    assert (results[0].status, results[0].reason, results[0].publisher) == (
        "failed", "source_blocked", "The National Archives (legislation.gov.uk)")
    assert sum(1 for u, _ in t.calls if u == probe) == 1
    assert [r.status for r in results[1:]] == ["stored", "stored"]
    assert not any(k[0].startswith(B("eur/")) for k in store.rows)
    assert len(sentry) == 1 and getattr(sentry[0], "reason", None) == "source_blocked"


def test_K06_fail_3_server_and_network_errors_retry_a_bounded_number_of_times(sentry):
    """[K06.fail.3] 5xx and network errors are retried with backoff at most max_attempts times, then fail as
    retries_exhausted with nothing stored and the error in Sentry."""
    probe = B(f"uksi/2006/659/{TODAY.isoformat()}/data.xml")
    t = Scripted({probe: [TransportError("URLError"), Response(503, {}, b"", probe), Response(500, {}, b"", probe),
                          Response(502, {}, b"", probe)]})
    store = FakeStore()
    results = run(channels=[dataclasses.replace(CH, texts=(T659,))], transport=t, store=store)
    assert (results[0].status, results[0].reason) == ("failed", "retries_exhausted")
    assert sum(1 for u, _ in t.calls if u == probe) == 4 and not store.rows and len(sentry) == 1


def test_K06_fail_3_a_storage_failure_reports_its_reason_and_reaches_sentry(sentry):
    """[K06.fail.3] The upload fails: the text is failed with storage_error and no row (the store writes the row
    only after the object)."""
    results = run(channels=[dataclasses.replace(CH, texts=(T767,))], store=FakeStore(fail=True))
    assert (results[0].status, results[0].reason) == ("failed", "storage_error") and len(sentry) == 1


@pytest.mark.parametrize(("body", "reason"), [
    (b"<html>not clml</html>", "not_clml"),
    (b"<?xml version='1.0'?><!DOCTYPE x [<!ENTITY a 'b'>]><x>&a;</x>", "dtd_refused"),
    (b"<Legislation", "not_xml"),
])
def test_a_body_that_is_not_clml_is_refused_and_not_stored(body, reason):
    probe = B(f"eur/2009/767/{TODAY.isoformat()}/data.xml")
    store = FakeStore()
    results = run(channels=[dataclasses.replace(CH, texts=(T767,))], transport=Scripted({probe: [xml(body)]}),
                  store=store)
    assert (results[0].status, results[0].reason) == ("failed", reason) and not store.rows


def _recorded(path):
    return ReplayTransport(REC).send("GET", B(path), {"Accept": "application/xml"}).body


def test_a_body_for_another_text_or_language_is_refused():
    """K06.must.2's guard at the fetch: the body must name the text asked for and be in its language."""
    probe = B(f"eur/2009/767/{TODAY.isoformat()}/data.xml")
    other = _recorded(f"uksi/2006/659/{TODAY.isoformat()}/data.xml")
    welsh = _recorded(probe.removeprefix(lg.BASE + "/")).replace(b"<dc:language>en<", b"<dc:language>cy<")
    one = [dataclasses.replace(CH, texts=(T767,))]
    assert run(channels=one, transport=Scripted({probe: [xml(other)]}), store=FakeStore())[0].reason == \
        "identifier_mismatch"
    assert run(channels=one, transport=Scripted({probe: [xml(welsh)]}), store=FakeStore())[0].reason == \
        "language_mismatch"


def test_a_point_in_time_text_without_dct_valid_or_dated_ahead_is_refused():
    probe = B(f"eur/2009/767/{TODAY.isoformat()}/data.xml")
    body = _recorded(probe.removeprefix(lg.BASE + "/"))
    one = [dataclasses.replace(CH, texts=(T767,))]
    no_valid = body.replace(b"<dct:valid>2025-11-13</dct:valid>", b"")
    ahead = body.replace(b"<dct:valid>2025-11-13<", b"<dct:valid>2027-01-01<")
    assert run(channels=one, transport=Scripted({probe: [xml(no_valid)]}), store=FakeStore())[0].reason == \
        "no_valid_date"
    assert run(channels=one, transport=Scripted({probe: [xml(ahead)]}), store=FakeStore())[0].reason == \
        "valid_after_run_date"


def test_not_available_and_unexpected_content_type_fail_without_retry():
    probe = B(f"eur/2009/767/{TODAY.isoformat()}/data.xml")
    one = [dataclasses.replace(CH, texts=(T767,))]
    t = Scripted({probe: [Response(404, {}, b"", probe)]})
    assert run(channels=one, transport=t, store=FakeStore())[0].reason == "not_available"
    html = Response(200, {"content-type": "text/html"}, b"<html/>", probe)
    assert run(channels=one, transport=Scripted({probe: [html]}), store=FakeStore())[0].reason == \
        "unexpected_content_type"


def test_only_well_formed_ids_and_feed_paths_are_accepted_from_the_sources_file(tmp_path):
    for bad in ("../etc/passwd", "eur/2009/767/../../x", "https://evil.test/eur/1/2", "eur"):
        p = tmp_path / "s.yaml"
        p.write_text(json.dumps({"national": [{"channel": "legislation_gov_uk", "publisher": "P", "notice": "N",
                                               "licence": "ogl", "texts": [{"id": bad, "title": "T"}]}]}))
        with pytest.raises(ValueError):
            lg.load_channels(p)
    p.write_text(json.dumps({"national": [{"channel": "legislation_gov_uk", "publisher": "P", "notice": "N",
                                           "licence": "ogl", "texts": [], "feeds": ["https://evil.test/data.feed"]}]}))
    with pytest.raises(ValueError):
        lg.load_channels(p)


# ── source watch ───────────────────────────────────────────────────────────────────────────────────
def test_atom_feed_entries_since_the_window_feed_the_source_watch_flagging_stored_texts():
    """The Atom feeds feed source watch (J01): entries updated on or after `since`, followed texts first, no model,
    nothing stored."""
    ch = dataclasses.replace(CH, texts=(*CH.texts, Text("uksi/2015/255", "The Animal Feed (England) Regs 2015")))
    res = lg.watch([ch], client(), date(2026, 12, 7))
    assert [(e.id, e.followed) for e in res.entries] == [("uksi/2015/255", True), ("uksi/2026/9999", False)]
    assert not res.failures and res.feeds == ["/uksi/data.feed?title=Feed"]
    assert res.entries[0].as_dict()["official_status"] == lg.OFFICIAL_STATUS


def test_a_feed_follows_next_pages_on_the_same_host_only_and_a_failing_feed_is_reported(monkeypatch):
    monkeypatch.setattr(lg.sentry_sdk, "capture_exception", lambda e: None)
    feed = B("uksi/data.feed?title=Feed")
    page = ('<feed xmlns="http://www.w3.org/2005/Atom"><link rel="next" href="{nxt}"/><entry>'
            '<id>http://www.legislation.gov.uk/id/uksi/2026/{n}</id><title>S</title>'
            '<updated>2026-12-20T00:00:00Z</updated></entry></feed>')
    atom = {"content-type": "application/atom+xml"}
    t = Scripted({feed: [Response(200, atom, page.format(nxt="https://evil.test/p2", n=1).encode(), feed)]})
    res = lg.watch([dataclasses.replace(CH, feeds=("/uksi/data.feed?title=Feed",))], client(t), date(2026, 12, 1))
    assert [e.id for e in res.entries] == ["uksi/2026/1"] and not any("evil" in u for u, _ in t.calls)
    t = Scripted({feed: [Response(500, {}, b"", feed)] * 4})
    res = lg.watch([CH], client(t), date(2026, 12, 1))
    assert [(f.act, f.reason) for f in res.failures] == [("/uksi/data.feed?title=Feed", "retries_exhausted")]


def test_watch_report_lists_national_updates_and_counts_a_failed_feed():
    national = lg.WatchResult(entries=[lg.FeedEntry("/f", "uksi/2026/9999", "S", "2026-12-18", "u", False)],
                              failures=[lg.FeedFailure("/g", "source_blocked")], feeds=["/f", "/g"])
    report = watch_mod.run([], client(), None, run_id="r", since=date(2026, 12, 7), today=TODAY, national=national)
    d = report.as_dict()
    assert d["national_updates"][0]["id"] == "uksi/2026/9999" and d["summary"]["national_updates"] == 1
    assert d["failures"] == [{"act": "/g", "reason": "source_blocked"}]
    assert (d["summary"]["failed_acts"], d["summary"]["failed_feeds"]) == (0, 1)


# ── CLI ────────────────────────────────────────────────────────────────────────────────────────────
def test_cli_national_dry_run_from_recordings(capsys, monkeypatch):
    monkeypatch.setattr(lg, "datetime", type("DT", (), {"now": staticmethod(lambda tz=None: NOW)}))
    code = cli.main(["sources", "fetch", "--national", "eur/2009/767", "--national", "uksi/2006/659", "--dry-run",
                     "--replay", str(REC)])
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert code == 0
    assert [(x["act"], x["status"]) for x in lines if "act" in x and "status" in x] == [
        ("eur/2009/767", "fetched"), ("uksi/2006/659", "fetched")]
    assert lines[-1]["summary"] == {"fetched": 2}


def test_cli_refuses_a_national_id_not_in_the_sources_file(capsys):
    assert cli.main(["sources", "fetch", "--national", "uksi/1999/1", "--dry-run", "--replay", str(REC)]) == 2


# ── review of #697: robots wildcards, the read-time cap ────────────────────────────────────────────
def test_robots_wildcards_are_matched_as_the_site_writes_them():
    """The real robots.txt (21 Dec 2026) disallows `*/data.pdf`: matched with its wildcard, while data.xml and
    data.feed stay allowed and its Crawl-delay is read."""
    real = lg.parse_robots(ROBOTS.decode())
    assert real.crawl_delay == 5.0
    assert not real.allows(B("eur/2009/767/data.pdf")) and not real.allows(B("defralex/x"))
    assert real.allows(B("eur/2009/767/2025-11-13/data.xml")) and real.allows(B("uksi/data.feed?title=Feed"))
    r = lg.parse_robots("User-agent: *\nDisallow: /*/data.xml$\nAllow: /eur/*/data.xml$\nDisallow: /*?title=\n")
    assert not r.allows(B("uksi/2015/255/data.xml")) and r.allows(B("uksi/2015/255/data.xml.bak"))
    assert r.allows(B("eur/2009/767/data.xml"))                  # the longer Allow wins
    assert not r.allows(B("uksi/data.feed?title=Feed"))           # the query is part of the matched path


def test_robots_group_naming_the_fetcher_wins_over_the_star_group():
    text = "User-agent: *\nDisallow: /\n\nUser-agent: Nutrivo-source-fetcher\nDisallow: /defralex\nCrawl-delay: 7\n"
    r = lg.parse_robots(text)
    assert r.allows(B("eur/2009/767/data.xml")) and not r.allows(B("defralex")) and r.crawl_delay == 7.0
    assert not lg.parse_robots("User-agent: *\nDisallow: /\n").allows(B("eur/2009/767/data.xml"))
    assert lg.parse_robots("User-agent: *\nDisallow:\n").allows(B("eur/2009/767/data.xml"))


def test_a_wildcard_disallow_stops_the_request_before_it_is_sent():
    t = Scripted({lg.ROBOTS_URL: [Response(200, {}, b"User-agent: *\nDisallow: /*/2026-*/data.xml$\n", "u")]})
    results = run(channels=[dataclasses.replace(CH, texts=(T767,))], transport=t, store=FakeStore())
    assert (results[0].status, results[0].reason) == ("failed", "robots_disallowed")
    assert [u for u, _ in t.calls] == [lg.ROBOTS_URL]


def test_a_body_over_the_cap_is_refused_while_reading_and_not_retried(monkeypatch, sentry):
    """The cap is enforced by the transport as it reads (too_large), never after a full download."""
    monkeypatch.setattr(lg, "MAX_BODY_BYTES", 100)
    store = FakeStore()
    t = Scripted()
    results = run(channels=[dataclasses.replace(CH, texts=(T767,))], transport=t, store=store)
    assert (results[0].status, results[0].reason) == ("failed", "too_large") and not store.rows
    assert sum(1 for u, _ in t.calls if u.endswith("/data.xml")) == 1 and len(sentry) == 1


# ── review of #697 (e0b120a): shipped paused; the whole product token ─────────────────────────────────
def test_the_channel_ships_paused_so_a_storing_run_requests_nothing():
    """docs/12: until real recordings replace the synthetic ones, a storing run reports `paused` and sends no request
    (ref.sources is insert-only); the sources file ships the channel paused."""
    (shipped,) = lg.load_channels(SOURCES)
    assert shipped.paused and "docs/12" in shipped.paused
    t, store = Scripted(), FakeStore()
    results = run(channels=[dataclasses.replace(CH, paused="unverified")], transport=t, store=store)
    assert {(r.status, r.reason, r.note) for r in results} == {("paused", "paused", "unverified")}
    assert t.calls == [] and not store.rows


def test_a_paused_channel_still_fetches_on_a_dry_run_so_the_first_live_answers_can_be_recorded():
    results = run(channels=[dataclasses.replace(CH, paused="unverified")], store=None)
    assert {r.status for r in results} == {"fetched"}


def test_robots_group_matches_the_whole_product_token_case_insensitively():
    assert lg.PRODUCT_TOKEN == "nutrivo-source-fetcher"
    mine = "User-agent: *\nDisallow: /\n\nUser-agent: NUTRIVO-Source-Fetcher\nDisallow: /defralex\n"
    assert lg.parse_robots(mine).allows(B("eur/2009/767/data.xml"))
    for partial in ("nutrivo", "source", "fetcher", "nutrivo-source-fetcher-2"):
        other = f"User-agent: *\nDisallow: /\n\nUser-agent: {partial}\nAllow: /\n"
        assert not lg.parse_robots(other).allows(B("eur/2009/767/data.xml")), partial
