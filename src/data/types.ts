// Contract with the pipeline (pipeline/src/strassennamen/site.py). Whoever changes fields or file
// names bumps VERSION there and DATA_VERSION here in the same commit.

export const DATA_VERSION = 1;

export type StreetClass = "street" | "square" | "path";
export type Gender = "f" | "m" | "x" | "+";
export type Kind =
  | "person"
  | "place"
  | "water"
  | "nature"
  | "event"
  | "organisation"
  | "structure"
  | "other";

export interface License {
  data: string;
  source: string;
  license: string;
  url: string;
}

export interface Level {
  field: string;
  title: string;
}

export interface RegionInfo {
  name: string;
  osm_timestamp: string | null;
  generated: string;
  levels: Level[];
  files: { names: string; stats: string; tiles?: string };
}

export interface Manifest {
  version: number;
  default: string;
  regions: Record<string, RegionInfo>;
  licenses: License[];
}

export interface Namesake {
  label?: string;
  description?: string;
  kind?: Kind;
  gender?: Gender;
  born?: number;
  died?: number;
  wiki?: string;
}

export interface NamesFile {
  version: number;
  region: string;
  osm_timestamp: string | null;
  fields: string[];
  rows: unknown[][];
  namesakes: Record<string, Namesake>;
}

export interface AreaStats {
  name: string;
  streets: number;
  known: number;
  persons: number;
  f: number;
  m: number;
}

export interface Stats {
  version: number;
  region: string;
  generated: string;
  osm_timestamp: string | null;
  counts: {
    ways: number;
    streets: number;
    names: number;
    duplicate_names: number;
    duplicate_streets: number;
    paths: number;
    outside: number;
  };
  classes: Record<string, number>;
  generics: [string, number][];
  top_duplicates: [string, number][];
  namesakes: {
    known: number;
    persons: number;
    f: number;
    m: number;
    x: number;
    multiple: number;
    kinds: Record<string, number>;
    sources: Record<string, number>;
  };
  levels: Record<string, AreaStats[]>;
  checks: Record<string, string[]>;
}

/** One street (several OSM ways with the same name joined), as the map works with it. */
export interface Street {
  id: string;
  name: string;
  areas: Record<string, string | null>;
  length: number;
  lon: number;
  lat: number;
  bbox: [number, number, number, number];
  generic: string;
  cls: StreetClass;
  namesakes: string[];
  gender: Gender | null;
  kind: Kind | null;
  count: number;
}
