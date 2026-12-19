// Loading the map data: manifest, then names and figures of the default region.
import { DATA_VERSION } from "./types";
import type { Manifest, NamesFile, RegionInfo, Stats } from "./types";

export interface Loaded {
  manifest: Manifest;
  code: string;
  region: RegionInfo;
  names: NamesFile;
  stats: Stats | null;
}

/** No data built yet (no manifest.json) – the page explains how to get them. */
export class NoDataError extends Error {}
/** Data from another contract version than this build of the map expects. */
export class VersionError extends Error {}

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

export async function loadData(base = "./data/"): Promise<Loaded> {
  const res = await fetch(`${base}manifest.json`);
  if (res.status === 404) throw new NoDataError("manifest.json missing");
  if (!res.ok) throw new Error(`manifest.json: HTTP ${res.status}`);
  const manifest = (await res.json()) as Manifest;
  if (manifest.version !== DATA_VERSION) {
    throw new VersionError(`data version ${manifest.version}, map expects ${DATA_VERSION}`);
  }
  const code = manifest.default;
  const region = manifest.regions[code];
  if (!region) throw new Error(`region ${code} missing in manifest.json`);
  const [names, stats] = await Promise.all([
    fetchJson<NamesFile>(base + region.files.names),
    fetchJson<Stats>(base + region.files.stats).catch(() => null),
  ]);
  return { manifest, code, region, names, stats };
}
