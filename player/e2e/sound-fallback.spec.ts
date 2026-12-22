// These browser builds can't play the sound (no AAC, or no Web Audio), which makes them
// the right place to prove a reader is told so, and that the story keeps working.
import { expect, test } from "@playwright/test";
import { join, resolve } from "node:path";

const url = `file:///${join(resolve(import.meta.dirname, "fixtures"), "sound.html").replace(/\\/g, "/")}`;

test("if sound can't play, the reader is told and the story carries on", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto(url);
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(page.locator(".ng-sound-note")).toContainText("can't play", { timeout: 8000 });
  await expect(page.locator(".ng-sound-note")).toContainText("Read the narration");
  await expect(page.getByRole("button", { name: "Mute" })).toBeHidden();
  await page.locator("#chapter-two").evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
  await expect(page.locator('.ng-rail [aria-current="step"]')).toHaveAttribute("href", "#chapter-two");
  expect(errors).toEqual([]);
});
