// Builds the page from the story, then lets scrolling drive it.
import { drawArc } from "./arc";
import { createJourneys, stampFor } from "./journeys";
import { smallMark } from "./mark";
import { AudioEngine, hasSound, soundControls } from "./audio";
import { safeFragment, safeUrl } from "./safe";
import { createImageStage } from "./stage-image";
import type { AssetUrls, Chapter, Driver, Stage, StageFactory, Story } from "./types";

type Attrs = Record<string, string>;

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Attrs = {},
  ...children: (Node | string | null | undefined)[]
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  for (const child of children) if (child !== null && child !== undefined) element.append(child);
  return element;
}

export function minutes(seconds: number): string {
  const value = Math.max(1, Math.round(seconds / 60));
  return `${value} min`;
}

export function driverLine(driver: Driver): string {
  const value = driver.value === null ? "no value" : String(driver.value);
  const unit = driver.unit ? ` ${driver.unit}` : "";
  const source = driver.source ? ` (source: ${driver.source})` : "";
  return `${driver.label}: ${value}${unit}${source}`;
}

function assetUrls(story: Story): AssetUrls {
  const byId = new Map(story.assets.map((a) => [a.id, a]));
  return (id) => {
    const asset = byId.get(id);
    return asset?.data ?? asset?.path ?? "";
  };
}

