"""Lovdata (NO, K06, D-50, T-1129): the Norwegian forskrifter content/sources.yaml lists, from Lovdata's free public
data only (`api.lovdata.no/v1/publicData`, docs/14), never from the lovdata.no site.

The free data is one nightly bulk set of the current consolidations (`gjeldende-sentrale-forskrifter.tar.bz2`, one
`sf/sf-YYYYMMDD-NNNN.xml` member per forskrift) with no past versions, so each stored body is a dated snapshot:
its sha256 and the retrieval date pin it, and a later night's changed text is a new row next to it. Each member is
stored byte for byte as served; nothing is parsed out of it but the identifier, title and language its header
carries, which are checked against the sources file before anything is stored.

The archive is untrusted input: it is read as a stream, only the wanted members are read, each and the whole
are bounded, and nothing is extracted to disk."""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import tarfile
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

import yaml

from ..logs import get_logger, kv
from .fetch import Result, _failed
from .http import PoliteClient, SourceError, Transport
from .legislation import USER_AGENT
from .store import Meta, Stored

log = get_logger(__name__)

API = "https://api.lovdata.no/v1/publicData"
LIST_URL = f"{API}/list"
CONTENT_TYPE = "text/html"
LICENCES = frozenset({"nlod_2_0"})
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024     # the set was 21.8 MB on 21 Dec 2026
MAX_MEMBER_BYTES = 32 * 1024 * 1024       # the largest member was 7.0 MB
MAX_SCANNED_BYTES = 1024 * 1024 * 1024    # 225 MB uncompressed in all
_ID = re.compile(r"^FOR-(\d{4})-(\d{2})-(\d{2})-(\d{1,4})$")
_DATASET = re.compile(r"^[a-z0-9-]+\.tar\.bz2$")
_LANGUAGES = {"nb": ("no", "nb")}         # Lovdata marks Bokmål texts <html lang="no">


class LovdataError(SourceError):
    reason = "lovdata_error"


@dataclass(frozen=True)
class Text:
    """One forskrift: its Lovdata identifier (datokode), title as Lovdata prints it, and language."""
    id: str
    title: str
    language: str


@dataclass(frozen=True)
class Channel:
    publisher: str
    dataset: str
    licence: str
    notice: str
    texts: tuple[Text, ...]
    paused: str | None = None

    @property
    def url(self) -> str:
        return f"{API}/get/{self.dataset}"


@dataclass(frozen=True)
class Document:
    """A forskrift as stored: the member's bytes, unchanged, and what identifies them."""
    id: str
    language: str
    title: str
    url: str                          # the archive URL with the member as fragment
    member: str
    body: bytes
    sha256: str
    last_change_in_force: str | None  # as Lovdata's header prints it, never computed
    content_type: str = CONTENT_TYPE
    channel: str = "lovdata"          # store.national_path: national/lovdata/{id}/{language}/{sha256}.html
    extension: str = "html"


@dataclass
class Archive:
    url: str
    sha256: str
    size: int
    last_modified: str | None
    members: dict[str, bytes | SourceError] = field(default_factory=dict)


def member_name(text_id: str) -> str:
    """FOR-2011-04-02-360 → sf/sf-20110402-0360.xml, the member Lovdata's set holds it under."""
    m = _ID.match(text_id)
    if not m:
        raise LovdataError(f"not a Lovdata forskrift id: {text_id[:40]!r}", "invalid_id")
    y, mo, d, n = m.groups()
    return f"sf/sf-{y}{mo}{d}-{int(n):04d}.xml"


def load_channels(path: Path) -> list[Channel]:
    """The Lovdata channels of the sources file (`national` entries with `channel: lovdata`). Refuses an entry that
    lacks the attribution K06.must.4 needs, so a run never fetches what it could not store."""
    data = yaml.safe_load(path.read_text()) or {}
    out = []
    for entry in data.get("national") or []:
        if entry.get("channel") != "lovdata":
            continue
        dataset, licence = str(entry.get("dataset") or ""), str(entry.get("licence") or "")
        publisher, notice = str(entry.get("publisher") or "").strip(), str(entry.get("notice") or "").strip()
        if not _DATASET.match(dataset):
            raise ValueError(f"lovdata: dataset {dataset!r} is not a publicData file name")
        if licence not in LICENCES or not publisher or not notice:
            raise ValueError("lovdata: a channel needs its publisher, notice and the nlod_2_0 licence (K06.must.4)")
        texts = []
        for t in entry.get("texts") or []:
            member_name(str(t["id"]))
            language = str(t["language"])
            if language not in _LANGUAGES:
                raise ValueError(f"lovdata: {t['id']} names language {language!r}, which the fetcher cannot check")
            texts.append(Text(str(t["id"]), str(t["title"]), language))
        paused = entry.get("paused")
        out.append(Channel(publisher, dataset, licence, notice, tuple(texts),
                           str(paused).strip() if paused else None))
    return out


