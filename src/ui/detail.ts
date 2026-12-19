// Side panel for one name: its namesake(s) and every street that carries it.
import type { App } from "../app";
import type { Namesake, Street } from "../data/types";
import { fmtLength, fmtYears } from "../format";
import { CLASS_LABEL, GENDER_LABEL, KIND_LABEL, T } from "../texts";
import { esc } from "./html";

const osmWay = (id: string) => id.replace(/^w/, "");

function namesakeCard(qid: string, n: Namesake | undefined, streets: number, total: number): string {
  const title = n?.label ?? qid;
  const link = n?.wiki ? `<a href="${esc(n.wiki)}" target="_blank" rel="noreferrer">${esc(title)}</a>` : esc(title);
  const years = fmtYears(n?.born, n?.died);
  const tags = [
    n?.kind ? KIND_LABEL[n.kind] : null,
    n?.kind === "person" && n.gender ? GENDER_LABEL[n.gender] : null,
    streets < total ? `${streets} von ${total} Straßenzügen` : null,
  ].filter(Boolean);
  return `<div class="namesake">
    <div class="namesake-title">${link}${years ? ` <span class="muted">(${esc(years)})</span>` : ""}</div>
    ${n?.description ? `<p class="namesake-text">${esc(n.description)}</p>` : ""}
    <div class="tags">${tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")}
      <a class="tag tag--link" href="https://www.wikidata.org/wiki/${esc(qid)}" target="_blank" rel="noreferrer">${esc(T.inWikidata)}</a>
    </div>
  </div>`;
}

function place(app: App, s: Street): [string, string] {
  const [first, second] = app.levels;
  const main = (first && s.areas[first.field]) || "–";
  const sub = (second && s.areas[second.field]) || "";
  return [main, sub];
}

export function renderDetail(app: App, container: HTMLElement): void {
  const { name, id } = app.state;
  const entry = name ? app.entry(name) : undefined;
  if (!name || !entry) {
    container.innerHTML = "";
    return;
  }
  const streets = entry.streets;
  const selected = id ? streets.find((s) => s.id === id) : undefined;

  const counts = new Map<string, number>();
  for (const s of streets) for (const q of s.namesakes) counts.set(q, (counts.get(q) ?? 0) + 1);
  const namesakes = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const cards = namesakes.length
    ? namesakes.map(([q, n]) => namesakeCard(q, app.namesakes[q], n, streets.length)).join("")
    : `<p class="muted">${esc(T.noNamesake)}</p>`;

  const rows = streets.map((s) => {
    const [main, sub] = place(app, s);
    const cls = s.cls === "street" ? "" : ` · ${CLASS_LABEL[s.cls]}`;
    return `<tr class="${s.id === selected?.id ? "is-selected" : ""}">
      <td><button type="button" class="link-button" data-street="${esc(s.id)}" title="${esc(T.zoomTo(main))}">${esc(main)}</button>
        ${sub ? `<div class="muted small">${esc(sub)}</div>` : ""}</td>
      <td class="num">${fmtLength(s.length)}${esc(cls)}</td>
    </tr>`;
  });

  const links = selected
    ? `<div class="links">
        <a href="https://www.openstreetmap.org/way/${esc(osmWay(selected.id))}" target="_blank" rel="noreferrer">${esc(T.inOsm)}</a>
        <a href="https://www.openstreetmap.org/edit?way=${esc(osmWay(selected.id))}" target="_blank" rel="noreferrer">${esc(T.editOsm)}</a>
      </div>`
    : "";

  container.innerHTML = `
    <header class="side-head">
      <div>
        <div class="kicker">Straßenname</div>
        <h2>${esc(name)}</h2>
        <p class="side-sub">${esc(T.streetsIn(streets.length, app.regionName))} · ${fmtLength(entry.length)}</p>
      </div>
      <button type="button" class="icon-button" data-close aria-label="${esc(T.close)}">×</button>
    </header>
    <section>
      <div class="section-title">${esc(T.namedAfter)}</div>
      ${cards}
    </section>
    <section>
      <div class="section-title row-between">${esc(T.where)}
        <button type="button" class="link-button" data-show-all>${esc(T.showAll)}</button></div>
      <table class="occurrences"><tbody>${rows.join("")}</tbody></table>
      ${links}
    </section>`;
}
