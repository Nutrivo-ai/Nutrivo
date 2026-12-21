"""Writes the synthetic legislation.gov.uk recordings in this directory (T-1135). Run from worker/:

    uv run python tests/recordings/legislation/build.py

Why synthetic: on 21 Dec 2026 legislation.gov.uk answered every content URL from the Claude Code cloud container with
an AWS WAF challenge (HTTP 202, x-amzn-waf-action: challenge), so nothing could be recorded live (README.md). Each
body follows the documented CLML and Atom shapes. It carries only what the fetcher reads (identifier, language,
dct:valid, RestrictExtent) and placeholder text. It holds no words of any act. robots.txt is the real file, read with
the D-48 User-Agent on 21 Dec 2026. The dates are those docs/14 records. The exchanges go through the real
RecordingTransport, so the files are what `nutrivo sources fetch --record` writes."""
from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

from nutrivo_worker.sources.http import RecordingTransport, Response

HERE = Path(__file__).parent
BASE = "https://www.legislation.gov.uk"
TODAY = "2026-12-21"

ROBOTS = (HERE / "robots.txt").read_bytes()


def clml(doc_id: str, valid: str | None, extent: str | None, language: str = "en") -> bytes:
    valid_el = f"\n    <dct:valid>{valid}</dct:valid>" if valid else ""
    extent_attr = f' RestrictExtent="{extent}"' if extent else ""
    ident = f"http://www.legislation.gov.uk/{doc_id}" + (f"/{valid}" if valid else "")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC test recording (T-1135): placeholder text only, not legislation. -->
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
    xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
    xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dct="http://purl.org/dc/terms/"
    DocumentURI="http://www.legislation.gov.uk/{doc_id}"{extent_attr}>
  <ukm:Metadata>
    <dc:identifier>{ident}</dc:identifier>
    <dc:title>Synthetic placeholder for {doc_id}</dc:title>
    <dc:language>{language}</dc:language>{valid_el}
  </ukm:Metadata>
  <Primary><Body><P><Text>[synthetic placeholder: no legislative text]</Text></P></Body></Primary>
</Legislation>
""".encode()


def feed(entries: list[tuple[str, str, str]]) -> bytes:
    items = "".join(f"""
  <entry>
    <id>http://www.legislation.gov.uk/id/{doc_id}</id>
    <title>{title}</title>
    <updated>{updated}</updated>
    <link rel="self" href="http://www.legislation.gov.uk/{doc_id}"/>
  </entry>""" for doc_id, title, updated in entries)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC test recording (T-1135) -->
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>{BASE}/uksi/data.feed</id>
  <title>Synthetic feed</title>
  <updated>2026-12-21T00:00:00Z</updated>{items}
</feed>
""".encode()


XML = {"content-type": "application/xml"}
ATOM = {"content-type": "application/atom+xml"}
EXCHANGES: dict[str, tuple[int, Mapping[str, str], bytes]] = {
    f"{BASE}/robots.txt": (200, {"content-type": "text/plain"}, ROBOTS),
    # eur/2009/767: in force on the run date is the version valid from 2025-11-13 (docs/14), extent as metadata says
    f"{BASE}/eur/2009/767/{TODAY}/data.xml": (200, XML, clml("eur/2009/767", "2025-11-13", "E+W+S+N.I.")),
    f"{BASE}/eur/2009/767/2025-11-13/data.xml": (200, XML, clml("eur/2009/767", "2025-11-13", "E+W+S+N.I.")),
    # uksi/2006/659: metadata extent E+W+S+N.I. although its reg 1(3) says it does not extend to NI (docs/14 q 2)
    f"{BASE}/uksi/2006/659/{TODAY}/data.xml": (200, XML, clml("uksi/2006/659", "2022-12-31", "E+W+S+N.I.")),
    f"{BASE}/uksi/2006/659/2022-12-31/data.xml": (200, XML, clml("uksi/2006/659", "2022-12-31", "E+W+S+N.I.")),
    # the Withdrawal Agreement attachment: as published, no version date
    f"{BASE}/eut/withdrawal-agreement/attachment/1/data.xml":
        (200, XML, clml("eut/withdrawal-agreement/attachment/1", None, None)),
    f"{BASE}/uksi/data.feed?title=Feed": (200, ATOM, feed([
        ("uksi/2015/255", "Synthetic entry for a followed text", "2026-12-15T09:00:00Z"),
        ("uksi/2026/9999", "Synthetic entry for a new instrument", "2026-12-18T09:00:00Z"),
        ("uksi/2020/9998", "Synthetic entry updated before the window", "2026-01-05T09:00:00Z"),
    ])),
}


class Synthetic:
    def send(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None) -> Response:
        status, hdrs, payload = EXCHANGES[url]
        return Response(status, dict(hdrs), payload, url)


def main() -> int:
    for old in [*HERE.glob("*.json"), *HERE.glob("*.body.gz")]:
        old.unlink()
    rec = RecordingTransport(Synthetic(), HERE)
    for url in EXCHANGES:
        accept = {} if url.endswith("robots.txt") else (
            {"Accept": "application/atom+xml"} if "data.feed" in url else {"Accept": "application/xml"})
        rec.send("GET", url, {"User-Agent": "build", **accept})
    print(f"wrote {len(EXCHANGES)} recordings to {HERE}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
