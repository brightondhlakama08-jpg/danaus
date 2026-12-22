// Web Audio engine. Nothing is created until the reader presses Start with sound,
// because browsers block autoplay and a story should never surprise anyone.
import type { AssetUrls, AudioTrack, Chapter, Story } from "./types";

const FADE_SECONDS = 1.2;
const DUCKED = 0.25; // ambience and music level under narration
const START_SECONDS = 4; // Firefox waits forever on a computer with no sound output

export interface Cue {
  start: number;
  end: number;
  text: string;
}

function seconds(stamp: string): number {
  const [h, m, s] = stamp.split(":");
  return Number(h) * 3600 + Number(m) * 60 + Number(s);
}

export function parseVtt(vtt: string): Cue[] {
  const cues: Cue[] = [];
  const lines = vtt.split(/\r?\n/);
  lines.forEach((line, i) => {
    const match = /^([\d:.]+)\s+-->\s+([\d:.]+)/.exec(line);
    if (match) cues.push({ start: seconds(match[1]), end: seconds(match[2]), text: lines[i + 1] ?? "" });
  });
  return cues;
}

export function linearGain(volume: number, gainDb: number): number {
  return volume * 10 ** (gainDb / 20);
}

async function loadBytes(url: string): Promise<ArrayBuffer> {
  if (url.startsWith("data:")) {
    const binary = atob(url.slice(url.indexOf(",") + 1));
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes.buffer;
  }
  return (await fetch(url)).arrayBuffer();
}

interface Playing {
  kind: string;
  source: AudioBufferSourceNode;
  gain: GainNode;
  level: number;
}

export class AudioEngine {
  private context: AudioContext | null = null;
  private master: GainNode | null = null;
  private buffers = new Map<string, Promise<AudioBuffer>>();
  private playing: Playing[] = [];
  private token = 0;
  private current: Chapter | null = null;
  private cues: Cue[] = [];
  private cueStart = 0;
  private muted = false;
  private failed = false;
  captionsOn = true;

  constructor(
    private story: Story,
    private assets: AssetUrls,
    private captionBox: HTMLElement,
  ) {
    this.report("off");
  }

  private report(state: string): void {
    document.documentElement.dataset.ngAudio = state;
  }

  private buffer(asset: string): Promise<AudioBuffer> {
    let found = this.buffers.get(asset);
    if (!found) {
      found = loadBytes(this.assets(asset)).then((bytes) => this.context!.decodeAudioData(bytes));
      this.buffers.set(asset, found);
    }
    return found;
  }

  /** Returns false if this browser can't play the story's sound. */
  async start(): Promise<boolean> {
    const Context = window.AudioContext ?? (window as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Context) return false;
    this.context = new Context();
    const ready = await Promise.race([
      this.context.resume().then(() => true, () => false),
      new Promise<boolean>((done) => setTimeout(() => done(false), START_SECONDS * 1000)),
    ]);
    if (!ready) return false;
    this.master = this.context.createGain();
    this.master.connect(this.context.destination);
    this.report("on");
    const opening = this.story.audio?.opening;
    addEventListener("visibilitychange", () => {
      if (document.hidden) void this.context?.suspend();
      else void this.context?.resume();
    });
    try {
      if (opening) await this.playOnce(opening);
      if (this.current) await this.play(this.current);
      return true;
    } catch {
      return false; // usually a codec the browser lacks
    }
  }

  get started(): boolean {
    return this.context !== null;
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    if (this.context && this.master) {
      this.master.gain.setTargetAtTime(muted ? 0 : 1, this.context.currentTime, 0.05);
    }
    this.report(muted ? "muted" : "on");
  }

  show(chapter: Chapter): void {
    this.current = chapter;
    if (this.context && !this.failed) this.play(chapter).catch(() => undefined);
  }

  /** Stop trying, and let the story carry on in silence. */
  giveUp(): void {
    this.failed = true;
    this.report("unavailable");
  }

  private fadeOutAll(): void {
    const now = this.context!.currentTime;
    for (const item of this.playing) {
      item.gain.gain.cancelScheduledValues(now);
      item.gain.gain.setTargetAtTime(0, now, FADE_SECONDS / 3);
      item.source.stop(now + FADE_SECONDS * 2);
    }
    this.playing = [];
    this.cues = [];
    this.captionBox.textContent = "";
    this.captionBox.hidden = true;
  }

  private duck(active: boolean): void {
    const now = this.context!.currentTime;
    for (const item of this.playing) {
      if (item.kind === "narration") continue;
      const level = active ? item.level * DUCKED : item.level;
      item.gain.gain.setTargetAtTime(level, now, 0.3);
    }
    document.documentElement.dataset.ngDucked = String(active);
  }

