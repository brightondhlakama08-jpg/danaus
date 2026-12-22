# SPDX-License-Identifier: GPL-2.0-or-later
"""One calm message when the server says something needs a plan. It never blocks local work."""

from __future__ import annotations

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..account import moments
from ..account.plan import plan_name
from ..constants import PRODUCT_NAME
from . import brand
from .brand import tr
from .labels import plain


class UpgradeDialog(QDialog):
    def __init__(self, error, pricing_url: str, parent=None, instead: str = ""):
        """instead names a free way to carry on, such as publishing with the badge."""
        super().__init__(parent)
        self.pricing_url = pricing_url
        self.use_instead = False
        found = moments.moment(error.feature)
        self.setWindowTitle(tr(found.title))
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(brand.mark_label(32))
        title = plain(tr(found.title), bold=True)
        title.setFont(brand.brand_font(13, 500))
        head.addWidget(title, 1)
        layout.addLayout(head)
        about = tr(found.about).format(name=PRODUCT_NAME) if found.about else str(error)
        self.about = plain(about)
        layout.addWidget(self.about)
        plans = [plan_name(p) for p in error.plans or found.plans]
        self.plans = plain(tr("Included in: {}").format(", ".join(tr(p) for p in plans)))
        self.plans.setVisible(bool(plans))
        layout.addWidget(self.plans)
        self.safe = plain(tr(moments.SAFE), muted=True)
        layout.addWidget(self.safe)
        row = QHBoxLayout()
        row.addStretch(1)
        self.later_button = QPushButton(tr("Not now"))
        self.later_button.clicked.connect(self.reject)
        self.instead_button = QPushButton(instead)
        self.instead_button.setVisible(bool(instead))
        self.instead_button.clicked.connect(self._carry_on)
        self.plans_button = QPushButton(tr("See plans"))
        self.plans_button.setToolTip(tr("Opens the AFINA website in your browser"))
        self.plans_button.clicked.connect(self._see_plans)
        for button in (self.later_button, self.instead_button, self.plans_button):
            row.addWidget(button)
        layout.addLayout(row)
        (self.instead_button if instead else self.later_button).setDefault(True)

    def _carry_on(self) -> None:
        self.use_instead = True
        self.accept()

    def _see_plans(self) -> None:
        QDesktopServices.openUrl(QUrl(self.pricing_url))
        self.reject()
