// The six story layouts, from real exports opened from file://.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join, resolve } from "node:path";

const FIXTURES = resolve(import.meta.dirname, "fixtures");
const url = (name: string) => `file:///${join(FIXTURES, `layout-${name}.html`).replace(/\\/g, "/")}`;
const LAYOUTS = ["cinematic", "report", "swipe", "timeline", "fieldtour", "dates"];

const goTo = (page: Page, n: number) =>
  page.locator(".ng-chapter").nth(n).evaluate((node) => {
    // The middle of the chapter's card, in the middle of the screen.
    node.querySelector(".ng-card")!.scrollIntoView({ behavior: "instant", block: "center" });
  });

/** How many pixels of the journey canvas are painted. */
const painted = (page: Page) =>
  page.locator(".ng-tracks canvas").evaluate((canvas: HTMLCanvasElement) => {
    const { data } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
    let count = 0;
    for (let i = 3; i < data.length; i += 4) if (data[i]) count++;
    return count;
  });

for (const name of LAYOUTS) {
  for (const width of [375, 1280]) {
    test(`${name} at ${width}px: no errors, no sideways scroll, no WCAG A or AA violations`, async ({ browser }) => {
      const context = await browser.newContext({ viewport: { width, height: 800 } });
      const page = await context.newPage();
      const problems: string[] = [];
      page.on("pageerror", (error) => problems.push(String(error)));
      page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
      page.on("request", (request) => !/^(file|blob|data):/.test(request.url()) && problems.push(request.url()));
      await page.goto(url(name));
      await goTo(page, 1);
      await page.waitForTimeout(300);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
      expect(problems).toEqual([]);
      await context.close();
    });
  }
}

test("cinematic: the map fills the screen under a full-width mood line", async ({ page }) => {
  await page.goto(url("cinematic"));
  await goTo(page, 0);
  const width = page.viewportSize()!.width;
  expect((await page.locator(".ng-stage-inner").first().boundingBox())!.width).toBeGreaterThan(width - 20);
  expect((await page.locator(".ng-arc").boundingBox())!.width).toBeGreaterThan(width - 20);
});

test("report: numbered contents, and the facts are open", async ({ page }) => {
  await page.goto(url("report"));
  await goTo(page, 1);
  await expect(page.locator("#chapter-two h2")).toHaveText("2 Where the water goes");
  await expect(page.locator(".ng-rail-text").first()).toBeVisible();
  await expect(page.locator("#chapter-one .ng-facts li")).toBeVisible();
  const rail = (await page.locator(".ng-rail").boundingBox())!;
  const card = (await page.locator("#chapter-two .ng-card").boundingBox())!;
  expect(rail.x + rail.width).toBeLessThanOrEqual(card.x);
});

test("swipe: one slider keeps its place, with the two map names", async ({ page }) => {
  await page.goto(url("swipe"));
  await expect(page.locator(".ng-compare")).toBeHidden(); // not over the opening
  await goTo(page, 0);
  const slider = page.getByLabel("Compare Before (left) and After (right)");
  await expect(page.locator("input[type=range]")).toHaveCount(1);
  await slider.focus();
  for (let i = 0; i < 5; i++) await page.keyboard.press("ArrowLeft");
  await expect(slider).toHaveValue("45");
  await expect(page.locator(".ng-map-before")).toHaveText("Before");
  await goTo(page, 1);
  await expect(page.locator(".ng-compare")).toBeHidden(); // nothing to compare in this chapter
  await goTo(page, 3);
  await expect(slider).toHaveValue("45");
});

