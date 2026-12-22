# SPDX-License-Identifier: GPL-2.0-or-later
"""Settings dialog: AI connection, models, publishing defaults and advanced options."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..constants import PRODUCT_NAME
from ..core import secrets
from ..core.settings import (
    DEFAULT_AFINA_API_URL,
    DEFAULT_ANTHROPIC_URL,
    DEFAULT_DRAFT_MODEL,
    DEFAULT_FAST_MODEL,
    MODE_ACCOUNT,
    MODE_OWN_KEY,
    Settings,
)
from ..themes.resolve import from_setting
from . import brand
from .brand import tr
from .labels import plain
from .theme_combo import theme_combo


class SecretField(QWidget):
    """A password box that saves to the QGIS Authentication Manager."""

    def __init__(self, slot: str, settings: Settings, placeholder: str, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.settings = settings
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setPlaceholderText(placeholder)
        self.status = QLabel()
        self.status.setStyleSheet(f"color: {brand.muted()};")
        self.remove_button = QPushButton(tr("Remove"))
        self.remove_button.clicked.connect(self._remove)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.remove_button)
        self.refresh()

    def refresh(self) -> None:
        saved = secrets.has_secret(self.slot, self.settings)
        self.status.setText(
            tr("Saved in the QGIS Authentication Manager.") if saved else tr("Not saved yet.")
        )
        self.remove_button.setEnabled(saved)

    def save(self) -> None:
        text = self.edit.text().strip()
        if text:
            secrets.store(self.slot, text, self.settings)
            self.edit.clear()
        self.refresh()

    def _remove(self) -> None:
        answer = QMessageBox.question(
            self, tr("Remove key"), tr("Remove the saved key from the QGIS Authentication Manager?")
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                secrets.remove(self.slot, self.settings)
            except secrets.SecretStoreError as exc:
                QMessageBox.warning(self, tr(PRODUCT_NAME), str(exc))
            self.refresh()


class SettingsDialog(QDialog):
    def __init__(self, parent=None, settings: Settings | None = None):
        super().__init__(parent)
        self.settings = settings or Settings()
        self.setWindowTitle(tr("{name} settings").format(name=PRODUCT_NAME))
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)

        header = QHBoxLayout()
        header.addWidget(brand.Wordmark(240), 1)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._connection_tab(), tr("AI connection"))
        self.tabs.addTab(self._models_tab(), tr("Models"))
        self.tabs.addTab(self._publish_tab(), tr("Publishing"))
        self.tabs.addTab(self._advanced_tab(), tr("Advanced"))
        layout.addWidget(self.tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._mode_changed()

    # Tabs ----------------------------------------------------------------

    def _connection_tab(self) -> QWidget:
        s = self.settings
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.account = QRadioButton(tr("{name} account").format(name=PRODUCT_NAME))
        self.own_key = QRadioButton(tr("My own Anthropic API key"))
        (self.own_key if s.connection_mode == MODE_OWN_KEY else self.account).setChecked(True)
        self.own_key.toggled.connect(self._mode_changed)
        layout.addWidget(self.account)
        self.account_note = QLabel(tr(
            "AI text through your account isn't available yet. Use your own key."))
        self.account_note.setWordWrap(True)
        self.account_note.setStyleSheet(f"color: {brand.muted()}; margin-left: 22px;")
        layout.addWidget(self.account_note)

        layout.addWidget(self.own_key)
        self.own_box = QWidget()
        form = QFormLayout(self.own_box)
        self.api_key = SecretField(secrets.ANTHROPIC, s, tr("Paste your key (starts with sk-ant-)"))
        form.addRow(tr("API key"), self.api_key)
        form.addRow("", self.api_key.status)
        self.anthropic_url = QLineEdit(s.anthropic_url)
        form.addRow(tr("API address"), self.anthropic_url)
        layout.addWidget(self.own_box)

        note = QLabel(
            tr(
                "Keys are kept in the QGIS Authentication Manager, never in the project "
                "file or the log. QGIS may ask for its master password the first time."
            )
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(note)
        layout.addStretch(1)
        return tab

    def _models_tab(self) -> QWidget:
        s = self.settings
        tab = QWidget()
        form = QFormLayout(tab)
        self.draft_model = QComboBox()
        self.draft_model.setEditable(True)
        self.draft_model.addItems([DEFAULT_DRAFT_MODEL, "claude-opus-5-5"])
        self.draft_model.setCurrentText(s.draft_model)
        form.addRow(tr("Drafting model"), self.draft_model)
        self.fast_model = QComboBox()
        self.fast_model.setEditable(True)
        self.fast_model.addItems([DEFAULT_FAST_MODEL, DEFAULT_DRAFT_MODEL])
        self.fast_model.setCurrentText(s.fast_model)
        form.addRow(tr("Captions and alt text model"), self.fast_model)
        help_text = QLabel(
            tr(
                "The drafting model writes chapters and whole stories. The faster, "
                "lower-cost model writes captions and alt text."
            )
        )
        help_text.setWordWrap(True)
        help_text.setStyleSheet(f"color: {brand.muted()};")
        form.addRow(help_text)
        self.timeout = QSpinBox()
        self.timeout.setRange(15, 600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(s.timeout_s)
        form.addRow(tr("Time limit per request"), self.timeout)
        return tab

    def _publish_tab(self) -> QWidget:
        s = self.settings
        tab = QWidget()
        form = QFormLayout(tab)
        self.theme = theme_combo(from_setting(s.default_theme)[0])
        form.addRow(tr("Default theme"), self.theme)
        self.footer = plain(
            tr("Stories show “Made with {name}” at the end. You choose that for each story when "
               "you publish it online.").format(name=PRODUCT_NAME), muted=True)
        form.addRow(self.footer)
        self.comments_endpoint = QLineEdit(s.comments_endpoint)
        self.comments_endpoint.setPlaceholderText(
            tr("Default: your {name} account").format(name=PRODUCT_NAME)
        )
        form.addRow(tr("Comments address"), self.comments_endpoint)
        self.comments_email = QLineEdit(s.comments_email)
        self.comments_email.setPlaceholderText("consultation@example.org")
        form.addRow(tr("Comments email (offline)"), self.comments_email)
        return tab

    def _advanced_tab(self) -> QWidget:
        s = self.settings
        tab = QWidget()
        form = QFormLayout(tab)
        self.debug = QCheckBox(tr("Write debug messages to the QGIS message log"))
        self.debug.setChecked(s.debug)
        form.addRow(self.debug)
        masked = QLabel(tr("Keys and tokens are always masked. Full prompts are never logged."))
        masked.setWordWrap(True)
        masked.setStyleSheet(f"color: {brand.muted()};")
        form.addRow(masked)
        self.prices = QLineEdit(s._get("prices"))
        self.prices.setPlaceholderText("claude-sonnet-5-5=2,10; claude-haiku-5-5=0.1,0.5")
        form.addRow(tr("Price overrides (USD per million tokens)"), self.prices)
        self.ffmpeg = QLineEdit(s.ffmpeg_path)
        self.ffmpeg.setPlaceholderText(tr("Optional. Compresses sound for the web."))
        form.addRow(tr("ffmpeg program"), self.ffmpeg)
        self.afina_url = QLineEdit("" if s.afina_api_url == DEFAULT_AFINA_API_URL
                                   else s.afina_api_url)
        self.afina_url.setPlaceholderText(tr("Leave empty unless AFINA gives you one"))
        form.addRow(tr("AFINA server address"), self.afina_url)
        self.show_welcome = QCheckBox(
            tr("Show the welcome screen when {name} opens").format(name=PRODUCT_NAME)
        )
        self.show_welcome.setChecked(s.show_welcome)
        form.addRow(self.show_welcome)
        return tab

    # Behaviour -----------------------------------------------------------

    def _mode_changed(self) -> None:
        self.own_box.setEnabled(self.own_key.isChecked())

    def _save(self) -> None:
        s = self.settings
        try:
            self.api_key.save()
        except secrets.SecretStoreError as exc:
            QMessageBox.warning(self, tr(PRODUCT_NAME), str(exc))
            return
        s.connection_mode = MODE_OWN_KEY if self.own_key.isChecked() else MODE_ACCOUNT
        s.anthropic_url = self.anthropic_url.text().strip() or DEFAULT_ANTHROPIC_URL
        s.draft_model = self.draft_model.currentText().strip() or DEFAULT_DRAFT_MODEL
        s.fast_model = self.fast_model.currentText().strip() or DEFAULT_FAST_MODEL
        s.timeout_s = self.timeout.value()
        s.default_theme = self.theme.currentData()
        s.comments_endpoint = self.comments_endpoint.text().strip()
        s.comments_email = self.comments_email.text().strip()
        s.debug = self.debug.isChecked()
        s.ffmpeg_path = self.ffmpeg.text().strip()
        s.afina_api_url = self.afina_url.text().strip() or DEFAULT_AFINA_API_URL
        s.prices = self.prices.text().strip()
        s.show_welcome = self.show_welcome.isChecked()
        self.accept()
