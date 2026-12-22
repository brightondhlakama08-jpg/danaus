// Map mode: the story's own layers in MapLibre. Offline there is no basemap and no
// glyph server, so labels are small DOM elements rather than MapLibre text.
import maplibregl from "maplibre-gl";
import type { Map as MapLibreMap, StyleSpecification } from "maplibre-gl";
import type { AssetUrls, Chapter, Layer, Stage, Story } from "./types";

const EASING = {
  "ease-in": (t: number) => t * t,
  "ease-out": (t: number) => t * (2 - t),
  "ease-in-out": (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2),
};

function webglWorks(): boolean {
  const canvas = document.createElement("canvas");
  return Boolean(canvas.getContext("webgl2") || canvas.getContext("webgl"));
}

function decodeJson(url: string): unknown {
  const comma = url.indexOf(",");
  const bytes = Uint8Array.from(atob(url.slice(comma + 1)), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

function geojsonData(url: string): unknown {
  // Inline data can go straight in. A path is fetched by MapLibre's worker.
  return url.startsWith("data:") ? decodeJson(url) : url;
}

function layerIds(layer: Layer): string[] {
  return layer.kind === "image"
    ? [`ng-${layer.id}`]
    : (layer.style ?? []).map((_, i) => `ng-${layer.id}-${i}`);
}

function popupContent(properties: Record<string, unknown>, fields: string[]): HTMLElement {
  const list = document.createElement("dl");
  list.className = "ng-popup";
  for (const field of fields) {
    if (!(field in properties)) continue;
    const term = document.createElement("dt");
    term.textContent = field;
    const value = document.createElement("dd");
    value.textContent = String(properties[field]);
    list.append(term, value);
  }
  return list;
}

export function createMapStage(host: HTMLElement, story: Story, assets: AssetUrls): Stage | null {
  if (!webglWorks()) return null;
  const online = navigator.onLine && story.basemap && !location.protocol.startsWith("file");
  const first = story.chapters[0];
  const blank: StyleSpecification = {
    version: 8,
    sources: {},
    layers: [{ id: "ng-bg", type: "background", paint: { "background-color": "#F6F5F2" } }],
  };
  let map: MapLibreMap;
  try {
    map = new maplibregl.Map({
      container: host,
      style: online ? story.basemap!.url : blank,
      center: first?.camera.center,
      zoom: first?.camera.zoom,
      attributionControl: online ? { compact: false, customAttribution: story.basemap!.attribution } : false,
      canvasContextAttributes: { preserveDrawingBuffer: true },
      cooperativeGestures: true,
    });
  } catch {
    return null;
  }

  const markers = new Map<string, maplibregl.Marker[]>();
  let pending: Chapter | null = first ?? null;
  let reduced = false;
  let ready = false;

  function addLayers(): void {
    for (const layer of story.layers) {
      const url = assets(layer.asset);
      if (layer.kind === "image" && layer.bounds) {
        const [w, s, e, n] = layer.bounds;
        map.addSource(`ng-${layer.id}`, {
          type: "image",
          url,
          coordinates: [[w, n], [e, n], [e, s], [w, s]],
        });
        map.addLayer({ id: `ng-${layer.id}`, type: "raster", source: `ng-${layer.id}` });
        continue;
      }
      map.addSource(`ng-${layer.id}`, {
        type: "geojson",
        data: geojsonData(url) as never,
      });
      (layer.style ?? []).forEach((style, i) => {
        const id = `ng-${layer.id}-${i}`;
        map.addLayer({ ...style, id, source: `ng-${layer.id}` } as never);
        if (layer.popupFields?.length) {
          map.on("click", id, (event) => {
            const feature = event.features?.[0];
            if (!feature) return;
            new maplibregl.Popup({ closeButton: true })
              .setLngLat(event.lngLat)
              .setDOMContent(popupContent(feature.properties ?? {}, layer.popupFields!))
              .addTo(map);
          });
        }
      });
      const labels = layer.labels;
      if (labels) {
        markers.set(
          layer.id,
          labels.items.map(([lon, lat, text]) => {
            const element = document.createElement("span");
            element.className = "ng-map-label";
            element.textContent = text;
            element.style.color = labels.color;
            element.style.fontSize = `${labels.size}px`;
            // Beside the point, as QGIS places it, so the label never hides the data.
            return new maplibregl.Marker({ element, anchor: "left", offset: [8, 0] }).setLngLat([lon, lat]);
          }),
        );
      }
    }
  }

  function setVisible(chapter: Chapter): void {
    const wanted = new Set(chapter.layers);
    for (const layer of story.layers) {
      const on = wanted.has(layer.id);
      for (const id of layerIds(layer)) {
        if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
      }
      for (const marker of markers.get(layer.id) ?? []) {
        if (on) marker.addTo(map);
        else marker.remove();
      }
    }
  }

  function move(chapter: Chapter, reducedMotion: boolean): void {
    setVisible(chapter);
    map.resize(); // the map's panel can change size between layouts
    const { camera } = chapter;
    const target = {
      bearing: camera.bearing,
      pitch: camera.pitch,
      padding: chapter.layout === "side" ? { left: Math.min(host.clientWidth * 0.1, 40), right: 40, top: 40, bottom: 40 } : 40,
    };
    const fitted = map.cameraForBounds(camera.bounds, target);
    if (!fitted) return;
    if (reducedMotion) map.jumpTo(fitted);
    else map.flyTo({ ...fitted, duration: camera.durationMs, easing: EASING[camera.easing], essential: false });
  }

  map.on("load", () => {
    addLayers();
    ready = true;
    host.dataset.ready = "true";
    if (pending) move(pending, reduced);
  });

  return {
    show(chapter: Chapter, reducedMotion: boolean) {
      pending = chapter;
      reduced = reducedMotion;
      if (ready) move(chapter, reducedMotion);
    },
    place(track, part, index) {
      const [lon, lat] = track.parts[part][index];
      const { x, y } = map.project([lon, lat]);
      return [x, y];
    },
    onMove(callback) {
      map.on("move", callback);
      map.on("resize", callback);
      map.on("load", callback);
    },
    destroy() {
      map.remove();
    },
  };
}
