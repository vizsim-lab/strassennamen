// The view as a link: #q=Berliner%20Straße&m=c&n=Berliner%20Straße&t=count&map=12/52.52/13.40
// (pure). Keys are a contract with shared links: never reinterpret one, only add new ones.
import type { SearchMode } from "./data/search";
import type { ThemeId } from "./map/themes";

export interface ViewState {
  query: string;
  mode: SearchMode;
  name: string | null; // selected street name
  id: string | null; // selected street (OSM id of its first way)
  theme: ThemeId;
  paths: boolean;
  analysis: boolean;
}

export interface MapView {
  zoom: number;
  lat: number;
  lon: number;
}

export const DEFAULT_STATE: ViewState = {
  query: "",
  mode: "contains",
  name: null,
  id: null,
  theme: "count",
  paths: false,
  analysis: false,
};

const MODES: Record<string, SearchMode> = { c: "contains", p: "prefix", e: "exact" };
const MODE_KEYS: Record<SearchMode, string> = { contains: "c", prefix: "p", exact: "e" };
const THEME_IDS: ThemeId[] = ["count", "generic", "gender", "kind"];

export function parseHash(hash: string): { state: ViewState; view: MapView | null } {
  const p = new URLSearchParams(hash.replace(/^#/, ""));
  const state: ViewState = { ...DEFAULT_STATE };
  state.query = p.get("q") ?? "";
  state.mode = MODES[p.get("m") ?? ""] ?? DEFAULT_STATE.mode;
  state.name = p.get("n") || null;
  state.id = p.get("s") || null;
  const t = p.get("t") as ThemeId | null;
  state.theme = t && THEME_IDS.includes(t) ? t : DEFAULT_STATE.theme;
  state.paths = p.get("w") === "1";
  state.analysis = p.get("a") === "1";
  const [z, lat, lon] = (p.get("map") ?? "").split("/").map(Number);
  const view =
    z !== undefined && lat !== undefined && lon !== undefined && [z, lat, lon].every(Number.isFinite)
      ? { zoom: z, lat, lon }
      : null;
  return { state, view };
}

export function toHash(state: ViewState, view: MapView | null): string {
  const p = new URLSearchParams();
  if (state.query) p.set("q", state.query);
  if (state.mode !== DEFAULT_STATE.mode) p.set("m", MODE_KEYS[state.mode]);
  if (state.name) p.set("n", state.name);
  if (state.id) p.set("s", state.id);
  if (state.theme !== DEFAULT_STATE.theme) p.set("t", state.theme);
  if (state.paths) p.set("w", "1");
  if (state.analysis) p.set("a", "1");
  if (view) p.set("map", `${view.zoom.toFixed(2)}/${view.lat.toFixed(5)}/${view.lon.toFixed(5)}`);
  return p.toString().replace(/\+/g, "%20").replace(/%2F/g, "/");
}