function reducedMotionWanted(): boolean {
  return matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function factsBox(chapter: Chapter, open = false): HTMLElement | null {
  const lines = chapter.mood.drivers.length ? chapter.mood.drivers.map(driverLine) : chapter.facts ?? [];
  if (!lines.length) return null;
  const relative = chapter.mood.drivers.some((d) => d.basis === "story");
  return el(
    "details",
    open ? { class: "ng-facts", open: "" } : { class: "ng-facts" },
    el("summary", {}, "The facts behind this chapter"),
    el("ul", {}, ...lines.map((line) => el("li", {}, line))),
    relative ? el("p", { class: "ng-note" }, "Mood compares the chapters of this story with each other.") : null,
  );
}

function swipeControl(chapter: Chapter, stage: HTMLElement): HTMLElement | null {
  if (chapter.layout !== "swipe" || !chapter.mapImage?.after) return null;
  const id = `ng-swipe-${chapter.id}`;
  const input = el("input", { type: "range", min: "0", max: "100", value: "50", id });
  input.addEventListener("input", () => stage.style.setProperty("--ng-swipe", `${input.value}%`));
  return el("div", { class: "ng-swipe" }, el("label", { for: id }, "Compare before (left) and after (right)"), input);
}

/** The swipe layout's one slider. It keeps its place from chapter to chapter. */
function sharedSlider(stage: HTMLElement): { bar: HTMLElement; show: (chapter: Chapter) => boolean } {
  const input = el("input", { type: "range", min: "0", max: "100", value: "50", id: "ng-compare" });
  const label = el("label", { for: "ng-compare" });
  const before = el("span", { class: "ng-map-side ng-map-before" });
  const after = el("span", { class: "ng-map-side ng-map-after" });
  stage.append(before, after);
  input.addEventListener("input", () => stage.style.setProperty("--ng-swipe", `${input.value}%`));
  return {
    bar: el("div", { class: "ng-compare" }, label, input),
    show(chapter) {
      const comparing = chapter.layout === "swipe" && Boolean(chapter.mapImage?.after);
      before.textContent = comparing ? chapter.mapImage?.beforeLabel || "Before" : "";
      after.textContent = comparing ? chapter.mapImage?.afterLabel || "After" : "";
      label.textContent = `Compare ${before.textContent} (left) and ${after.textContent} (right)`;
      return comparing;
    },
  };
}

/** Point the theme's mood variables at this chapter's mood. No variant, no tint. */
export function setMood(target: HTMLElement, variant?: string): void {
  if (variant) target.dataset.ngMood = variant;
  else delete target.dataset.ngMood;
}

function chapterSection(
  story: Story,
  chapter: Chapter,
  index: number,
  assets: AssetUrls,
  stage: HTMLElement,
): HTMLElement {
  const layout = story.theme.layout ?? "sidebar";
  const numbered = layout === "report" || layout === "fieldtour";
  const stamp = stampFor(chapter, story);
  const body = el("div", { class: "ng-body" });
  const own = (section: HTMLElement): HTMLElement => {
    // Each chapter keeps its own mood colours; the page follows the active one.
    setMood(section, chapter.mood.variant);
    return section;
  };
  body.append(safeFragment(chapter.body));
  const card = el(
    "div",
    { class: "ng-card" },
    stamp ? el("p", { class: "ng-stamp" }, stamp) : null,
    chapter.placeName ? el("p", { class: "ng-place" }, chapter.placeName) : null,
    el("h2", { style: `font-weight:${chapter.mood.typeWeight}` },
      numbered ? el("span", { class: "ng-number" }, String(index + 1)) : null,
      numbered ? " " : null,
      chapter.title || `Chapter ${index + 1}`),
    chapter.mood.name ? el("p", { class: "ng-mood" }, `Mood: ${chapter.mood.name}`) : null,
    body,
  );
  const map = chapter.mapImage;
  if (map) {
    const figure = el(
      "figure",
      { class: "ng-print-map" },
      el("img", { src: assets(map.asset), alt: map.alt, loading: "lazy" }),
      map.caption ? el("figcaption", {}, map.caption) : null,
    );
    card.append(figure);
  }
  if (map?.alt) card.append(el("p", { class: "ng-sr" }, `Map: ${map.alt}`));
  if (map?.caption) card.append(el("p", { class: "ng-caption" }, map.caption));
  if (layout !== "swipe") card.append(swipeControl(chapter, stage) ?? "");
  if (chapter.legend?.length) {
    card.append(
      el(
        "ul",
        { class: "ng-legend", "aria-label": "Legend" },
        ...chapter.legend.map((item) =>
          el("li", {}, el("img", { src: assets(item.asset), alt: "", width: "20", height: "14" }), item.label),
        ),
      ),
    );
  }
  if (chapter.image) {
    card.append(
      el(
        "figure",
        { class: "ng-photo" },
        el("img", { src: assets(chapter.image.asset), alt: chapter.image.alt, loading: "lazy" }),
        chapter.image.caption || chapter.image.credit
          ? el("figcaption", {}, [chapter.image.caption, chapter.image.credit].filter(Boolean).join(" "))
          : null,
      ),
    );
  }
  const transcript = chapter.audio?.find((t) => t.transcript)?.transcript;
  if (transcript) {
    card.append(
      el("details", { class: "ng-facts" }, el("summary", {}, "Read the narration"), el("p", {}, transcript)),
    );
  }
  card.append(factsBox(chapter, layout === "report") ?? "");
  return own(el(
    "section",
    {
      class: `ng-chapter ng-${chapter.layout}`,
      id: `chapter-${chapter.id}`,
      "data-index": String(index),
      "aria-labelledby": `title-${chapter.id}`,
    },
    card,
  ));
}

function arcTable(story: Story): HTMLElement | null {
  const scored = story.emotion.arc.filter((p) => p.mood);
  if (!scored.length) return null;
  const titles = new Map(story.chapters.map((c) => [c.id, c.title]));
  return el(
    "details",
    { class: "ng-facts" },
    el("summary", {}, "The emotional arc as a table"),
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Chapter"), el("th", { scope: "col" }, "Mood"),
        el("th", { scope: "col" }, "Pleasant"), el("th", { scope: "col" }, "Intensity"))),
      el("tbody", {}, ...story.emotion.arc.map((p) =>
        el("tr", {}, el("td", {}, titles.get(p.chapter) ?? ""), el("td", {}, p.mood || "no mood"),
          el("td", {}, p.valence === null ? "" : String(p.valence)),
          el("td", {}, p.arousal === null ? "" : String(p.arousal))))),
    ),
  );
}

/** "Made with Danaus" with the small mark. In the opening it flaps once (CSS). */
function madeWith(className: string): HTMLElement {
  const badge = el("p", { class: className });
  badge.append(smallMark(), "Made with Danaus");
  return badge;
}

function closing(story: Story): HTMLElement | null {
  const data = story.closing;
  if (!data && !story.story.badge) return null;
  const block = (title: string, text?: string) =>
    text ? el("div", {}, el("h3", {}, title), el("p", {}, text)) : null;
  return el(
    "footer",
    { class: "ng-closing" },
    data ? el("h2", {}, data.title) : null,
    block("Credits", data?.credits),
    block("Data sources", data?.sources),
    block("Contact", data?.contact),
    arcTable(story),
    story.basemap ? el("p", { class: "ng-note" }, `Basemap: ${story.basemap.attribution}`) : null,
    story.story.badge ? madeWith("ng-badge") : null,
  );
}

