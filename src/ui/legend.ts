// Legend (top right): title, colour theme, classes with counts, paths switch, data notes.
import type { App } from "../app";
import { fmtDate, fmtInt, fmtPercent } from "../format";
import { THEMES, classCounts, theme } from "../map/themes";
import type { ThemeId } from "../map/themes";
import { T } from "../texts";
import { byId, esc } from "./html";

export function setupLegend(app: App): void {
  const chips = byId("theme-chips");
  chips.innerHTML = THEMES.map(
    (t) => `<button type="button" class="chip" data-theme="${t.id}">${esc(t.title)}</button>`,
  ).join("");
  chips.addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-theme]");
    if (b) app.set({ theme: b.dataset.theme as ThemeId });
  });
  const paths = byId<HTMLInputElement>("toggle-paths");
  paths.addEventListener("change", () => app.set({ paths: paths.checked }));
  byId("open-analysis").addEventListener("click", () => app.set({ analysis: !app.state.analysis }));
  const toggle = byId("legend-toggle");
  toggle.addEventListener("click", () => {
    const legend = byId("legend");
    const collapsed = legend.classList.toggle("is-collapsed");
    toggle.setAttribute("aria-expanded", String(!collapsed));
  });
  if (window.matchMedia("(max-width: 760px)").matches) toggle.click();
}

export function renderLegend(app: App): void {
  const t = theme(app.state.theme);
  for (const b of byId("theme-chips").querySelectorAll<HTMLButtonElement>("button")) {
    b.classList.toggle("is-active", b.dataset.theme === t.id);
    b.setAttribute("aria-pressed", String(b.dataset.theme === t.id));
  }
  byId("theme-hint").textContent = t.hint;
  const streets = app.visibleStreets();
  const counts = classCounts(t, streets);
  byId("legend-items").innerHTML = t.classes
    .map(
      (c, i) => `<li><span class="swatch" style="background:${c.color}"></span>
        <span class="legend-label">${esc(c.label)}</span>
        <span class="legend-count">${fmtInt(counts[i] ?? 0)}</span></li>`,
    )
    .join("");
  byId<HTMLInputElement>("toggle-paths").checked = app.state.paths;
  byId("open-analysis").classList.toggle("is-active", app.state.analysis);

  const known = streets.filter((s) => s.namesakes.length).length;
  const stand = app.region.osm_timestamp ? T.dataAsOf(fmtDate(app.region.osm_timestamp)) : "";
  byId("legend-sub").textContent = [app.regionName, stand].filter(Boolean).join(" · ");
  byId("legend-foot").innerHTML = [
    esc(T.coverage(fmtPercent(streets.length ? known / streets.length : 0))),
    `Daten: <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap-Mitwirkende</a> (ODbL), <a href="https://www.wikidata.org" target="_blank" rel="noreferrer">Wikidata</a> (CC0)`,
  ].join("<br>");
}
