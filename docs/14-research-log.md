# 14 · Research log

## Verified on 8 Oct 2026
| Fact | Source |
|---|---|
| Edge Functions: 256 MB memory, 2 s CPU per request, wall clock 150 s (Free) / 400 s (paid), idle timeout 150 s, so PDF work cannot run there | Supabase docs source, apps/docs/content/guides/functions/limits.mdx (github.com/supabase/supabase) |
| Regions include eu-central-1 Frankfurt, eu-north-1 Stockholm, eu-west-1 Ireland, eu-west-3 Paris, eu-central-2 Zurich, eu-west-2 London | packages/shared-data/regions.ts |
| Pro from $25/month (100k MAU, 8 GB disk, 250 GB egress, 100 GB storage included); Team from $599/month | packages/shared-data/plans.ts |
| SAML 2.0 SSO on Pro and above | guides/auth/enterprise-sso/auth-sso-saml.mdx |
| MFA with TOTP or phone; the JWT carries `aal` (aal1 / aal2) for database rules | guides/auth/auth-mfa.mdx |
| Queues are built on pgmq: guaranteed delivery, exactly once within a visibility window, RLS-controlled | guides/queues.mdx |
| PyMuPDF 1.28.2: AGPL-3.0 or Artifex commercial · pypdfium2 5.14.0: BSD-3 / Apache-2.0 · fontTools 4.66.1: MIT · pdfplumber 0.11.10: MIT · WeasyPrint 70.0: BSD · ReportLab 5.0.1: BSD · lingua 2.2.0: Apache-2.0, Python 3.12+ · anthropic 1.12.1: MIT · pgmq 1.1.4: Apache-2.0 · psycopg 3.3.6: LGPL-3.0 · stripe 16.0.0: MIT · langfuse 4.17.0: MIT | PyPI |
| next 16.4.0 (Node 20.9+) · @supabase/supabase-js 2.117.3 (Node 22+) · @supabase/ssr 0.12.7 · supabase CLI 2.120.0 · @anthropic-ai/claude-code 2.1.295 (Node 22+) · tailwindcss 4.3.3 · @playwright/test 1.64.0 · stripe 23.0.0 | npm registry |
| Claude Code: CLAUDE.md and path-scoped `.claude/rules`; skills; subagents with tools frontmatter; Stop hooks block with exit code 2 and the turn ends after 8 consecutive blocks; `Edit(path)` and `Read(path)` permission rules; native installer `curl -fsSL https://claude.ai/install.sh \| bash` | CHANGELOG.md, github.com/anthropics/claude-code |
| cloud.langfuse.com is Langfuse's EU region | Langfuse README |
| The migrations apply on PostgreSQL 16; 44 gate tests pass; removing two guards fails exactly the matching tests | Own run |
| Synthetic fixtures behave as labelled; pypdfium2 measures the clean label's net-quantity digits at 6.09–6.20 mm against 6.2 mm | Own run (pdfplumber, pypdfium2) |

## Found in the design files
- The Backend Action Register's text says seven GATE rows; its data tags thirteen. All thirteen are gates (D-08).
- BE-43 (the Compliance Worker) is deliberately after launch, after coverage (D-09).
- The Priced Ladder's Free row is stale; the three-label allowance supersedes it (Handoff §06).
- Standard with two regions is €698; a third region exists only on Advanced at €999; Basic €249; caps €374 / €749.
- The DPA draft names "Supabase on AWS Ireland"; D-02 moves hosting to Frankfurt, so the DPA must change.
- Legal 2.0 (founder, 1 Dec 2026): the draft 1.0 legal pages are replaced by published, uncounselled version 2.0 texts
  (Terms, DPA, Privacy, Sub-processors, Cookies, Company information), hosted in Frankfurt; docs/20 "Legal 2.0".
- The Handoff says it "supersedes the earlier Claude Code handoff": this repository supersedes both.
- Company details for Stripe and legal pages (founder, 30 Nov 2026; `apps/web/src/lib/public/company.ts`): Sunny Ventures
  AB, trading as Nutrivo.ai, c/o Karlbergsvägen 48, 113 37 Stockholm, Sweden; organisation number 559429-7151; registered
  office Stockholm; legal representative Alexander Baumann; VAT SE559429715101; privacy and legal contact
  privacy@nutrivo.ai. No phone number is published. The full provider information is at /about#company, linked from
  every public footer.

## Verified on 21 Oct 2026 (milestone 0, T-011)
Web search and the primary pages below, read on 21 Oct 2026. "Unconfirmed" means the page did not show the fact; nothing
here is filled in from memory. Prices are list prices excluding VAT.

