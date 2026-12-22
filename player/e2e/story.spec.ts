// Runs real exports from the real exporter, opened from file://, as a reader would.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";

const FIXTURES = resolve(import.meta.dirname, "fixtures");
const url = (name: string) => `file:///${join(FIXTURES, name).replace(/\\/g, "/")}`;

function watchNetwork(page: Page): string[] {
  const calls: string[] = [];
  page.on("request", (request) => {
    if (!/^(file|blob|data):/.test(request.url())) calls.push(request.url());
  });
  return calls;
}

function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  return errors;
}

for (const name of ["image.html", "map.html"]) {
  test.describe(name, () => {
    test("opens from file with no network requests and no errors", async ({ page }) => {
      const calls = watchNetwork(page);
      const errors = watchErrors(page);
      await page.goto(url(name));
      await expect(page.locator("h1")).toHaveText("A sample story map");
      await expect(page.locator(".ng-chapter")).toHaveCount(3);
      if (name === "map.html") {
        await expect(page.locator(".ng-stage-inner").first()).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
        await expect(page.locator(".ng-stage")).toHaveAttribute("data-stage", "map");
      }
      await page.locator("#chapter-two").scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      expect(calls).toEqual([]);
      expect(errors).toEqual([]);
    });

    test("scrolling moves the chapter, chip and rail", async ({ page }) => {
      await page.goto(url(name));
      await page.locator("#chapter-three").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
      await expect(page.locator('.ng-rail [aria-current="step"]')).toHaveAttribute("href", "#chapter-three");
      await expect(page.locator(".ng-chip")).toHaveText("Wells (sample data)");
    });

    test("has no WCAG A or AA violations", async ({ page }) => {
      await page.goto(url(name));
      await page.locator("#chapter-one").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
    });
  });
}

test("image stage shows a real map image", async ({ page }) => {
  await page.goto(url("image.html"));
  const shown = page.locator(".ng-stage-img:not(.ng-hidden):not(.ng-after)").first();
  await expect(shown).toHaveAttribute("src", /^data:image\/jpeg/);
  const width = await shown.evaluate((img: HTMLImageElement) => img.naturalWidth);
  expect(width).toBe(1600);
});

test("map mode draws the story's layers", async ({ page, browserName }) => {
  await page.goto(url("map.html"));
  await expect(page.locator(".ng-stage-inner").first()).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
  await page.waitForTimeout(1500);
  const shot = await page.locator(".ng-stage canvas").screenshot();
  expect(shot.length, browserName).toBeGreaterThan(3000);
  await expect(page.locator(".ng-map-label").first()).toHaveText(/Well [AB]/);
});

test("map mode keeps the colours QGIS shows", async ({ page }) => {
  await page.goto(url("map.html"));
  await expect(page.locator(".ng-stage-inner").first()).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
  const story = await page.evaluate(() => JSON.parse(document.getElementById("danaus-story")!.textContent!));
  const river = story.layers.find((l: { name: string }) => l.name === "Sample river");
  expect(river.style[0].paint["line-color"].toLowerCase()).toBe("#00aff0");
});

test("phone: the map sits above the text, not behind it", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const page = await context.newPage();
  await page.goto(url("image.html"));
  await page.locator("#chapter-one").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
  const stage = await page.locator(".ng-stage-inner").first().boundingBox();
  const card = await page.locator("#chapter-one .ng-card").boundingBox();
  expect(stage!.y + stage!.height).toBeLessThanOrEqual(card!.y + 1);
  await context.close();
});

test("the exported file publishes no attribute that wasn't chosen", () => {
  expect(readFileSync(join(FIXTURES, "map.html"), "utf8")).not.toContain("PRIVATE-OWNER");
});

test("keyboard: skip link, arrow keys and focus are visible", async ({ page, browserName }) => {
  await page.goto(url("image.html"));
  const skip = page.locator(".ng-skip");
  // Safari's Tab key skips links unless the reader turns that on.
  if (browserName === "webkit") await skip.focus();
  else await page.keyboard.press("Tab");
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(page.locator('.ng-rail [aria-current="step"]')).toHaveAttribute("href", "#chapter-two", { timeout: 5000 });
});

test("swipe works from the keyboard", async ({ page }) => {
  await page.goto(url("image.html"));
  await page.locator("#chapter-three").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
  const slider = page.getByLabel("Compare before (left) and after (right)");
  await slider.focus();
  await page.keyboard.press("ArrowLeft");
  const value = await page.locator(".ng-stage").evaluate((n: HTMLElement) => n.style.getPropertyValue("--ng-swipe"));
  expect(value).not.toBe("");
  await expect(page.locator(".ng-after")).toBeVisible();
});

test("map mode: swipe shows the two QGIS pictures, not the live map", async ({ page }) => {
  await page.goto(url("map.html"));
  await expect(page.locator(".ng-stage-inner").first()).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
  await page.locator("#chapter-three").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
  const overlay = page.locator(".ng-overlay");
  await expect(overlay).toBeVisible();
  await expect(overlay.locator(".ng-after")).toHaveAttribute("src", /^data:image\/jpeg/);
  const slider = page.getByLabel("Compare before (left) and after (right)");
  await slider.fill("20");
  const clip = await overlay.locator(".ng-after").evaluate((n) => getComputedStyle(n).clipPath);
  expect(clip).toContain("20%");
  await page.locator("#chapter-two").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
  await expect(overlay).toBeHidden();
});

