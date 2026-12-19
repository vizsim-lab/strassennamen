import { describe, expect, it } from "vitest";
import cases from "../cases/search_form.json";
import { groupByName } from "../../src/data/model";
import { search, searchForm } from "../../src/data/search";
import type { Street } from "../../src/data/types";

const street = (id: string, name: string): Street => ({
  id,
  name,
  areas: {},
  length: 100,
  lon: 13.4,
  lat: 52.5,
  bbox: [13.4, 52.5, 13.41, 52.51],
  generic: "straße",
  cls: "street",
  namesakes: [],
  gender: null,
  kind: null,
  count: 1,
});

const entries = groupByName([
  street("w1", "Berliner Straße"),
  street("w2", "Berliner Straße"),
  street("w3", "Berliner Allee"),
  street("w4", "Eisenbahnstraße"),
  street("w5", "An der Eisenbahn"),
  street("w6", "Neue Berliner Straße"),
  street("w7", "Köpenicker Straße"),
]);

describe("searchForm", () => {
  it("matches the cases shared with the pipeline", () => {
    for (const [name, expected] of cases as [string, string][]) expect(searchForm(name), name).toBe(expected);
  });
});

describe("search", () => {
  it("finds parts of names and ranks exact matches first", () => {
    const r = search(entries, "berliner straße", "contains");
    expect(r.hits.map((e) => e.name)).toEqual(["Berliner Straße", "Neue Berliner Straße"]);
    expect(r.streets).toBe(3);
  });

  it("finds compounds like the old notebook (*Eisenbahn*)", () => {
    const r = search(entries, "Eisenbahn", "contains");
    expect(r.hits.map((e) => e.name)).toEqual(["Eisenbahnstraße", "An der Eisenbahn"]);
  });

  it("understands abbreviations and spelled-out umlauts", () => {
    expect(search(entries, "Berliner Str.", "exact").names).toBe(1);
    expect(search(entries, "koepenicker", "prefix").hits[0]?.name).toBe("Köpenicker Straße");
  });

  it("prefix and exact modes are stricter", () => {
    expect(search(entries, "berliner", "prefix").hits.map((e) => e.name)).toEqual([
      "Berliner Straße",
      "Berliner Allee",
    ]);
    expect(search(entries, "berliner", "exact").names).toBe(0);
    expect(search(entries, "", "contains").names).toBe(0);
  });
});
