// Side panel "Auswertung": the figures behind the map, for the streets currently shown.
import type { App } from "../app";
import { countBy, womenShareByArea } from "../data/model";
import { fmtInt, fmtPercent } from "../format";
import { KIND_LABEL, T, genericLabel } from "../texts";
import { barRow, esc } from "./html";

const TOP = 15;

export function renderAnalysis(app: App, container: HTMLElement): void {
  const streets = app.visibleStreets().filter((s) => s.cls !== "path");
  const entries = app.entries().filter((e) => e.streets.some((s) => s.cls !== "path"));

  const duplicates = entries
    .map((e) => [e.name, e.streets.filter((s) => s.cls !== "path").length] as const)
    .filter(([, n]) => n > 1)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "de"))
    .slice(0, TOP);
  const maxDup = duplicates[0]?.[1] ?? 0;

  const generics = countBy(streets, (s) => s.generic).slice(0, 10);
  const maxGen = generics[0]?.[1] ?? 0;

  const level = app.levels[0];
  const shares = level ? womenShareByArea(streets, level.field) : [];
  const women = shares.reduce((n, a) => n + a.women, 0);
  const men = shares.reduce((n, a) => n + a.men, 0);
  const overall = women + men ? women / (women + men) : 0;
  const maxShare = Math.max(overall, ...shares.map((a) => a.share));

  const known = streets.filter((s) => s.namesakes.length).length;
  const kinds = countBy(streets, (s) => (s.namesakes.length ? (s.kind ?? "other") : null));
  const maxKind = kinds[0]?.[1] ?? 0;
  const selfRefs = app.stats?.checks?.["namesake_is_street"] ?? [];

  container.innerHTML = `
    <header class="side-head">
      <div>
        <div class="kicker">${esc(app.regionName)}</div>
        <h2>${esc(T.analysis)}</h2>
        <p class="side-sub">${fmtInt(streets.length)} Straßenzüge, ${fmtInt(entries.length)} Namen</p>
      </div>
      <button type="button" class="icon-button" data-close aria-label="${esc(T.close)}">×</button>
    </header>
    <section>
      <div class="section-title">${esc(T.topDuplicates)}</div>
      <ul class="bars">${duplicates
        .map(([name, n]) => barRow(name, n, maxDup, `${n}×`, `data-name="${esc(name)}" role="button" tabindex="0"`))
        .join("")}</ul>
    </section>
    <section>
      <div class="section-title">${esc(T.generics)}</div>
      <ul class="bars">${generics.map(([g, n]) => barRow(genericLabel(g), n, maxGen, fmtInt(n))).join("")}</ul>
    </section>
    ${
      level && shares.length
        ? `<section>
      <div class="section-title">${esc(T.womenShare(level.title))}</div>
      <p class="muted small">${esc(T.womenShareNote)}</p>
      <ul class="bars">
        ${barRow(T.overall(app.regionName), overall, maxShare, fmtPercent(overall), 'class="bar-row is-total"')}
        ${shares.map((a) => barRow(a.area, a.share, maxShare, fmtPercent(a.share), `title="${a.women} Frauen, ${a.men} Männer"`)).join("")}
      </ul>
    </section>`
        : ""
    }
    <section>
      <div class="section-title">${esc(T.namesakes)}</div>
      <p class="muted small">${esc(T.coverage(fmtPercent(streets.length ? known / streets.length : 0)))}</p>
      <ul class="bars">${kinds
        .map(([k, n]) => barRow(KIND_LABEL[k as keyof typeof KIND_LABEL] ?? k, n, maxKind, fmtInt(n)))
        .join("")}</ul>
    </section>
    ${
      selfRefs.length
        ? `<section><div class="section-title">${esc(T.checks)}</div>
      <p class="muted small">${esc(T.checkSelfRef)}: ${selfRefs.map(esc).join(", ")}</p></section>`
        : ""
    }`;
}
