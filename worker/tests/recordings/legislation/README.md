# legislation.gov.uk recordings (T-1135): synthetic

These recordings are **synthetic**. On 21 Dec 2026 legislation.gov.uk answered every content URL (`data.xml`,
`data.feed`, `/contents`) from the Claude Code cloud container with an AWS WAF challenge (HTTP 202,
`x-amzn-waf-action: challenge`). The fetcher fails that as `source_blocked` and never works around it, so nothing
could be recorded live.

- `robots.txt` is the real file, read on 21 Dec 2026 with the D-48 User-Agent.
- Each `data.xml` body follows the documented CLML shape and carries only what the fetcher reads: the
  `Legislation` root and its `RestrictExtent`, `ukm:Metadata` with `dc:identifier`, `dc:language` and `dct:valid`.
  The rest is placeholder text and holds no words of any act. The version dates are those docs/14 records.
- The feed is a small Atom document with synthetic entries.

`build.py` writes them through the real `RecordingTransport`, so the files match what
`nutrivo sources fetch --record DIR` writes. Nothing here may be extracted from: these bodies are never stored
outside a test.

Once a run from GitHub Actions gets past the WAF, re-record with
`scripts/env/run.sh dev -- uv run nutrivo sources fetch --national eur/2009/767 --dry-run --record DIR` and compare
the real CLML with these shapes. The fetcher fails closed (`not_clml`, `identifier_mismatch`, `language_mismatch`,
`no_valid_date`) if the real shape differs.
