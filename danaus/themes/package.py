# SPDX-License-Identifier: GPL-2.0-or-later
"""Danaus theme packages: a .danaus-theme zip holding theme.json and the files it lists.

Themes hold styles, fonts, pictures and sounds, never code. Loading checks the
manifest against theme.schema.json, then the files themselves: every listed file
exists, nothing unlisted is present, paths stay inside the package, file types
are on an allow list, and QGIS styles carry no form code or HTML.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .validator import Validator

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "theme.schema.json"
BUNDLED_DIR = HERE / "bundled"
EXTENSION = ".danaus-theme"
DEFAULT_THEME_ID = "afina-classic"

ALLOWED_SUFFIXES = {
    ".json", ".qml", ".qpt", ".png", ".jpg", ".jpeg", ".webp",
    ".ttf", ".otf", ".woff2", ".m4a", ".mp3", ".ogg", ".txt",
}
# Licence texts may sit in a package without being listed in its manifest.
LICENCE_FILES = {"LICENCE.txt", "LICENSE.txt", "fonts/OFL.txt", "fonts/LICENSE.txt"}
MAX_FILES = 200
MAX_TOTAL_BYTES = 20 * 1024 * 1024
# QGIS style and layout parts that can run code or show web content.
FORBIDDEN_IN_STYLES = ("editforminitcode", "<actions", "LayoutMultiFrame", "<script")

MOODS = ("calm", "joy", "hope", "tense", "sad", "triumph", "unsettled")
# Emotion Engine mood names to theme mood variants (approved in PLAN-danaus.md, Q5).
ENGINE_TO_THEME_MOOD = {
    "calm": "calm", "hope": "hope", "resolve": "hope", "wonder": "joy", "joy": "joy",
    "triumph": "triumph", "tension": "unsettled", "fear": "tense", "grief": "sad",
    "longing": "sad",
}

_validator = None


class ThemeError(ValueError):
    """A theme package that can't be used. The message says why, in plain words."""


def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validator() -> Validator:
    global _validator
    if _validator is None:
        _validator = Validator(schema())
    return _validator


def _safe_relative(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name:
        return False
    parts = PurePosixPath(name).parts
    return ".." not in parts and "." not in parts and not any(p.startswith("~") for p in parts)


def referenced_files(data: dict) -> set:
    """Files theme.json points at, which must also be in its manifest."""
    refs = {"theme.json", data.get("thumbnail", "")}
    for font in data.get("tokens", {}).get("fonts", {}).values():
        if font.get("file"):
            refs.add(font["file"])
    for role in data.get("map", {}).get("roles", {}).values():
        refs.add(role.get("qml", ""))
    refs.add(data.get("print", {}).get("qpt", ""))
    sound = data.get("sound", {})
    refs.add(sound.get("ambient") or "")
    for mood in data.get("moods", {}).values():
        refs.add(mood.get("sound") or "")
    return {r for r in refs if r}


def check_manifest(data: dict) -> list:
    """Schema errors plus the rules the schema can't express."""
    errors = validator().errors(data)
    if errors:
        return errors
    files = data.get("files")
    if files is None:
        return ["files: the package must list every file it holds"]
    for name in files:
        if not _safe_relative(name):
            errors.append(f"files: {name} is not a safe path inside the package")
        elif PurePosixPath(name).suffix.lower() not in ALLOWED_SUFFIXES:
            errors.append(f"files: {name} is a file type themes can't hold")
    missing = referenced_files(data) - set(files)
    errors += [f"files: {name} is used but not listed" for name in sorted(missing)]
    for slot, font in data["tokens"]["fonts"].items():
        if font["licence"] == "system" and font.get("file"):
            errors.append(f"tokens/fonts/{slot}: a system font can't ship a file")
        if font["licence"] != "system" and not font.get("file"):
            errors.append(f"tokens/fonts/{slot}: a bundled font needs its file")
    return errors


def check_files(root: Path, data: dict) -> list:
    """Problems with the files on disk, compared with the manifest."""
    errors = []
    listed = set(data.get("files", []))
    present = {
        p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
    }
    if len(present) > MAX_FILES:
        errors.append(f"The package holds more than {MAX_FILES} files.")
    total = sum((root / p).stat().st_size for p in present)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"The package is larger than {MAX_TOTAL_BYTES // (1024 * 1024)} MB.")
    errors += [f"{name} is listed but missing" for name in sorted(listed - present)]
    unlisted = sorted(present - listed - LICENCE_FILES)
    errors += [f"{name} is in the package but not listed" for name in unlisted]
    for name in sorted(listed & present):
        if PurePosixPath(name).suffix.lower() in (".qml", ".qpt"):
            text = (root / name).read_text(encoding="utf-8", errors="replace")
            for bad in FORBIDDEN_IN_STYLES:
                if bad.lower() in text.lower():
                    errors.append(f"{name} contains {bad.strip('<')}, which themes can't use")
    return errors


