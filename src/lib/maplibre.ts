// The ONE place where MapLibre is imported.
//
// Since v6 MapLibre is ESM-only. In the build "maplibre-gl" is NOT bundled but resolved through an
// import map to a versioned copy of its three .mjs files (vite.config.ts, maplibreExternal):
// MapLibre finds its worker next to its own file at runtime (import.meta.url), and main thread and
// worker share the same -shared.mjs.
export * from "maplibre-gl";
