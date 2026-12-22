// A reader whose browser can't play the sound is told so, and the story keeps working.
// Whether a test browser has AAC depends on the computer, so this one is made to fail.
import { expect, test } from "@playwright/test";
import { join, resolve } from "node:path";

const url = `file:///${join(resolve(import.meta.dirname, "fixtures"), "sound.html").replace(/\\/g, "/")}`;

test("if sound can't play, the reader is told and the story carries on", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.addInitScript(() => {
    const Context = window.AudioContext ?? (window as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (Context) Context.prototype.decodeAudioData = () => Promise.reject(new Error("no codec"));
  });
  await page.goto(url);
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(page.locator(".ng-sound-note")).toBeVisible({ timeout: 8000 });
  await expect(page.locator(".ng-sound-note")).toContainText("can't play");
  await expect(page.locator(".ng-sound-note")).toContainText("Read the narration");
  await expect(page.getByRole("button", { name: "Mute" })).toBeHidden();
  await page.locator("#chapter-two").evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
  await expect(page.locator('.ng-rail [aria-current="step"]')).toHaveAttribute("href", "#chapter-two");
  expect(errors).toEqual([]);
});

test("if sound never starts, the reader is told", async ({ page }) => {
  await page.addInitScript(() => {
    const Context = window.AudioContext ?? (window as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (Context) Context.prototype.resume = () => new Promise(() => undefined);
  });
  await page.goto(url);
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(page.locator(".ng-sound-note")).toBeVisible({ timeout: 8000 });
  await expect(page.getByRole("button", { name: "Mute" })).toBeHidden();
});
