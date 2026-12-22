// Danaus Story Format v1. The schema in schemas/danaus-story-v1.json is the source of truth.

export interface Asset {
  id: string;
  mime: string;
  bytes: number;
  licence?: string;
  path?: string;
  data?: string;
}

export interface Camera {
  center: [number, number];
  zoom: number;
  bearing: number;
  pitch: number;
  durationMs: number;
  easing: "ease-in" | "ease-out" | "ease-in-out";
  bounds: [number, number, number, number];
}

export interface Driver {
  label: string;
  value: number | null;
  unit: string;
  source: string;
  basis: "story" | "range" | "";
}

export type MoodVariant = "calm" | "joy" | "hope" | "tense" | "sad" | "triumph" | "unsettled";
export type ThemeLayout = "sidebar" | "cinematic" | "report" | "swipe" | "timeline" | "fieldtour";

/** The theme a story was published with. Colours and fonts arrive as CSS from the exporter. */
export interface StoryTheme {
  /** A theme package id. Files from before themes say afina, dusk or paper. */
  id: string;
  version?: string;
  overrides?: Record<string, unknown>;
  name?: string;
  layout?: ThemeLayout;
  dark?: boolean;
  moods?: MoodVariant[];
  motion?: { flyToMs?: number; transition?: "fade" | "slide" | "none"; routeDraw?: boolean };
  captionsRequired?: boolean;
  comments?: boolean;
}

export interface Mood {
  name: string;
  valence?: number | null;
  arousal?: number | null;
  grade: { saturation: number; warmth: number; vignette: number };
  typeWeight: 300 | 400 | 500;
  drivers: Driver[];
  /** The theme's colour variant for this mood; empty in facts mode. */
  variant?: MoodVariant | "";
}

export interface Image {
  asset: string;
  alt: string;
  caption?: string;
  credit?: string;
}

export interface MapImage {
  asset: string;
  alt: string;
  caption?: string;
  after?: string;
  beforeLabel?: string;
  afterLabel?: string;
  /** Per track id, each part's points as shares of the picture's width and height. */
  tracks?: Record<string, [number, number][][]>;
}

/** Longitude, latitude and the place's own clock time in seconds. */
export type TrackPoint = [number, number, number];

export interface Track {
  id: string;
  name: string;
  /** Split where nothing was recorded. */
  parts: TrackPoint[][];
}

export interface AudioTrack {
  kind: "narration" | "ambience" | "music";
  asset: string;
  volume: number;
  gainDb: number;
  loop: boolean;
  captions?: string;
  transcript?: string;
}

export interface Chapter {
  id: string;
  title: string;
  body: string;
  placeName?: string;
  layout: "side" | "full" | "swipe";
  camera: Camera;
  layers: string[];
  mood: Mood;
  facts?: string[];
  mapImage?: MapImage;
  image?: Image;
  legend?: { label: string; asset: string }[];
  audio?: AudioTrack[];
  commentForm?: boolean;
  /** Clock time with no offset, such as 2026-03-04T09:40:00. */
  time?: string;
  timeHasClock?: boolean;
  travelledKm?: number;
  tracks?: string[];
  readingSeconds: number;
}

export interface Layer {
  id: string;
  name: string;
  kind: "geojson" | "image";
  asset: string;
  bounds?: [number, number, number, number];
  style?: Record<string, unknown>[];
  popupFields?: string[];
  labels?: { color: string; size: number; items: [number, number, string][] };
}

export interface ArcPoint {
  chapter: string;
  mood: string;
  valence: number | null;
  arousal: number | null;
}

export interface Story {
  format: "danaus-story-v1";
  story: {
    id: string;
    slug: string;
    title: string;
    subtitle?: string;
    language: string;
    authors?: string[];
    licence?: string;
    credits?: string;
    sources?: string[];
    created: string;
    updated: string;
    badge: boolean;
  };
  theme: StoryTheme;
  emotion: { mode: "full" | "facts"; arc: ArcPoint[] };
  basemap?: { kind: "vector-style"; url: string; attribution: string };
  audio?: { opening?: AudioTrack; closing?: AudioTrack };
  intro?: { date?: string; cover?: Image };
  chapters: Chapter[];
  closing?: { title: string; credits?: string; sources?: string; contact?: string };
  tracks?: Track[];
  layers: Layer[];
  assets: Asset[];
}

/** What shows the map. Image mode and MapLibre both implement this. */
export interface Stage {
  show(chapter: Chapter, reducedMotion: boolean): void;
  /** Where a journey's point is on the stage, in CSS pixels. */
  place?(track: Track, part: number, index: number): [number, number] | null;
  /** The part of the stage the map covers: x, y, width, height. All of it when missing. */
  frame?(): [number, number, number, number] | null;
  /** Call back when places change: the map moved or the picture loaded. */
  onMove?(callback: () => void): void;
  destroy?(): void;
}

export type StageFactory = (host: HTMLElement, story: Story, assets: AssetUrls) => Stage | null;
export type AssetUrls = (id: string) => string;
