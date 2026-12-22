# SPDX-License-Identifier: GPL-2.0-or-later
"""Run an export: render, collect layers, build the document, write the files."""

from __future__ import annotations

import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from qgis.core import QgsFeedback, QgsProject, QgsTask, QgsVectorLayer
from qgis.PyQt.QtCore import QObject, pyqtSignal

from ..audio import encode, tracks
from ..audio import library as audio_library
from ..core import log, story_format, tasks
from ..core.model import LAYOUT_SWIPE, MAP_MODE_INTERACTIVE, AudioTrack, Story
from ..field import consent
from ..flow import journeys, layouts
from ..flow.make_story import Pipeline, Step
from ..themes import styles
from . import html, layers, render
from .assets import ALWAYS_INLINE, Assets

MIB = 1024 * 1024


@dataclass
class ExportOptions:
    path: str  # the .html file, or the .zip
    map_mode: str = "image"
    as_zip: bool = False
    limit_mb: int = 15
    force: bool = False  # write a single file even over the limit
    ffmpeg: str = ""
    with_sound: bool = True
    try_theme: object = None  # preview: draw the map in this Theme without applying it


@dataclass
class ExportResult:
    path: str = ""
    bytes: int = 0
    over_limit: bool = False
    message: str = ""


class _LayerTask(QgsTask):
    """Write GeoJSON in the background."""

    done = pyqtSignal()
    broken = pyqtSignal(str)

    def __init__(self, jobs: list):
        super().__init__("Preparing map layers", QgsTask.Flag.CanCancel)
        self.jobs = jobs
        self.feedback = QgsFeedback()
        self.results = {}
        self.error = ""

    def run(self):
        try:
            for job in self.jobs:
                self.results[job.public_id] = layers.to_geojson(job, self.feedback)
            return not self.feedback.isCanceled()
        except Exception as exc:  # noqa: BLE001 (a task must never crash QGIS)
            log.error(f"Layer export failed: {exc!r}")
            self.error = str(exc)
            return False

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def finished(self, ok):
        if ok:
            self.done.emit()
        else:
            self.broken.emit(self.error or "The export was cancelled.")


class _AudioTask(QgsTask):
    """Measure and encode sound in the background."""

    done = pyqtSignal()
    broken = pyqtSignal(str)

    def __init__(self, items: list, ffmpeg: str, folder: str):
        super().__init__("Preparing sound", QgsTask.Flag.CanCancel)
        self.items = items  # (key, path, kind)
        self.ffmpeg = ffmpeg
        self.folder = folder
        self.results = {}  # key: (bytes, mime, gain in dB)
        self.skipped = []

    def run(self):
        ready = {}  # a theme's sound plays in many chapters, but is encoded once
        for n, (key, path, kind) in enumerate(self.items):
            if self.isCanceled():
                return False
            try:
                if (path, kind) not in ready:
                    ready[path, kind] = self._prepare(path, kind, n)
                self.results[key] = ready[path, kind]
            except (OSError, encode.EncodeError) as exc:
                log.warning(f"Couldn't prepare sound {Path(path).name}: {exc}")
                self.skipped.append(Path(path).name)
        return True

    def _prepare(self, path: str, kind: str, n: int) -> tuple:
        if not self.ffmpeg:
            suffix = Path(path).suffix.lower()
            return Path(path).read_bytes(), tracks.MIMES.get(suffix, "audio/mpeg"), 0.0
        target = str(Path(self.folder) / f"track-{n}.m4a")
        gain = encode.gain_db(encode.measure_lufs(self.ffmpeg, path))
        encode.encode(self.ffmpeg, path, target, kind)
        return Path(target).read_bytes(), "audio/mp4", gain

    def finished(self, ok):
        if ok:
            self.done.emit()
        else:
            self.broken.emit("The export was cancelled.")