def client_for(transport: Transport, min_interval_s: float) -> PoliteClient:
    """A client whose User-Agent names Nutrivo and gives a contact address, as Lovdata was told (docs/14, #533)."""
    return PoliteClient(transport, min_interval_s=min_interval_s, user_agent=USER_AGENT)


def _listing(client: PoliteClient, dataset: str) -> str | None:
    """The set's lastModified from the publisher's list; it must be listed."""
    resp = client.get(LIST_URL, {"Accept": "application/json"})
    if resp.status != 200:
        raise LovdataError(f"publicData list answered HTTP {resp.status}", "not_available")
    try:
        entries = json.loads(resp.body)
        entry = next((e for e in entries if isinstance(e, dict) and e.get("filename") == dataset), None)
    except (ValueError, TypeError) as exc:
        raise LovdataError("publicData list is not the expected JSON", "unexpected_shape") from exc
    if entry is None:
        raise LovdataError(f"{dataset} is not in the publicData list", "not_available")
    modified = entry.get("lastModified")
    return str(modified) if modified else None


def download(client: PoliteClient, channel: Channel, wanted: Iterable[str]) -> Archive:
    """The set and the wanted members' bytes. A member that is missing or too large maps to its error."""
    last_modified = _listing(client, channel.dataset)
    # The cap is enforced while reading (and a larger Content-Length refused before), not after the body is in memory.
    resp = client.get(channel.url, {"Accept": "application/x-bzip2"}, max_bytes=MAX_ARCHIVE_BYTES)
    if resp.status != 200:
        raise LovdataError(f"{channel.dataset} answered HTTP {resp.status}", "not_available")
    if len(resp.body) > MAX_ARCHIVE_BYTES:
        raise LovdataError(f"{channel.dataset} is larger than {MAX_ARCHIVE_BYTES} bytes", "too_large")
    archive = Archive(channel.url, hashlib.sha256(resp.body).hexdigest(), len(resp.body), last_modified)
    names = set(wanted)
    scanned = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(resp.body), mode="r|bz2") as tf:
            for info in tf:
                scanned += max(info.size, 0)
                if scanned > MAX_SCANNED_BYTES:
                    raise LovdataError(f"{channel.dataset} unpacks to more than {MAX_SCANNED_BYTES} bytes",
                                       "too_large")
                if info.name not in names or info.name in archive.members:
                    continue
                if not info.isfile():
                    archive.members[info.name] = LovdataError(f"{info.name} is not a file", "unexpected_shape")
                elif info.size > MAX_MEMBER_BYTES:
                    archive.members[info.name] = LovdataError(f"{info.name} is larger than {MAX_MEMBER_BYTES} "
                                                              "bytes", "too_large")
                else:
                    f = tf.extractfile(info)
                    archive.members[info.name] = f.read() if f else LovdataError(f"{info.name} is unreadable",
                                                                                 "unexpected_shape")
    except (tarfile.TarError, OSError, EOFError) as exc:   # a truncated or corrupt bz2 stream
        raise LovdataError(f"{channel.dataset} is not a readable tar.bz2 ({type(exc).__name__})",
                           "unreadable_archive") from exc
    for name in names - archive.members.keys():
        archive.members[name] = LovdataError(f"{name} is not in {channel.dataset}", "not_available")
    return archive


_HEADER_FIELD = re.compile(r'<dd class="(legacyID|title|lastChangeInForce)">(.*?)</dd>', re.DOTALL)
_LANG = re.compile(r'<html\b[^>]*\blang="([A-Za-z-]+)"')


def header(body: bytes) -> dict[str, str]:
    """The identifier, title, last change in force and html lang from the member's header, as printed."""
    # Cut in bytes, then decode: a fixed byte offset can fall inside a multibyte character of a valid text.
    head = body.split(b"</header>", 1)[0].decode("utf-8", errors="strict")
    out = {k: _plain(v) for k, v in _HEADER_FIELD.findall(head)}
    if m := _LANG.search(head):
        out["lang"] = m.group(1).lower()
    return out


