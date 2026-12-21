# Recorded Lovdata public data responses (T-1129)

Fetched from `api.lovdata.no/v1/publicData` on 21 Dec 2026, the channel docs/14 records. Two requests in all; the
tests never reach the network. Never edit a body by hand: `body_sha256` in each `<key>.json` must match the gzipped
body, and the replay refuses a mismatch.

- `GET /v1/publicData/list` (`Accept: application/json`): the response body exactly as served, six sets.
- `GET /v1/publicData/get/gjeldende-sentrale-forskrifter.tar.bz2` (`Accept: application/x-bzip2`): **repacked, not
  the served bytes.** The served set is 21,827,714 bytes (sha256
  `5d554d7cb12cc8e5cf105c1410a7c1fb640a4c7910d6951de26a944fbfa7471a`, 5,311 members), too large to keep in the
  repository. The recording is a tar.bz2 of the `sf/` directory entry and six of its members, each with its tar
  header and bytes exactly as served:

  | Member | sha256 of the member, as served |
  |---|---|
  | `sf/sf-20110402-0360.xml` (FOR-2011-04-02-360) | `43bd57318a3fcb4e5ae7c4b893a8509550d445c22dd0181c2d21ce1173dbf76f` |
  | `sf/sf-20050412-0319.xml` (FOR-2005-04-12-319) | `c32a6738fb63aadfeb2ac10bc1737c3a0bb7b98eeb867e815706e233d1349ffb` |
  | `sf/sf-20021107-1290.xml` (FOR-2002-11-07-1290) | `674244ff4a35bda386723ec8b4a0b0c10d84bf6d96294482dcaed6c5f9717055` |
  | `sf/sf-20100114-0039.xml` (FOR-2010-01-14-39) | `703403492b8592f28543e22419a77d1bac85ab453c153db277eee1edeb3bf5f1` |
  | `sf/sf-20210616-2130.xml` (FOR-2021-06-16-2130) | `e4e5bde01b03dd69cb267aa379c8d8347ba3bb8a784f3ab91bb285d1be78ca9e` |
  | `sf/sf-19051115-0002.xml` (unrelated, to show other members are skipped) | `28959fb158ae02e370eec7a7cb9943ff1fade4d0170e8204d3daf859ab331770` |

  The fetcher stores members, never the archive, so what a test stores is what a live run stores for the same night.

Contains data under the Norwegian licence for Open Government data (NLOD) 2.0 distributed by Stiftelsen Lovdata
(https://data.norge.no/nlod/en/2.0; source: https://api.lovdata.no/v1/publicData/get/gjeldende-sentrale-forskrifter.tar.bz2).

To re-record, fetch both URLs and repack the members listed above the same way. A plain `--record` would write the
whole 22 MB set.
