// The emotional arc. One axis: the line is valence and the band's width is arousal.
// Chapters with no mood leave a gap rather than a guess.
import type { ArcPoint } from "./types";

const SVG = "http://www.w3.org/2000/svg";
const WIDTH = 240;
const HEIGHT = 36;
const MAX_BAND = 0.35;

export function x(index: number, count: number, width = WIDTH): number {
  return count < 2 ? width / 2 : 4 + ((width - 8) * index) / (count - 1);
}

export function y(valence: number): number {
  const clamped = Math.max(-1.35, Math.min(1.35, valence));
  return 2 + ((HEIGHT - 4) * (1.35 - clamped)) / 2.7;
}

export interface Run {
  start: number;
  points: { i: number; v: number; a: number }[];
}

/** Unbroken stretches of chapters that have a mood. */
export function runs(arc: ArcPoint[]): Run[] {
  const out: Run[] = [];
  let current: Run | null = null;
  arc.forEach((point, i) => {
    if (point.valence === null || point.arousal === null) {
      current = null;
      return;
    }
    if (!current) {
      current = { start: i, points: [] };
      out.push(current);
    }
    current.points.push({ i, v: point.valence, a: point.arousal });
  });
  return out;
}

function shape(name: string, attrs: Record<string, string>): SVGElement {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  return element;
}

export function drawArc(arc: ArcPoint[], pageWidth?: number): { svg: SVGSVGElement; mark: (index: number) => void } {
  // Across the whole page the line is 1.5 times as tall, so its dots stay round.
  const width = pageWidth ? pageWidth / 1.5 : WIDTH;
  const svg = shape("svg", {
    viewBox: `0 0 ${width} ${HEIGHT}`,
    preserveAspectRatio: pageWidth ? "none" : "xMidYMid meet",
    class: "ng-arc",
    "aria-hidden": "true",
    focusable: "false",
  }) as SVGSVGElement;
  const n = arc.length;
  svg.appendChild(shape("line", { x1: "0", x2: String(width), y1: String(y(0)), y2: String(y(0)), class: "ng-arc-zero" }));
  for (const run of runs(arc)) {
    if (run.points.length > 1) {
      const upper = run.points.map((p) => `${x(p.i, n, width)},${y(p.v + p.a * MAX_BAND)}`);
      const lower = run.points.map((p) => `${x(p.i, n, width)},${y(p.v - p.a * MAX_BAND)}`).reverse();
      svg.appendChild(shape("polygon", { points: [...upper, ...lower].join(" "), class: "ng-arc-band" }));
      svg.appendChild(shape("polyline", { points: run.points.map((p) => `${x(p.i, n, width)},${y(p.v)}`).join(" "), class: "ng-arc-line" }));
    }
  }
  const dots = arc.map((point, i) => {
    if (point.valence === null) return null;
    const dot = shape("circle", { cx: String(x(i, n, width)), cy: String(y(point.valence)), r: "2.5", class: "ng-arc-dot" });
    svg.appendChild(dot);
    return dot;
  });
  return {
    svg,
    mark(index: number) {
      dots.forEach((dot, i) => dot?.classList.toggle("ng-arc-now", i === index));
    },
  };
}
