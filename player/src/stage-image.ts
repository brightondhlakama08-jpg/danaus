// Image mode: the maps QGIS rendered, cross-faded as the reader scrolls.
import type { AssetUrls, Chapter, Stage, Story } from "./types";

export function createImageStage(host: HTMLElement, _story: Story, assets: AssetUrls): Stage {
  const front = document.createElement("img");
  const back = document.createElement("img");
  const after = document.createElement("img");
  // The chapter text carries the map's description, so these stay out of the reading order.
  for (const img of [front, back, after]) {
    img.alt = "";
    img.decoding = "async";
    img.className = "ng-stage-img";
    host.appendChild(img);
  }
  back.classList.add("ng-hidden");
  after.classList.add("ng-after");
  let current = "";
  let places: Record<string, [number, number][][]> = {};
  let shown = front;

  // The picture is fitted inside the stage, so it can have empty bands beside it.
  function frame(): [number, number, number, number] | null {
    const { naturalWidth, naturalHeight } = shown;
    if (!naturalWidth) return null;
    const scale = Math.min(host.clientWidth / naturalWidth, host.clientHeight / naturalHeight);
    const [width, height] = [naturalWidth * scale, naturalHeight * scale];
    return [(host.clientWidth - width) / 2, (host.clientHeight - height) / 2, width, height];
  }

  return {
    frame,
    place(track, part, index) {
      const spot = places[track.id]?.[part]?.[index];
      const box = frame();
      return spot && box ? [box[0] + spot[0] * box[2], box[1] + spot[1] * box[3]] : null;
    },
    onMove(callback) {
      front.addEventListener("load", callback);
      back.addEventListener("load", callback);
    },
    show(chapter: Chapter, reducedMotion: boolean) {
      places = chapter.mapImage?.tracks ?? {};
      const asset = chapter.mapImage?.asset;
      if (!asset || asset === current) return;
      current = asset;
      const url = assets(asset);
      const [show, hide] = front.classList.contains("ng-hidden") ? [front, back] : [back, front];
      show.src = url;
      shown = show;
      host.classList.toggle("ng-instant", reducedMotion);
      show.classList.remove("ng-hidden");
      hide.classList.add("ng-hidden");
      const afterAsset = chapter.layout === "swipe" ? chapter.mapImage?.after : undefined;
      after.hidden = !afterAsset;
      if (afterAsset) after.src = assets(afterAsset);
    },
  };
}
