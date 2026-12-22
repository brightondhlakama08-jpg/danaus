// Render the Danaus brand SVGs to PNG with a real browser engine.
// Qt's SVG renderer ignores clipPath, which these marks use, so the plugin ships PNGs.
// Run: node e2e/render-brand.mjs   (reads docs/brand, made by scripts/build_brand.py; writes danaus/icons)
import { chromium } from "@playwright/test";
import { copyFileSync, mkdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

const brand = resolve(import.meta.dirname, "../../docs/brand");
const out = resolve(import.meta.dirname, "../../danaus/icons");
mkdirSync(out, { recursive: true });

// file, output stem, widths in pixels
const jobs = [
  ["danaus-mark-small.svg", "mark-small", [16, 20, 24, 32, 40, 48]],
  ["danaus-mark-small-reversed.svg", "mark-small-reversed", [16, 20, 24, 32, 40, 48]],
  ["danaus-mark-medium.svg", "mark-medium", [48, 64, 96, 128, 192]],
  ["danaus-mark-medium-reversed.svg", "mark-medium-reversed", [48, 64, 96, 128, 192]],
  ["danaus-mark.svg", "mark", [128, 256]],
  ["danaus-mark-reversed.svg", "mark-reversed", [128, 256]],
  ["danaus-lockup.svg", "wordmark", [160, 240, 320, 480, 640]],
  ["danaus-lockup-reversed.svg", "wordmark-reversed", [160, 240, 320, 480, 640]],
  ["danaus-name.svg", "name", [120, 160, 240, 320]],
  ["danaus-name-reversed.svg", "name-reversed", [120, 160, 240, 320]],
];

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
for (const [file, stem, widths] of jobs) {
  const svg = readFileSync(join(brand, file), "utf8");
  const url = `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;
  for (const width of widths) {
    await page.setContent(
      `<html><body style="margin:0;background:transparent"><img id="m" src="${url}" style="display:block;width:${width}px"></body></html>`,
    );
    await page.locator("#m").evaluate((img) => img.decode());
    await page.locator("#m").screenshot({ path: join(out, `${stem}-${width}.png`), omitBackground: true });
  }
}
await browser.close();

// The QGIS plugin manager icon: the medium mark at 64 px.
copyFileSync(join(out, "mark-medium-64.png"), join(out, "danaus-plugin-icon-64.png"));
console.log("done");
