// Which browsers here can decode the exported sound? Real Edge against Playwright's builds.
import { chromium, webkit } from "@playwright/test";
import { join, resolve } from "node:path";

const url = `file:///${join(resolve(import.meta.dirname, "fixtures"), "sound.html").replace(/\\/g, "/")}`;

for (const [name, launch] of [
  ["Microsoft Edge", () => chromium.launch({ channel: "msedge" })],
  ["Playwright Chromium", () => chromium.launch()],
  ["Playwright WebKit", () => webkit.launch()],
]) {
  try {
    const browser = await launch();
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e).slice(0, 110)));
    await page.goto(url);
    await page.getByRole("button", { name: "Start with sound" }).click();
    await page.waitForTimeout(2500);
    const playing = await page.evaluate(() => document.documentElement.dataset.ngPlaying ?? "");
    const canPlay = await page.evaluate(() => new Audio().canPlayType('audio/mp4; codecs="mp4a.40.2"'));
    console.log(name, JSON.stringify({ playing, canPlay, errors }));
    await browser.close();
  } catch (e) {
    console.log(name, "FAILED", String(e).slice(0, 160));
  }
}
