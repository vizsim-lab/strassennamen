import { describe, expect, it } from "vitest";
import { classCounts, theme, THEMES } from "../../src/map/themes";
import { DEFAULT_STATE, parseHash, toHash } from "../../src/permalink";
import type { Street } from "../../src/data/types";

describe("permalink", () => {
  it("round-trips the view state and the map position", () => {
    const state = { ...DEFAULT_STATE, query: "Berliner Str", name: "Berliner Straße", id: "w42", theme: "gender" as const, paths: true };
    const hash = toHash(state, { zoom: 12.5, lat: 52.52, lon: 13.4 });
    expect(hash).toContain("q=Berliner%20Str");
    const back = parseHash(`#${hash}`);
    expect(back.state).toEqual(state);
    expect(back.view).toEqual({ zoom: 12.5, lat: 52.52, lon: 13.4 });
  });

  it("falls back to defaults for unknown or broken values", () => {
    const { state, view } = parseHash("#m=x&t=nonsense&map=abc");
    expect(state).toEqual(DEFAULT_STATE);
    expect(view).toBeNull();
    expect(toHash(DEFAULT_STATE, null)).toBe("");
  });
});

describe("themes", () => {
  const s = (over: Partial<Street>): Street => ({
    id: "w1", name: "X", areas: {}, length: 1, lon: 0, lat: 0, bbox: [0, 0, 0, 0], generic: "straße",
    cls: "street", namesakes: [], gender: null, kind: null, count: 1, ...over,
  });

  it("counts every street in exactly one class", () => {
    const streets = [s({ count: 12 }), s({ count: 2 }), s({ count: 1 }), s({ count: 7 })];
    for (const t of THEMES) {
      expect(classCounts(t, streets).reduce((a, b) => a + b, 0)).toBe(streets.length);
    }
    expect(classCounts(theme("count"), streets)).toEqual([1, 1, 0, 1, 1]);
  });

  it("only counts persons by gender", () => {
    const streets = [s({ kind: "person", gender: "f" }), s({ kind: "place", gender: "f" }), s({ kind: "person", gender: "+" })];
    expect(classCounts(theme("gender"), streets)).toEqual([1, 0, 1, 0, 1]);
  });

  it("uses the count theme for unknown ids", () => {
    expect(theme("nope").id).toBe("count");
  });
});
