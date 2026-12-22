import Ajv2020 from "ajv/dist/2020";
import addFormats from "ajv-formats";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { runs, x, y } from "../src/arc";
import { elapsedText, spotAt, trailOpacity } from "../src/journeys";
import type { TrackPoint } from "../src/types";
import { safeUrl } from "../src/safe";

const schema = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../schemas/danaus-story-v1.json"), "utf8"));

function fixtureStory(name: string): unknown {
  const html = readFileSync(resolve(import.meta.dirname, "../e2e/fixtures", name), "utf8");
  const match = /id="danaus-story">(.*?)<\/script>/s.exec(html);
  return JSON.parse(match![1]);
}

describe("schema", () => {
  const ajv = new Ajv2020({ strict: false, allErrors: true });
  addFormats(ajv);
  const validate = ajv.compile(schema);

  it.each(["image.html", "map.html", "dusk.html", "layout-timeline.html", "layout-fieldtour.html", "layout-swipe.html"])("accepts the exporter's %s", (name) => {
    const ok = validate(fixtureStory(name));
    expect(validate.errors ?? []).toEqual([]);
    expect(ok).toBe(true);
  });

  it("rejects unknown fields, so private data can't slip through", () => {
    const story = fixtureStory("image.html") as { chapters: Record<string, unknown>[] };
    story.chapters[0].notes = "private";
    expect(validate(story)).toBe(false);
  });
});

describe("safeUrl", () => {
  it("allows web and mail links", () => {
    expect(safeUrl("https://a.example/")).toBe("https://a.example/");
    expect(safeUrl("mailto:a@b.example")).toBe("mailto:a@b.example");
  });

  it.each(["javascript:alert(1)", "java\tscript:alert(1)", " javascript:alert(1)", "data:text/html,x", "/relative"])(
    "blocks %s",
    (url) => expect(safeUrl(url)).toBe(""),
  );
});

describe("arc", () => {
  const point = (valence: number | null) => ({ chapter: "c", mood: "m", valence, arousal: valence === null ? null : 0.5 });

  it("leaves a gap where a chapter has no mood", () => {
    const parts = runs([point(0.1), point(0.2), point(null), point(0.3)]);
    expect(parts.map((r) => r.points.length)).toEqual([2, 1]);
  });

  it("puts pleasant moods higher", () => {
    expect(y(0.8)).toBeLessThan(y(-0.8));
  });

  it("spreads chapters across the width", () => {
    expect(x(0, 3)).toBeLessThan(x(1, 3));
    expect(x(1, 3)).toBeLessThan(x(2, 3));
  });
});

describe("journeys", () => {
  const parts: TrackPoint[][] = [[[0, 0, 100], [1, 0, 200], [2, 0, 400]], [[5, 0, 1000], [6, 0, 1100]]];

  it("places the marker between two points", () => {
    expect(spotAt(parts, 50)).toBeNull();
    expect(spotAt(parts, 150)).toEqual({ part: 0, index: 0, share: 0.5, lost: false });
    expect(spotAt(parts, 200)).toEqual({ part: 0, index: 1, share: 0, lost: false });
    expect(spotAt(parts, 1050)).toEqual({ part: 1, index: 0, share: 0.5, lost: false });
  });

  it("doesn't invent places in a gap, and rests at the end", () => {
    expect(spotAt(parts, 700)).toEqual({ part: 0, index: 2, share: 0, lost: true });
    expect(spotAt(parts, 9999)).toEqual({ part: 1, index: 1, share: 0, lost: false });
  });

  it("fades the trail with age but keeps it visible", () => {
    expect(trailOpacity(0, 100)).toBe(1);
    expect(trailOpacity(20, 100)).toBeLessThan(1);
    expect(trailOpacity(100, 100)).toBe(0.3);
  });

  it("says how long a journey has run", () => {
    expect(elapsedText(200 * 60)).toBe("3 h 20 min after the start");
    expect(elapsedText(26 * 3600)).toBe("1 d 2 h after the start");
  });
});