for (const name of ["timeline", "timeline-map"]) {
  test(`${name}: chapters and the time bar move the journey`, async ({ page }) => {
    await page.goto(url(name));
    await expect(page.locator(".ng-time")).toBeHidden();
    if (name === "timeline-map") {
      await expect(page.locator(".ng-stage-inner").first()).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
    }
    await goTo(page, 0);
    await expect(page.locator(".ng-stamp").first()).toHaveText("3 Mar 2026, 09:00");
    const now = page.locator(".ng-time-now");
    await expect(now).toHaveText("3 Mar 2026, 09:00");
    const slider = page.getByLabel("Move through time");
    await slider.fill("0");
    await expect(now).toHaveText("3 Mar 2026, 08:00");
    await page.waitForTimeout(name === "timeline-map" ? 2500 : 900);
    const atStart = await painted(page);
    expect(atStart).toBeGreaterThan(100); // the marker
    await slider.fill("400");
    expect(await painted(page)).toBeGreaterThan(atStart * 2); // and now the trail
    await expect(slider).toHaveAttribute("aria-valuetext", "4 Mar 2026, 10:21");
  });
}

test("timeline: nothing plays by itself; Play and Pause work", async ({ page }) => {
  await page.goto(url("timeline"));
  await goTo(page, 0);
  const now = page.locator(".ng-time-now");
  await expect(now).toHaveText("3 Mar 2026, 09:00");
  await page.waitForTimeout(700);
  await expect(now).toHaveText("3 Mar 2026, 09:00");
  await page.getByRole("button", { name: "Play" }).click();
  await page.waitForTimeout(700);
  await page.getByRole("button", { name: "Pause" }).click();
  const stopped = await now.textContent();
  expect(stopped).not.toBe("3 Mar 2026, 09:00");
  await page.waitForTimeout(400);
  await expect(now).toHaveText(stopped!);
});

test("timeline: Compare journeys starts every journey at zero", async ({ page }) => {
  await page.goto(url("timeline"));
  await goTo(page, 0);
  await expect(page.locator(".ng-time-names li")).toHaveText(["Team A", "Team B"]);
  const compare = page.getByRole("button", { name: "Compare journeys" });
  await compare.click();
  await expect(compare).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".ng-time-now")).toHaveText("0 min after the start");
  await compare.click();
  await expect(page.locator(".ng-time-now")).toHaveText("3 Mar 2026, 09:00");
});

test("timeline with dates only: the bar steps between chapters", async ({ page }) => {
  await page.goto(url("dates"));
  await goTo(page, 0);
  await expect(page.locator(".ng-time-now")).toHaveText("1 Jun 2014");
  await expect(page.getByRole("button", { name: "Play" })).toHaveCount(0);
  const slider = page.getByLabel("Move through time");
  await slider.focus();
  await page.keyboard.press("End");
  await expect(page.locator('.ng-rail [aria-current="step"]')).toHaveAttribute("href", "#chapter-three", { timeout: 5000 });
  await expect(page.locator(".ng-time-now")).toHaveText("1 Jun 2024");
});

test("field tour: day, time and distance; the way there is drawn", async ({ page }) => {
  await page.goto(url("fieldtour"));
  const stamps = page.locator(".ng-stamp");
  await expect(stamps.first()).toHaveText("Day 1 · 09:00");
  await expect(stamps.last()).toHaveText(/^Day 2 · 09:39 · \d+(\.\d)? km from the last stop$/);
  await expect(page.locator(".ng-time")).toHaveCount(0);
  await goTo(page, 0);
  await page.waitForTimeout(1900);
  expect(await painted(page)).toBeGreaterThan(500);
});

test("reduced motion: the whole route shows at once and the bar still works", async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  await page.goto(url("timeline"));
  await goTo(page, 0);
  const slider = page.getByLabel("Move through time");
  await slider.fill("0");
  await page.waitForTimeout(300);
  const start = await painted(page);
  await slider.fill("400");
  await expect(page.locator(".ng-time-now")).toHaveText("4 Mar 2026, 10:21");
  expect(Math.abs((await painted(page)) - start)).toBeLessThan(start * 0.3);
  await context.close();
});

test("print leaves out the time bar and the slider", async ({ page }) => {
  await page.goto(url("timeline"));
  await goTo(page, 0);
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".ng-time")).toBeHidden();
  await expect(page.locator(".ng-print-map img").first()).toBeVisible();
});
