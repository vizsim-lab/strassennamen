// Search panel (top left): input, search mode and the list of matching names.
import type { App } from "../app";
import { search } from "../data/search";
import type { SearchMode } from "../data/search";
import { fmtInt } from "../format";
import { T } from "../texts";
import { byId, esc } from "./html";

const MODES: SearchMode[] = ["contains", "prefix", "exact"];
let firstHit: string | null = null;

export function setupSearch(app: App): void {
  const input = byId<HTMLInputElement>("search-input");
  const modes = byId("search-modes");
  input.value = app.state.query;
  modes.innerHTML = MODES.map(
    (m) => `<button type="button" class="chip" data-mode="${m}">${esc(T.modes[m])}</button>`,
  ).join("");

  let timer: ReturnType<typeof setTimeout> | undefined;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => app.set({ query: input.value, name: null, id: null, analysis: false }), 120);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && firstHit) {
      clearTimeout(timer);
      app.set({ query: input.value, name: firstHit, id: null, analysis: false }, { zoom: "name" });
    } else if (e.key === "Escape") {
      input.value = "";
      app.set({ query: "", name: null, id: null });
    }
  });
  byId("search-clear").addEventListener("click", () => {
    input.value = "";
    app.set({ query: "", name: null, id: null });
    input.focus();
  });
  modes.addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-mode]");
    if (b) app.set({ mode: b.dataset.mode as SearchMode, name: null, id: null });
  });
  byId("search-results").addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-name]");
    if (b?.dataset.name) app.set({ name: b.dataset.name, id: null, analysis: false }, { zoom: "name" });
  });
}

export function renderSearch(app: App): void {
  const { query, mode, name } = app.state;
  const input = byId<HTMLInputElement>("search-input");
  if (document.activeElement !== input && input.value !== query) input.value = query;
  byId("search-clear").hidden = !query;
  for (const b of byId("search-modes").querySelectorAll<HTMLButtonElement>("button")) {
    b.classList.toggle("is-active", b.dataset.mode === mode);
    b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  }
  const box = byId("search-results");
  const result = query ? search(app.entries(), query, mode) : null;
  firstHit = result?.hits[0]?.name ?? null;
  if (!result || name || app.state.analysis) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  if (!result.names) {
    box.innerHTML = `<p class="muted">${esc(T.noHits)}</p>`;
    return;
  }
  const summary = `${fmtInt(result.names)} ${result.names === 1 ? "Name" : "Namen"} · ${fmtInt(result.streets)} ${
    result.streets === 1 ? "Straßenzug" : "Straßenzüge"
  }`;
  const field = app.levels[0]?.field;
  const items = result.hits.map((e) => {
    const areas = field ? [...new Set(e.streets.map((s) => s.areas[field]).filter(Boolean))] : [];
    const where = areas.length > 3 ? `${areas.slice(0, 3).join(", ")} …` : areas.join(", ");
    return `<li><button type="button" class="hit" data-name="${esc(e.name)}">
      <span class="hit-name">${esc(e.name)}</span>
      <span class="badge">${e.streets.length}×</span>
      <span class="hit-where">${esc(where)}</span>
    </button></li>`;
  });
  const more = result.names > result.hits.length ? `<p class="muted">… und ${fmtInt(result.names - result.hits.length)} weitere</p>` : "";
  box.innerHTML = `<p class="result-summary">${summary}</p><ul class="hits">${items.join("")}</ul>${more}`;
}