### 1. AWS Bedrock (Claude models, prices, data handling)
| Finding | Source |
|---|---|
| Sonnet 5.5, Opus 5.5 and Haiku 4.5 are **not** offered in-Region in eu-central-1; from Frankfurt they run only through the EU geo profile (`eu.anthropic.claude-sonnet-5-5`, `eu.anthropic.claude-opus-5-5`, `eu.anthropic.claude-haiku-4-5-20251001-v1:0`) or the global profile (`global.…`) | docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-sonnet-5-5.html, …-opus-5-5.html, …-haiku-4-5.html |
| From eu-central-1 the EU profile routes to eu-central-1, eu-north-1, eu-south-1, eu-south-2, eu-west-1 and eu-west-3; AWS says to confirm with GetInferenceProfile. Geo and global profiles "don't provide single-Region data residency" | docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html |
| Opus 5.5 is in-Region only in eu-west-2 (London) among European Regions | model card above |
| Haiku 4.5's card gives EOL "no sooner than" 16 Oct 2026 (status still Active). Haiku 5.5 is available from Frankfurt through the EU and global profiles | model-card-anthropic-claude-haiku-4-5.html; docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html |
| Fable 5 and 5.1 require the `aws_review` retention mode (stored up to 30 days, possible human review), so they cannot run with retention `none` | model-cards.html |
| Bedrock data handling: model providers have no access to prompts, completions or logs. A per-Region retention setting `none` means no request or response data is written to durable storage by AWS or shared with the provider; it is set through the API per Region (no console option). With cross-Region inference, retained data stays in the Region that processed it | docs.aws.amazon.com/bedrock/latest/userguide/data-protection.html, …/data-retention.html |
| Bedrock per-token prices: **unconfirmed** (the AWS pricing page did not render its Anthropic tables). Anthropic states Bedrock regional and multi-region endpoints carry a 10% premium over global endpoints for Haiku 4.5, Opus 4.5 and all later models | aws.amazon.com/bedrock/pricing; platform.claude.com/docs/en/about-claude/pricing |
| Anthropic list prices per million tokens (input / output): Sonnet 5.5 $2 / $10; Opus 5.5 $4 / $20; Haiku 4.5 $1 / $5; Haiku 5.5 $0.10 / $0.50 (prompts up to 100k tokens; $0.50 / $2.50 above). Batch is half price | platform.claude.com/docs/en/about-claude/pricing |
| An explicit "not used for training" sentence on a Bedrock page: **unconfirmed** | — |

### 2. Anthropic API (fallback route)
| Finding | Source |
|---|---|
| Zero data retention is arranged per organisation through Anthropic sales, not self-serve; the Batch and Files APIs are not covered. Without ZDR, API data is deleted within 30 days and is not used for training without express permission | platform.claude.com/docs/en/manage-claude/api-and-data-retention; privacy.claude.com/en/articles/7996866 |
| No EU data residency: `inference_geo` accepts only `global` or `us` (`us` at 1.1×) and is rejected with a 400 on Haiku 4.5; workspace geo (storage at rest) is `us` only and cannot be changed after creation | platform.claude.com/docs/en/manage-claude/data-residency |

### 3. Prices
| Service | Finding | Source |
|---|---|---|
| Supabase | Pro from $25/month including $10 of compute credit (one Micro). Compute per month: Micro ~$10, Small ~$15, Medium ~$60, Large ~$110, XL ~$210, 2XL ~$410, 4XL ~$960, billed hourly. PITR: 7 days ~$100, 14 days ~$200, 28 days ~$400 per month, outside the spend cap | supabase.com/pricing; supabase.com/docs/guides/platform/compute-and-disk; …/manage-your-usage/point-in-time-recovery |
| Vercel Pro | $20/month platform fee with $20 included credit; developer seat $20/month; 10M edge requests and 1 TB fast data transfer included (then from $0.15/GB); function invocations from $0.60 per million | vercel.com/pricing |
| Render | Instance prices per month: Starter $7, Standard $25, Pro $85, Pro Plus $175, Pro Max $225, Pro Ultra $450. That background workers use this table and that Frankfurt costs the same: **unconfirmed** (no regional pricing stated) | render.com/pricing; render.com/docs/regions |
| AWS SES | $0.10 per 1,000 emails plus $0.12 per GB of attachments; the eu-central-1 rate specifically: **unconfirmed** | aws.amazon.com/ses/pricing |
| Stripe (Sweden) | Billing 0.7% of billing volume (pay as you go). Tax Basic 0.5% per transaction (no-code) or SEK 5.00 per transaction via API (10 calculations included, then SEK 0.50); Tax Complete from SEK 960/month. EEA cards 1.5% + SEK 1.80 (premium 2.8% + SEK 1.80). Which Tax tier applies through Billing: **unconfirmed** | stripe.com/se/pricing |
| Sentry | Team $29/month ($26 annual); Business $89/month ($80 annual); both include 50k errors, 5M spans, 50 replays | sentry.io/pricing |
| PostHog | Free monthly: 1M analytics events, 5k recordings, 1M flag requests, 100k exceptions, 100k AI events. Usage prices above that: **unconfirmed** | posthog.com/pricing |
| Langfuse Cloud | Hobby free (50k units, 30 days, 2 users); Core $29/month (100k units, $8 per extra 100k, 90 days); Pro $199/month (3 years); Teams add-on $300/month | langfuse.com/pricing |