class ExportJob(QObject):
    progress = pyqtSignal(str, int, int)
    finished = pyqtSignal(object)  # ExportResult
    failed = pyqtSignal(str)

    def __init__(self, story: Story, options: ExportOptions, project=None, parent=None):
        super().__init__(parent)
        self.story = story
        self.options = options
        self.project = project or QgsProject.instance()
        self.assets = Assets(consent.for_project(self.project))
        self.maps = {}  # chapter id or "<id>:after": asset id
        self.queue = None
        self.layer_task = None
        self.layer_ids = {}
        self.layer_docs = []
        self.audio_assets = {}  # key: (asset id, gain in dB)
        self.theme_sound = None  # worked out once, from the story's theme
        self.audio_task = None
        self.audio_folder = None
        self.result = ExportResult()
        self.pipeline = None
        self.tracks = []  # published journeys, only in layouts that play them
        self.track_places = {}  # chapter id: {track id: parts in the picture}
        self.copies = {}  # layer id: a copy styled by options.try_theme

    @property
    def map_mode(self) -> bool:
        return self.options.map_mode == MAP_MODE_INTERACTIVE

    def start(self) -> None:
        problems = self.story.problems() + consent.problems(self.story, self.assets.refusals)
        if problems:
            self.failed.emit("\n".join(problems))
            return
        self.pipeline = Pipeline(
            [
                Step("Drawing the maps", self._render),
                Step("Preparing map layers", self._layers),
                Step("Preparing sound", self._audio),
                Step("Building your story", self._write),
            ],
            on_step=self.progress.emit,
            on_finish=self._finish,
            on_note=lambda text: setattr(self.result, "message", text),
        )
        self.pipeline.start()

    def cancel(self) -> None:
        if self.pipeline is not None:
            self.pipeline.cancel()
        if self.queue is not None:
            self.queue.cancel()
        if self.layer_task is not None:
            self.layer_task.cancel()

    def _finish(self, ok: bool) -> None:
        if ok:
            self.finished.emit(self.result)
        else:
            self.failed.emit(self.result.message or "The export was cancelled.")

    def _layer(self, layer_id: str):
        """The layer as this story shows it: a themed copy in a preview, or the real one."""
        return self.copies.get(layer_id) or self.project.mapLayer(layer_id)

    # Steps ---------------------------------------------------------------

    def _render(self, done, fail) -> None:
        overrides = {}
        if self.options.try_theme is not None:
            used = {i for c in self.story.chapters for i in c.view.layers}
            found = [self.project.mapLayer(i) for i in used]
            self.copies = styles.styled_copies(
                self.options.try_theme, [layer for layer in found if layer is not None])
            overrides = styles.style_overrides(self.copies)
        jobs = []
        for chapter in self.story.chapters:
            view = chapter.view
            if chapter.layout == LAYOUT_SWIPE:
                jobs.append((chapter.id, render.settings_for(
                    view, self.project, chapter.swipe_theme_before)))
                jobs.append((f"{chapter.id}:after", render.settings_for(
                    view, self.project, chapter.swipe_theme_after)))
            else:
                jobs.append((chapter.id, render.settings_for(
                    view, self.project, view.theme, overrides)))
        self._collect_tracks()
        self.queue = render.RenderQueue(jobs, self)
        self.queue.rendered.connect(
            lambda key, data: self.maps.__setitem__(key, self.assets.add_bytes(data, "image/jpeg"))
        )
        self.queue.finished.connect(done)
        self.queue.start()

    def _collect_tracks(self) -> None:
        """Journeys on the chapters' maps, and where they run in each picture.

        Times say where someone was and when, so they're only published in the two layouts
        that need them.
        """
        _theme, data, _overrides = story_format.story_theme(self.story)
        if data["layout"] not in (layouts.TIMELINE, layouts.FIELDTOUR):
            return
        ids = {}  # layer id: its track ids
        for chapter in self.story.chapters:
            shown = render.visible_layers(chapter.view, self.project)
            places = {}
            for layer in shown:
                if not journeys.is_journey(layer):
                    continue
                if layer.id() not in ids:
                    ids[layer.id()] = []
                    for name, parts in journeys.published_tracks(layer):
                        track_id = f"track-{len(self.tracks) + 1}"
                        ids[layer.id()].append(track_id)
                        self.tracks.append({
                            "id": track_id, "name": name,
                            "parts": [[[round(x, 6), round(y, 6), round(t)] for x, y, t in p]
                                      for p in parts]})
                for track in self.tracks:
                    if track["id"] in ids[layer.id()]:
                        places[track["id"]] = render.picture_shares(
                            chapter.view, self.project, track["parts"])
            self.track_places[chapter.id] = places

    def _layers(self, done, fail) -> None:
        if not self.map_mode:
            done()
            return
        used = []
        for chapter in self.story.chapters:
            for layer_id in chapter.view.layers:
                if layer_id not in used and self.project.mapLayer(layer_id) is not None:
                    used.append(layer_id)
        jobs, skipped = [], []
        for n, layer_id in enumerate(used, 1):
            layer = self._layer(layer_id)
            public = f"layer-{n}"  # QGIS ids stay private
            self.layer_ids[layer_id] = public
            if isinstance(layer, QgsVectorLayer):
                options = self.story.layer_options.get(layer_id, {})
                jobs.append(layers.prepare(layer, public, options, self.project))
            else:
                skipped.append(layer.name())
        if skipped:
            # A map that silently lost a layer would mislead readers, so say so.
            self.result.message = (
                f"These layers aren't in the interactive map yet: {', '.join(skipped)}. "
                "Choose pictures of your maps to include them."
            )
        self.layer_task = _LayerTask(jobs)

        def finished():
            for job in jobs:
                data, labels = self.layer_task.results[job.public_id]
                entry = {
                    "id": job.public_id,
                    "name": job.name,
                    "kind": "geojson",
                    "asset": self.assets.add_bytes(data, "application/geo+json"),
                    "style": job.styles,
                    "popupFields": job.popup_fields,
                    "role": job.role,
                }
                if labels:
                    entry["labels"] = {
                        "color": job.label_color,
                        "size": job.label_size,
                        "items": labels,
                    }
                self.layer_docs.append(entry)
            done()

        self.layer_task.done.connect(finished)
        self.layer_task.broken.connect(fail)
        tasks.start(self.layer_task)

    def _sounds(self, chapter) -> list:
        """A chapter's sounds, with the theme's own ambience where the author chose none."""
        if self.theme_sound is None:
            theme, data, _overrides = story_format.story_theme(self.story)
            sound = data.get("sound") or {}
            self.theme_sound = [AudioTrack(
                kind=tracks.AMBIENCE, path=str(theme.path(sound["ambient"])),
                volume=sound.get("ambient_volume", 0.3), source="theme",
            )] if sound.get("ambient") else []
        if tracks.track(chapter, tracks.AMBIENCE) is not None:
            return chapter.audio
        return chapter.audio + self.theme_sound

    def _tracks(self) -> list:
        """Everything to play: (key, track). Muted tracks stay out of the file."""
        if not self.options.with_sound:
            return []
        out = [
            (f"{c.id}:{t.kind}", t) for c in self.story.chapters for t in self._sounds(c)
            if not t.muted
        ]
        for key, track in (("opening", self.story.opening_audio),
                           ("closing", self.story.closing_audio)):
            if track.path and not track.muted:
                out.append((key, track))
        return out

    def _audio(self, done, fail) -> None:
        items = []
        missing = []
        for key, track in self._tracks():
            path = audio_library.resolve(track)
            if path and Path(path).exists():
                items.append((key, path, track.kind))
            else:
                missing.append(Path(track.path).name or track.path)
        if not items:
            self._note_sound(missing, [])
            done()
            return
        self.audio_folder = tempfile.TemporaryDirectory(prefix="danaus-audio-")
        self.audio_task = _AudioTask(items, self.options.ffmpeg, self.audio_folder.name)

        def finished():
            for key, (data, mime, gain) in self.audio_task.results.items():
                self.audio_assets[key] = (self.assets.add_bytes(data, mime), gain)
            self._note_sound(missing, self.audio_task.skipped)
            done()

        self.audio_task.done.connect(finished)
        self.audio_task.broken.connect(fail)
        tasks.start(self.audio_task)

    def _note_sound(self, missing: list, skipped: list) -> None:
        notes = [self.result.message] if self.result.message else []
        gone = missing + skipped
        if gone:
            notes.append(f"Left out sound that couldn't be read: {', '.join(gone)}.")
        if self.audio_assets and not self.options.ffmpeg:
            notes.append(
                "ffmpeg isn't installed, so sound files were kept as they are. "
                "They may make the story large, and volumes aren't evened out."
            )
        self.result.message = " ".join(notes)

    def _track_doc(self, key: str, track) -> dict | None:
        if key not in self.audio_assets:
            return None
        asset, gain = self.audio_assets[key]
        entry = {
            "kind": track.kind,
            "asset": asset,
            "volume": round(max(0.0, min(1.0, track.volume)), 2),
            "gainDb": gain,
            "loop": track.kind != "narration",
        }
        if track.captions:
            entry["captions"] = track.captions
        if track.transcript:
            entry["transcript"] = track.transcript
        return entry

    def _legend(self, chapter) -> list:
        items = []
        for layer_id in chapter.view.layers:
            layer = self._layer(layer_id)
            if isinstance(layer, QgsVectorLayer):
                for label, png in render.legend_items(layer):
                    items.append({"label": label, "asset": self.assets.add_bytes(png, "image/png")})
        return items

    def build_document(self, inline: bool) -> dict:
        doc = story_format.to_v1(self.story, self.assets, self.layer_ids, self.project)
        by_id = {c.id: c for c in self.story.chapters}
        for entry in doc["chapters"]:
            chapter = by_id[entry["id"]]
            image = {
                "asset": self.maps[entry["id"]],
                "alt": chapter.map_alt or f"Map for the chapter {chapter.title}",
            }
            if chapter.map_caption:
                image["caption"] = chapter.map_caption
            if f"{chapter.id}:after" in self.maps:
                image["after"] = self.maps[f"{chapter.id}:after"]
                image["beforeLabel"] = chapter.swipe_theme_before
                image["afterLabel"] = chapter.swipe_theme_after
            if self.track_places.get(chapter.id):
                image["tracks"] = self.track_places[chapter.id]
                entry["tracks"] = list(self.track_places[chapter.id])
            entry["mapImage"] = image
            if chapter.show_legend:
                entry["legend"] = self._legend(chapter)
            sound = [self._track_doc(f"{chapter.id}:{t.kind}", t) for t in self._sounds(chapter)]
            sound = [s for s in sound if s]
            if sound:
                entry["audio"] = sound
        ends = {}
        for key, track in (("opening", self.story.opening_audio),
                           ("closing", self.story.closing_audio)):
            entry = self._track_doc(key, track)
            if entry:
                entry["loop"] = False
                ends[key] = entry
        if ends:
            doc["audio"] = ends
        if self.tracks:
            doc["tracks"] = self.tracks
        doc["layers"] = self.layer_docs
        doc["assets"] = self.assets.manifest(inline)
        return doc

    def theme_css(self) -> str:
        from ..themes import resolve

        theme, data, _overrides = story_format.story_theme(self.story)
        return resolve.css(theme, data)

    def _write(self, done, fail) -> None:
        lite = not self.map_mode
        target = Path(self.options.path)
        try:
            if self.options.as_zip:
                self._write_zip(target, lite)
            else:
                text = html.page(self.build_document(inline=True), lite, theme_css=self.theme_css())
                size = len(text.encode("utf-8"))
                self.result.bytes = size
                if size > self.options.limit_mb * MIB and not self.options.force:
                    self.result.over_limit = True
                    self.result.message = (
                        f"This story is {size / MIB:.1f} MB, over the {self.options.limit_mb} MB "
                        "limit for one file. Large files are slow to open and to send. "
                        "A zip folder keeps images as separate files."
                    )
                    done()
                    return
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            self.result.path = str(target)
            log.info(f"Exported {self.result.bytes} bytes to {target}")
            done()
        except (OSError, ValueError) as exc:
            fail(f"Couldn't write the story. {exc}")

    def _write_zip(self, target: Path, lite: bool) -> None:
        doc = self.build_document(inline=False)
        name = html.player_name(lite)
        folder = f"{story_format.slugify(self.story.intro.title)}/"
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(folder + "index.html",
                             html.page(doc, lite, linked=True, theme_css=self.theme_css()))
            archive.writestr(folder + "fonts/jost.css", html.linked_fonts().replace("fonts/", ""))
            for suffix in ("js", "css"):
                archive.write(html.PLAYER / f"{name}.{suffix}", f"{folder}{name}.{suffix}")
            for weight in html.FONT_WEIGHTS:
                font = f"jost-latin-{weight}-normal.woff2"
                archive.write(html.FONTS / font, f"{folder}fonts/{font}")
            archive.write(html.FONTS / "OFL.txt", f"{folder}fonts/OFL.txt")
            for asset_id, (data, mime, _) in self.assets.items.items():
                if mime not in ALWAYS_INLINE:
                    archive.writestr(f"{folder}assets/{self.assets.filename(asset_id)}", data)
        self.result.bytes = target.stat().st_size

