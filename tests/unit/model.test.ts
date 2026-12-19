import { describe, expect, it } from "vitest";
import { countBy, groupByName, parseStreets, unionBbox, womenShareByArea } from "../../src/data/model";
import type { NamesFile } from "../../src/data/types";

const file: NamesFile = {
  version: 1,
  region: "test",
  osm_timestamp: null,
  fields: ["id", "name", "district", "length", "lon", "lat", "bbox", "generic", "class", "namesakes", "gender", "kind", "count", "future"],
  rows: [
    ["w1", "Rosa-Luxemburg-Platz", "Mitte", 300, 13.41, 52.52, [13.4, 52.51, 13.42, 52.53], "platz", "square", ["Q7231"], "f", "person", 1, "x"],
    ["w2", "Goethestraße", "Mitte", 800, 13.3, 52.5, [13.29, 52.49, 13.31, 52.51], "straße", "street", ["Q5879"], "m", "person", 2, null],
    ["w3", "Goethestraße", "Pankow", 1200, 13.4, 52.6, [13.39, 52.59, 13.41, 52.61], "straße", "street", ["Q5879"], "m", "person", 2, null],
    ["w4", "Hauptweg", null, 90, 13.5, 52.4, null, "weg", "path", null, null, null, 1, null],
  ],
  namesakes: {},
};

describe("parseStreets", () => {
  const streets = parseStreets(file, ["district", "locality"]);

  it("reads the columns by name and tolerates unknown or missing ones", () => {
    expect(streets[0]).toMatchObject({ id: "w1", cls: "square", gender: "f", namesakes: ["Q7231"] });
    expect(streets[0]?.areas).toEqual({ district: "Mitte", locality: null });
    expect(streets[3]?.bbox).toEqual([13.5, 52.4, 13.5, 52.4]);
    expect(streets[3]?.namesakes).toEqual([]);
  });

  it("groups by name, longest street first", () => {
    const goethe = groupByName(streets).find((e) => e.name === "Goethestraße");
    expect(goethe?.streets.map((s) => s.id)).toEqual(["w3", "w2"]);
    expect(goethe?.length).toBe(2000);
    expect(goethe?.key).toBe("goethestrasse");
  });

  it("computes bounding boxes, counts and women's share", () => {
    expect(unionBbox(streets.slice(1, 3))).toEqual([13.29, 52.49, 13.41, 52.61]);
    expect(countBy(streets, (s) => s.generic)).toEqual([["straße", 2], ["platz", 1], ["weg", 1]]);
    expect(womenShareByArea(streets, "district")).toEqual([
      { area: "Mitte", women: 1, men: 1, share: 0.5 },
      { area: "Pankow", women: 0, men: 1, share: 0 },
    ]);
  });
});