### 4. Data regions
| Finding | Source |
|---|---|
| Sentry EU region is Frankfurt (`de.sentry.io`); the region is chosen when the organisation is created and cannot be changed | docs.sentry.io/organization/data-storage-location |
| PostHog EU: app `https://eu.posthog.com`, ingestion `https://eu.i.posthog.com`, hosted in Frankfurt | posthog.com/docs/libraries/js; posthog.com/pricing |
| Vercel `fra1` (Frankfurt) exists; new projects default to `iad1`, so the region must be set in `vercel.json` or project settings; Pro allows several function regions; automatic failover regions are Enterprise only | vercel.com/docs/regions; vercel.com/docs/functions/configuring-functions/region |
| Render offers Frankfurt, Germany | render.com/docs/regions |
| Langfuse EU (`cloud.langfuse.com`) runs in AWS eu-west-1 (Ireland), not Frankfurt | langfuse.com/security/data-regions |

### 5. Hosted Supabase
| Finding | Source |
|---|---|
| Queues (pgmq): enabled under Integrations → Queues; needs Postgres 15.6.1.143 or later. Not exposed through the Data API unless "Expose Queues via PostgREST" is switched on, which creates `pgmq_public` and grants `authenticated` full queue access by default. No plan restriction stated (Pro restriction: **unconfirmed**, none found) | supabase.com/docs/guides/queues/quickstart; …/database/extensions/pgmq |
| pg_cron: enabled under Integrations → Cron or `create extension pg_cron with schema pg_catalog`; recommended at most 8 concurrent jobs, each under 10 minutes. No plan restriction stated | supabase.com/docs/guides/cron/install; supabase.com/docs/guides/cron |
| Custom schemas: add `app` and `ref` under API settings → Exposed schemas, then grant. The guide's sample grants `ALL` to anon and authenticated; the securing-your-API guide says grant only what each role needs and allows switching off automatic exposure of new tables. Revoking EXECUTE from PUBLIC also needs explicit grants for helpers that RLS policies call | supabase.com/docs/guides/api/using-custom-schemas; supabase.com/docs/guides/api/securing-your-api |

### 6. Legal sources (content/sources.yaml)
EUR-Lex returned a bot challenge to every automated request, so identifiers, titles and consolidated versions come
from the Publications Office (the EUR-Lex back end): its SPARQL endpoint publications.europa.eu/webapi/rdf/sparql and
the consolidated texts at publications.europa.eu/resource/celex/{id}. Reader links:
eur-lex.europa.eu/legal-content/EN/ALL/?uri=CELEX:{celex}. A cross-check on the EUR-Lex pages themselves is still to do.

T-201 (23 Oct 2026, own run of `nutrivo sources fetch --dry-run`) confirms every row below except 31980L0181 and fetched
all 40 texts. The 31980L0181 row (D-46, 15 Dec 2026) is confirmed from the CELLAR record only; its texts follow with
the next `nutrivo sources fetch`.
The run covered 8 acts × EN, SV, DA, FI and DE, and each text passed the language check. The challenge is AWS WAF:
HTTP 202 with an empty body and `x-amzn-waf-action: challenge`. The fetcher fails it as `source_blocked` and does not
try to pass it. CELLAR needs no key. The text is negotiated with `Accept: application/xhtml+xml` and an ISO 639-2
`Accept-Language` (eng, swe, dan, fin, deu), and the request is redirected (303, on plain http) to the language
manifestation. A version that does not exist answers 404. Recorded responses: worker/tests/recordings/eurlex.

| CELEX | Exists, title matches | Latest consolidated version |
|---|---|---|
| 32009R0767 | Yes (amended by 568/2010, 939/2010, 2017/2279, 2018/1903) | 02009R0767-20181226 |
| 32017R2279 | Yes (amending act, OJ L 328, 12.12.2017) | none (amending act) |
| 32003R1831 | Yes; official wording "additives for use in animal nutrition" | 02003R1831-20210327 |
| 32013R0068 | Yes; amended by 2017/1017, 2019/145, 2020/764 and 2022/1104 (32022R1104 confirmed) | 02013R0068-20220724 |
| 32002L0032 | Yes | 02002L0032-20191128 |
| 31976L0211 | Yes; official wording "certain prepackaged products" | 01976L0211-20190726 |
| 32020R0354 | Yes (amended by 2024/2899 and 2025/639) | 02020R0354-20250422 |
| 32005R0183 | Yes | 02005R0183-20220128 |
| 31980L0181 | Yes; "Council Directive 80/181/EEC of 20 December 1979 on the approximation of the laws of the Member States relating to units of measurement and on the repeal of Directive 71/354/EEC" (CELLAR SPARQL, 15 Dec 2026, D-46); the act's own CELEX holds no XHTML manifestation, so its consolidated text is fetched | 01980L0181-20200613 |

