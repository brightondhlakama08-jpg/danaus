# SPDX-License-Identifier: GPL-2.0-or-later
"""Premium themes from AFINA. A theme's files come from the server only after it agrees, and
are then checked and installed like any other theme file."""

from __future__ import annotations

import base64
import binascii
import hashlib
import tempfile
from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..account import api
from ..themes.library import ThemeLibrary
from ..themes.package import ThemeError
from .account_window import AccountWindow
from .brand import tr
from .labels import plain

THEMES = 2


class ThemeStoreDialog(AccountWindow):
    TITLE = "More themes"
    CLOSED_TITLE = "Premium themes aren't open yet"
    CLOSED = ("AFINA will offer more themes with their own map styles, fonts and sounds. They "
              "need an AFINA account, and accounts aren't open yet. You can make your own theme "
              "now, with Make a theme.")

    def __init__(self, library=None, parent=None, settings=None, transport=None):
        super().__init__(parent, settings, transport)
        self.library = library or ThemeLibrary()
        self.installed = ""  # the id of the last theme added
        self.resize(480, 420)
        self.open_window(self._themes_page)

    def _themes_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName(tr("Premium themes"))
        self.list.currentItemChanged.connect(lambda *_: self._chosen())
        column.addWidget(self.list, 1)
        self.empty = plain(tr("There are no premium themes yet."))
        self.empty.hide()
        column.addWidget(self.empty)
        row = QHBoxLayout()
        row.addStretch(1)
        self.add_button = self._button(tr("Add to my themes"), self.add)
        row.addWidget(self.add_button)
        column.addLayout(row)
        return page

    def home(self) -> None:
        self._go(THEMES)
        self._call(api.themes(), self._show)

    def _show(self, reply: dict) -> None:
        self.list.clear()
        found = reply.get("themes")
        for data in found if isinstance(found, list) else []:
            if not isinstance(data, dict) or not data.get("id") or not data.get("name"):
                continue
            row = QListWidgetItem()
            row.setData(Qt.ItemDataRole.UserRole, data)
            self.list.addItem(row)
        self._label_rows()
        self.empty.setVisible(not self.list.count())
        self.list.setVisible(bool(self.list.count()))
        self.list.setCurrentRow(0)
        self._chosen()

    def _has(self, data: dict) -> bool:
        have = {t.id: t.version for t in self.library.installed()}
        return have.get(data["id"]) == data.get("version")

    def _label_rows(self) -> None:
        for n in range(self.list.count()):
            data = self.list.item(n).data(Qt.ItemDataRole.UserRole)
            name = tr("✓ {}, added").format(data["name"]) if self._has(data) else data["name"]
            self.list.item(n).setText(f"{name}\n{data.get('description') or ''}".strip())

    def _chosen(self) -> None:
        item = self.list.currentItem()
        self.add_button.setEnabled(
            item is not None and not self._has(item.data(Qt.ItemDataRole.UserRole)))

    def add(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            data = item.data(Qt.ItemDataRole.UserRole)
            self._call(api.theme_package(data["id"]), lambda reply: self._install(data, reply),
                       busy=tr("Getting {}…").format(data["name"]))

    def _install(self, data: dict, reply: dict) -> None:
        try:
            package = base64.b64decode(str(reply["package"]), validate=True)
            if hashlib.sha256(package).hexdigest() != reply["sha256"]:
                raise ValueError("sha256")
        except (KeyError, ValueError, binascii.Error):
            self.status.setText(tr("The theme arrived damaged, so it wasn't added. Try again."))
            return
        with tempfile.TemporaryDirectory(prefix="danaus-theme-") as folder:
            path = Path(folder) / "theme.danaus-theme"
            path.write_bytes(package)
            try:
                theme = self.library.install(path)
            except (ThemeError, OSError) as exc:
                self.status.setText(tr(str(exc)))
                return
        self.installed = theme.id
        self._label_rows()
        self._chosen()
        self.status.setText(tr("{} is in your themes. Click it in the panel to use it.").format(
            theme.name))
