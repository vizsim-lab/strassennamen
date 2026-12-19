// Pure functions on the map data (no DOM, no map): tested in tests/unit/.
import type { Gender, Kind, NamesFile, Street, StreetClass } from "./types";
import { searchForm } from "./search";

/** All streets with the same name in the region. */
export interface NameEntry {
  name: string;
  key: string; // search form of the name
  streets: Street[];
  length: number;
}

const BBOX_SIZE = 4;

function isBbox(v: unknown): v is [number, number, number, number] {
  return Array.isArray(v) && v.length === BBOX_SIZE && v.every((x) => typeof x === "number");
}

/** Turn the table of names.json into street objects. Unknown or missing columns stay empty. */
export function parseStreets(file: NamesFile, levelFields: string[]): Street[] {
  const col = new Map(file.fields.map((f, i) => [f, i]));
  const get = (row: unknown[], field: string): unknown => {
    const i = col.get(field);
    return i === undefined ? undefined : row[i];
  };
  return file.rows.map((row) => {
    const bbox = get(row, "bbox");
    const lon = Number(get(row, "lon"));
    const lat = Number(get(row, "lat"));
    const namesakes = get(row, "namesakes");
    return {
      id: String(get(row, "id")),
      name: String(get(row, "name")),
      areas: Object.fromEntries(levelFields.map((f) => [f, (get(row, f) as string | null) ?? null])),
      length: Number(get(row, "length") ?? 0),
      lon,
      lat,
      bbox: isBbox(bbox) ? bbox : [lon, lat, lon, lat],
      generic: String(get(row, "generic") ?? "sonstige"),
      cls: (get(row, "class") as StreetClass | undefined) ?? "street",
      namesakes: Array.isArray(namesakes) ? namesakes.map(String) : [],
      gender: (get(row, "gender") as Gender | null | undefined) ?? null,
      kind: (get(row, "kind") as Kind | null | undefined) ?? null,
      count: Number(get(row, "count") ?? 1),
    };
  });
}

/** Group streets by name; the streets of a name are sorted by length, longest first. */
export function groupByName(streets: Street[]): NameEntry[] {
  const byName = new Map<string, Street[]>();
  for (const s of streets) {
    const list = byName.get(s.name);
    if (list) list.push(s);
    else byName.set(s.name, [s]);
  }
  return [...byName.entries()].map(([name, list]) => {
    list.sort((a, b) => b.length - a.length);
    return { name, key: searchForm(name), streets: list, length: list.reduce((n, s) => n + s.length, 0) };
  });
}

/** Bounding box around several streets. */
export function unionBbox(streets: Street[]): [number, number, number, number] {
  const first = streets[0];
  if (!first) throw new Error("unionBbox needs at least one street");
  const box: [number, number, number, number] = [...first.bbox];
  for (const s of streets) {
    box[0] = Math.min(box[0], s.bbox[0]);
    box[1] = Math.min(box[1], s.bbox[1]);
    box[2] = Math.max(box[2], s.bbox[2]);
    box[3] = Math.max(box[3], s.bbox[3]);
  }
  return box;
}

/** Count streets per value of a key, most frequent first (ties by value). */
export function countBy<T>(items: T[], key: (item: T) => string | null): [string, number][] {
  const counts = new Map<string, number>();
  for (const item of items) {
    const k = key(item);
    if (k !== null) counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "de"));
}

/** Share of streets named after women among those named after a woman or a man, per area. */
export function womenShareByArea(
  streets: Street[],
  field: string,
): { area: string; women: number; men: number; share: number }[] {
  const per = new Map<string, { women: number; men: number }>();
  for (const s of streets) {
    const area = s.areas[field];
    if (!area || s.kind !== "person" || (s.gender !== "f" && s.gender !== "m")) continue;
    const c = per.get(area) ?? { women: 0, men: 0 };
    if (s.gender === "f") c.women += 1;
    else c.men += 1;
    per.set(area, c);
  }
  return [...per.entries()]
    .map(([area, c]) => ({ area, ...c, share: c.women / (c.women + c.men) }))
    .sort((a, b) => b.share - a.share || a.area.localeCompare(b.area, "de"));
}
