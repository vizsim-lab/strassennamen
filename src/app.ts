// Shared state of the running map: data, view state and the few actions the panels call.
import type { NameEntry } from "./data/model";
import type { Level, Namesake, RegionInfo, Stats, Street } from "./data/types";
import type { ViewState } from "./permalink";

export interface App {
  regionName: string;
  region: RegionInfo;
  levels: Level[]; // areas with data, e.g. district (and locality)
  streets: Street[];
  byId: Map<string, Street>;
  namesakes: Record<string, Namesake>;
  stats: Stats | null;
  state: ViewState;
  /** Names of the streets currently shown (without named paths unless switched on). */
  entries(): NameEntry[];
  entry(name: string): NameEntry | undefined;
  visibleStreets(): Street[];
  set(change: Partial<ViewState>, options?: { zoom?: "name" | "street" }): void;
  zoomTo(streets: Street[]): void;
}
