# SPDX-License-Identifier: GPL-2.0-or-later
"""The Sound tab of the chapter editor: narration, ambience and music."""

from __future__ import annotations

import copy
from pathlib import Path

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..audio import library, recorder, tracks
from ..core.model import AudioTrack
from . import brand
from .brand import tr

AI_VOICE = "ai_voice"
LABELS = {
    tracks.NARRATION: "Narration",
    tracks.AMBIENCE: "Ambience",
    tracks.MUSIC: "Music",
}


class TrackRow(QWidget):
    """One track: what's chosen, plus choose, remove, mute and volume."""

    voiceRequested = pyqtSignal()  # noqa: N815

    def __init__(self, kind: str, track: AudioTrack | None, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.track = copy.deepcopy(track)
        self.recorder = None
        self.record_path = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        row = QHBoxLayout()
        row.addWidget(QLabel(f"<b>{tr(LABELS[kind])}</b>"))
        self.name = QLabel()
        self.name.setStyleSheet(f"color: {brand.muted()};")
        row.addWidget(self.name, 1)
        layout.addLayout(row)

        controls = QHBoxLayout()
        self.library = None
        sounds = library.sounds() if kind == tracks.AMBIENCE else []
        if sounds:
            self.library = QComboBox()
            self.library.setAccessibleName(tr("Sound library"))
            self.library.addItem(tr("Choose from the library…"), "")
            for sound in sounds:
                self.library.addItem(sound["title"], sound["id"])
                if sound.get("note"):
                    self.library.setItemData(
                        self.library.count() - 1, sound["note"], Qt.ItemDataRole.ToolTipRole
                    )
            self.library.activated.connect(self._pick_library)
            controls.addWidget(self.library, 1)
        self.choose = QPushButton(tr("Import…"))
        self.choose.clicked.connect(self._import)
        controls.addWidget(self.choose)
        self.record = None
        if kind == tracks.NARRATION and recorder.available():
            self.record = QPushButton(tr("Record"))
            self.record.clicked.connect(self._toggle_record)
            controls.addWidget(self.record)
        if kind == tracks.NARRATION:
            self.voice = QPushButton(tr("AI voice…"))
            self.voice.setToolTip(tr("AFINA reads your narration aloud"))
            self.voice.clicked.connect(self.voiceRequested)
            controls.addWidget(self.voice)
        self.remove = QPushButton(tr("Remove"))
        self.remove.clicked.connect(self._remove)
        controls.addWidget(self.remove)
        layout.addLayout(controls)

        levels = QHBoxLayout()
        self.mute = QCheckBox(tr("Mute"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setAccessibleName(tr("{} volume").format(tr(LABELS[kind])))
        levels.addWidget(self.mute)
        levels.addWidget(QLabel(tr("Volume")))
        levels.addWidget(self.volume, 1)
        layout.addLayout(levels)
        self._show()

    def _show(self) -> None:
        track = self.track
        if track is None:
            self.name.setText(tr("None"))
        elif track.path.startswith(library.PREFIX):
            sound = library.by_id(track.path[len(library.PREFIX):])
            self.name.setText(sound["title"] if sound else tr("Missing from the library"))
        elif track.source in ("recorded", AI_VOICE):
            self.name.setText(tr("AI voice") if track.source == AI_VOICE else tr("Your recording"))
        else:
            self.name.setText(Path(track.path).name)
        self.remove.setEnabled(track is not None)
        self.mute.setEnabled(track is not None)
        self.volume.setEnabled(track is not None)
        self.mute.setChecked(bool(track and track.muted))
        self.volume.setValue(round(track.volume * 100) if track else 100)

    def set_file(self, path: str, source: str = "imported") -> None:
        keep = self.track.volume if self.track else 1.0
        self.track = AudioTrack(kind=self.kind, path=path, source=source, volume=keep)
        self._show()

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose a sound"), "", tr("Sound files (*.mp3 *.ogg *.wav *.m4a)")
        )
        if not path:
            return
        try:
            tracks.check_import(path)
        except ValueError as exc:
            QMessageBox.warning(self, tr("Sound"), tr(str(exc)))
            return
        self.set_file(path)

    def _pick_library(self) -> None:
        sound_id = self.library.currentData()
        if sound_id:
            sound = library.by_id(sound_id)
            self.set_file(library.PREFIX + sound_id, sound_id)
            self.track.licence = sound["licence"]

    def _remove(self) -> None:
        self.track = None
        self._show()

    def _toggle_record(self) -> None:
        if self.recorder is None:
            self.record_path = str(tracks.new_file(".m4a"))
            self.recorder = recorder.Recorder(self.record_path)
            self.recorder.start()
            self.record.setText(tr("Stop"))
            return
        self.recorder.stop()
        self.recorder = None
        self.record.setText(tr("Record"))
        self.set_file(self.record_path, "recorded")

    def result(self) -> AudioTrack | None:
        if self.track is None:
            return None
        self.track.muted = self.mute.isChecked()
        self.track.volume = self.volume.value() / 100
        return self.track


class SoundTab(QWidget):
    def __init__(self, chapter, language: str = "en", parent=None):
        super().__init__(parent)
        self.chapter = chapter
        self.language = language
        layout = QVBoxLayout(self)
        self.rows = {
            kind: TrackRow(kind, tracks.track(chapter, kind)) for kind in tracks.KINDS
        }
        self.rows[tracks.NARRATION].voiceRequested.connect(self.make_voice)
        layout.addWidget(self.rows[tracks.NARRATION])
        if not recorder.available():
            note = QLabel(tr("Recording isn't available in this QGIS. You can import a file."))
            note.setStyleSheet(f"color: {brand.muted()};")
            layout.addWidget(note)
        self.advice = QLabel(tr(tracks.HUMAN_VOICE_ADVICE))
        self.advice.setWordWrap(True)
        self.advice.setVisible(language != "en")
        layout.addWidget(self.advice)
        layout.addWidget(QLabel(tr("What the narrator says, for captions and the transcript")))
        self.script = QPlainTextEdit(chapter.narration_script)
        self.script.setAccessibleName(tr("Narration script"))
        self.script.setMaximumHeight(90)
        layout.addWidget(self.script)
        layout.addWidget(self.rows[tracks.AMBIENCE])
        layout.addWidget(self.rows[tracks.MUSIC])
        if not library.sounds():
            note = QLabel(tr("The sound library is empty. You can import your own sounds."))
            note.setStyleSheet(f"color: {brand.muted()};")
            layout.addWidget(note)
        layout.addStretch(1)

    def make_voice(self) -> None:
        from .voice_dialog import VoiceDialog

        dialog = VoiceDialog(self.script.toPlainText(), self.language, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.path:
            self.rows[tracks.NARRATION].set_file(dialog.path, AI_VOICE)
        dialog.deleteLater()

    def save(self) -> None:
        chapter = self.chapter
        chapter.narration_script = self.script.toPlainText().strip()
        chapter.audio = [t for t in (r.result() for r in self.rows.values()) if t]
        tracks.attach_script(chapter)