test("reduced motion: no cross-fade", async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  await page.goto(url("image.html"));
  const duration = await page.locator(".ng-stage-img").first().evaluate((n) => getComputedStyle(n).transitionDuration);
  expect(duration).toMatch(/^0s/);
  await context.close();
});

test("phone width: no sideways scroll and big enough targets", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const page = await context.newPage();
  await page.goto(url("image.html"));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  const box = await page.locator(".ng-rail a").first().boundingBox();
  expect(box!.height).toBeGreaterThanOrEqual(44);
  expect(box!.width).toBeGreaterThanOrEqual(44);
  await context.close();
});

test("dark scheme and themes keep contrast", async ({ browser }) => {
  const files = [["image.html", "dark"], ["dusk.html", "light"], ["paper.html", "dark"], ["story-arc.html", "light"]] as const;
  for (const [file, colorScheme] of files) {
    const context = await browser.newContext({ colorScheme });
    const page = await context.newPage();
    await page.goto(url(file));
    await page.locator("#chapter-one").evaluate((node) => node.scrollIntoView({ behavior: "instant" }));
    const results = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
    expect(results.violations.map((v) => `${file}: ${v.nodes[0]?.html}`)).toEqual([]);
    await context.close();
  }
});

test("old looks keep their colours, and dark themes get the reversed mark", async ({ page }) => {
  const look = async (file: string) => {
    await page.goto(url(file));
    return page.evaluate(() => ({
      bg: getComputedStyle(document.body).backgroundColor,
      ink: getComputedStyle(document.querySelector(".ng-made .ng-mark-ink-fill")!).fill,
    }));
  };
  expect(await look("dusk.html")).toEqual({ bg: "rgb(29, 35, 41)", ink: "rgb(255, 255, 255)" });
  expect(await look("paper.html")).toEqual({ bg: "rgb(255, 255, 255)", ink: "rgb(52, 50, 49)" });
  expect((await look("story-arc.html")).bg).toBe("rgb(250, 248, 244)");
});

test("a theme from the builder sets corners, spacing and how pictures change", async ({ browser }) => {
  const look = async (file: string, reducedMotion: "reduce" | "no-preference") => {
    const context = await browser.newContext({ reducedMotion });
    const page = await context.newPage();
    await page.goto(url(file));
    await page.waitForSelector(".ng-stage-img");
    const seen = await page.evaluate(() => {
      const card = getComputedStyle(document.querySelector(".ng-card")!);
      const picture = getComputedStyle(document.querySelector(".ng-stage-img")!);
      return {
        radius: card.borderTopLeftRadius,
        padding: card.paddingTop,
        moves: picture.transitionProperty.includes("transform") && picture.transitionDuration !== "0s",
      };
    });
    await context.close();
    return seen;
  };
  expect(await look("built-theme.html", "no-preference")).toEqual({ radius: "0px", padding: "12px", moves: true });
  // Readers who turn off motion get none, whatever the theme asks for.
  expect((await look("built-theme.html", "reduce")).moves).toBe(false);
  const plain = await look("image.html", "no-preference");
  expect(plain).toMatchObject({ padding: "16px", moves: false });
  expect(plain.radius).not.toBe("0px");
});

test("print view shows every chapter's map and hides the stage", async ({ page }) => {
  await page.goto(url("image.html"));
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".ng-stage")).toBeHidden();
  await expect(page.locator(".ng-print-map img")).toHaveCount(3);
  await expect(page.locator(".ng-print-map img").first()).toBeVisible();
});

test("hostile text stays text", async ({ page }) => {
  await page.goto(url("hostile.html"));
  await page.waitForTimeout(500);
  expect(await page.evaluate("window.__xss")).toBeUndefined();
  await expect(page.locator(".ng-body img, .ng-body script")).toHaveCount(0);
  await expect(page.locator('a[href^="javascript"]')).toHaveCount(0);
  await expect(page.locator("h1")).toContainText("<img");
});

test("unzipped folder works from file://", async ({ page }) => {
  const calls = watchNetwork(page);
  const errors = watchErrors(page);
  await page.goto(url("unzipped/a-sample-story-map/index.html"));
  await expect(page.locator("h1")).toHaveText("A sample story map");
  const shown = page.locator(".ng-stage-img:not(.ng-hidden):not(.ng-after)").first();
  await expect.poll(() => shown.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1600);
  await expect.poll(() => page.evaluate(() => document.fonts.check("16px Jost"))).toBe(true);
  expect(calls).toEqual([]);
  expect(errors).toEqual([]);
});

test("the font is bundled", async ({ page }) => {
  await page.goto(url("image.html"));
  await expect.poll(() => page.evaluate(() => document.fonts.check("16px Jost"))).toBe(true);
});

test("the mark flaps once as the story opens, then rests", async ({ page }) => {
  await page.goto(url("image.html"));
  const wing = page.locator(".ng-made .ng-mark-wing");
  await expect(wing).toHaveCount(1);
  await expect(page.locator(".ng-made")).toHaveText("Made with Danaus");
  await expect(page.locator(".ng-made svg")).toHaveAttribute("aria-hidden", "true");
  const timing = await wing.evaluate((node) =>
    node.getAnimations().map((a) => (a.effect as KeyframeEffect).getComputedTiming().iterations));
  expect(timing).toEqual([1]);
  await page.waitForTimeout(2000);
  expect(await wing.evaluate((node) => node.getAnimations().filter((a) => a.playState === "running").length)).toBe(0);
});

test("reduced motion: the mark stays still", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(url("image.html"));
  const wing = page.locator(".ng-made .ng-mark-wing");
  expect(await wing.evaluate((node) => node.getAnimations().length)).toBe(0);
});
