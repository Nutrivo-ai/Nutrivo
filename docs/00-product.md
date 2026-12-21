# 00 · Product

**Nutrivo** checks a pet-food label against encoded feed law and answers, for each market and each printed language
panel: what is compliant, what needs action, and what was not assessed and why. Every result names its rule, its
citation and its provenance. Where no rule is held, the product says so instead of guessing.

**Buyers.** Pet-food brands and manufacturers, co-packers and private-label owners; later, consultants managing
several client workspaces (the Partner tier). Buyers work in English, German, French or Spanish (D-43); checking happens in the printed language.

**What the designs promise, and the backend must keep** (Handoff §01 and §03):
results per language panel; findings pinned to the artwork with measured character heights; registration modelled
apart from label compliance (the Texas case); every Not assessed linking to a published coverage gap; alerts that
name the affected recipes; a plan picker that knows the workspace; an audit log that marks external work; public
verification that outlives the subscription.

## The MVP

The MVP Tracker's Alpha: *a trustworthy EU single-label checker people can log into and use.*
Of the 71 workflows in the register: **53 are built, 7 are run by people with scripts and 11 come after launch.** K06 (D-50) adds a 72nd, run by staff with scripts.
The full table is in `docs/workflows/README.md`.

| Area | At launch |
|---|---|
| Markets | Two regions, each priced as one (D-43): EU + NO + CH (Sweden, Denmark, Finland and Germany first (D-01), then Norway and Switzerland) and UK (nodes UK-GB and UK-NI). A node is sold only once encoded. USA comes in 2.0 and APAC in 3.0. |
| Content | EU primary law (EUR-Lex) and the EU Register of Feed Additives, plus the official primary law of UK-GB, UK-NI, NO and CH (D-43). FEDIAF and AAFCO material is not ingested (D-10). |
| Interface | English, German, French and Spanish (D-43). Label panels are checked in en, sv, da, fi, de, nb, fr and it. |
| Artwork | Vector print PDFs. Photos and flattened images are accepted, but every check on them is withheld as rasterised, text checks as well as geometry, with a request for the print PDF; no OCR (D-15). |
| Checks | Mandatory particulars, composition and additives, prescribed wording, language, net-quantity figure height, registration state, general claims judgement (model, with abstention). |
| Documents | Pinned PDF reports, share links, public verification. Signed certificates come after launch (database ready). |
| Billing | Free (one recipe, D-34), Starter, Basic, Standard, Advanced through Stripe, with VAT by place of supply. |

## After launch
**The assistant (D-44), a beta for paying pilots after G9:** a second client of the same actions as the UI. It runs
checks, uploads and lookups under the member's own role and explains results, but never judges: every state it shows
is a finding with its rule, and no rule means Not assessed. Writes happen only when a person confirms a proposed
action. GA in 1.5 (docs/11 M12, docs/25).

Signed certificates and signing grants (A08, I03) · search and saved views (F02) · user-started bulk re-check (F03) ·
SSO (A09) · Partner tier (N01, N03) · US and APAC regions · GBP and USD catalogues · OCR for raster artwork (revisited
for 1.5, D-15 and D-44).
