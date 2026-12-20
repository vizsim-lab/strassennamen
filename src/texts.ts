// User-facing texts. The map speaks German; an English version can add a second table here.
import type { Gender, Kind, StreetClass } from "./data/types";

export const CLASS_LABEL: Record<StreetClass, string> = {
  street: "Straße",
  square: "Platz",
  path: "Weg",
};

export const KIND_LABEL: Record<Kind, string> = {
  person: "Person",
  place: "Ort",
  water: "Gewässer",
  nature: "Natur",
  event: "Ereignis",
  organisation: "Organisation",
  structure: "Bauwerk",
  other: "Sonstiges",
};

export const GENDER_LABEL: Record<Gender, string> = {
  f: "Frau",
  m: "Mann",
  x: "divers",
  "+": "mehrere Personen",
};

/** Generic part as shown in the analysis: "weg" -> "-weg"; the two catch-all groups get words. */
export function genericLabel(generic: string): string {
  if (generic === "präposition") return "Am …, Unter den …";
  if (generic === "sonstige") return "ohne Grundwort";
  return `-${generic}`;
}

export const T = {
  appTitle: "Straßennamen",
  searchPlaceholder: "Straßenname suchen …",
  modes: { contains: "enthält", prefix: "beginnt mit", exact: "genau" },
  noHits: "Kein Straßenname gefunden.",
  close: "Schließen",
  streetsIn: (n: number, region: string) => `${n === 1 ? "1 Straßenzug" : `${n} Straßenzüge`} in ${region}`,
  namedAfter: "Benannt nach",
  noNamesake: "Kein Namensgeber verknüpft.",
  where: "Wo",
  showAll: "Alle zeigen",
  zoomTo: (place: string) => `Auf ${place} zoomen`,
  inOsm: "In OpenStreetMap",
  editOsm: "In OSM ergänzen",
  inWikidata: "Wikidata",
  wikipedia: "Wikipedia",
  analysis: "Auswertung",
  openAnalysis: "Auswertung ›",
  topDuplicates: "Am häufigsten mehrfach vergeben",
  generics: "Grundwörter",
  womenShare: (level: string) => `Frauenanteil je ${level}`,
  womenShareNote: "Anteil der Straßenzüge nach Frauen an allen nach Frauen oder Männern benannten.",
  namesakes: "Namensgeber",
  coverage: (share: string) => `Namensgeber bekannt: ${share}`,
  overall: (region: string) => `${region} gesamt`,
  checks: "Prüfungen",
  checkSelfRef: "Namensgeber zeigt auf die Straße selbst",
  pathsToggle: "benannte Fuß- und Parkwege zeigen",
  dataAsOf: (date: string) => `OSM-Stand ${date}`,
  noData:
    "Noch keine Kartendaten. Sie entstehen im Workflow „Build data“ und liegen dann als Release-Asset bereit.",
  loadError: "Die Kartendaten ließen sich nicht laden.",
  mapUnavailable:
    "Dieser Browser kann die Karte nicht anzeigen, ihm fehlt WebGL2. Meist hilft ein aktueller Browser oder eingeschaltete Hardwarebeschleunigung.",
  versionMismatch: "Die Kartendaten passen nicht zu dieser Version der Karte.",
} as const;
