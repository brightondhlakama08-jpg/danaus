# SPDX-License-Identifier: GPL-2.0-or-later
"""Collect the files a story needs, and describe them in the asset manifest."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, Qt
from qgis.PyQt.QtGui import QImage

from ..field import consent

MAX_IMAGE_SIDE = 1600
JPEG_QUALITY = 80
EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "application/geo+json": "geojson",
}
# A browser can't fetch these from file://, so a zip keeps them inline too.
ALWAYS_INLINE = {"application/geo+json", "audio/mp4", "audio/mpeg", "audio/ogg", "audio/wav"}


def image_bytes(image: QImage, fmt: str = "JPEG", quality: int = JPEG_QUALITY) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, fmt, quality)
    buffer.close()
    return bytes(data)


class Assets:
    def __init__(self, refusals=None):
        """refusals: photos marked no for consent. The open project's, unless given."""
        self.refusals = consent.for_project() if refusals is None else refusals
        self.items = {}  # id: (bytes, mime, licence)

    def add_bytes(self, data: bytes, mime: str, licence: str = "") -> str:
        """Add data and return its id. Identical files are stored once."""
        asset_id = hashlib.sha1(data, usedforsecurity=False).hexdigest()[:12]
        self.items.setdefault(asset_id, (data, mime, licence))
        return asset_id

    def add_file(self, path: str) -> str:
        """Add an image, shrinking large ones.

        Raises ValueError if it can't be read, or PhotoRefusedError if its subject said no.
        """
        self.refusals.check(path)
        image = QImage(str(path))
        if image.isNull():
            raise ValueError(f"Couldn't read the image {Path(path).name}.")
        if max(image.width(), image.height()) > MAX_IMAGE_SIDE:
            image = image.scaled(
                MAX_IMAGE_SIDE,
                MAX_IMAGE_SIDE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        if image.hasAlphaChannel():
            return self.add_bytes(image_bytes(image, "PNG", -1), "image/png")
        return self.add_bytes(image_bytes(image), "image/jpeg")

    def total_bytes(self) -> int:
        return sum(len(item[0]) for item in self.items.values())

    def filename(self, asset_id: str) -> str:
        return f"{asset_id}.{EXTENSIONS.get(self.items[asset_id][1], 'bin')}"

    def manifest(self, inline: bool) -> list:
        out = []
        for asset_id, (data, mime, licence) in self.items.items():
            entry = {"id": asset_id, "mime": mime, "bytes": len(data)}
            if licence:
                entry["licence"] = licence
            if inline or mime in ALWAYS_INLINE:
                entry["data"] = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
            else:
                entry["path"] = f"assets/{self.filename(asset_id)}"
            out.append(entry)
        return out
