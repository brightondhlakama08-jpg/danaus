// The Danaus mark for the "Made with Danaus" chip: the small mark from the brand kit
// (docs/brand/danaus-mark-small.svg), built with DOM calls so no HTML string is parsed.
// The shapes come from scripts/build_brand.py (mark-shapes.ts).
// The wings flap twice when the story opens, then rest (see docs/brand/animated-mark.html).
import { MARK_BOX, SHAPES, type Shape } from "./mark-shapes";

const SVG = "http://www.w3.org/2000/svg";

function build([tag, attrs, children]: Shape): SVGElement {
  const node = document.createElementNS(SVG, tag) as SVGElement;
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  for (const child of children) node.append(build(child));
  return node;
}

/** The small mark. Ink parts use --ng-mark-ink so dark themes get the reversed mark. */
export function smallMark(): SVGSVGElement {
  const svg = document.createElementNS(SVG, "svg");
  const attrs = { viewBox: MARK_BOX, class: "ng-mark", "aria-hidden": "true", focusable: "false" };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  for (const shape of SHAPES) svg.append(build(shape));
  return svg;
}