function intro(story: Story, assets: AssetUrls): HTMLElement {
  const meta = [story.story.authors?.join(", "), story.intro?.date].filter(Boolean).join(" · ");
  const cover = story.intro?.cover;
  return el(
    "header",
    { class: "ng-intro" },
    cover ? el("img", { class: "ng-cover", src: assets(cover.asset), alt: cover.alt }) : null,
    el(
      "div",
      { class: "ng-intro-text" },
      story.story.badge ? madeWith("ng-made") : null,
      el("h1", {}, story.story.title),
      story.story.subtitle ? el("p", { class: "ng-subtitle" }, story.story.subtitle) : null,
      meta ? el("p", { class: "ng-meta" }, meta) : null,
      story.chapters[0] ? el("a", { class: "ng-start", href: `#chapter-${story.chapters[0].id}` }, "Start reading") : null,
    ),
  );
}

function rail(story: Story): { nav: HTMLElement; links: HTMLAnchorElement[] } {
  const links = story.chapters.map((chapter, i) =>
    el("a", { href: `#chapter-${chapter.id}`, "aria-label": `Chapter ${i + 1}: ${chapter.title}, ${minutes(chapter.readingSeconds)}` },
      story.theme.layout === "report" ? el("span", { class: "ng-rail-number" }, String(i + 1)) : null,
      el("span", { class: "ng-dot" }),
      el("span", { class: "ng-rail-text" }, chapter.title, el("small", {}, minutes(chapter.readingSeconds)))),
  );
  const nav = el("nav", { class: "ng-rail", "aria-label": "Chapters" },
    el("ol", {}, ...links.map((a) => el("li", {}, a))));
  return { nav, links };
}

