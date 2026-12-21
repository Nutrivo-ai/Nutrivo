"""legislation.gov.uk (UK-GB and UK-NI; K06, D-48, D-50, T-1135): the texts content/sources.yaml lists under the
`legislation_gov_uk` channel, as point-in-time CLML (`data.xml`), stored byte for byte with sha256 as national_gazette
rows carrying the publisher, OGL v3 and its notice (K06.must.4).

- **Polite by the publisher's own rules** (docs/14, read on 21 Dec 2026): the User-Agent D-48 sets; robots.txt is read
  at the start of every run and matched with its `*` and `$` wildcards (the site uses them: `Disallow: */data.pdf`),
  so a disallowed URL is never requested; its Crawl-delay is the least gap between requests; at most 1,500 requests in any 5 minutes, retries and redirects included. A bot challenge (the AWS WAF
  answer) fails at once as `source_blocked` and is never worked around.
- **Point in time.** A text is asked for as in force on the run date (`/{id}/{run date}/data.xml`). Its `dct:valid`
  names the version that answered, and that version is then fetched under its own date (`/{id}/{valid}/data.xml`),
  so the stored URL names the version and a later run of the same version is `unchanged`. A text marked
  `point_in_time: false` (the Withdrawal Agreement attachment, which has no versions) is fetched as published.
- **Checked before it is stored**, and nothing is parsed out of it but what identifies it: a CLML root, a
  `dc:identifier` naming the text asked for, `dc:language` the text's language, `dct:valid`, and no DTD. The body is
  untrusted and bounded in size.
- **The extent is reported, never applied** (docs/14 question 2): `RestrictExtent` is read from the root, printed
  with the result and kept in the stored body. No column holds it and nothing reads it to decide where a text applies;
  that is K02's reading of the text, and the metadata is known to disagree with it (SI 2006/659).
- **Paused until the shapes are verified.** The channel ships `paused` (content/sources.yaml): the CLML and Atom
  shapes were built from the publisher's documentation, not from a live answer (the host challenged the build
  container), and ref.sources is insert-only. A storing run requests nothing and reports each text `paused`; a dry
  run (`--dry-run`, store None) still fetches, writes nothing, and can `--record` the first live answers (docs/12).
- **Source watch.** The Atom feeds listed for the channel are read for entries updated since a date; each is listed
  for a person with its id, title and update time, flagged when it is a text we store. No model reads them and nothing
  is stored (J01)."""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import sentry_sdk
import yaml

from ..logs import get_logger, kv
from .fetch import Result, _failed
from .http import PoliteClient, SourceError
from .store import Meta, NationalStore

log = get_logger(__name__)

CHANNEL = "legislation_gov_uk"
HOST = "www.legislation.gov.uk"
BASE = f"https://{HOST}"
ROBOTS_URL = f"{BASE}/robots.txt"
# D-48: the fetcher identifies as this, with the role mailbox the founders created (#539), never a person.
USER_AGENT = "Nutrivo-source-fetcher/1 (+https://nutrivo.ai; mailto:sources@nutrivo.ai)"
RATE_WINDOW = (1500, 300.0)               # the fair use policy: 1,500 requests in any 5-minute period
MIN_INTERVAL_WITHOUT_DELAY_S = 1.0        # robots.txt sets no delay: the fair use policy's example rate (docs/14)
MAX_BODY_BYTES = 64 * 1024 * 1024         # enforced while reading (http.BodyTooLarge, `too_large`)
MAX_ROBOTS_BYTES = 512 * 1024
MAX_FEED_PAGES = 3
LICENCES = frozenset({"ogl"})             # OGL v3 (ref.sources.licence)
LANGUAGES = frozenset({"en"})             # Welsh versions exist for WSIs; cy is not a panel language (D-43)
CONTENT_TYPE = "application/xml"

NS_LEG = "http://www.legislation.gov.uk/namespaces/legislation"
NS_UKM = "http://www.legislation.gov.uk/namespaces/metadata"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCT = "http://purl.org/dc/terms/"
NS_ATOM = "http://www.w3.org/2005/Atom"

_ID = re.compile(r"^[a-z]{2,6}/[a-z0-9-]+(?:/[a-z0-9-]+){1,3}$")     # eur/2009/767, eut/withdrawal-agreement/attachment/1
_FEED = re.compile(r"^/[a-z]{2,6}/data\.feed(?:\?[A-Za-z0-9=&%._-]*)?$")