@dataclass
class Theme:
    data: dict
    root: Path
    source: str = "bundled"  # bundled or installed
    errors: list = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def version(self) -> str:
        return self.data["version"]

    @property
    def tier(self) -> str:
        return self.data["tier"]

    @property
    def layout(self) -> str:
        return self.data["layout"]

    @property
    def colors(self) -> dict:
        return self.data["tokens"]["colors"]

    @property
    def dark(self) -> bool:
        return bool(self.data["tokens"].get("dark", False))

    @property
    def palette(self) -> tuple:
        default = ("#6E9A44", "#E3B23C", "#B7441D", "#0090C8", "#7A5A9E")
        return tuple(self.data["map"].get("categorical_palette", default))

    def path(self, name: str) -> Path:
        return self.root / name

    @property
    def thumbnail(self) -> Path:
        return self.path(self.data["thumbnail"])

    def role(self, role: str) -> dict:
        return self.data["map"]["roles"][role]

    def mood(self, name: str) -> dict:
        """The theme's variant for a mood. Engine names are mapped first (Q5).

        A missing variant falls back to the theme's own accent, with no tint.
        """
        key = ENGINE_TO_THEME_MOOD.get(name, name)
        variant = self.data.get("moods", {}).get(key)
        if variant:
            return {"accent": variant.get("accent", self.colors["accent"]),
                    "tint": variant.get("tint"), "sound": variant.get("sound"),
                    "variant": key, "fallback": False}
        return {"accent": self.colors["accent"], "tint": None, "sound": None,
                "variant": key if key in MOODS else "", "fallback": True}


def load_dir(root: Path, source: str = "bundled") -> Theme:
    root = Path(root)
    manifest = root / "theme.json"
    if not manifest.is_file():
        raise ThemeError("This theme has no theme.json.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ThemeError(f"theme.json can't be read: {exc}") from exc
    if not isinstance(data, dict):
        raise ThemeError("theme.json must hold one object.")
    errors = check_manifest(data)
    if not errors:
        errors = check_files(root, data)
    if errors:
        raise ThemeError("This theme can't be used: " + "; ".join(errors[:5]))
    return Theme(data=data, root=root, source=source)


def _members(archive: zipfile.ZipFile) -> list:
    infos = [i for i in archive.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise ThemeError(f"The package holds more than {MAX_FILES} files.")
    if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
        raise ThemeError("The package is too large once unpacked.")
    for info in infos:
        if not _safe_relative(info.filename):
            raise ThemeError(f"{info.filename} is not a safe path inside the package.")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ThemeError(f"{info.filename} is a link, which themes can't hold.")
    return infos


def unpack(package: Path, target: Path) -> Theme:
    """Check a .danaus-theme zip, then unpack it into target. Target must not exist."""
    try:
        archive = zipfile.ZipFile(package)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ThemeError("This file isn't a Danaus theme package.") from exc
    with archive:
        infos = _members(archive)
        if "theme.json" not in {i.filename for i in infos}:
            raise ThemeError("This theme has no theme.json.")
        staging = Path(tempfile.mkdtemp(prefix="danaus-theme-"))
        try:
            for info in infos:
                out = staging / info.filename
                out.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            load_dir(staging, "installed")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staging), str(target))
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return load_dir(target, "installed")


def pack(theme_dir: Path, package: Path) -> Path:
    """Write a theme folder to a .danaus-theme zip, after checking it."""
    theme = load_dir(Path(theme_dir))
    names = list(theme.data["files"]) + sorted(
        n for n in LICENCE_FILES if theme.path(n).is_file()
    )
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(theme.path(name), name)
    return package


def bundled_themes() -> list:
    """The free themes that ship with the plugin, AFINA Classic first."""
    themes = [load_dir(p) for p in sorted(BUNDLED_DIR.iterdir()) if (p / "theme.json").is_file()]
    return sorted(themes, key=lambda t: (t.id != DEFAULT_THEME_ID, t.name))
