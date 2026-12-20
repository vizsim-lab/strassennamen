// Browser tests with the fixture data (tests/web/fixtures/data/, built from the pipeline fixture).
// The network is blocked except for the test server: the map must work without basemap tiles.
import { expect, test, type Page } from "@playwright/test";

const errors: string[] = [];

async function open(page: Page, hash = ""): Promise<void> {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
  await page.goto(`./${hash}`);
  await expect(page.locator("body")).toHaveAttribute("data-ready", "true");
}

/** On phones the legend starts collapsed. */
async function expandLegend(page: Page): Promise<void> {
  if (await page.locator("#legend.is-collapsed").count()) await page.click("#legend-toggle");
  await expect(page.locator("#legend-body")).toBeVisible();
}

test.afterEach(() => {
  expect(errors).toEqual([]);
});

test("search finds a name and shows all its streets", async ({ page }) => {
  await open(page);
  await page.fill("#search-input", "berliner");
  const hit = page.locator(".hit").first();
  await expect(hit).toContainText("Berliner Straße");
  await expect(hit.locator(".badge")).toHaveText("2×");
  await hit.click();
  const side = page.locator("#side");
  await expect(side).toBeVisible();
  await expect(side.locator("h2")).toHaveText("Berliner Straße");
  await expect(side).toContainText("2 Straßenzüge in Berlin");
  await expect(side.locator(".namesake-title")).toContainText("Berlin");
  await expect(side.locator(".occurrences tr")).toHaveCount(2);
  await expect(page).toHaveURL(/n=Berliner%20Stra%C3%9Fe/);
});

test("search modes: exact matches only the whole name", async ({ page }) => {
  await open(page);
  await page.click('#search-modes [data-mode="exact"]');
  await page.fill("#search-input", "Eisenbahn");
  await expect(page.locator("#search-results")).toContainText("Kein Straßenname gefunden.");
  await page.fill("#search-input", "Eisenbahnstr.");
  await expect(page.locator(".hit")).toHaveCount(1);
});

test("themes recolour the legend, paths can be switched on", async ({ page }) => {
  await open(page);
  await expandLegend(page);
  await page.click('#theme-chips [data-theme="gender"]');
  const items = page.locator("#legend-items li");
  await expect(items.filter({ hasText: "Frau" })).toContainText("1");
  await expect(items.filter({ hasText: "Mann" })).toContainText("1");
  const total = async () =>
    (await items.locator(".legend-count").allTextContents()).reduce((n, t) => n + Number(t), 0);
  expect(await total()).toBe(8);
  await page.locator("#toggle-paths").check();
  await expect.poll(total).toBe(9);
  await expect(page).toHaveURL(/t=gender/);
});

test("analysis lists names used more than once", async ({ page }) => {
  await open(page);
  await expandLegend(page);
  await page.click("#open-analysis");
  const side = page.locator("#side");
  await expect(side.locator("h2")).toHaveText("Auswertung");
  const rows = side.locator(".bars").first().locator(".bar-row");
  await expect(rows).toHaveCount(2);
  await rows.filter({ hasText: "Hauptstraße" }).click();
  await expect(side.locator("h2")).toHaveText("Hauptstraße");
});

test("a shared link opens the same name, namesake found via the street's Wikidata item", async ({ page }) => {
  await open(page, "#n=Goethestra%C3%9Fe&map=13/52.53/13.415");
  await expect(page.locator("#side h2")).toHaveText("Goethestraße");
  await expect(page.locator("#side .namesake-title")).toContainText("Johann Wolfgang von Goethe");
  await expect(page.locator("#side .namesake-title")).toContainText("1749–1832");
});

test("clicking a street on the map selects it", async ({ page }) => {
  await open(page, "#map=15/52.52/13.445");
  const canvas = page.locator("#map canvas");
  await expect.poll(() => page.evaluate(() => document.querySelector("#map canvas") !== null)).toBe(true);
  const box = await canvas.boundingBox();
  if (!box) throw new Error("no map canvas");
  await expect
    .poll(async () => {
      await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      return page.locator("#side h2").textContent();
    })
    .toBe("Eisenbahnstraße");
  await expect(page.locator("#side .occurrences tr.is-selected")).toHaveCount(1);
});

test("without WebGL2 the page says so instead of staying empty", async ({ page }) => {
  errors.length = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => {
    const getContext = HTMLCanvasElement.prototype.getContext;
    // @ts-expect-error -- test double: no WebGL2, everything else as usual
    HTMLCanvasElement.prototype.getContext = function (type: string, ...rest: unknown[]) {
      return type === "webgl2" ? null : getContext.call(this, type as "2d", ...(rest as []));
    };
  });
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
  await page.goto("./");
  await expect(page.locator("#message")).toBeVisible();
  await expect(page.locator("#message")).toContainText("WebGL2");
});