  private async playTrack(track: AudioTrack): Promise<Playing> {
    const context = this.context!;
    const buffer = await this.buffer(track.asset);
    const source = context.createBufferSource();
    const gain = context.createGain();
    source.buffer = buffer;
    source.loop = track.loop;
    source.connect(gain).connect(this.master!);
    const level = linearGain(track.volume, track.gainDb);
    gain.gain.value = 0;
    gain.gain.setTargetAtTime(level, context.currentTime, FADE_SECONDS / 3);
    source.start();
    return { kind: track.kind, source, gain, level };
  }

  private async playOnce(track: AudioTrack): Promise<void> {
    const item = await this.playTrack(track);
    await new Promise((done) => {
      item.source.onended = done;
    });
  }

  /** Play a chapter's tracks. Scrolling on cancels anything still loading. */
  private async play(chapter: Chapter): Promise<void> {
    const token = ++this.token;
    this.fadeOutAll();
    const tracks = chapter.audio ?? [];
    await Promise.all(tracks.map((t) => this.buffer(t.asset)));
    if (token !== this.token) return;
    const started = await Promise.all(tracks.map((t) => this.playTrack(t)));
    if (token !== this.token) {
      for (const item of started) item.source.stop();
      return;
    }
    this.playing = started;
    document.documentElement.dataset.ngPlaying = started.map((p) => p.kind).sort().join(",");
    const narration = started.find((p) => p.kind === "narration");
    if (!narration) return;
    this.duck(true);
    narration.source.onended = () => {
      if (token === this.token) {
        this.duck(false);
        this.captionBox.hidden = true;
      }
    };
    const track = tracks.find((t) => t.kind === "narration");
    this.cues = track?.captions ? parseVtt(track.captions) : [];
    this.cueStart = this.context!.currentTime;
    this.tickCaptions(token);
  }

  private tickCaptions(token: number): void {
    if (token !== this.token || !this.cues.length) return;
    const now = this.context!.currentTime - this.cueStart;
    const cue = this.cues.find((c) => now >= c.start && now < c.end);
    this.captionBox.textContent = cue?.text ?? "";
    this.captionBox.hidden = !cue || !this.captionsOn;
    requestAnimationFrame(() => this.tickCaptions(token));
  }

  closing(): void {
    const closing = this.story.audio?.closing;
    if (this.context && closing && !this.failed) {
      this.token++;
      this.fadeOutAll();
      void this.playOnce(closing);
    }
  }

  stop(): void {
    this.token++;
    this.fadeOutAll();
    this.muted = false;
  }
}

/** The sound controls. Readers on a data-saver connection are asked before anything loads. */
export function soundControls(engine: AudioEngine, saveData: boolean): HTMLElement {
  const bar = document.createElement("div");
  bar.className = "ng-sound";
  const start = document.createElement("button");
  start.type = "button";
  start.textContent = saveData ? "Sound is off to save data. Turn on" : "Start with sound";
  const mute = document.createElement("button");
  mute.type = "button";
  mute.textContent = "Mute";
  mute.setAttribute("aria-pressed", "false");
  mute.hidden = true;
  const captions = document.createElement("button");
  captions.type = "button";
  captions.textContent = "Captions";
  captions.setAttribute("aria-pressed", "true");
  captions.hidden = true;
  start.addEventListener("click", () => {
    start.hidden = true;
    mute.hidden = false;
    captions.hidden = false;
    void engine.start().then((ok) => {
      if (ok) return;
      engine.giveUp();
      mute.hidden = true;
      captions.hidden = true;
      note.hidden = false;
    });
  });
  mute.addEventListener("click", () => {
    const next = mute.getAttribute("aria-pressed") !== "true";
    mute.setAttribute("aria-pressed", String(next));
    engine.setMuted(next);
  });
  captions.addEventListener("click", () => {
    engine.captionsOn = !engine.captionsOn;
    captions.setAttribute("aria-pressed", String(engine.captionsOn));
  });
  const note = document.createElement("p");
  note.className = "ng-sound-note";
  note.setAttribute("role", "status");
  note.textContent = "This browser can't play the sound. Open Read the narration in a chapter for the words.";
  note.hidden = true;
  bar.append(start, mute, captions, note);
  return bar;
}

export function hasSound(story: Story): boolean {
  return Boolean(
    story.audio?.opening || story.audio?.closing || story.chapters.some((c) => c.audio?.length),
  );
}
