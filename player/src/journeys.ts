// Journeys on the stage: where each traveller is at a moment, the trail behind them, and the
// time bar. Times are the place's own clock, in seconds, so they are always formatted as UTC.
import type { Chapter, Stage, Story, Track, TrackPoint } from "./types";

/** Blue, vermilion, green, purple: told apart by most colour-blind readers. */
const COLOURS = ["#0072B2", "#B84A00", "#00755A", "#8F4A78"];
const GRADIENT: [number, number, number][] = [[140, 196, 232], [11, 60, 111]];
const PLAY_MS = 14_000;
const DRAW_MS = 1600;
const STEPS = 400;

export interface Spot {
  part: number;
  index: number;
  /** How far on from that point to the next one, 0 to 1. */
  share: number;
  /** True while nothing was recorded, so the place is only the last one known. */
  lost: boolean;
}

export function clockSeconds(iso: string): number {
  return Date.parse(`${iso}Z`) / 1000;
}

export function trackSpan(track: Track): [number, number] {
  const last = track.parts[track.parts.length - 1];
  return [track.parts[0][0][2], last[last.length - 1][2]];
}

/** Where a journey is at time t. Null before it starts; its last place after it ends. */
export function spotAt(parts: TrackPoint[][], t: number): Spot | null {
  if (!parts.length || t < parts[0][0][2]) return null;
  for (let p = parts.length - 1; p >= 0; p--) {
    const part = parts[p];
    if (t < part[0][2]) continue;
    const end = part.length - 1;
    if (t >= part[end][2]) {
      return { part: p, index: end, share: 0, lost: p < parts.length - 1 && t > part[end][2] };
    }
    let low = 0;
    let high = end;
    while (high - low > 1) {
      const middle = (low + high) >> 1;
      if (part[middle][2] <= t) low = middle;
      else high = middle;
    }
    return { part: p, index: low, share: (t - part[low][2]) / (part[high][2] - part[low][2]), lost: false };
  }
  return null;
}

/** The trail fades with age but never disappears, so the way travelled stays readable. */
export function trailOpacity(age: number, span: number): number {
  return Math.max(0.3, 1 - age / Math.max(1, span * 0.35));
}

function format(t: number, language: string, options: Intl.DateTimeFormatOptions): string {
  const date = new Date(t * 1000);
  if (language === "en") language = "en-GB"; // plain "en" gives the American order
  try {
    return new Intl.DateTimeFormat(language, { ...options, timeZone: "UTC" }).format(date);
  } catch {
    return new Intl.DateTimeFormat("en", { ...options, timeZone: "UTC" }).format(date);
  }
}

export function dateText(t: number, hasClock: boolean, language: string): string {
  const day = format(t, language, { day: "numeric", month: "short", year: "numeric" });
  return hasClock ? `${day}, ${clockText(t)}` : day;
}

export function clockText(t: number): string {
  return new Date(t * 1000).toISOString().slice(11, 16);
}

export function elapsedText(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const parts = [days && `${days} d`, hours && `${hours} h`, !days && `${minutes % 60} min`];
  return `${parts.filter(Boolean).join(" ")} after the start`;
}

/** The line above a chapter's title: its date, or the day of the tour and the way there. */
export function stampFor(chapter: Chapter, story: Story): string {
  if (!chapter.time) return "";
  const t = clockSeconds(chapter.time);
  const hasClock = chapter.timeHasClock !== false;
  if (story.theme.layout === "timeline") return dateText(t, hasClock, story.story.language);
  if (story.theme.layout !== "fieldtour") return "";
  const first = Math.min(...story.chapters.filter((c) => c.time).map((c) => clockSeconds(c.time!)));
  const day = Math.floor(t / 86400) - Math.floor(first / 86400) + 1;
  const km = chapter.travelledKm;
  return [`Day ${day}`, hasClock ? clockText(t) : "", km === undefined ? "" : `${km} km from the last stop`]
    .filter(Boolean)
    .join(" · ");
}

export interface JourneyView {
  /** The time bar, in the timeline layout only. */
  bar: HTMLElement | null;
  show(chapter: Chapter, stage: Stage | null, reducedMotion: boolean): void;
  redraw(): void;
}

function button(className: string, text: string): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = text;
  return element;
}

/** A bar that steps through dated chapters, for stories with dates but no recorded route. */
function chapterBar(story: Story, goTo: (index: number) => void): JourneyView | null {
  const dated = story.chapters
    .map((chapter, index) => ({ chapter, index }))
    .filter((item) => item.chapter.time)
    .sort((a, b) => clockSeconds(a.chapter.time!) - clockSeconds(b.chapter.time!));
  if (dated.length < 2) return null;
  const { bar, input, output } = barParts();
  input.max = String(dated.length - 1);
  const label = () => {
    const { chapter } = dated[Number(input.value)];
    output.textContent = dateText(clockSeconds(chapter.time!), chapter.timeHasClock !== false, story.story.language);
    input.setAttribute("aria-valuetext", `${output.textContent}: ${chapter.title}`);
  };
  input.addEventListener("input", label);
  input.addEventListener("change", () => goTo(dated[Number(input.value)].index));
  label();
  return {
    bar,
    show(chapter) {
      const at = dated.findIndex((item) => item.chapter === chapter);
      if (at < 0) return;
      input.value = String(at);
      label();
    },
    redraw() {},
  };
}

