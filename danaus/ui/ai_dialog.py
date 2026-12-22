# SPDX-License-Identifier: GPL-2.0-or-later
"""Write with AI: choose an action, see exactly what will be sent, then send it."""

from __future__ import annotations

from dataclasses import asdict

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from ..ai import client, context, cost, prompts, task
from ..core import secrets, tasks
from ..core.settings import MODE_OWN_KEY, Settings
from . import brand
from .brand import tr


class PreviewDialog(QDialog):
    """Shows the exact text that will leave this computer."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("What will be sent"))
        self.resize(640, 560)
        layout = QVBoxLayout(self)
        note = QLabel(
            tr(
                "This is the exact text the AI provider receives. Map coordinates of your "
                "features are never sent, only the bounds of each chapter."
            )
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setAccessibleName(tr("Text that will be sent"))
        layout.addWidget(self.text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AiDialog(QDialog):
    # result, action id, language, model
    resultReady = pyqtSignal(dict, str, str, str)  # noqa: N815
    privacyAgreed = pyqtSignal(dict)  # noqa: N815

    def __init__(self, story, chapter_id: str = "", parent=None, settings=None, extra: str = ""):
        super().__init__(parent)
        self.extra = extra
        self.story = story
        self.chapter_id = chapter_id
        self.settings = settings or Settings()
        self.task = None
        self.context_task = None
        self.context_text = None
        self.setWindowTitle(tr("Write with AI"))
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.action = QComboBox()
        for action in prompts.ACTIONS.values():
            if not action.for_theme:  # those live in the theme builder
                self.action.addItem(tr(action.label), action.id)
        self.action.currentIndexChanged.connect(self._update)
        form.addRow(tr("What should it do?"), self.action)
        self.language = QComboBox()
        for code, name in prompts.LANGUAGES.items():
            self.language.addItem(tr(name), code)
        self.language.currentIndexChanged.connect(self._update)
        form.addRow(tr("Language"), self.language)
        layout.addLayout(form)

        self.warning = QLabel(tr(prompts.FLUENT_WARNING))
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(f"color: {brand.ink()}; font-weight: 600;")
        layout.addWidget(self.warning)

        layout.addWidget(QLabel(tr("The AI may read:")))
        self.use_values = QCheckBox(tr("Attribute values, such as category names and counts"))
        self.use_stats = QCheckBox(tr("Statistics for number fields"))
        self.use_notes = QCheckBox(tr("My chapter notes"))
        for box in (self.use_values, self.use_stats, self.use_notes):
            box.setChecked(True)
            box.toggled.connect(self._invalidate)
            layout.addWidget(box)

        self.cost_label = QLabel()
        self.cost_label.setWordWrap(True)
        self.cost_label.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(self.cost_label)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)

        row = QHBoxLayout()
        self.preview_button = QPushButton(tr("Preview what will be sent"))
        self.preview_button.clicked.connect(self._preview)
        row.addWidget(self.preview_button)
        row.addStretch(1)
        self.send_button = QPushButton(tr("Send"))
        self.send_button.setDefault(True)
        self.send_button.clicked.connect(self._send)
        self.close_button = QPushButton(tr("Close"))
        self.close_button.clicked.connect(self._close_or_cancel)
        row.addWidget(self.send_button)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self._update()
        self._invalidate()

    # Helpers -------------------------------------------------------------

    def _privacy(self) -> context.Privacy:
        return context.Privacy(
            attribute_values=self.use_values.isChecked(),
            statistics=self.use_stats.isChecked(),
            notes=self.use_notes.isChecked(),
        )

    def _request(self) -> client.Request:
        s = self.settings
        return client.build_request(
            self.action.currentData(),
            self.context_text or "",
            s.draft_model,
            s.fast_model,
            s.anthropic_url,
            self.language.currentData(),
            self.chapter_id if self._needs_chapter() else "",
            self.story.ai_instructions,
            self.extra,
        )

    def _needs_chapter(self) -> bool:
        return prompts.ACTIONS[self.action.currentData()].needs_chapter

    def _update(self) -> None:
        self.warning.setVisible(self.language.currentData() != "en")
        if self._needs_chapter() and not self.chapter_id:
            self.status.setText(tr("Select a chapter in the panel first."))
        else:
            self.status.clear()
        self._update_cost()

    def _update_cost(self) -> None:
        if self.settings.connection_mode != MODE_OWN_KEY or self.context_text is None:
            self.cost_label.clear()
            return
        request = self._request()
        usd = cost.estimate_usd(
            request.preview,
            prompts.ACTIONS[request.action].max_tokens,
            request.model,
            self.settings.prices(),
        )
        if usd is None:
            self.cost_label.setText(tr("No price is known for {}.").format(request.model))
        else:
            self.cost_label.setText(
                tr("Estimated cost on your key: about US${:.3f}").format(usd)
            )

    def _invalidate(self, *args) -> None:
        """Recompute the context in the background, without freezing QGIS."""
        self.context_text = None
        self._set_ready(False)
        if self.context_task is not None:
            self.context_task.cancel()
        snap = context.snapshot(self.story)
        self.context_task = task.ContextTask(snap, self._privacy())
        self.context_task.ready.connect(self._context_ready)
        self.context_task.failed.connect(self._context_failed)
        tasks.start(self.context_task)

    def _context_ready(self, text: str) -> None:
        self.context_text = text
        self._set_ready(True)
        self._update_cost()

    def _context_failed(self, message: str) -> None:
        if message:
            self.status.setText(tr("Couldn't read the project: {}").format(message))

    def _set_ready(self, ready: bool) -> None:
        self.preview_button.setEnabled(ready)
        self.send_button.setEnabled(ready)

    def _preview(self) -> None:
        PreviewDialog(self._request().preview, self).exec()

    # Sending -------------------------------------------------------------

    def _send(self) -> None:
        if self._needs_chapter() and not self.chapter_id:
            return
        try:
            key = secrets.read(secrets.ANTHROPIC, self.settings)
        except secrets.SecretStoreError as exc:
            self.status.setText(str(exc))
            return
        if self.settings.connection_mode != MODE_OWN_KEY or not key:
            self.status.setText(str(client.AiError(client.NO_KEY)))
            return
        request = self._request()
        self.action_sent = (request.action, self.language.currentData(), request.model)
        self.task = task.AiTask(
            tr("Writing with AI"),
            lambda feedback: request,
            key,
            task.qgis_transport(self.settings.timeout_s),
        )
        self.task.finished_ok.connect(self._done)
        self.task.failed.connect(self._failed)
        self._busy(True)
        self.status.setText(tr("Writing a draft. You can keep working in QGIS."))
        tasks.start(self.task)

    def _busy(self, busy: bool) -> None:
        self.progress.setVisible(busy)
        self.send_button.setEnabled(not busy)
        self.close_button.setText(tr("Cancel") if busy else tr("Close"))

    def _close_or_cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()
        else:
            self.reject()

    def _done(self, result: dict) -> None:
        self.task = None
        self._busy(False)
        self.privacyAgreed.emit(asdict(self._privacy()))
        self.resultReady.emit(result, *self.action_sent)
        self.accept()

    def _failed(self, kind: str, message: str) -> None:
        self.task = None
        self._busy(False)
        self.status.setText(tr(message))
