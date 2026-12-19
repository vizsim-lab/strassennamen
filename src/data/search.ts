// Search over street names (pure). `searchForm` must match `search_form` in
// pipeline/src/strassennamen/names.py; both are tested against tests/cases/search_form.json.
import type { NameEntry } from "./model";

const UMLAUTS: Record<string, string> = { ä: "ae", ö: "oe", ü: "ue", ß: "ss" };

/** Lower case, umlauts spelled out, letters and digits only, "str" expanded to "strasse". */
export function searchForm(name: string): string {
  const s = name
    .toLowerCase()
    .replace(/[äöüß]/g, (c) => UMLAUTS[c] ?? c)
    .normalize("NFKD")
    .replace(/\p{M}/gu, "");
  return s
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .map((w) => (w.endsWith("str") ? `${w.slice(0, -3)}strasse` : w))
    .join(" ");
}

export type SearchMode = "contains" | "prefix" | "exact";

export interface SearchResult {
  hits: NameEntry[]; // at most `limit`, best first
  names: number; // all matching names
  streets: number; // all matching streets
}

function rank(entry: NameEntry, q: string): number {
  if (entry.key === q) return 0;
  if (entry.key.startsWith(q)) return 1;
  if (entry.key.split(" ").some((w) => w.startsWith(q))) return 2;
  return 3;
}

/**
 * Names matching the query. Exact matches come first, then names starting with the query, then
 * names with a word starting with it, then the rest; within each group more streets first.
 */
export function search(entries: NameEntry[], query: string, mode: SearchMode, limit = 100): SearchResult {
  const q = searchForm(query);
  if (!q) return { hits: [], names: 0, streets: 0 };
  const compact = q.replace(/ /g, "");
  const matches = entries.filter((e) => {
    if (mode === "exact") return e.key === q;
    if (mode === "prefix") return e.key.startsWith(q);
    // "Eisenbahn" also finds "Eisenbahnstraße"; "berliner str" finds "Berliner Straße"
    return e.key.includes(q) || e.key.replace(/ /g, "").includes(compact);
  });
  matches.sort(
    (a, b) =>
      rank(a, q) - rank(b, q) || b.streets.length - a.streets.length || a.name.localeCompare(b.name, "de"),
  );
  return {
    hits: matches.slice(0, limit),
    names: matches.length,
    streets: matches.reduce((n, e) => n + e.streets.length, 0),
  };
}
