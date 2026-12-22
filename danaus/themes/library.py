# SPDX-License-Identifier: GPL-2.0-or-later
"""Where themes live: the free ones in the plugin, others in the QGIS profile.

Installed themes sit in <profile>/danaus/themes/<id>/<version>/. An installed
theme can never take the id of a bundled one, so a downloaded package can't
pose as AFINA Classic.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from .package import (
    DEFAULT_THEME_ID,
    Theme,
    ThemeError,
    bundled_themes,
    load_dir,
    unpack,
)


def _version_key(version: str) -> tuple:
    return tuple(int(p) for p in version.split("."))


def user_dir() -> Path:
    from qgis.core import QgsApplication

    return Path(QgsApplication.qgisSettingsDirPath()) / "danaus" / "themes"


class ThemeLibrary:
    def __init__(self, folder: Path | None = None):
        self.folder = Path(folder) if folder else user_dir()
        self._bundled = None

    @property
    def bundled(self) -> list:
        if self._bundled is None:
            self._bundled = bundled_themes()
        return self._bundled

    def installed(self) -> list:
        """The newest valid version of each installed theme. Broken ones are skipped."""
        newest = {}
        if not self.folder.is_dir():
            return []
        for version_dir in self.folder.glob("*/*"):
            try:
                theme = load_dir(version_dir, "installed")
            except ThemeError:
                continue
            if theme.id != version_dir.parent.name:
                continue
            best = newest.get(theme.id)
            if best is None or _version_key(theme.version) > _version_key(best.version):
                newest[theme.id] = theme
        bundled_ids = {t.id for t in self.bundled}
        return sorted((t for t in newest.values() if t.id not in bundled_ids),
                      key=lambda t: t.name)

    def all(self) -> list:
        return self.bundled + self.installed()

    def get(self, theme_id: str, version: str = "") -> Theme:
        """The theme with this id. Falls back to AFINA Classic if it isn't here.

        A wanted version is preferred when installed, but any version is better
        than none: the story still opens, in the closest look available.
        """
        if version and self.folder.is_dir():
            exact = self.folder / theme_id / version
            if exact.is_dir():
                try:
                    return load_dir(exact, "installed")
                except ThemeError:
                    pass
        for theme in self.all():
            if theme.id == theme_id:
                return theme
        return self.default()

    def has(self, theme_id: str) -> bool:
        return any(t.id == theme_id for t in self.all())

    def default(self) -> Theme:
        return next(t for t in self.bundled if t.id == DEFAULT_THEME_ID)

    def install(self, package: Path) -> Theme:
        """Check and install a .danaus-theme file. Replaces the same version if present."""
        import tempfile

        staging = Path(tempfile.mkdtemp(prefix="danaus-install-")) / "theme"
        try:
            theme = unpack(Path(package), staging)
            if theme.id in {t.id for t in self.bundled}:
                raise ThemeError(
                    f"{theme.name} uses the name of a theme that comes with Danaus. "
                    "Give it a different id in the theme builder."
                )
            target = self.folder / theme.id / theme.version
            if target.exists():
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staging), str(target))
        finally:
            shutil.rmtree(staging.parent, ignore_errors=True)
        return load_dir(target, "installed")

    def remove(self, theme_id: str) -> None:
        if theme_id in {t.id for t in self.bundled}:
            raise ThemeError("Themes that come with Danaus can't be removed.")
        shutil.rmtree(self.folder / theme_id, ignore_errors=True)
