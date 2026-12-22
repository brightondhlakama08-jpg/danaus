// Screenshots of real exports, for reviews.
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";

const here = import.meta.dirname;
const out = resolve(here, "../test-results/screens");
mkdirSync(out, { recursive: true });
const url = (name) => `file:///${join(here, "fixtures", name).replace(/\\/g, "/")}`;
const browser = await chromium.launch();

async function shots(file, tag, viewport, colorScheme = "light") {
  const context = await browser.newContext({ viewport, colorScheme, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await page.goto(url(file));
  await page.waitForTimeout(file === "map.html" ? 1500 : 300);
  await page.screenshot({ path: join(out, `${tag}-intro.png`) });
  for (const id of ["one", "two", "three"]) {
    await page.locator(`#chapter-${id}`).evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
    await page.waitForTimeout(file === "map.html" ? 7000 : 900);
    await page.screenshot({ path: join(out, `${tag}-${id}.png`) });
  }
  await context.close();
}

await shots("image.html", "desktop", { width: 1280, height: 720 });
await shots("image.html", "phone", { width: 375, height: 812 });
await shots("image.html", "dark", { width: 1280, height: 720 }, "dark");
await shots("map.html", "map", { width: 1280, height: 720 });

const edge = await chromium.launch({ channel: "msedge" });
const context = await edge.newContext({ viewport: { width: 1280, height: 720 } });
const page = await context.newPage();
await page.goto(url("sound.html"));
await page.locator("#chapter-one").evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
await page.waitForTimeout(300);
await page.screenshot({ path: join(out, "sound-start.png") });
await page.getByRole("button", { name: "Start with sound" }).click();
await page.waitForTimeout(1500);
await page.screenshot({ path: join(out, "sound-playing.png") });
await edge.close();
await browser.close();
