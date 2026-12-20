# Straßennamen – street names on a map

How many streets in Berlin are called "Berliner Straße"? Which names occur most often, how many
streets are named after women, and after whom exactly? The map shows every named street of a
region, coloured by how often its name occurs, by the generic part of the name (-straße, -weg,
-platz, …), by the gender of the person it is named after or by the kind of namesake.

**[To the map →](https://vizsim-lab.github.io/strassennamen/)** (after the first deploy)

The user interface is German; code, comments and docs are English. Berlin comes first, other
German states follow once the pipeline has proven itself.

## What the map shows

- **Search** by name (contains, starts with, exact). "Berliner Str." finds "Berliner Straße";
  umlauts and ß can be typed as ae, oe, ue and ss. Each hit says how many streets carry the name
  and where.
- **Name card**: all streets with that name, their district and length, and the namesake from
  Wikidata (description, life dates, occupation, Wikipedia article).
- **Colouring**: number of streets with the same name · generic part · gender of the namesake ·
  kind of namesake (person, place, water, nature, event, organisation, structure).
- **Analysis**: names used most often, generic parts, share of streets named after women per
  district, coverage of namesakes, and the pipeline's checks.
- **Links** to every view (search, name, street, colouring and map position are in the URL).

## Terms

- **Street** (Straßenzug): all OSM ways with the same name that touch or lie at most 50 m apart
  (dual carriageways, gaps at squares and bridges), and pieces with the same name in the same
  Ortsteil up to 1 km apart (a street interrupted by a square or a junction). One name can have
  several streets, in different Ortsteile.
- A street belongs to the region if at least half of its length lies inside its boundary, and to
  the district and locality with the largest share of its length.
- **Counts** include roads, streets and squares. Named footways, paths and park ways are on the
  map (switch in the legend) but not counted.
- **Namesake**: OSM tag `name:etymology:wikidata`; if missing, "named after" (P138) of the
  street's own Wikidata item (`wikidata` tag). Gender, kind, life dates and occupations come from
  Wikidata. Whatever is missing there is missing here – corrections belong in OSM or Wikidata.

## How it works

```
Geofabrik extract ─ osmium tags-filter ─ pyosmium ─ streets ─ areas ─ Wikidata ─ names.json
  (berlin-latest)   (highways, squares,  (named     (merge   (district, (namesakes,   stats.json
                     boundaries)          ways)      ways)    locality)  cached)       streets.pmtiles
                                                                                        │
     release asset data-berlin.tar.gz ◄─ workflow "Build data" (monthly, by hand) ◄─────┘
                    │
                    └─► CI: typecheck, unit + browser tests, Vite build ─► GitHub Pages
```

- **`pipeline/`** – uv package `strassennamen` (Python): `fetch` downloads the extract, `build`
  merges ways into streets and assigns areas and namesakes, `site` writes the map data to
  `public/data/` and compares them with the published state. Config in `pipeline/config/`
  (regions, road classes, generic parts, namesake categories).
- **Namesakes** come from Wikidata via [QLever](https://qlever.dev) – Wikimedia's new query
  service v2 runs on it, the QLever team's own endpoint is the second choice; fast: one run for
  Berlin needs about 50 queries. The old Wikidata Query Service only answers what they do not know
  yet or fail on. Results are cached for 4–6 months and shared between all regions.
- **OSM extract** from Geofabrik: kept in the release and downloaded again at most every 4 weeks
  (the monthly run); when Geofabrik cannot be reached, the stored extract is used.
- **Map data** are not in git: the workflow "Build data" publishes them as release asset
  `data-<region>.tar.gz` (release `data-<region>`). If streets or names drop by more than 2 % or an
  area disappears, nothing is published ("LOSS") and the site keeps its state.
- **Frontend** – TypeScript, Vite, MapLibre GL JS (not bundled, loaded via import map) and
  PMTiles; one vector tile layer with all streets, names and namesakes in `names.json`.

## Development

Requirements: [uv](https://docs.astral.sh/uv/), Node.js 22.18 or newer, pnpm (version pinned in
`package.json`), optionally [osmium-tool](https://osmcode.org/osmium-tool/) (faster).

```sh
# map data: build them …
cd pipeline
uv sync
uv run strassennamen fetch --region berlin   # about 100 MB
uv run strassennamen build --region berlin   # streets, areas, Wikidata
uv run strassennamen site --region berlin    # -> ../public/data/
cd ..
# … or take the published ones
gh release download data-berlin --pattern data-berlin.tar.gz
mkdir -p public/data && tar -xzf data-berlin.tar.gz -C public/data

# map
pnpm install
pnpm dev
```

Tests:

```sh
cd pipeline && uv run ruff check && uv run pytest && cd ..
pnpm typecheck
pnpm test:unit
pnpm build && pnpm test:web    # Playwright, with the fixture data in tests/web/fixtures/
```

The browser tests never use the real data: `tests/web/fixtures/data/` is built from the small OSM
file `pipeline/tests/fixtures/mini.opl` (`uv run python tools/web_fixture.py` in `pipeline/`).

## Adding a region

1. Add it to `pipeline/config/regions.yaml` (extract URL, outer boundary, area levels).
2. Add its code to the `region` options in `.github/workflows/data.yml` and to `REGIONS` in
   `.github/workflows/ci.yml`.
3. Run "Build data" for it by hand – first on a branch (preview: pre-release `preview-<branch>`),
   then on main.

## Related projects

Where this project takes its bearings:

- [vizsim/osm_analyse_strassennamen](https://github.com/vizsim/osm_analyse_strassennamen) – the
  idea and the questions (Jupyter notebook on street names in OSM).
- [vizsim-lab/zaehlkarte](https://github.com/vizsim-lab/zaehlkarte) – pipeline as uv package,
  workflows with release assets and loss check, map design.
- [EqualStreetNames](https://equalstreetnames.org/) – the approach: namesake from
  `name:etymology:wikidata`, gender from Wikidata. Started in Brussels in 2020 (Open Knowledge
  Belgium), now in many cities, Berlin among them
  ([map](https://equalstreetnames-berlin.openstreetmap.de),
  [data](https://github.com/EqualStreetNames/equalstreetnames-berlin)); its Berlin data were used to
  test this pipeline before the first real run.

Similar maps, tools and studies:

- [Open Etymology Map](https://etymology.dsantini.it) – worldwide map of what streets and places
  are named after, from OSM and Wikidata.
- [Mapping Diversity](https://mappingdiversity.eu/) – gender of the namesakes in more than 30
  European cities, Berlin included (European Data Journalism Network).
- [osmetymology](https://github.com/PeterBrodersen/osmetymology)
  ([navne.findvej.dk](https://navne.findvej.dk/)) – Danish street names with search, same data path:
  Geofabrik extract, `name:etymology:wikidata`, Wikidata.
- [StreetToPerson](https://arxiv.org/abs/2302.12907) – a method that links OSM streets in all of
  Germany to the persons in Wikidata they are named after (Gurtovoy and Gottschalk, 2023) – of
  interest once the map covers areas where few namesakes are tagged.
- [MapComplete Etymology](https://mapcomplete.org/etymology) – adds missing namesakes to OSM with a
  few clicks; the way to fill gaps in this map.

## Licence

- **Code:** AGPL-3.0-or-later.
- **Data:** streets © OpenStreetMap contributors (ODbL); namesakes from Wikidata (CC0).
- Base map © OpenStreetMap contributors, OpenFreeMap.
