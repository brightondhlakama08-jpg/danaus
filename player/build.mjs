// Builds the player. Lite has no MapLibre, for image-only stories on low bandwidth.
import { build } from "esbuild";
import { copyFileSync, mkdirSync, readFileSync, statSync } from "node:fs";

const OUT = "dist";
const VENDOR = "../danaus/export/assets/player";
mkdirSync(OUT, { recursive: true });
mkdirSync(VENDOR, { recursive: true });

const common = {
  bundle: true,
  minify: true,
  format: "iife",
  target: ["es2019"],
  legalComments: "none",
  logLevel: "warning",
};

// MapLibre's licence must travel with every copy, and each interactive story carries one.
const maplibre = readFileSync("node_modules/maplibre-gl/LICENSE.txt", "utf8").replace(/\r/g, "");
if (maplibre.includes("*/")) throw new Error("The MapLibre licence would close the comment");
const notice = `/*! Includes MapLibre GL JS.\n${maplibre}*/`;

for (const [entry, name, banner] of [
  ["src/entry-lite.ts", "danaus-player-lite", {}],
  ["src/entry-full.ts", "danaus-player", { js: notice }],
]) {
  await build({ ...common, banner, entryPoints: [entry], outfile: `${OUT}/${name}.js` });
  for (const ext of ["js", "css"]) {
    const file = `${name}.${ext}`;
    copyFileSync(`${OUT}/${file}`, `${VENDOR}/${file}`);
    console.log(file, statSync(`${OUT}/${file}`).size);
  }
}