def _plain(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _same(a: str, b: str) -> bool:
    return unicodedata.normalize("NFC", " ".join(a.split())) == unicodedata.normalize("NFC", " ".join(b.split()))


def document(text: Text, archive: Archive) -> Document:
    """The member as a Document, after checking it is the forskrift the sources file names, in its language."""
    member = member_name(text.id)
    got = archive.members.get(member)
    if got is None:
        raise LovdataError(f"{member} was not read", "not_available")
    if isinstance(got, SourceError):
        raise got
    try:
        head = header(got)
    except UnicodeDecodeError as exc:
        raise LovdataError(f"{member} is not UTF-8", "unreadable") from exc
    if head.get("legacyID") != text.id:
        raise LovdataError(f"{member} is {head.get('legacyID', 'unidentified')[:40]}, not {text.id}",
                           "identifier_mismatch")
    if not _same(head.get("title", ""), text.title):
        raise LovdataError(f"{text.id}'s title is not the one the sources file names", "title_mismatch")
    if head.get("lang") not in _LANGUAGES[text.language]:
        raise LovdataError(f"{text.id} is marked lang={head.get('lang')!r}, not {text.language}",
                           "language_mismatch")
    return Document(text.id, text.language, text.title, f"{archive.url}#{member}", member, got,
                    hashlib.sha256(got).hexdigest(), head.get("lastChangeInForce"))


def title(doc: Document, publisher: str) -> str:
    when = f"last change in force {doc.last_change_in_force}" if doc.last_change_in_force else "no change in force"
    return f"{doc.id} {doc.title} · {publisher} consolidation, not official ({when})"


class NationalStore(Protocol):
    """What `run` needs of the store (PgSourceStore.save_national)."""

    def save_national(self, doc: Document, meta: Meta, retrieved_at: datetime) -> Stored: ...


def run(channels: Iterable[Channel], client: PoliteClient, store: NationalStore | None, *,
        only: set[str] | None = None, languages: set[str] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> list[Result]:
    """Every listed forskrift of every Lovdata channel: `stored`, `unchanged`, `fetched` (dry run, `store` None),
    `paused` (the channel is paused in the sources file; nothing is requested) or `failed` with a reason, which
    also goes to Sentry. A failed download fails every text of the channel and stores nothing."""
    results: list[Result] = []
    for channel in channels:
        texts = [t for t in channel.texts if (only is None or t.id in only)
                 and (languages is None or t.language in languages)]
        if not texts:
            continue
        if channel.paused:
            for t in texts:
                log.warning("source paused", extra=kv(act=t.id, language=t.language, publisher=channel.publisher))
                results.append(Result(t.id, t.language, "paused", reason="paused", note=channel.paused[:300],
                                      publisher=channel.publisher))
            continue
        try:
            archive = download(client, channel, [member_name(t.id) for t in texts])
        except Exception as exc:  # noqa: BLE001  every text of the channel fails visibly; nothing is stored
            results.extend(_failed(t.id, t.language, exc, publisher=channel.publisher) for t in texts)
            continue
        for t in texts:
            try:
                doc = document(t, archive)
                if store is None:
                    results.append(_result(t, "fetched", channel, archive, doc))
                    continue
                meta = Meta(title=title(doc, channel.publisher), licence=channel.licence,
                            publisher=channel.publisher, notice=channel.notice)
                status, source_id = store.save_national(doc, meta, now())
            except Exception as exc:  # noqa: BLE001
                results.append(_failed(t.id, t.language, exc, publisher=channel.publisher,
                                       archive_sha256=archive.sha256, archive_last_modified=archive.last_modified))
                continue
            log.info("source " + status, extra=kv(act=t.id, language=t.language, sha256=doc.sha256,
                                                   source_id=source_id, publisher=channel.publisher))
            results.append(_result(t, status, channel, archive, doc, source_id))
    return results


def _result(t: Text, status: Literal["stored", "unchanged", "fetched"], channel: Channel, archive: Archive,
            doc: Document, source_id: str | None = None) -> Result:
    return Result(t.id, t.language, status, consolidated_on=doc.last_change_in_force, sha256=doc.sha256, url=doc.url,
                  source_id=source_id, publisher=channel.publisher, archive_sha256=archive.sha256,
                  archive_last_modified=archive.last_modified)
