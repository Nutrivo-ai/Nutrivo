# Recorded GB Register of Feed Additives response (T-1136)

The real answer of the FSA's public API (`https://data.food.gov.uk/regulated-products`), written by
`nutrivo sources import gb-additives --dry-run --record tests/recordings/gb_register` on 2 Jan 2027: every authorisation
entry (1,633). Contains public sector information licensed under the Open Government Licence v3.0
(https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Source: Register of regulated Food and
Feed Products for Great Britain, Food Standards Agency and Food Standards Scotland.

Never edit the body by hand: `body_sha256` must match it, and the replay refuses a mismatch. To re-record, run the
command above (it writes nothing else).