function barParts() {
  const bar = document.createElement("div");
  bar.className = "ng-time";
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Time");
  const input = document.createElement("input");
  input.type = "range";
  input.min = "0";
  input.step = "1";
  input.value = "0";
  input.setAttribute("aria-label", "Move through time");
  const output = document.createElement("span");
  output.className = "ng-time-now";
  bar.append(input, output);
  return { bar, input, output };
}

export function createJourneys(
  story: Story,
  stageHost: HTMLElement,
  goTo: (index: number) => void,
): JourneyView | null {
  const tracks = story.tracks ?? [];
  const timeline = story.theme.layout === "timeline";
  if (!timeline && story.theme.layout !== "fieldtour") return null;
  if (!tracks.length) return timeline ? chapterBar(story, goTo) : null;

  const layer = document.createElement("div");
  layer.className = "ng-stage-inner ng-tracks";
  const canvas = document.createElement("canvas");
  layer.append(canvas);
  stageHost.append(layer);
  const pen = canvas.getContext("2d");
  const colour = new Map(tracks.map((track, i) => [track.id, COLOURS[i % COLOURS.length]]));

  const spans = tracks.map(trackSpan);
  const moments = story.chapters.filter((c) => c.time && c.timeHasClock !== false).map((c) => clockSeconds(c.time!));
  const start = Math.min(...spans.map((s) => s[0]), ...moments);
  const end = Math.max(...spans.map((s) => s[1]), ...moments);
  const longest = Math.max(1, ...spans.map((s) => s[1] - s[0]));
  let now = start;
  let comparing = false;
  let chapter: Chapter | null = null;
  let stage: Stage | null = null;
  let still = false; // reduced motion
  let frame = 0;
  const watched = new Set<Stage>();

  const from = () => (comparing ? 0 : start);
  const length = () => (comparing ? longest : Math.max(1, end - start));

  const parts = timeline ? barParts() : null;
  const play = parts ? button("ng-play", "Play") : null;
  if (parts && play) {
    parts.input.max = String(STEPS);
    parts.bar.prepend(play);
    parts.input.addEventListener("input", () => {
      stop();
      set(from() + (Number(parts.input.value) / STEPS) * length());
    });
    play.addEventListener("click", () => {
      if (frame) return stop();
      if (now >= from() + length()) now = from();
      play.textContent = "Pause";
      run(from() + length(), (PLAY_MS * (from() + length() - now)) / length());
    });
    if (tracks.length > 1) {
      const compare = button("ng-compare-journeys", "Compare journeys");
      compare.setAttribute("aria-pressed", "false");
      compare.addEventListener("click", () => {
        stop();
        comparing = !comparing;
        compare.setAttribute("aria-pressed", String(comparing));
        const time = !comparing && chapter?.time ? clockSeconds(chapter.time) : from();
        set(Math.max(from(), Math.min(from() + length(), time)));
      });
      const names = document.createElement("ul");
      names.className = "ng-time-names";
      for (const track of tracks) {
        const item = document.createElement("li");
        const swatch = document.createElement("span");
        swatch.style.background = colour.get(track.id)!;
        item.append(swatch, track.name);
        names.append(item);
      }
      parts.bar.append(compare, names);
    }
  }

  function stop(): void {
    cancelAnimationFrame(frame);
    frame = 0;
    if (play) play.textContent = "Play";
  }

  function run(to: number, ms: number): void {
    cancelAnimationFrame(frame);
    const began = performance.now();
    const first = now;
    const tick = (time: number) => {
      const share = Math.max(0, Math.min(1, (time - began) / Math.max(1, ms)));
      set(first + (to - first) * share);
      if (share < 1) frame = requestAnimationFrame(tick);
      else stop();
    };
    frame = requestAnimationFrame(tick);
  }

  function set(t: number): void {
    now = t;
    if (parts) {
      parts.input.value = String(Math.round(((now - from()) / length()) * STEPS));
      const text = comparing ? elapsedText(now) : dateText(now, true, story.story.language);
      parts.output.textContent = text;
      parts.input.setAttribute("aria-valuetext", text);
    }
    draw();
  }

  function line(points: [number, number][], stroke: string, width: number, opacity: number): void {
    pen!.globalAlpha = opacity;
    pen!.strokeStyle = stroke;
    pen!.lineWidth = width;
    pen!.beginPath();
    points.forEach(([x, y], i) => (i ? pen!.lineTo(x, y) : pen!.moveTo(x, y)));
    pen!.stroke();
  }

  function draw(): void {
    if (!pen) return;
    const scale = devicePixelRatio || 1;
    const { clientWidth: width, clientHeight: height } = layer;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
    }
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.clearRect(0, 0, width, height);
    pen.lineCap = pen.lineJoin = "round";
    const shown = new Set(chapter?.tracks ?? []);
    if (!stage?.place) return;
    const box = stage.frame ? stage.frame() : [0, 0, width, height];
    if (!box) return;
    pen.save();
    pen.beginPath();
    pen.rect(box[0], box[1], box[2], box[3]);
    pen.clip();
    drawTracks(shown, box as [number, number, number, number]);
    pen.restore();
  }

  function drawTracks(shown: Set<string>, box: [number, number, number, number]): void {
    tracks.forEach((track, n) => {
      if (!shown.has(track.id)) return;
      const [began, ended] = spans[n];
      const t = comparing ? now + began : now;
      const at = (p: number, i: number) => stage!.place!(track, p, i);
      if (still) drawGradient(track, began, ended, at);
      const spot = spotAt(track.parts, t);
      if (!spot) return;
      const paint = colour.get(track.id)!;
      let head: [number, number] | null = null;
      // Neighbours of about the same age join into one line, so their edges never overlap.
      const trail: { opacity: number; points: [number, number][] }[] = [];
      for (let p = 0; p <= spot.part; p++) {
        const part = track.parts[p];
        const last = p < spot.part ? part.length - 1 : spot.index;
        let joined = false;
        for (let i = 0; i <= last; i++) {
          const a = at(p, i);
          const next = i + 1 < part.length ? at(p, i + 1) : null;
          if (!a) return;
          const whole = i < last;
          const b: [number, number] | null = whole
            ? next
            : p === spot.part && next
              ? [a[0] + (next[0] - a[0]) * spot.share, a[1] + (next[1] - a[1]) * spot.share]
              : null;
          if (p === spot.part && i === last) head = b ?? a;
          if (!b || still) continue;
          const opacity = Math.round(trailOpacity(t - part[i][2], ended - began) * 10) / 10;
          const before = trail[trail.length - 1];
          if (joined && before.opacity === opacity) before.points.push(b);
          else trail.push({ opacity, points: [a, b] });
          joined = true;
        }
      }
      pen!.lineCap = "butt";
      for (const { opacity, points } of trail) line(points, "#fff", 7, opacity);
      for (const { opacity, points } of trail) line(points, paint, 4, opacity);
      if (!head) return;
      // Off this chapter's map, a small dot at the edge says which way the traveller is.
      const edge: [number, number] = [
        Math.max(box[0] + 8, Math.min(box[0] + box[2] - 8, head[0])),
        Math.max(box[1] + 8, Math.min(box[1] + box[3] - 8, head[1])),
      ];
      const off = Math.hypot(edge[0] - head[0], edge[1] - head[1]) > 8;
      drawMarker(off ? edge : head, paint, spot.lost, tracks.length > 1 && !off ? track.name : "", off ? 4 : 9);
    });
  }

  /** With reduced motion the whole route shows at once, light where it began, dark at its end. */
  function drawGradient(
    track: Track,
    began: number,
    ended: number,
    at: (p: number, i: number) => [number, number] | null,
  ): void {
    pen!.lineCap = "round";
    track.parts.forEach((part, p) => {
      const whole = part.map((_, i) => at(p, i));
      if (whole.every((spot) => spot)) line(whole as [number, number][], "#fff", 7, 1);
      for (let i = 0; i + 1 < part.length; i++) {
        const a = at(p, i);
        const b = at(p, i + 1);
        if (!a || !b) return;
        const share = (part[i][2] - began) / Math.max(1, ended - began);
        const rgb = GRADIENT[0].map((low, k) => Math.round(low + (GRADIENT[1][k] - low) * share));
        line([a, b], `rgb(${rgb.join(",")})`, 4, 1);
      }
    });
  }

  function drawMarker([x, y]: [number, number], paint: string, lost: boolean, name: string, radius: number): void {
    pen!.globalAlpha = 1;
    pen!.beginPath();
    pen!.arc(x, y, radius, 0, Math.PI * 2);
    pen!.fillStyle = lost ? "#fff" : paint;
    pen!.fill();
    pen!.lineWidth = 3;
    pen!.strokeStyle = lost ? paint : "#fff";
    pen!.stroke();
    if (!name) return;
    pen!.font = `500 14px ${getComputedStyle(document.body).fontFamily}`;
    pen!.textBaseline = "middle";
    pen!.lineWidth = 4;
    pen!.strokeStyle = "#fff";
    pen!.strokeText(name, x + 14, y);
    pen!.fillStyle = "#343231";
    pen!.fillText(name, x + 14, y);
  }

  if ("ResizeObserver" in window) new ResizeObserver(() => draw()).observe(layer);
  set(now);

  return {
    bar: parts?.bar ?? null,
    show(next, nextStage, reducedMotion) {
      const first = !chapter;
      chapter = next;
      stage = nextStage;
      still = reducedMotion;
      if (stage?.onMove && !watched.has(stage)) {
        watched.add(stage);
        stage.onMove(draw);
      }
      stop();
      // A date without a clock time says nothing about where on the route to stand.
      if (comparing || !next.time || next.timeHasClock === false) return draw();
      const to = clockSeconds(next.time);
      const drawn = story.theme.motion?.routeDraw !== false;
      if (first || reducedMotion || !drawn) set(to);
      else run(to, DRAW_MS);
    },
    redraw: draw,
  };
}
