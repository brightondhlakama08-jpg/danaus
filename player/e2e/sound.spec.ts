// Real encoded audio in a real export. Tones stand in for the voice and the ambience.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join, resolve } from "node:path";

const FIXTURES = resolve(import.meta.dirname, "fixtures");
const url = (name: string) => `file:///${join(FIXTURES, name).replace(/\\/g, "/")}`;
const root = (page: Page) => page.locator("html");

async function countAudioContexts(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const Real = window.AudioContext;
    (window as unknown as { made: number }).made = 0;
    window.AudioContext = class extends Real {
      constructor(options?: AudioContextOptions) {
        super(options);
        (window as unknown as { made: number }).made++;
      }
    };
  });
}

test("nothing plays or loads until the reader asks", async ({ page }) => {
  await countAudioContexts(page);
  await page.goto(url("sound.html"));
  await page.locator("#chapter-two").evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
  await page.waitForTimeout(400);
  expect(await page.evaluate("window.made")).toBe(0);
  await expect(root(page)).toHaveAttribute("data-ng-audio", "off");
  await expect(page.getByRole("button", { name: "Start with sound" })).toBeVisible();
});

test("a story without sound shows no sound controls", async ({ page }) => {
  await page.goto(url("image.html"));
  await expect(page.locator(".ng-sound")).toHaveCount(0);
});

test("Start with sound plays the chapter and ducks under narration", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(root(page)).toHaveAttribute("data-ng-audio", "on");
  await expect(root(page)).toHaveAttribute("data-ng-playing", "ambience,narration", { timeout: 8000 });
  await expect(root(page)).toHaveAttribute("data-ng-ducked", "true");
  await expect(root(page)).toHaveAttribute("data-ng-ducked", "false", { timeout: 9000 });
  expect(errors).toEqual([]);
});

/** Taps what actually reaches the speakers, so the level can be measured. */
async function tapOutput(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const connect = AudioNode.prototype.connect as (...args: unknown[]) => unknown;
    AudioNode.prototype.connect = function (this: AudioNode, ...args: unknown[]) {
      if (args[0] instanceof AudioDestinationNode) {
        const analyser = this.context.createAnalyser();
        analyser.fftSize = 2048;
        connect.call(this, analyser);
        (window as unknown as { tap: AnalyserNode }).tap = analyser;
      }
      return connect.apply(this, args);
    } as typeof AudioNode.prototype.connect;
  });
}

const level = (page: Page) =>
  page.evaluate(() => {
    const tap = (window as unknown as { tap: AnalyserNode }).tap;
    const samples = new Float32Array(tap.fftSize);
    tap.getFloatTimeDomainData(samples);
    return Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length);
  });

test("real signal reaches the output, and mute silences it", async ({ page }) => {
  await tapOutput(page);
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(root(page)).toHaveAttribute("data-ng-playing", "ambience,narration", { timeout: 8000 });
  await expect.poll(() => level(page), { timeout: 5000 }).toBeGreaterThan(0.01);
  await page.getByRole("button", { name: "Mute" }).click();
  await expect.poll(() => level(page), { timeout: 5000 }).toBeLessThan(0.001);
});

/** Level in dB at one pitch. The test ambience is 220 Hz and the test voice 440 Hz. */
const levelAt = (page: Page, hertz: number) =>
  page.evaluate((frequency) => {
    const tap = (window as unknown as { tap: AnalyserNode }).tap;
    const bins = new Float32Array(tap.frequencyBinCount);
    tap.getFloatFrequencyData(bins);
    const width = tap.context.sampleRate / tap.fftSize;
    const centre = Math.round(frequency / width);
    return Math.max(...bins.slice(centre - 2, centre + 3));
  }, hertz);

test("ambience dips under narration and comes back after it", async ({ page }) => {
  await tapOutput(page);
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(root(page)).toHaveAttribute("data-ng-ducked", "true", { timeout: 8000 });
  await page.waitForTimeout(1800);
  const under = await levelAt(page, 220);
  await expect(root(page)).toHaveAttribute("data-ng-ducked", "false", { timeout: 9000 });
  await page.waitForTimeout(1500);
  const after = await levelAt(page, 220);
  // The duck is 0.25, about 12 dB. Allow for measurement spread.
  expect(after - under).toBeGreaterThan(8);
});

test("captions follow the narration and can be turned off", async ({ page }) => {
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  const box = page.locator(".ng-captions");
  await expect(box).toHaveText("The water is low this year.", { timeout: 8000 });
  await expect(box).toHaveText("People walk further to fetch it.", { timeout: 8000 });
  await page.getByRole("button", { name: "Captions" }).click();
  await expect(box).toBeHidden();
});

test("mute works from the keyboard", async ({ page }) => {
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  const mute = page.getByRole("button", { name: "Mute" });
  await mute.focus();
  await page.keyboard.press("Enter");
  await expect(root(page)).toHaveAttribute("data-ng-audio", "muted");
  await expect(mute).toHaveAttribute("aria-pressed", "true");
});

test("moving on changes the sound", async ({ page }) => {
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(root(page)).toHaveAttribute("data-ng-playing", "ambience,narration", { timeout: 8000 });
  await page.locator("#chapter-two").evaluate((n) => n.scrollIntoView({ behavior: "instant" }));
  await expect(root(page)).toHaveAttribute("data-ng-playing", "ambience", { timeout: 8000 });
});

test("the transcript is there without sound", async ({ page }) => {
  await page.goto(url("sound.html"));
  await page.getByText("Read the narration", { exact: true }).click();
  await expect(page.getByText("The water is low this year. People walk")).toBeVisible();
});

test("a data-saver reader is asked first", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "connection", { value: { saveData: true } });
  });
  await countAudioContexts(page);
  await page.goto(url("sound.html"));
  await expect(page.getByRole("button", { name: "Sound is off to save data. Turn on" })).toBeVisible();
  expect(await page.evaluate("window.made")).toBe(0);
});

test("sound controls pass the accessibility checks", async ({ page }) => {
  await page.goto(url("sound.html"));
  await page.getByRole("button", { name: "Start with sound" }).click();
  await expect(page.locator(".ng-captions")).toBeVisible({ timeout: 8000 });
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
});
