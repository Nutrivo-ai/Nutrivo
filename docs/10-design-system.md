# 10 · Design system (Cobalt)

## Tokens (verified in the design files)
```css
--ink: #101216; --paper: #ffffff; --rule: #dde0e6; --panel: #f4f5f7;
--accent: #2f5eff; --accent-100: #eef2ff; --accent-200: #d8e2ff; --accent-600: #1f49d9; --accent-700: #1738a8;
--n200: #eef0f2; --n300: #dde0e6; --n400: #c3c8d0; --n500: #8b9098; --n600: #6b7178; --n700: #42464c; --n800: #26292e;
--clear: #0f7a4d;  --clear-bg: #e6f2ec;     /* Clear */
--action: #9e5600; --action-bg: #fdf0dd;    /* Action */
--none: #5f6570;   --none-bg: #f1f2f4;      /* Not assessed */
--blocked: #b3251f; --blocked-bg: #fbe8e7;  /* Blocked */
--head: 'Instrument Sans', system-ui, sans-serif;   /* 400 500 600 700 */
--mono: 'IBM Plex Mono', ui-monospace, monospace;   /* 400 500 */
```
Self-host both fonts with `next/font`. Headings use letter-spacing −0.03em.

## The verdict vocabulary
Four states, each with its own glyph, defined in `Nutrivo Brand - Cobalt Specification.dc.html` (extract the glyphs
in milestone 1). A state is never shown by colour alone, and the accent never reads as a verdict: follow the
specification's three rules on this exactly.

## Which design file wins (Handoff §06)
| File | Authoritative for |
|---|---|
| Nutrivo 2.0.dc.html | Every in-product surface (34 screens), states, findings, registration packs, the Worker panel |
| Nutrivo - Missing Surfaces.dc.html | Alerts inbox, horizon, board at portfolio scale, bulk re-check, help |
| Nutrivo - Gap Register.dc.html | Scope: undrawn surfaces, placeholders, open decisions |
| Nutrivo - Full Coverage Requirements.dc.html | What makes each coverage claim true |
| Nutrivo Pricing - Priced Ladder.dc.html | Prices and dials (its Free row is stale) |
| Nutrivo Workspace Settings.dc.html | Permission model, retention per record kind, audit log content |
| Nutrivo Brand - Cobalt Specification.dc.html | Tokens, state values and glyphs |
| Nutrivo Legal - Terms, DPA, Privacy.dc.html | The legal pages' frame; its draft 1.0 text is superseded by Legal 2.0 (docs/20) |

## Layout
Desktop designs at 1600 px; document pages have a minimum width of 1120 px; phone layouts for reading results;
tablet is the desktop layout reflowed. Interface in English, German, French and Spanish (D-43).

## Time: one zone, UTC (T-316; founder decision 19 Dec 2026)
Every timestamp a check, report, run or export shows is rendered in UTC and labelled "UTC", never in the browser's or
the server's local zone, so the same check reads the same on every screen, in every report PDF and on /verify.
- One formatter: `formatUtc` in `apps/web/src/lib/time/utc.ts`. Styles: `datetime` "18 Dec 2026, 14:05 UTC" (the
  default), `iso` "2026-12-18 14:05 UTC" where a design prints the mono form (share panel, brief envelope, artwork
  "Received"), `clock` "14:05:09 UTC" (check in progress), and `date` "18 Dec 2026" / `longDate` "18 December 2026".
