# SPDX-License-Identifier: GPL-2.0-or-later
"""About dialog."""

from __future__ import annotations

import configparser
from pathlib import Path

from qgis.PyQt.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

from ..constants import COMPANY, DESCRIPTION, PRODUCT_NAME
from . import brand
from .brand import tr


def plugin_metadata() -> dict:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(Path(__file__).resolve().parent.parent / "metadata.txt", encoding="utf-8")
    return dict(parser["general"]) if parser.has_section("general") else {}


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        meta = plugin_metadata()
        self.setWindowTitle(tr("About {name}").format(name=PRODUCT_NAME))
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(brand.Wordmark(320), 1)
        layout.addLayout(header)

        text = QLabel(
            "<p><b>{tagline}</b></p><p>{desc}</p>"
            "<p>{version_label} {version}{experimental}</p>"
            "<p>{by}</p>"
            "<p>{licence}</p>"
            "<p>{links}</p>".format(
                tagline=tr(DESCRIPTION),
                desc=tr("A story map plugin for QGIS."),
                version_label=tr("Version"),
                version=meta.get("version", "?"),
                experimental=" (experimental)" if meta.get("experimental") == "True" else "",
                by=tr("By {company}, Harare, Zimbabwe.").format(company=COMPANY),
                licence=tr(
                    "Free software under the GNU General Public License, version 2 or later."
                ),
                links=" · ".join(
                    f'<a style="color:{brand.LINK}" href="{url}">{words}</a>'
                    for url, words in ((meta.get("repository", ""), tr("Source code")),
                                       (meta.get("tracker", ""), tr("Report a problem")))
                    if url.startswith("https://")),
            )
        )
        text.setWordWrap(True)
        text.setOpenExternalLinks(True)
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
