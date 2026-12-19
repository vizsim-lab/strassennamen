/// <reference types="vitest/config" />
// Dev server, build and unit tests of the map (pattern from vizsim-lab/zaehlkarte).
//
// Two deviations from the Vite defaults, both as in the Zählkarte:
//  1. MapLibre is NOT bundled (maplibreExternal). It looks for its worker next to its own file at
//     runtime (import.meta.url); bundled, the map stays empty without any error. The three .mjs
//     files are copied to dist/lib/ with their version in the path, and an import map resolves the
//     bare import "maplibre-gl".
//  2. appType "mpa": the SPA fallback would answer every unknown path with index.html and status
//     200 – a missing data file would then look like broken JSON instead of a 404.
// The map data live in public/data/ (built by the pipeline) and are copied unchanged to dist/data/.
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { defineConfig, type Plugin } from "vite";

const require = createRequire(import.meta.url);
const ML_PKG = require.resolve("maplibre-gl/package.json");
const ML_DIR = `lib/maplibre-gl@${(require(ML_PKG) as { version: string }).version}`;
// Since 6.2x the shared chunk is empty; copy and preload only files with content.
const ML_FILES = ["maplibre-gl.mjs", "maplibre-gl-shared.mjs", "maplibre-gl-worker.mjs"].filter(
  (f) => statSync(join(dirname(ML_PKG), "dist", f)).size > 0,
);
const ML_PRELOAD = ML_FILES.filter((f) => !f.includes("worker"));

function maplibreExternal(): Plugin {
  return {
    name: "strassennamen:maplibre-external",
    apply: "build",
    config: () => ({ build: { rolldownOptions: { external: ["maplibre-gl"] } } }),
    transformIndexHtml: () => [
      // The import map has to come before the first module.
      {
        tag: "script",
        attrs: { type: "importmap" },
        injectTo: "head-prepend",
        children: JSON.stringify({ imports: { "maplibre-gl": `./${ML_DIR}/maplibre-gl.mjs` } }),
      },
      // Without preloading, the browser discovers MapLibre only after parsing the bundle.
      ...ML_PRELOAD.map((f) => ({
        tag: "link",
        attrs: { rel: "modulepreload", href: `./${ML_DIR}/${f}` },
        injectTo: "head-prepend" as const,
      })),
    ],
    writeBundle(options) {
      const dir = options.dir ?? "dist";
      mkdirSync(join(dir, ML_DIR), { recursive: true });
      for (const f of ML_FILES) {
        // We do not ship .map files, so drop the reference (avoids 404s in the dev tools).
        const code = readFileSync(join(dirname(ML_PKG), "dist", f), "utf8").replace(
          /\/\/# sourceMappingURL=\S+\s*$/,
          "",
        );
        writeFileSync(join(dir, ML_DIR, f), code);
      }
    },
  };
}

export default defineConfig({
  base: "./", // served under vizsim-lab.github.io/strassennamen/; relative works everywhere
  appType: "mpa", // see 2. above
  server: { watch: { ignored: ["**/pipeline/**", "**/test-results/**", "**/playwright-report/**"] } },
  // Dev: load MapLibre straight from node_modules instead of pre-bundling it (worker next to it).
  optimizeDeps: { exclude: ["maplibre-gl"] },
  plugins: [maplibreExternal()],
  test: { include: ["tests/unit/**/*.test.ts"], environment: "node" },
});
