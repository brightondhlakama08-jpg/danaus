# SPDX-License-Identifier: GPL-2.0-or-later
"""Your account: who is signed in, the plan, the trial and what is left."""

from __future__ import annotations

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..account import api
from ..account.plan import account_from
from .account_window import AccountWindow
from .brand import tr
from .labels import plain

ACCOUNT = 2


class AccountDialog(AccountWindow):
    TITLE = "Your account"

    def __init__(self, parent=None, settings=None, transport=None):
        super().__init__(parent, settings, transport)
        self.account = None
        self.resize(460, 340)
        self.open_window(self._account_page)

    def _account_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        self.who = plain(bold=True)
        column.addWidget(self.who)
        self.lines = plain()
        column.addWidget(self.lines)
        column.addWidget(plain(tr(
            "Always free, with or without an account: every layout, the four themes you already "
            "have, recording your own voice, saving and exporting, and AI text with your own "
            "Anthropic key."), muted=True))
        column.addStretch(1)
        row = QHBoxLayout()
        self.refresh_button = self._button(tr("Refresh"), self.home)
        self.plans_button = self._button(
            tr("See plans"), lambda: QDesktopServices.openUrl(QUrl(self.api.pricing_url)))
        self.plans_button.setToolTip(tr("Opens the AFINA website in your browser"))
        row.addWidget(self.refresh_button)
        row.addStretch(1)
        row.addWidget(self.plans_button)
        column.addLayout(row)
        return page

    def home(self) -> None:
        self._go(ACCOUNT)
        self._call(api.me(), self._show)

    def _show(self, reply: dict) -> None:
        self.account = account_from(reply)
        self.who.setText(" · ".join(p for p in (self.account.name, self.account.email) if p))
        self.lines.setText("\n".join(self.account.lines(tr)))