EU Register of Feed Additives: since 5 April 2023 the PDF register has been replaced by an online database in the
Food and Feed Information Portal (ec.europa.eu/food/food-feed-portal/screen/feed-additives/search, with a "latest
updates" page). There are no numbered editions any more. Source: food.ec.europa.eu/food-safety/animal-feed/feed-additives_en

T-202 (23 Oct 2026, read from the portal itself): **no bulk download, export button or documented API.** The portal
is an Angular application; its `assets/env-json-config.json` names its back end, `ec.europa.eu/food/food-feed-portal/
backend/api`, and its feed-additives screen reads three JSON answers from it, which need no key and meet no bot
challenge:
- `policy-items?foodDomain=fed&authorisationType=fed_auth`: every register entry in one answer (2,026, about 20 MB, all
  `PUBLISHED`): identification number, name, subclass, functional-group code, and per authorisation the species,
  holder, entry, authorisation, expiry and deletion dates and the linked legislation (by id and link type). The detail
  page reads from the same list.
- `food_legislations?domain_code=fed`: 1,028 acts with title, OJ reference and EUR-Lex link; every legislation id the
  entries cite resolves (2,966 of 2,966).
- `feed-refdata/en`: functional-group and link-type labels (Primary, Amended by, Withdrawn by, Repealed by,
  Authorisation denied, ...).

Maximum contents and conditions are not in it (they are in each authorising act). Identification numbers are not
unique: 164 numbers are on more than one entry (different holders, preparations or species), and 473 entries have
none (`.` or empty). Reuse: Commission Decision 2011/833/EU, CC BY 4.0 (commission.europa.eu/legal-notice_en).
`nutrivo sources import additives` stores the three answers byte for byte (docs/12).

### 7. References in content/candidates/eu-core.yaml
Checked only whether each cited provision covers the named subject, against 02009R0767-20181226 and
01976L0211-20190726. No values or wording are recorded here; the candidates file is unchanged (content lane).
| Target | Finding |
|---|---|
| EU.767.TYPE_OF_FEED | Type of feed is Art. 15(a), not Art. 17 (re-read in the consolidated text) |
| EU.767.OPERATOR, BATCH, NET_QUANTITY | Confirmed: Art. 15(b), 15(d), 15(e) |
| EU.767.ESTABLISHMENT_NUMBER | Art. 15(c) covers the establishment approval number "if available" (with Reg. 183/2005 Art. 10); "registration number" is not used there. Art. 17(1)(c) adds the producer's number where the producer is not the labeller. Two rule keys since 28 Dec 2026 (#737): EU.767.ESTABLISHMENT_APPROVAL_NUMBER and EU.767.PRODUCER_IDENTIFICATION |
| EU.767.ADDITIVES_DECLARATION | Art. 15(f) refers to Chapter I of Annex VI or VII "as applicable"; Annex VII covers non-food producing animals (not only pet food); Ch. I is largely as amended by 2017/2279 and 2018/1903 |
| EU.767.MOISTURE | Art. 15(g) refers to point 6 of Annex I only; Annex II is not cited for moisture (re-read in the consolidated text) |
| EU.767.SPECIES_AND_USE, COMPOSITION, MINIMUM_STORAGE_LIFE | Confirmed: Art. 17(1)(a) and (b), 17(1)(e), 17(1)(d) |
| EU.767.ANALYTICAL_CONSTITUENTS | Annex VII Ch. II (as amended by 2017/2279) is referred to from Art. 17(1)(f) and 22(1), not Art. 15 |
| EU.767.EMPHASIS_PERCENTAGE | Art. 17(2)(a), not 17(1) |
| EU.767.PET_FOOD_CONTACT | Confirmed Art. 19; it allows a free telephone number or other appropriate means of communication |
| EU.767.LANGUAGE | Confirmed Art. 14(1) |
| EU.767.CLAIMS_GENERAL | Confirmed: Art. 11(1) and Art. 13(3)(a) (with exceptions in the text) |
| EU.76-211.FIGURE_HEIGHT | The provision is Annex I point 3.1 (as amended). Art. 1 limits the Directive to prepackages in constant nominal quantities within set ranges, and Art. 3 ties compliance to the EEC sign: it is not a general rule for every prepackage |

### 8. Event dates
| Event | Finding | Source |
|---|---|---|
| Breakit | No single main event; Breakit runs themed one-day events. October's is the AI x SaaS Summit, 22 Oct 2026 at SPACE, Stockholm (tomorrow). Still ahead: Funding Day Göteborg 3 Nov 2026; Fintech Day 26 Nov 2026 (Epicenter) | event.breakit.se/ai-saas-summit-2026; event.breakit.se/funding-day-goteborg-2026; event.breakit.se/fintech-day-2026 |
| Slush 2026 | 18–19 Nov 2026, Helsinki (venue not named on slush.org) | slush.org |
| TechArena 2027 | 3–4 Feb 2027, Strawberry Arena, Stockholm | techarena.se/events/techarena-2027 |

### 9. EU AI Act (not legal advice; counsel must confirm)
| Finding | Source |
|---|---|
| Annex III's eight high-risk areas: biometrics; critical infrastructure; education; employment; access to essential private and public services; law enforcement; migration, asylum and border control; administration of justice and democratic processes. None names product-label or feed-compliance checking. Annex I (product-safety legislation) was not checked | ai-act-service-desk.ec.europa.eu/en/ai-act/annex-3 |
| After the AI Act omnibus amendment (in force 27 July 2026) Annex III high-risk obligations apply from 2 Dec 2027 and Annex I ones from 2 Aug 2028 | digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai |
| Counsel's confirmation: **still open** | — |

### 10. Particulars that print no term (T-214, 30 Nov 2026)
Read from the consolidated English text `02009R0767-20181226` fetched from CELLAR with `sources.eurlex.fetch`
(sha256 `da76a11a…7eb45567`). Art. 15 quotes wording only in (a), the type of feed, and (f), the heading
‘additives’. (b) "the name or business name and the address of the feed business operator responsible for the
labelling", (c) "if available, the establishment approval number … in accordance with … Article 10 of Regulation (EC)
No 183/2005", (d) "the batch or lot reference number" and (e) "the net quantity expressed in units of mass in the
case of solid products, and in units of mass or volume in the case of liquid products" quote nothing a label must
print. Art. 17(1)(c) adds the producer's name and address or number, pointing to the format in Chapter II of Annex V
to Reg. 183/2005, which is not among the stored sources yet. The K02 term extraction therefore has no target for
these four; how they are detected is a founder decision (the T-214 issue). Only the English text was read here;
each language's own text is read again when any detection is extracted.

## Verified on 7 Dec 2026: sources for UK-GB, UK-NI, NO and CH
Each identifier, title and URL below was fetched from the official publisher on 7 Dec 2026. This records where the
law is published, not what it says; nothing here is a rule. The working notes, with every quote, are in
`content/research/2026-12-07-sources-uk-no-ch.md`. Mappings to the EU acts are the researcher's reading of titles and
headings, to be confirmed in K02; applicability is not decided here. "Valid" is the publisher's latest point-in-time version.

**UK-GB** (legislation.gov.uk; the UK version of EU-origin law, `eur`, kept with UK amendments since 31 Dec 2020)

| sources.yaml act | GB source | Valid |
|---|---|---|
| 767/2009 (+ 2017/2279, folded in) | `eur/2009/767` (and `eur/2017/2279`) | 2025-11-13 |
| 1831/2003 | `eur/2003/1831` | 2025-04-01 |
| 68/2013 | `eur/2013/68` | 2025-11-13 |
| 2020/354 | `eur/2020/354` | 2024-12-20 |
| 183/2005 | `eur/2005/183` | 2025-02-27 |
| Dir 2002/32 | not assimilated (`eudr/2002/32` is the EU text at exit): England SI 2015/255 Part 6, Wales WSI 2016/386 Part 6, Scotland SSI 2010/373 Part 4 | per instrument |
| Dir 76/211 | SI 2006/659, The Weights and Measures (Packaged Goods) Regulations 2006 (reg 1(3): does not extend to NI) | 2022-12-31 |

Per-nation regulations: England SI 2015/255 (Composition, Marketing and Use) and SI 2015/454 (Hygiene, Sampling etc.
and Enforcement); Wales WSI 2016/386 and 2016/387 (English and Welsh); Scotland SSI 2010/373 (The Animal Feed
(Scotland) Regulations 2010) and SSI 2005/608 (Feed (Hygiene and Enforcement)).

**UK-NI** (legislation.gov.uk). The Windsor Framework, Annex 2 ("Provisions of Union law referred to in Article
5(4)"; `eut/withdrawal-agreement/attachment/1`), lists 767/2009, 2002/32, 1831/2003 and 183/2005 under heading 34
"Feed – products and hygiene" and 76/211 under heading 13; s.7A of the EU (Withdrawal) Act 2018 gives it effect.
Which acts apply in NI, and in which version, is for the content task (question 1). NI regulations: SR 2016/4 (Composition, Marketing and Use),
SR 2016/5 (Hygiene, Sampling etc. and Enforcement), SR 2011/331 (Packaged Goods). 68/2013, 2017/2279 and 2020/354 are
not named in the Annex as published there.

**NO** (Lovdata; each forskrift makes the EU act apply under the EEA Agreement, with the Norwegian text inside it)

| sources.yaml act | Forskrift | Last change in force |
|---|---|---|
| 767/2009, 2017/2279, 68/2013, 2020/354 | FOR-2011-04-02-360, Forskrift om merking og omsetning av fôrvarer | 2025-03-19 |
| 1831/2003 | FOR-2005-04-12-319, Forskrift om tilsetningsstoffer til bruk i fôrvarer | 2026-10-26 |
| Dir 2002/32 (by the researcher's reading, its § 6 and Vedlegg 1) | FOR-2002-11-07-1290, Forskrift om fôrvarer | 2026-11-12 |
| 183/2005 | FOR-2010-01-14-39, Forskrift om fôrhygiene | 2016-03-14 |
| Dir 76/211 | FOR-2021-06-16-2130, Forskrift om krav til nettoinnhold i ferdigpakninger | 2021-07-01 |

Norwegian (nb) only. Lovdata says its consolidations are not official; Norsk Lovtidend is.

**CH** (Fedlex; Switzerland has its own ordinances, matched to the EU acts by heading, in de, fr and it)

| sources.yaml act | Swiss source | Consolidation in force |
|---|---|---|
| 767/2009, 1831/2003, 2002/32, 183/2005 (by chapter heading, to be confirmed) | SR 916.307, Futtermittel-Verordnung (FMV) | 2025-01-01; next 2027-01-01 published |
| Annex-level detail; references 68/2013, 2002/32, 1831/2003, 2020/354 by OJ citation | SR 916.307.1, Futtermittelbuch-Verordnung (FMBV) | 2026-06-01; next 2027-01-01 published |
| Dir 76/211 | SR 941.204, Mengenangabeverordnung (MeAV), and SR 941.204.1 (MeAV-EJPD) | 2020-01-01; 2025-01-01 |

No separate Swiss act for 68/2013, 2020/354, 2017/2279 or the additive authorisations. The SR consolidations are not
authoritative: the AS publication is (PublG SR 170.512 Art. 15).

**Access and reuse**

| Publisher | Machine access | Point in time | Licence and conditions |
|---|---|---|---|
| legislation.gov.uk | `data.xml` (CLML), `data.akn`, Atom feeds | `/{type}/{year}/{n}/{yyyy-mm-dd}/data.xml` | Open Government Licence v3 (attribution). Fair-use policy: a named, non-anonymous User-Agent; at most 1,500 requests per 5 minutes |
| Lovdata | `api.lovdata.no/v1/publicData` bulk sets, no key | current consolidation only in the free data | NLOD 2.0 (attribution). lovdata.no's robots.txt disallows all crawlers: fetch through the API only. **Corrected 21 Dec 2026 (T-1129):** `lovdata.no/robots.txt` names only search-engine crawlers (googlebot, bingbot and others) with a list of paths; `api.lovdata.no/robots.txt` is `User-agent: *` `Disallow: /`. Lovdata's API page (`api.lovdata.no/om-api-tjenesten/`) publishes the two consolidation sets' download URLs, needs no user or key and says the data may be used freely for all purposes under NLOD 2.0; its FAQ asks users to credit Lovdata and gives no wording, so NLOD 2.0 §5's default applies (`data.norge.no/nlod/no/2.0`). Whether the nightly download is acceptable despite the API host's robots.txt: founders, #533 |
| Fedlex | SPARQL (`fedlex.data.admin.ch/sparqlendpoint`), Akoma Ntoso XML per language | consolidations with applicability dates | Not copyrighted (URG Art. 5), but PublV SR 170.512.1 Art. 49: no change to the text, visual separation from commentary, the notice «Dies ist keine amtliche Veröffentlichung. Massgebend ist allein die Veröffentlichung durch die Bundeskanzlei.», and paid redistribution only "in veredelter Form". `fedlex.data.admin.ch/robots.txt` disallows `/filestore/*`, where every file is stored Asked the Federal Chancellery through its contact form (fedlex.admin.ch/de/contact/form) on 9 Dec 2026 about low-volume filestore downloads and PublV Art. 49 for a paid service; receipt confirmed, reply pending (founder) |

**Open questions** (for the content task and, where marked, the founders or counsel)
1. UK-NI: whether 68/2013, 2017/2279 and 2020/354 apply in NI as amending or implementing acts (Windsor Framework
   Art. 13(3)), and which version of Annex 2 to cite (the 2023 Joint Committee decisions). Counsel: the gate T-1147 (D-48).
2. legislation.gov.uk's extent metadata (`E+W+S+N.I.` on the `eur` items, and on SI 2006/659 despite its reg 1(3))
   must not decide applicability.
3. UK-GB: England, Wales and Scotland have their own enforcement and registration regulations: one UK-GB node, or
   per-nation layers for those domains. Founders. Answered by D-48: one UK-GB node.
4. UK-GB: the GB register of authorised feed additives (FSA, outside legislation.gov.uk) replaces the EU register,
   which does not apply in GB. Researched on 21 Dec 2026 (below, D-48).
5. NO: store Lovdata's (unofficial) consolidations under NLOD 2.0, or also the Norsk Lovtidend announcements; the
   free data has no past versions, so pinning means a nightly snapshot with sha256 and date.
   **Answered 21 Dec 2026 (#533):** both. Lovdata's consolidations are what K01/K02 read (T-1129); the official Norsk Lovtidend avd. I announcements, published under NLOD 2.0 on data.norge.no, are stored as well (T-1153); how a NO finding cites them beside the consolidation is decided later on #533. api.lovdata.no/robots.txt disallows all paths (checked 21 Dec 2026), so the Lovdata channel stays paused until Lovdata (marked@lovdata.no) confirms automated download of the publicData files in writing.
6. NO: whether the Norwegian 767/2009 text inside FOR-2011-04-02-360 includes the 2017/2279 annex changes.
7. CH: whether excerpts next to findings in a paid product meet PublV Art. 49 ("veredelte Form", separation, the
   notice). Counsel.
8. CH: ask the Federal Chancellery whether low-volume automated download from `/filestore/` is acceptable despite
   robots.txt, or which channel is intended. Founders; their answer, and until then whether CH is fetched at all, goes
   into docs/12.
9. CH: FMBV refers to EU acts by OJ citation, so the referenced version is the law in CH (PublG Art. 15); which
   EUR-Lex text to store for CH. Counsel.
10. The fetcher's User-Agent for legislation.gov.uk (the policy recommends contact details): a generic product contact
    such as a role mailbox, never a person's details. Founders.

## Verified on 21 Dec 2026: GB Register of Feed Additives (T-1134, D-48)
The FSA and FSS publish it in the "Register of regulated Food and Feed Products for Great Britain"
(https://data.food.gov.uk/regulated-products; feed section last updated 11 Dec 2026). The page says these "are now the
official public registers", updated when a ministerial decision takes effect, with no fixed cadence. The REST API needs no
key (`/regulated-products/id/feed-additives/authorisation`), serves JSON, CSV, TTL and XLS, pages with `_limit` and
`_offset`, is versioned ("2.1.0") and is licensed OGL v3. 1,633 authorisation entries were fetched; statuses include
Authorised (876) and Revoked (161). Each entry has a GB id (`feedadd-NNNN`) next to the EU identification number (e.g.
`4b1820`), and `jurisdictionDetail` gives dates and source legislation per nation, which differ in 59 entries (e.g. Patent
Blue V for non-food producing animals: transitional measures to 11 June 2027 in England and Wales only, `feedadd-253`,
`feedadd-1646`). The entries checked carry no maximum contents; those sit in the linked authorising acts on
legislation.gov.uk. No rate limit is documented. Per the FSA Business Committee (Sep 2026, para 3.18,
https://www.gov.uk/government/publications/food-standards-agency-business-committee-meeting-september-2026/animal-feed-report-fsa-business-committee),
the FSA assumes GB "will revert to using the EU Register" under the UK–EU SPS Agreement, which applies from 1 Mar 2028
(https://www.gov.uk/government/publications/ukeu-summit-2026-key-documents/uk-eu-summit-2026-explainer-sps-html).
The pet-food category lists sit in each nation's instrument (England SI 2015/255 Sch 3, Wales WSI 2016/386 Sch 1A,
Scotland SSI 2010/373 Sch 3); the first six names match and some definitions are worded differently (K02 compares the
full texts). Question 10 above (the User-Agent) is answered by D-48.

Read again on 2 Jan 2027 for the importer (T-1136): `?_limit=5000` returns all 1,633 entries in one answer, and two calls
gave the same bytes. Statuses: Authorised (869), Authorised - Article 10 (480), Revoked (168), Subject to review (112),
Urgent authorisation (4). 502 entries carry no identification number. No entry has an expiry date. One entry
(`feedadd-1645`) links a "Feed Additive Terms of Authorisation" file, which was not read: a possible source of maximum
contents to check.

Read on 2 Jan 2027 for the GB Catalogue of feed materials (T-1148): `https://www.legislation.gov.uk/eur/2013/68/data.xml`
answered HTTP 503, "We have temporarily taken the site down", with an update promised for Monday at 3pm. The text was not
read, so how its Annex Part C is laid out in CLML is still unknown, and no GB catalogue importer was written.

## Checked on 21 Dec 2026: legislation.gov.uk access for the fetcher (T-1135)
Read with the D-48 User-Agent before the first fetch. `robots.txt`: `User-agent: *`, `Crawl-delay: 5`, and
`Disallow: */data.pdf`, `*/data.docx` and `/defralex` only, so `data.xml` and `data.feed` are allowed. The fair use
policy (`/fair-use-policy`) says, quoted: "we encourage the downloading of data for re-use". It requires a legitimate,
non-anonymous User-Agent ("strongly recommended" with contact details), following robots.txt and its crawl-delay,
"If the crawl-delay setting is not provided, use a conservative crawl rate (e.g. 10 requests per 5-10 seconds)" (the
fetcher's 1 s floor when robots.txt sets none), and "You must not exceed the request rate limit of 1,500 requests in
any 5-minute period". For new or updated content it
points to the New Legislation and Publication Log feeds. No terms page exists (`/terms-and-conditions` is 404).
Reuse is under the site footer's OGL v3. The footer of every page, quoted the same day, ends "This site additionally
contains content derived from EUR-Lex, reused under the terms of the Commission Decision 2011/833/EU on the reuse of
documents from the EU institutions. ... © Crown and database right" (the source of both sentences in the stored
notice). The OGL page gives the default attribution "Contains public sector information licensed under the Open
Government Licence v3.0." From the Claude Code cloud container every content URL
answered with an AWS WAF challenge (HTTP 202, `x-amzn-waf-action: challenge`) while robots.txt and the policy page
served 200. The fetcher treats that as `source_blocked` (docs/12).

## Still to verify
1. Counsel's confirmation that label checking is not a high-risk use (Annex III and Annex I).
2. Bedrock per-token prices for the EU profiles; whether the retention setting `none` applies in every Region the EU
   profile routes to; a Bedrock "not used for training" statement.
3. Render background-worker pricing and any Frankfurt difference; the SES eu-central-1 rate; PostHog usage prices;
   which Stripe Tax tier applies through Billing.
4. The consolidated versions in §6 on the EUR-Lex pages themselves. (The Feed Additives Register's format: done in T-202, §6.)
5. Haiku 4.5's retirement date on Bedrock (its earliest end-of-life date has passed).
6. Whether Haiku 5.5 runs with Bedrock retention `none` (T-014). Its model card, checked 23 Oct 2026, gives
   `eu.anthropic.claude-haiku-5-5`, Frankfurt through the EU profile only, and EOL no sooner than 7 Oct 2027. The
   data-retention page names only the Fable models as needing `aws_review` and does not list Haiku 5.5
   (docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html, …/data-retention.html).

## Conflicts for the founders
Found on 21 Oct 2026. Decided by abnutrivo on 23 Oct 2026; how each was resolved is in the bracket at its end.
Enforcement is T-014.
1. **D-02 and D-11 (Bedrock in eu-central-1).** None of the three planned models runs in-Region in Frankfurt. From
   eu-central-1 they are reachable only through the `eu.` cross-Region profile, which may process requests in
   Stockholm, Milan, Spain, Ireland or Paris (all EU). Decide whether the EU profile is acceptable and say so in D-02,
   D-11 and the DPA; never use `global.` profiles (an AWS organisation policy can block them). Set Bedrock retention
   to `none` per Region.
   [Decided 23 Oct 2026: the EU profile is accepted; D-02, D-11.]
2. **D-11 fallback and non-negotiable 10 (Anthropic API under ZDR).** ZDR requires a contract with Anthropic sales,
   and the API offers no EU processing or storage (inference `global` or `us`; storage `us`). As written, the fallback
   would send customer data outside the EU. Decide: drop the fallback, restrict it to non-customer data, or accept
   it with a DPA change.
   [Decided 23 Oct 2026: no fallback for customer data; the API stays in dev; D-11.]
3. **D-11 (Haiku 4.5 for triage).** Its earliest Bedrock end-of-life date (16 Oct 2026) has passed; Haiku 5.5 is
   available through the EU profile and lists at a tenth of Haiku 4.5's price. Model ids live in config, so this is a
   choice, not a migration.
   [Decided 23 Oct 2026: Haiku 5.5 once it runs with retention `none` and passes the triage evaluation; D-11.]
4. **D-17 / D-02 (co-located EU services).** Langfuse EU (`cloud.langfuse.com`) is in Ireland, not Frankfurt. Still
   EU; the DPA should name the right region.
   [Decided 23 Oct 2026: accepted; the DPA names Ireland; D-17, docs/09.]
5. **docs/11 event dates (a plan, not a decision).** Slush is 18–19 Nov 2026 (not December); TechArena is 3–4 Feb
   2027 (not January); Breakit's October event is 22 Oct 2026, the day after this check.
   [Done 23 Oct 2026: docs/11.]
6. **content/sources.yaml (T-202 input).** The Feed Additives Register has no "current edition" any more; it is an
   online database since 5 April 2023, so the importer needs a different source shape.
   [Done 23 Oct 2026: content/sources.yaml. T-202 found no export: the importer reads the portal's JSON API (§6).]
7. **content/candidates/eu-core.yaml.** Seven article references are wrong or incomplete (§7). They are candidates,
   not accepted content; the correction belongs to a content-lane task and to K01/K02 acceptance by a person.
   [Done 23 Oct 2026: references corrected in content/candidates/eu-core.yaml; a person still confirms them at acceptance.]
8. **Supabase grants (non-negotiable 1, D-05).** Supabase's custom-schema guide grants `ALL` on exposed schemas to
   anon and authenticated, and "Expose Queues via PostgREST" grants authenticated full queue access. Neither may be
   followed; the hosted project needs a minimal-grant setup for `app` and `ref` and Queues left unexposed.
   [Decided 23 Oct 2026: D-26.]