export function boot(root: HTMLElement, story: Story, mapFactory?: StageFactory): void {
  document.documentElement.lang = story.story.language;
  // Old files named one of three built-in looks; newer ones carry theme CSS.
  document.documentElement.dataset.ngTheme = story.theme.id;
  if (story.theme.layout) document.documentElement.dataset.ngLayout = story.theme.layout;
  if (story.theme.motion?.transition) document.documentElement.dataset.ngTransition = story.theme.motion.transition;
  document.title = story.story.title;
  const assets = assetUrls(story);

  const stageHost = el("div", { class: "ng-stage", "aria-hidden": "true" });
  const stageInner = el("div", { class: "ng-stage-inner" });
  const vignette = el("div", { class: "ng-vignette" });
  const overlay = el("div", { class: "ng-stage-inner ng-overlay", hidden: "" });
  stageHost.append(stageInner, overlay, vignette);
  const placeChip = el("p", { class: "ng-chip", hidden: "" });
  const progress = el("div", { class: "ng-progress" }, el("span"));
  const { nav, links } = rail(story);
  const main = el("main", { id: "ng-main" });
  const skip = el("a", { class: "ng-skip", href: "#ng-main" }, "Skip to the story");
  main.append(intro(story, assets));
  const sections = story.chapters.map((c, i) => chapterSection(story, c, i, assets, stageHost));
  sections.forEach((section, i) => {
    const heading = section.querySelector("h2");
    if (heading) heading.id = `title-${story.chapters[i].id}`;
    main.append(section);
  });
  main.append(closing(story) ?? "");

  const captionBox = el("p", { class: "ng-captions", hidden: "" });
  const engine = hasSound(story) ? new AudioEngine(story, assets, captionBox) : null;
  const connection = (navigator as { connection?: { saveData?: boolean } }).connection;
  const scored = story.emotion.arc.some((point) => point.valence !== null);
  // The cinematic layout runs the mood line across the whole page.
  const wide = story.theme.layout === "cinematic" ? innerWidth : undefined;
  const arc = scored ? drawArc(story.emotion.arc, wide) : null;
  if (arc) document.documentElement.dataset.ngArc = "";
  const top = el("div", { class: "ng-top" }, progress, arc?.svg ?? null);
  const goTo = (index: number) =>
    sections[index]?.scrollIntoView({ behavior: reducedMotionWanted() ? "auto" : "smooth" });
  const journeys = createJourneys(story, stageHost, goTo);
  const slider = story.theme.layout === "swipe" ? sharedSlider(stageHost) : null;
  root.append(skip, top, stageHost, placeChip, nav);
  // Controls come before the text, so they are next to the map in the reading order too.
  if (journeys?.bar) root.append(journeys.bar);
  if (slider) root.append(slider.bar);
  root.append(main);
  if (engine) root.append(captionBox, soundControls(engine, Boolean(connection?.saveData)));

  const fallback = createImageStage;
  let stage: Stage | null = null;
  const wantsMap = story.layers.length > 0 && mapFactory;
  if (wantsMap) stage = mapFactory(stageInner, story, assets);
  const usesImages = !stage;
  if (usesImages) stage = fallback(stageInner, story, assets);
  stageHost.dataset.stage = usesImages ? "image" : "map";
  // A swipe compares two rendered themes, so it always shows the QGIS pictures.
  const swipeStage = usesImages ? null : createImageStage(overlay, story, assets);
  if (usesImages && wantsMap && !story.chapters.some((c) => c.mapImage)) {
    stageInner.append(el("p", { class: "ng-no-map" }, "This browser can't show the map."));
  }

  let reading = false; // past the opening and before the closing part
  function showControls(): void {
    if (journeys?.bar) journeys.bar.hidden = !reading;
    if (slider) slider.bar.hidden = !reading || !slider.show(story.chapters[Math.max(0, active)]);
  }

  let active = -1;
  function activate(index: number): void {
    if (index === active) return;
    active = index;
    const chapter = story.chapters[index];
    links.forEach((link, i) => {
      if (i === index) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
    stageHost.dataset.layout = chapter.layout;
    stageHost.style.setProperty("--ng-vignette", String(chapter.mood.grade.vignette));
    setMood(document.documentElement, chapter.mood.variant);
    placeChip.textContent = chapter.placeName ?? "";
    placeChip.hidden = !chapter.placeName;
    arc?.mark(index);
    engine?.show(chapter);
    const swiping = Boolean(swipeStage && chapter.layout === "swipe" && chapter.mapImage?.after);
    overlay.hidden = !swiping;
    if (swiping) swipeStage?.show(chapter, true);
    else stage?.show(chapter, reducedMotionWanted());
    journeys?.show(chapter, swiping ? swipeStage : stage, reducedMotionWanted());
    showControls();
  }

  if (story.chapters.length) {
    activate(0);
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) activate(Number((entry.target as HTMLElement).dataset.index));
        }
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    sections.forEach((section) => observer.observe(section));
    if (journeys?.bar || slider) {
      const inside = new Set<Element>();
      const within = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (entry.isIntersecting) inside.add(entry.target);
            else inside.delete(entry.target);
          }
          reading = inside.size > 0;
          showControls();
        },
        { rootMargin: "-45% 0px -45% 0px" },
      );
      sections.forEach((section) => within.observe(section));
    }
    const end = main.querySelector(".ng-closing");
    if (end && engine) {
      new IntersectionObserver((entries) => {
        if (entries.some((entry) => entry.isIntersecting)) engine.closing();
      }).observe(end);
    }
  }

  const bar = progress.firstElementChild as HTMLElement;
  const onScroll = () => {
    const height = document.documentElement.scrollHeight - innerHeight;
    bar.style.transform = `scaleX(${height > 0 ? Math.min(1, scrollY / height) : 0})`;
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  addEventListener("keydown", (event) => {
    const target = event.target as HTMLElement;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || event.altKey || event.ctrlKey || event.metaKey) return;
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = sections[Math.max(0, Math.min(sections.length - 1, active + step))];
    if (next) {
      event.preventDefault();
      next.scrollIntoView({ behavior: reducedMotionWanted() ? "auto" : "smooth" });
    }
  });
}

/** Read the story from the page and start. */
export function start(mapFactory?: StageFactory): void {
  const data = document.getElementById("danaus-story");
  const root = document.getElementById("danaus-root");
  if (!data || !root) return;
  boot(root, JSON.parse(data.textContent ?? "{}") as Story, mapFactory);
}

export { safeUrl };