class LegislationError(SourceError):
    reason = "legislation_error"


@dataclass(frozen=True)
class Text:
    """One text: its legislation.gov.uk id (`{type}/{year}/{number}`), its title as docs/14 records it, language."""
    id: str
    title: str
    language: str = "en"
    point_in_time: bool = True


@dataclass(frozen=True)
class Channel:
    publisher: str
    licence: str
    notice: str
    texts: tuple[Text, ...]
    feeds: tuple[str, ...] = ()
    paused: str | None = None         # why storing is paused; a dry run still fetches (docs/12)


@dataclass(frozen=True)
class Document:
    """A text as stored: the body exactly as served, and what identifies it (store.NationalText)."""
    id: str
    language: str
    url: str                          # the point-in-time URL of the version, or the as-published URL
    body: bytes
    sha256: str
    valid_from: str | None            # dct:valid as served, never computed
    extent: str | None                # RestrictExtent as served: reported, never applied
    channel: str = CHANNEL
    content_type: str = CONTENT_TYPE
    extension: str = "xml"


@dataclass(frozen=True)
class Identity:
    identifier: str
    language: str | None
    valid_from: date | None
    extent: str | None


def load_channels(path: Path) -> list[Channel]:
    """The legislation.gov.uk channels of the sources file (`national` entries with `channel: legislation_gov_uk`).
    Refuses an entry without the attribution K06.must.4 needs, so a run never fetches what it could not store."""
    data = yaml.safe_load(path.read_text()) or {}
    out = []
    for entry in data.get("national") or []:
        if entry.get("channel") != CHANNEL:
            continue
        licence = str(entry.get("licence") or "")
        publisher, notice = str(entry.get("publisher") or "").strip(), str(entry.get("notice") or "").strip()
        if licence not in LICENCES or not publisher or not notice:
            raise ValueError(f"{CHANNEL}: a channel needs its publisher, notice and the ogl licence (K06.must.4)")
        texts = []
        for t in entry.get("texts") or []:
            text = Text(str(t.get("id") or ""), str(t.get("title") or "").strip(), str(t.get("language") or "en"),
                        bool(t.get("point_in_time", True)))
            if not _ID.match(text.id) or not text.title:
                raise ValueError(f"{CHANNEL}: text {text.id[:60]!r} needs a legislation.gov.uk id and a title")
            if text.language not in LANGUAGES:
                raise ValueError(f"{CHANNEL}: {text.id} in {text.language!r}: only {sorted(LANGUAGES)} are fetched")
            texts.append(text)
        if len({t.id for t in texts}) != len(texts):
            raise ValueError(f"{CHANNEL}: a text is listed twice")
        feeds = tuple(str(f) for f in entry.get("feeds") or [])
        if not all(_FEED.match(f) for f in feeds):
            raise ValueError(f"{CHANNEL}: a feed must be a {HOST} path ending in data.feed")
        paused = entry.get("paused")
        out.append(Channel(publisher, licence, notice, tuple(texts), feeds, str(paused).strip() if paused else None))
    return out


# ── robots.txt ─────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Robots:
    """The rules robots.txt sets for this fetcher: the group naming its product token, else the `*` group.
    Paths match as RFC 9309 and Google's parser do: `*` is any run of characters, a final `$` anchors the end, the
    longest matching rule wins and Allow wins a tie. An empty Disallow allows everything."""
    rules: tuple[tuple[bool, str], ...] = ()            # (allow, pattern)
    crawl_delay: float | None = None

    def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if pattern and _robots_match(pattern, path):
                rank = (len(pattern), allow)
                if best is None or rank > best:
                    best = rank
        return True if best is None else best[1]