- A date with no time of day is the UTC day and carries no label, as the designs draw it.
- Month names are fixed English three-letter abbreviations ("Sep", never ICU's "Sept"), as the worker's report
  templates write them ("29 Oct 2026, 10:44 UTC").
- Never `toLocaleString`, `toLocaleTimeString` or an `Intl.DateTimeFormat` without `timeZone: "UTC"` for a timestamp.
- Check in progress labels each time: "Requested 09:12:04 UTC · finished 09:12:31 UTC".
- Out of scope: the settings audit log ("4 Sep · 09:41", already UTC) is not a check, report, run or export and keeps
  its design's format.

## Component kit (milestone 1)
StateBadge (four states with glyphs) · ProvenanceTag · CitationLink · GapLink · Panel · DataTable · ArtworkViewer
with pins and measured-versus-required labels · LanguageSwitcher · RegionTree · Shell with left rail · Dialog ·
Toast · EmptyState and ErrorState (from the Empty and Error States file).

### Built in T-101 (`apps/web/src/components/kit`, imported from `@/components/kit`)
- **Tokens.** The block above is copied verbatim into `apps/web/src/styles/tokens.css`.
  - `globals.css` maps it into Tailwind after clearing Tailwind's default palette, fonts, radii and shadows.
  - The only colour classes are the tokens: `text-ink`, `bg-panel`, `border-rule`, `text-accent-700`, `text-n600`, …
    and `text-clear`, `text-action`, `text-na`, `text-blocked` with their `-bg` tints. Not assessed is `na` because
    Tailwind already has `border-none` and `bg-none`.
  - `tokens.test.ts` compares the file with this block and fails on a colour defined anywhere else in `src/`.
  - Both fonts are self-hosted through `next/font`, so the browser never contacts a font service.
- **Base styles.** There is no Tailwind preflight. The app renders on the design set's own base
  (`design/_ds/…/styles.css`: border-box sizing, body 15px/1.55, `p` and heading margins), so components match
  design/ pixel for pixel.
- **States.**
  - `StateGlyph` and `StateBadge` draw the specification's glyphs at 12 px (`md`) and the board's at 9 px (`sm`). A
    badge always shows the glyph and the name.
  - `StateCell` and `stateTint` make the board cells; `StateLegend` is the legend under the board.
- **Findings.**
  - `ProvenanceTag`: mono, neutral `--n600`, never tinted.
  - `CitationLink`: needs a `ruleKey`.
  - `GapLink`: needs a `gapId` and the coverage href.
  - `Finding`: the label-report row. Its type requires provenance. A Not assessed finding requires `reasonCode`,
    `gapId` and `gapHref`. A finding with a verdict requires `ruleKey` and a citation, and is never Clear.
- **Frames and controls.** `Panel`, `Blueprint` (the ink frame with registration marks), `SectionHeading`, and
  `Button` and `ButtonLink` (primary, secondary, ghost).
- **Tables.** `DataTable` renders loading, error, no permission and empty in place of its rows, in that order.
  - Every table sits in a `relative overflow-x-auto` scroller (DataTable has one built in), so a wide table scrolls
    on its own at 320 px instead of the page (WCAG 1.4.10). `relative` matters: without it an absolutely positioned
    `sr-only` caption or cell label escapes the scroller and widens the page.
- **Empty, error and loading.** `EmptyState` (kinds none and action), `ErrorState`, `NoPermissionState` and
  `LoadingState` (neutral, mono).
  - Each is built from the four parts of the Empty and Error States file: a mark, what is true, one action, and a
    reference.
  - The marks (`PatternMark`) are that file's own marks, never the verdict glyphs.
- **Dialog and Toast.** `Dialog` uses the native `<dialog>`; `Toast` uses `ToastProvider` and `useToast`. No design
  file draws either, so both are built only from the §5 primitives of the Cobalt specification. This is an open
  question on issue #23.
- **Accessibility (T-1104, WCAG 2.2 AA).** These leave every screen as its design draws it:
  - Every page is titled `<screen> · Nutrivo` (2.4.2), from its entry in spec/screens.yaml.
  - The root layout's first element is a **Skip to content** link to `<main id="main">`, hidden until focused (2.4.1).
    Every route renders exactly one `<main id="main">`.
  - Focus is the global `:focus-visible` ring (2px `--accent`, offset 2px). A control that is visually hidden (a
    styled radio card) draws the ring on its label with `has-[:focus-visible]:` (2.4.7); a hidden file input behind a
    "Choose a file" button is `tabIndex={-1}`, so it is not an invisible stop.
  - A form field's hint (`Field` in `components/auth/AuthCard.tsx`) is its description: the input's `aria-describedby`
    names it (1.3.1, 3.3.2). A hint that changes as the person types (the reset-password strength read-out) is a
    polite live region, `hintLive` (4.1.3).
  - A link inside running text whose colour alone does not set it apart (under 3:1 against the text) is underlined
    (1.4.1).
- **Deviations from the design, recorded on #23.**
  - Small text drawn in `--n500` is set in `--n600`, so axe finds no contrast failures (spec/nfr.yaml).
  - Finding rows in Nutrivo 2.0 tint provenance with verdict colours. The kit follows Cobalt §6 rule 3 and keeps
    provenance neutral.
- **Test pages.** `/kit` shows every component in every state; `/kit/empty-and-error-states` is S-EES-001 rebuilt
  from the kit. Both return 404 when `NUTRIVO_ENV=prod`.
  - `tests/e2e/kit.spec.ts` compares S-EES-001 with its design baseline, and the gallery sections and the dialog
    with their own images in `tests/visual/kit/`, all within spec/nfr.yaml's 2% (`--update-snapshots` rewrites
    the kit's images only).
  - It also runs axe on both pages and checks the dialog by keyboard.
  - Both Playwright configs launch Chromium with `tests/visual/render.ts`: no font hinting, greyscale antialiasing
    and an sRGB profile. The design baselines were captured with exactly these flags, and without them a stock
    ubuntu runner draws hinted, subpixel text that differs from the baselines by 3–4%.
- **Left to the screen tasks.** LanguageSwitcher and RegionTree go to the screens that use them; ArtworkViewer goes
  to T-404. The Shell was built in T-102 (below).

### Built in T-102: the shell (`apps/web/src/components/shell`, imported from `@/components/shell`)
- **Frame.** `Shell` draws Nutrivo 2.0's rail and puts the page beside it. `ShellFrame` is the same frame without data.
  - The rail is 216 px on `--panel`. It holds the wordmark, the workspace's regions in mono, and grouped links; the
    active link is `--accent` with white text.
  - `ScreenHeader` is the page header: a mono crumb in the accent over a 22 px title, on a 1 px ink rule.
  - Below 768 px the Mobile file's chrome replaces the rail: a top bar, the workspace name as the eyebrow, and a tab
    bar (Recipes, Alerts, More). More opens the rail in the kit `Dialog`. Every target is at least 44 px.
- **Rail entries** come from `src/lib/shell/routes.ts`, in Nutrivo 2.0's order, with only the screens that have a
  route of their own under a workspace. Left out of the rail:
  - entries that need a product or a check;
  - catalogue frames, LATER screens, /admin and public routes;
  - the design's counts, until each screen's own task can read them.

  `routes.test.ts` keeps the file in step with spec/screens.yaml and with the pages.
- **Workspace switcher (N02, S-PRT-002).** `WorkspaceSwitcher` sits in the header, where the design draws the
  Compliance Worker button (LATER).
  - It lists the person's active memberships, each as its name and the person's role, in Partner Tier's style: the
    current workspace on `--accent-100` with a 2 px accent edge.
  - Choosing one navigates to the same section of that workspace, or to its home when the page belongs to a product.
    Nothing is written and nothing is remembered.
- **States.**
  - `ShellLoading` is the kit LoadingState.
  - `ShellError` is the kit ErrorState with "Read it again", and reports to Sentry.
  - A workspace the person cannot read renders `NoAccess`, which reads the same whether the workspace exists or not.
    It lists the person's own workspaces, or shows an EmptyState when they have none.
  - A route above the person's role (spec/screens.yaml `role`) shows NoPermissionState inside the shell. This is
    presentation only; RLS decides every read.
  - With no session a workspace route renders Next's not-found page, until sign-in (T-103).
- **Routes.** Every BUILD screen of spec/screens.yaml under `/w/[workspace]` has a page. Screens owned by later tasks
  render `ScreenPlaceholder`: the design title and the screen ids, with no content and no reads.
- **Tests.** `tests/e2e/shell.spec.ts` covers:
  - the rail and the left of the header on `/kit/shell`, compared with crops of the S-NV2-001 baseline:
    `tests/visual/shell/rail-S-NV2-001.png` is the box (0, 0, 216, 1831) and `header-S-NV2-001.png` is
    (216, 0, 860, 68), cut unchanged from the baseline;
  - the switcher and every state on `/kit/shell/states`, compared with their own images;
  - N02 end to end, with people and workspaces made through the admin API and `app.create_workspace`;
  - axe, the no-dead-controls crawl, and the phone chrome at 390 px.
- **Open on issue #24.**
  - Where the switcher sits.
  - What its rows show: the design draws a roll-up glyph, a recipe count and partner billing.
  - The rail entries left out.
  - The header's ruleset chip, which is left out until "current" is defined for a workspace.
