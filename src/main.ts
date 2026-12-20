// Entry point: map, data, panels and the link in the address bar.
import "./style.css";
import type { App } from "./app";
import { loadData, NoDataError, VersionError } from "./data/load";
import type { Loaded } from "./data/load";
import { groupByName, parseStreets, unionBbox } from "./data/model";
import type { NameEntry } from "./data/model";
import type { Street } from "./data/types";
import { AttributionControl, Map as MapLibreMap, NavigationControl } from "./lib/maplibre";
import { STREET_LAYER, addStreetLayers, setHighlight, setPathsVisible, setTheme } from "./map/layers";
import { theme } from "./map/themes";
import { parseHash, toHash } from "./permalink";
import type { ViewState } from "./permalink";
import { T } from "./texts";
import { renderAnalysis } from "./ui/analysis";
import { renderDetail } from "./ui/detail";
import { byId } from "./ui/html";
import { renderLegend, setupLegend } from "./ui/legend";
import { renderSearch, setupSearch } from "./ui/search";

const START = { center: [13.404, 52.515] as [number, number], zoom: 10 };
const MOBILE = window.matchMedia("(max-width: 760px)");

function showMessage(text: string): void {
  const el = byId("message");
  el.textContent = text;
  el.hidden = false;
}

function padding(sideOpen: boolean): { top: number; bottom: number; left: number; right: number } {
  if (MOBILE.matches) {
    return { top: 130, bottom: sideOpen ? Math.round(window.innerHeight * 0.55) : 80, left: 24, right: 24 };
  }
  const legendOpen = !byId("legend").classList.contains("is-collapsed");
  return { top: 60, bottom: 60, left: sideOpen ? 420 : 60, right: legendOpen ? 340 : 60 };
}

async function start(): Promise<void> {
  const { state, view } = parseHash(location.hash);
  let map: MapLibreMap;
  try {
    map = new MapLibreMap({
      container: "map",
      style: "./style.json",
      center: view ? [view.lon, view.lat] : START.center,
      zoom: view?.zoom ?? START.zoom,
      attributionControl: false,
      dragRotate: false,
      touchPitch: false,
    });
  } catch (e) {
    // MapLibre needs WebGL2 and throws without it (old devices, hardware acceleration off)
    showMessage(T.mapUnavailable);
    console.error(e);
    return;
  }
  map.touchZoomRotate.disableRotation();
  map.addControl(new NavigationControl({ showCompass: false }), "bottom-left");
  map.addControl(new AttributionControl({ compact: true }), MOBILE.matches ? "top-right" : "bottom-right");
  // Wait for the STYLE, not for "load": "load" also waits for the background tiles, and without
  // OpenFreeMap the map would otherwise stay empty.
  const styleReady = new Promise<void>((ok) => (map.isStyleLoaded() ? ok() : map.once("style.load", () => ok())));

  let data: Loaded;
  try {
    [data] = await Promise.all([loadData(), styleReady]);
  } catch (e) {
    showMessage(e instanceof NoDataError ? T.noData : e instanceof VersionError ? T.versionMismatch : T.loadError);
    console.error(e);
    return;
  }

  const fields = data.region.levels.map((l) => l.field);
  const streets = parseStreets(data.names, fields);
  const byStreetId = new Map(streets.map((s) => [s.id, s]));
  let view_: { paths: boolean; visible: Street[]; entries: NameEntry[]; byName: Map<string, NameEntry> } | null =
    null;
  const current = () => {
    if (!view_ || view_.paths !== state.paths) {
      const visible = state.paths ? streets : streets.filter((s) => s.cls !== "path");
      const entries = groupByName(visible);
      view_ = { paths: state.paths, visible, entries, byName: new Map(entries.map((e) => [e.name, e])) };
    }
    return view_;
  };

  const side = byId("side");
  const writeHash = () => {
    const c = map.getCenter();
    history.replaceState(null, "", `#${toHash(state, { zoom: map.getZoom(), lat: c.lat, lon: c.lng })}`);
  };

  const app: App = {
    regionName: data.region.name,
    region: data.region,
    levels: data.region.levels.filter((l) => streets.some((s) => s.areas[l.field])),
    streets,
    byId: byStreetId,
    namesakes: data.names.namesakes,
    stats: data.stats,
    state,
    entries: () => current().entries,
    entry: (name) => current().byName.get(name),
    visibleStreets: () => current().visible,
    zoomTo(list) {
      if (!list.length) return;
      const [w, s, e, n] = unionBbox(list);
      map.fitBounds(
        [
          [w, s],
          [e, n],
        ],
        { padding: padding(!side.hidden), maxZoom: 16, duration: 600 },
      );
    },
    set(change: Partial<ViewState>, options) {
      Object.assign(state, change);
      if (state.name && !app.entry(state.name)) state.name = null;
      if (state.id && byStreetId.get(state.id)?.name !== state.name) state.id = null;
      render();
      if (options?.zoom === "name" && state.name) app.zoomTo(app.entry(state.name)?.streets ?? []);
      if (options?.zoom === "street" && state.id) app.zoomTo([byStreetId.get(state.id)!]);
      writeHash();
    },
  };

  function render(): void {
    renderSearch(app);
    renderLegend(app);
    if (state.analysis) renderAnalysis(app, side);
    else renderDetail(app, side);
    side.hidden = !(state.analysis || state.name);
    document.body.classList.toggle("side-open", !side.hidden);
    setTheme(map, theme(state.theme));
    setPathsVisible(map, state.paths);
    setHighlight(map, state.analysis ? null : state.name, state.analysis ? null : state.id);
  }

  side.addEventListener("click", (e) => {
    const el = e.target as HTMLElement;
    if (el.closest("[data-close]")) app.set({ name: null, id: null, analysis: false });
    const street = el.closest<HTMLElement>("[data-street]")?.dataset.street;
    if (street) app.set({ id: street }, { zoom: "street" });
    if (el.closest("[data-show-all]")) app.set({ id: null }, { zoom: "name" });
    const name = el.closest<HTMLElement>("[data-name]")?.dataset.name;
    if (name) app.set({ name, id: null, analysis: false }, { zoom: "name" });
  });
  side.addEventListener("keydown", (e) => {
    const name = (e.target as HTMLElement).closest<HTMLElement>("[data-name]")?.dataset.name;
    if (name && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      app.set({ name, id: null, analysis: false }, { zoom: "name" });
    }
  });

  if (!data.region.files.tiles) {
    showMessage(T.loadError);
    return;
  }
  addStreetLayers(map, `./data/${data.region.files.tiles}`, theme(state.theme));
  setupSearch(app);
  setupLegend(app);
  app.set({}, { zoom: state.name && !view ? "name" : undefined });

  map.on("click", (e) => {
    const box: [[number, number], [number, number]] = [
      [e.point.x - 4, e.point.y - 4],
      [e.point.x + 4, e.point.y + 4],
    ];
    const id = map.queryRenderedFeatures(box, { layers: [STREET_LAYER] })[0]?.properties?.["id"];
    const s = typeof id === "string" ? byStreetId.get(id) : undefined;
    if (s) app.set({ name: s.name, id: s.id, analysis: false });
  });
  map.on("mouseenter", STREET_LAYER, () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", STREET_LAYER, () => (map.getCanvas().style.cursor = ""));
  map.on("moveend", writeHash);
  document.body.dataset.ready = "true";
}

start().catch((e: unknown) => {
  showMessage(T.loadError);
  console.error(e);
});
