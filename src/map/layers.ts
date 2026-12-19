// Sources and layers of the street map: the streets from the vector tiles (pmtiles://), coloured
// by the chosen theme, and on top the streets of the selected name.
import type { ExpressionSpecification, FilterSpecification, Map as MapLibreMap } from "maplibre-gl";
import { Protocol } from "pmtiles";
import { addProtocol } from "../lib/maplibre";
import type { Theme } from "./themes";

export const STREET_LAYER = "streets-line";
const SOURCE = "streets";
const SOURCE_LAYER = "streets";

/** Line width by zoom, plus `extra` pixels (zoom expressions must stay top-level). */
function width(extra = 0): ExpressionSpecification {
  const stops: [number, number][] = [
    [9, 0.5],
    [12, 1.3],
    [14, 2.6],
    [16, 5],
    [18, 10],
  ];
  return ["interpolate", ["exponential", 1.6], ["zoom"], ...stops.flatMap(([z, w]) => [z, w + extra])];
}

let protocolAdded = false;

/** Absolute URL of a file next to the page (pmtiles needs it for range requests). */
const absolute = (path: string) => new URL(path, document.baseURI).href;

const classFilter = (paths: boolean): FilterSpecification =>
  paths ? ["has", "id"] : ["!=", ["get", "class"], "path"];

export function addStreetLayers(map: MapLibreMap, tilesPath: string, theme: Theme): void {
  if (!protocolAdded) {
    addProtocol("pmtiles", new Protocol().tile);
    protocolAdded = true;
  }
  map.addSource(SOURCE, {
    type: "vector",
    url: `pmtiles://${absolute(tilesPath)}`,
    attribution: "Straßen © OpenStreetMap-Mitwirkende, Namensgeber: Wikidata",
  });
  map.addLayer({
    id: STREET_LAYER,
    type: "line",
    source: SOURCE,
    "source-layer": SOURCE_LAYER,
    filter: classFilter(false),
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": theme.expression, "line-width": width(), "line-opacity": 0.9 },
  });
  for (const [id, color, extra] of [
    ["streets-highlight-casing", "#ffffff", 4],
    ["streets-highlight", "#0f172a", 1.5],
  ] as const) {
    map.addLayer({
      id,
      type: "line",
      source: SOURCE,
      "source-layer": SOURCE_LAYER,
      filter: ["==", ["get", "name"], ""],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": color, "line-width": width(extra) },
    });
  }
  map.addLayer({
    id: "streets-selected",
    type: "line",
    source: SOURCE,
    "source-layer": SOURCE_LAYER,
    filter: ["==", ["get", "id"], ""],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": "#f59e0b", "line-width": width(2.5) },
  });
}

export function setTheme(map: MapLibreMap, theme: Theme): void {
  map.setPaintProperty(STREET_LAYER, "line-color", theme.expression);
}

export function setPathsVisible(map: MapLibreMap, paths: boolean): void {
  map.setFilter(STREET_LAYER, classFilter(paths));
}

/** Emphasise all streets of a name, and one of them in particular. */
export function setHighlight(map: MapLibreMap, name: string | null, id: string | null): void {
  const byName: FilterSpecification = ["==", ["get", "name"], name ?? ""];
  map.setFilter("streets-highlight-casing", byName);
  map.setFilter("streets-highlight", byName);
  map.setFilter("streets-selected", ["==", ["get", "id"], id ?? ""]);
}
