// What the street colours mean (pure): one theme at a time, each a list of classes. The same
// definition drives the MapLibre expression and the legend, so both always agree.
import type { ExpressionSpecification } from "maplibre-gl";
import type { Street } from "../data/types";
import { GENDER_LABEL, KIND_LABEL } from "../texts";

export type ThemeId = "count" | "generic" | "gender" | "kind";

export interface ThemeClass {
  label: string;
  color: string;
  test: (s: Street) => boolean;
}

export interface Theme {
  id: ThemeId;
  title: string;
  hint: string;
  classes: ThemeClass[]; // the first matching class wins; the last one catches the rest
  expression: ExpressionSpecification;
}

const REST = "#a7aeb8";
const BLUES = ["#93c5fd", "#3b82f6", "#1d4ed8", "#1e3a8a"];

const COUNT: Theme = {
  id: "count",
  title: "Mehrfachnamen",
  hint: "Wie viele Straßenzüge in der Stadt denselben Namen tragen.",
  classes: [
    { label: "10 und mehr", color: BLUES[3]!, test: (s) => s.count >= 10 },
    { label: "5 bis 9", color: BLUES[2]!, test: (s) => s.count >= 5 },
    { label: "3 bis 4", color: BLUES[1]!, test: (s) => s.count >= 3 },
    { label: "2", color: BLUES[0]!, test: (s) => s.count === 2 },
    { label: "einmalig", color: REST, test: () => true },
  ],
  expression: ["step", ["get", "count"], REST, 2, BLUES[0]!, 3, BLUES[1]!, 5, BLUES[2]!, 10, BLUES[3]!],
};

const GENERIC_COLORS: [string, string, string[]][] = [
  ["Straße", "#94a3b8", ["straße"]],
  ["Weg", "#16a34a", ["weg"]],
  ["Allee", "#d97706", ["allee"]],
  ["Platz", "#dc2626", ["platz"]],
  ["Damm, Chaussee", "#7c3aed", ["damm", "chaussee"]],
  ["Ufer", "#0891b2", ["ufer"]],
  ["Am …, Unter den …", "#db2777", ["präposition"]],
];

const GENERIC: Theme = {
  id: "generic",
  title: "Grundwort",
  hint: "Die Endung des Namens: Straße, Weg, Allee, Platz …",
  classes: [
    ...GENERIC_COLORS.map(([label, color, values]) => ({
      label,
      color,
      test: (s: Street) => values.includes(s.generic),
    })),
    { label: "andere", color: "#475569", test: () => true },
  ],
  expression: [
    "match",
    ["get", "generic"],
    ...GENERIC_COLORS.flatMap(([, color, values]) => [values, color]),
    "#475569",
  ] as unknown as ExpressionSpecification,
};

const GENDER_COLORS: [keyof typeof GENDER_LABEL, string][] = [
  ["f", "#c026d3"],
  ["m", "#2563eb"],
  ["+", "#0d9488"],
  ["x", "#ea580c"],
];

const GENDER: Theme = {
  id: "gender",
  title: "Geschlecht",
  hint: "Nach Personen benannte Straßen, laut Wikidata.",
  classes: [
    ...GENDER_COLORS.map(([g, color]) => ({
      label: GENDER_LABEL[g],
      color,
      test: (s: Street) => s.kind === "person" && s.gender === g,
    })),
    { label: "keine Person oder unbekannt", color: "#c9ced6", test: () => true },
  ],
  expression: [
    "case",
    ["!=", ["get", "kind"], "person"],
    "#c9ced6",
    ["match", ["get", "gender"], ...GENDER_COLORS.flatMap(([g, c]) => [g, c]), "#c9ced6"],
  ] as unknown as ExpressionSpecification,
};

const KIND_COLORS: [keyof typeof KIND_LABEL, string][] = [
  ["person", "#2563eb"],
  ["place", "#16a34a"],
  ["water", "#0891b2"],
  ["nature", "#65a30d"],
  ["event", "#d97706"],
  ["organisation", "#7c3aed"],
  ["structure", "#a16207"],
  ["other", "#64748b"],
];

const KIND: Theme = {
  id: "kind",
  title: "Namensgeber",
  hint: "Wonach die Straße benannt ist, laut OSM und Wikidata.",
  classes: [
    ...KIND_COLORS.map(([k, color]) => ({ label: KIND_LABEL[k], color, test: (s: Street) => s.kind === k })),
    { label: "nicht verknüpft", color: "#d5d9df", test: () => true },
  ],
  expression: [
    "match",
    ["coalesce", ["get", "kind"], "none"],
    ...KIND_COLORS.flatMap(([k, c]) => [k, c]),
    "#d5d9df",
  ] as unknown as ExpressionSpecification,
};

export const THEMES: Theme[] = [COUNT, GENERIC, GENDER, KIND];

export function theme(id: string | null | undefined): Theme {
  return THEMES.find((t) => t.id === id) ?? COUNT;
}

/** Streets per class of a theme (each street in its first matching class). */
export function classCounts(t: Theme, streets: Street[]): number[] {
  const counts = t.classes.map(() => 0);
  for (const s of streets) {
    const i = t.classes.findIndex((c) => c.test(s));
    if (i >= 0) counts[i] = (counts[i] ?? 0) + 1;
  }
  return counts;
}