def _robots_match(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
    return re.match(regex + ("$" if anchored else ""), path) is not None


PRODUCT_TOKEN = USER_AGENT.split("/", 1)[0].lower()     # nutrivo-source-fetcher


def parse_robots(text: str) -> Robots:
    """Groups are runs of User-agent lines followed by rules; the group naming our token wins over `*`."""
    groups: list[tuple[set[str], list[tuple[bool, str]], list[float]]] = []
    agents: set[str] | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if agents is None or groups[-1][1] or groups[-1][2]:
                agents = set()
                groups.append((agents, [], []))
            agents.add(value.lower())
        elif agents is not None and key in ("allow", "disallow"):
            groups[-1][1].append((key == "allow", value))
        elif agents is not None and key == "crawl-delay":
            try:
                groups[-1][2].append(float(value))
            except ValueError:
                pass
    mine = [g for g in groups if PRODUCT_TOKEN in g[0]]       # the whole token, case-insensitive (agents are lowered)
    chosen = mine or [g for g in groups if "*" in g[0]]
    rules = tuple(r for g in chosen for r in g[1])
    delays = [d for g in chosen for d in g[2]]
    return Robots(rules, max(delays) if delays else None)


def read_robots(client: PoliteClient) -> Robots:
    """robots.txt as served now. Its Crawl-delay raises the client's gap between requests (never lowers it). No file
    (404, 410) allows everything, as the robots convention says; any other answer stops the run's requests."""
    resp = client.get(ROBOTS_URL, max_bytes=MAX_ROBOTS_BYTES)
    if resp.status in (404, 410):
        robots = Robots()
    elif resp.status == 200:
        robots = parse_robots(resp.body.decode("utf-8", "replace"))
    else:
        raise LegislationError(f"robots.txt answered HTTP {resp.status}", "robots_unavailable")
    client.min_interval_s = max(client.min_interval_s, robots.crawl_delay if robots.crawl_delay is not None
                                else MIN_INTERVAL_WITHOUT_DELAY_S)
    return robots


def _allowed(robots: Robots, url: str) -> None:
    if not robots.allows(url):
        raise LegislationError(f"robots.txt disallows {urlsplit(url).path[:120]}", "robots_disallowed")


def _get(client: PoliteClient, robots: Robots, url: str, accept: str) -> bytes:
    _allowed(robots, url)
    resp = client.get(url, {"Accept": accept}, max_bytes=MAX_BODY_BYTES)
    if resp.status == 404:
        raise LegislationError(f"{urlsplit(url).path[:120]} is not available (HTTP 404)", "not_available")
    if resp.status != 200:
        raise LegislationError(f"HTTP {resp.status} for {urlsplit(url).path[:120]}", f"http_{resp.status}")
    if "xml" not in (resp.header("content-type") or "") and "atom" not in (resp.header("content-type") or ""):
        raise LegislationError(f"{urlsplit(url).path[:120]} came as {(resp.header('content-type') or '')[:60]!r}",
                               "unexpected_content_type")
    if not resp.body.strip():
        raise LegislationError(f"{urlsplit(url).path[:120]} came empty", "empty_body")
    return resp.body


def _xml(body: bytes) -> ET.Element:
    """Parse an untrusted body: a DTD (and so any entity) is refused before the parser sees it."""
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise LegislationError("the body declares a DTD", "dtd_refused")
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        raise LegislationError("the body is not well-formed XML", "not_xml") from exc


# ── a text ─────────────────────────────────────────────────────────────────────────────────────────
def identify(body: bytes, text: Text) -> Identity:
    """What a CLML body says it is, checked against the text asked for. Nothing else is read from it."""
    root = _xml(body)
    meta = root.find(f"{{{NS_UKM}}}Metadata")
    if root.tag != f"{{{NS_LEG}}}Legislation" or meta is None:
        raise LegislationError(f"{text.id} did not come as CLML", "not_clml")
    identifier = (meta.findtext(f"{{{NS_DC}}}identifier") or "").strip()
    parts = urlsplit(identifier)
    if parts.netloc.removeprefix("www.") != HOST.removeprefix("www.") or not (
            parts.path == f"/{text.id}" or parts.path.startswith(f"/{text.id}/")):
        raise LegislationError(f"{text.id} came with identifier {identifier[:120]!r}", "identifier_mismatch")
    language = (meta.findtext(f"{{{NS_DC}}}language") or "").strip() or None
    valid_raw = (meta.findtext(f"{{{NS_DCT}}}valid") or "").strip()
    try:
        valid = date.fromisoformat(valid_raw) if valid_raw else None
    except ValueError as exc:
        raise LegislationError(f"{text.id} has dct:valid {valid_raw[:20]!r}", "bad_valid_date") from exc
    return Identity(identifier, language, valid, root.get("RestrictExtent"))


def _checked(body: bytes, text: Text) -> Identity:
    ident = identify(body, text)
    if ident.language != text.language:
        raise LegislationError(f"{text.id} asked in {text.language}, body says {ident.language or 'nothing'}",
                               "language_mismatch")
    return ident


def fetch_text(client: PoliteClient, robots: Robots, text: Text, today: date) -> Document:
    if not text.point_in_time:
        url = f"{BASE}/{text.id}/data.xml"
        body = _get(client, robots, url, CONTENT_TYPE)
        ident = _checked(body, text)
    else:
        probe = f"{BASE}/{text.id}/{today.isoformat()}/data.xml"
        body = _get(client, robots, probe, CONTENT_TYPE)
        ident = _checked(body, text)
        if ident.valid_from is None:
            raise LegislationError(f"{text.id} names no point-in-time version (dct:valid)", "no_valid_date")
        if ident.valid_from > today:
            raise LegislationError(f"{text.id} in force on {today} names a later version", "valid_after_run_date")
        url = f"{BASE}/{text.id}/{ident.valid_from.isoformat()}/data.xml"
        if url != probe:
            body = _get(client, robots, url, CONTENT_TYPE)
            again = _checked(body, text)
            if again.valid_from != ident.valid_from:
                raise LegislationError(f"{text.id} at {ident.valid_from} names another version", "version_moved")
            ident = again
    return Document(id=text.id, language=text.language, url=url, body=body,
                    sha256=hashlib.sha256(body).hexdigest(),
                    valid_from=ident.valid_from.isoformat() if ident.valid_from else None, extent=ident.extent)


def title_of(text: Text, doc: Document) -> str:
    return f"{text.title} · point in time {doc.valid_from}" if text.point_in_time else f"{text.title} · as published"


def run(channels: Iterable[Channel], client: PoliteClient, store: NationalStore | None, *,
        only: set[str] | None = None, today: date | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> list[Result]:
    """Fetch every listed text (or those in `only`). With `store` None it is a dry run: fetched, hashed, not stored.
    Every text ends `stored`, `unchanged`, `fetched`, `paused` (a storing run on a paused channel: nothing requested)
    or `failed` with its reason; a failure goes to Sentry with ids
    and the reason only, stores nothing, and the run goes on with the next text."""
    today = today or now().date()
    results: list[Result] = []
    for ch in channels:
        texts = [t for t in ch.texts if only is None or t.id in only]
        if not texts:
            continue
        if ch.paused and store is not None:     # nothing is requested; a dry run may still fetch and record
            for t in texts:
                log.warning("source paused", extra=kv(act=t.id, language=t.language, publisher=ch.publisher))
                results.append(Result(t.id, t.language, "paused", reason="paused", note=ch.paused[:300],
                                      publisher=ch.publisher))
            continue
        try:
            robots = read_robots(client)
        except Exception as exc:  # noqa: BLE001  without robots.txt nothing is requested: every text fails visibly
            results.extend(_failed(t.id, t.language, exc, publisher=ch.publisher) for t in texts)
            continue
        for text in texts:
            try:
                doc = fetch_text(client, robots, text, today)
                common: dict[str, Any] = {"sha256": doc.sha256, "url": doc.url, "publisher": ch.publisher,
                                          "valid_from": doc.valid_from, "extent": doc.extent}
                if store is None:
                    results.append(Result(text.id, text.language, "fetched", **common))
                    continue
                meta = Meta(title=title_of(text, doc), licence=ch.licence, publisher=ch.publisher, notice=ch.notice)
                status, source_id = store.save_national(doc, meta, now())
            except Exception as exc:  # noqa: BLE001
                results.append(_failed(text.id, text.language, exc, publisher=ch.publisher))
                continue
            log.info("source " + status, extra=kv(act=text.id, language=text.language, sha256=doc.sha256,
                                                   valid_from=doc.valid_from, source_id=source_id))
            results.append(Result(text.id, text.language, status, source_id=source_id, **common))
    return results


# ── source watch (J01) ─────────────────────────────────────────────────────────────────────────────
OFFICIAL_STATUS = "Listed in a legislation.gov.uk feed: read the text for what it is and its dates"


@dataclass
class FeedEntry:
    feed: str
    id: str | None                    # the legislation.gov.uk id the entry names, when it names one
    title: str
    updated: str
    url: str
    followed: bool                    # a text this channel stores: re-fetch it and compare

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["official_status"] = OFFICIAL_STATUS
        return {k: v for k, v in d.items() if v is not None}


@dataclass
class FeedFailure:
    act: str
    reason: str
    note: str | None = None


@dataclass
class WatchResult:
    entries: list[FeedEntry] = field(default_factory=list)
    failures: list[FeedFailure] = field(default_factory=list)
    feeds: list[str] = field(default_factory=list)


def _doc_id(atom_id: str) -> str | None:
    parts = urlsplit(atom_id)
    if parts.netloc.removeprefix("www.") != HOST.removeprefix("www."):
        return None
    path = parts.path.removeprefix("/id/").strip("/")
    m = re.match(r"^([a-z]{2,6}/[a-z0-9-]+(?:/[a-z0-9-]+){1,3})", path)
    return m.group(1) if m else None


def feed_entries(client: PoliteClient, robots: Robots, feed: str, since: date,
                 followed: set[str]) -> list[FeedEntry]:
    """Entries of one feed updated on or after `since`, following its `next` links on the same host only, at most
    MAX_FEED_PAGES pages."""
    url, out = f"{BASE}{feed}", []
    for _ in range(MAX_FEED_PAGES):
        root = _xml(_get(client, robots, url, "application/atom+xml"))
        if root.tag != f"{{{NS_ATOM}}}feed":
            raise LegislationError(f"{feed[:120]} is not an Atom feed", "not_atom")
        for e in root.findall(f"{{{NS_ATOM}}}entry"):
            updated = (e.findtext(f"{{{NS_ATOM}}}updated") or "").strip()
            if not updated or updated[:10] < since.isoformat():
                continue
            atom_id = (e.findtext(f"{{{NS_ATOM}}}id") or "").strip()
            link = next((ln.get("href") for ln in e.findall(f"{{{NS_ATOM}}}link")
                         if ln.get("rel") in (None, "alternate", "self") and ln.get("href")), None) or atom_id
            doc_id = _doc_id(atom_id) or _doc_id(link)
            title = " ".join((e.findtext(f"{{{NS_ATOM}}}title") or "").split())
            out.append(FeedEntry(feed, doc_id, title, updated, link, doc_id in followed if doc_id else False))
        nxt = next((ln.get("href") for ln in root.findall(f"{{{NS_ATOM}}}link") if ln.get("rel") == "next"), None)
        if not nxt:
            break
        nxt = urljoin(url, nxt)
        if urlsplit(nxt).netloc.removeprefix("www.") != HOST.removeprefix("www."):
            break
        url = "https://" + nxt.split("://", 1)[1] if nxt.startswith("http://") else nxt
    return out


def _watch_failure(feed: str, exc: Exception) -> FeedFailure:
    reason = getattr(exc, "reason", None) if isinstance(exc, SourceError) else None
    with sentry_sdk.isolation_scope() as scope:
        scope.set_tag("source_feed", feed)
        scope.set_tag("reason", reason or type(exc).__name__)
        sentry_sdk.capture_exception(exc)
    log.error("source watch feed failed", extra=kv(feed=feed, reason=reason or type(exc).__name__))
    return FeedFailure(feed, reason or f"error:{type(exc).__name__}", str(exc)[:300] if reason else None)


def watch(channels: Iterable[Channel], client: PoliteClient, since: date) -> WatchResult:
    """Every feed of every channel, read only. One entry per id (or URL) across feeds, newest first."""
    result = WatchResult()
    for ch in channels:
        if not ch.feeds:
            continue
        result.feeds += list(ch.feeds)
        followed = {t.id for t in ch.texts}
        try:
            robots = read_robots(client)
        except Exception as exc:  # noqa: BLE001
            result.failures += [_watch_failure(f, exc) for f in ch.feeds]
            continue
        for feed in ch.feeds:
            try:
                result.entries += feed_entries(client, robots, feed, since, followed)
            except Exception as exc:  # noqa: BLE001  the feed fails visibly; the run goes on
                result.failures.append(_watch_failure(feed, exc))
    seen: dict[str, FeedEntry] = {}
    for e in result.entries:
        key = e.id or e.url
        if key not in seen or e.updated > seen[key].updated:
            seen[key] = e
    result.entries = sorted(seen.values(), key=lambda e: e.updated, reverse=True)
    result.entries.sort(key=lambda e: not e.followed)       # stable: followed texts first, each group newest first
    return result


def client_for(transport: Any, min_interval_s: float, **kw: Any) -> PoliteClient:
    """A client that keeps this publisher's rules: its User-Agent, HTTPS, the 5-minute cap, and at least the
    crawl-delay robots.txt sets (read_robots raises min_interval_s to it)."""
    return PoliteClient(transport, min_interval_s=min_interval_s, user_agent=USER_AGENT, window=RATE_WINDOW,
                        https_hosts=(HOST, "legislation.gov.uk"), **kw)
