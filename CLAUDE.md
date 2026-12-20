# CLAUDE.md — strassennamen

Map of street names from OpenStreetMap with their namesakes from Wikidata: search a name, see how
often it occurs and where, colour the streets by frequency, generic part, gender or kind of the
namesake, and an analysis panel. Berlin first, other German states later. Pipeline, workflows and
design follow `vizsim-lab/zaehlkarte`; the idea comes from `vizsim/osm_analyse_strassennamen`.
Overview for people: `README.md`. This file = the rules that apply in every session.

## Repo layout
- **`pipeline/`** — uv package `strassennamen` (code `src/`, config `config/`, tests `tests/`,
  helper scripts `tools/`). CLI from `pipeline/`: `uv run strassennamen fetch|build|site --region <code>`.
  Raw and interim data in `pipeline/data/`, Wikidata cache in `pipeline/cache/` (both gitignored).
- **`public/data/`** — map data written by `strassennamen site`: `manifest.json`,
  `<region>/names.json`, `<region>/stats.json`, `<region>/streets.pmtiles`. NOT in git: the
  workflow "Build data" publishes them as release asset `data-<region>/data-<region>.tar.gz`
  (with `report-<region>.txt`, the Wikidata cache `wikidata.jsonl.gz` and the OSM extract
  `osm-<region>.osm.pbf`); CI fetches them on main before the build.
- **OSM extract:** downloaded from Geofabrik at most every 28 days (`fetch --max-age-days 28
  --stored …`); runs in between use the copy in the release, and so does a run that cannot reach
  Geofabrik (with a WARNING). A new extract is stored only on main after its data were published
  (loss check passed). Release assets are limited to 2 GiB each: fine per state (NRW ≈ 0.9 GB),
  not for Germany as one file.
- **Repo root** — the frontend: `index.html`, `src/` (TypeScript), `vite.config.ts`. Build ->
  `dist/` (gitignored).
- **`tests/`** — `unit/` (Vitest), `web/` (Playwright against the build with the fixture data in
  `tests/web/fixtures/data/`), `cases/` (cases shared by the Python and TypeScript tests).

## Hard rules
- **Language:** code, identifiers, comments, file names, commit messages and docs in English. The
  user interface is German: all UI strings live in `src/texts.ts` (or `index.html`).
- **pnpm**, never npm or yarn. Python only via uv.
- **Never bypass the loss check** (`pipeline/src/strassennamen/check.py`): if streets or names drop
  by more than 2 % or an area disappears, `strassennamen site` exits with 2 and the workflow
  publishes nothing. Find the cause (OSM edit, boundary, pipeline change) instead of raising the
  threshold. A preview run on a branch (pre-release `preview-<branch>`) is the place to try. The
  one deliberate exception: a change of what counts as a street bumps `STREETS_VERSION` in
  `site.py` (in the same PR); the next comparison then skips the street count, names and areas are
  still compared.
- **One search normalisation:** `names.search_form` (Python) and `searchForm` (`src/data/search.ts`)
  must give the same result. Both test suites read `tests/cases/search_form.json`; add cases there.
- **Data format:** `VERSION` in `pipeline/src/strassennamen/site.py` and `DATA_VERSION` in
  `src/data/types.ts` must match. Change both on any breaking change to the files in
  `public/data/`, then rebuild the fixtures (`uv run python tools/web_fixture.py` in `pipeline/`).
- **Fixtures, not real data, in tests.** Browser tests block every request except the test server;
  the map must work without base map tiles.
- **Config is the only list:** road classes (`ways.yaml`), generic parts (`generics.yaml`),
  namesake categories (`categories.yaml`) and regions (`regions.yaml`) live in
  `pipeline/config/`, never hard-coded. A new region also goes into the `region` options of
  `.github/workflows/data.yml` and `REGIONS` in `.github/workflows/ci.yml`.
- **No interpretation beyond the sources.** Gender, kind and dates come from Wikidata as stated
  there; missing values stay missing ("unbekannt"). Categories such as political orientation need a
  documented rule and source per person before they appear in the map – propose them, do not
  derive them ad hoc.
- **Wikidata:** the QLever endpoints first – Wikimedia's new WDQS v2 (`WDQS_NEXT`,
  query-next.wikidata.org), then the QLever team's qlever.dev – one query per property, 2,000 items
  per query; a failing endpoint is skipped for the rest of the run. The old Blazegraph WDQS (until
  June 2027) only gets what they do not know or fail on: 100 items per query, a pause of half the
  query's duration, retries on 429/5xx with `Retry-After`, batches split on timeouts. Queries start
  from `VALUES ?item` (never a `VALUES` inside an `OPTIONAL`: that timed out on Blazegraph). The
  User-Agent names the repo. Items are cached and refreshed after 120–180 days (spread by item
  number); `--wikidata-refresh` fetches all again. Every data run starts from the caches of all
  releases merged (`strassennamen merge-cache`) and keeps its cache in its release even when it
  fails; `--wikidata-minutes` stops in time for that. When query.wikidata.org switches to v2,
  move `WDQS_NEXT.url` there and drop `WDQS` (`wikidata.py`).
- **Licences:** OSM data ODbL (attribution "© OpenStreetMap-Mitwirkende" in the map), Wikidata CC0.
  Do not add sources without a licence that allows publishing.

## Definitions
- **Street** (Straßenzug): ways with the same name connected by shared nodes or at most `gap_m`
  (50 m) apart; then pieces with the same name in the same area of the finest level (Ortsteil) at
  most `merge_m` (1,000 m) apart – a street interrupted by a square, a junction or a gap in the OSM
  data. Paths and streets never join. Id `w<smallest way id>`. Rule version: `STREETS_VERSION`.
- A street belongs to the region if at least `min_share` (50 %) of its length lies inside the
  outer boundary; its district/locality is the area with the largest share of its length.
- **Counts** (how often a name occurs) exclude the class `path` (footways, park ways, tracks).
- **Namesake**: `name:etymology:wikidata`; otherwise P138 of the street's `wikidata` item. A
  namesake equal to the street's own item is dropped (and reported in the checks).

## Frontend
- MapLibre GL JS is NOT bundled: `vite.config.ts` keeps it external and maps it via import map to
  `lib/maplibre-gl@<version>/`. Wait for `style.load`, not `load` (base map tiles may never come).
- Zoom-dependent paint values must be top-level `interpolate`/`step` expressions (see
  `width()` in `src/map/layers.ts`); MapLibre rejects `["+", <zoom expression>, n]`.
- Design tokens and panel layout as in the Zählkarte: search top left, legend top right, side panel
  under the search; on phones (≤ 760 px) legend and side panel are bottom sheets.
- Every view is a link: state in the URL hash (`src/permalink.ts`).

## Checks before a commit
`cd pipeline && uv run ruff check && uv run pytest`, then in the root `pnpm typecheck`,
`pnpm test:unit`, `pnpm build && pnpm test:web`. Workflows: `actionlint` (with shellcheck).
