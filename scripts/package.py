# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the plugin zip and check it against the rules of plugins.qgis.org.

Run with any Python 3.9 or later: python scripts/package.py [--draft] [--out DIR]

Only files in git are packed, so notes and local files can't slip in. The prompt library is copied
in from prompts/. Without --draft, the build stops while metadata.txt still has placeholders.
Rules read on 2026-12-22: https://plugins.qgis.org/docs/publish
"""

from __future__ import annotations

import argparse
import configparser
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "danaus"
EXTRA = {"prompts/library.json": f"{PLUGIN}/ai/library.json"}
MAX_BYTES = 25 * 1024 * 1024
REQUIRED = ("name", "qgisMinimumVersion", "description", "about", "version", "author", "email",
            "repository", "tracker", "homepage", "icon")
MUST_HAVE = ("metadata.txt", "__init__.py", "LICENSE", "THIRD_PARTY.txt", "help/user-guide.md",
             "ai/library.json")
CATEGORIES = ("Raster", "Vector", "Database", "Mesh", "Web")
BAD_ENDINGS = (".exe", ".dll", ".so", ".dylib", ".pyd", ".sh", ".bat", ".cmd", ".pyc", ".zip")
BAD_PARTS = ("__pycache__", "__MACOSX", "tests", "node_modules", "danaus-handoff")
# The trainers' answer key must never be public.
PRIVATE = ("rukato_answer", "answer_key", "trainer")
# The same bytes give the same zip, whenever it is built.
STAMP = (2026, 1, 1, 0, 0, 0)


def git() -> str | None:
    """Git's program. QGIS's own command window on Windows leaves it off the path."""
    usual = Path(os.environ.get("PROGRAMFILES", ""), "Git", "cmd", "git.exe")
    return shutil.which("git") or (str(usual) if usual.is_file() else None)


def tracked(root: Path = ROOT) -> list:
    """The plugin's files that are in git, as paths from the repository's root."""
    out = subprocess.run(  # noqa: S603
        [git() or "git", "ls-files", "-z", PLUGIN], cwd=root, capture_output=True, check=True)
    return sorted(p for p in out.stdout.decode("utf-8").split("\0") if p)


def contents(root: Path = ROOT) -> dict:
    """{name in the zip: bytes}."""
    files = {name: (root / name).read_bytes() for name in tracked(root)}
    for source, name in EXTRA.items():
        files[name] = (root / source).read_bytes()
    return dict(sorted(files.items()))


def metadata(files: dict) -> dict:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read_string(files[f"{PLUGIN}/metadata.txt"].decode("utf-8"))
    return dict(parser["general"])


def placeholders(meta: dict) -> list:
    return [f"{key}: {value}" for key, value in meta.items() if re.search(r"\[[A-Z ]+\]", value)]


def problems(files: dict) -> list:
    """What would stop the plugin site, or a user, from accepting this zip."""
    found = []
    for name in MUST_HAVE:
        if f"{PLUGIN}/{name}" not in files:
            found.append(f"{name} is missing")
    for name in files:
        parts = name.split("/")
        if parts[0] != PLUGIN:
            found.append(f"{name} is outside the plugin's folder")
        if any(p.startswith(".") or p in BAD_PARTS for p in parts):
            found.append(f"{name} doesn't belong in the plugin")
        if name.lower().endswith(BAD_ENDINGS):
            found.append(f"{name} is a kind of file the site refuses")
        if any(word in name.lower() for word in PRIVATE):
            found.append(f"{name} looks private")
        if len(name) > 150:
            found.append(f"{name} is too long a path for Windows")
    try:
        meta = metadata(files)
    except (KeyError, configparser.Error, UnicodeDecodeError) as exc:
        return [*found, f"metadata.txt can't be read: {exc}"]
    for key in REQUIRED:
        if not meta.get(key, "").strip():
            found.append(f"metadata.txt has no {key}")
    for key in ("name", "description", "about"):
        if re.search(r"<[a-zA-Z/]", meta.get(key, "")):
            found.append(f"metadata.txt: {key} can't have HTML")
    if re.search(r"qgis|plugin", meta.get("name", ""), re.IGNORECASE):
        found.append("the name can't have QGIS or plugin in it")
    if not re.fullmatch(r"\d+(\.\d+){1,2}", meta.get("version", "")):
        found.append("the version must look like 0.2.0")
    if meta.get("category") not in CATEGORIES:
        found.append(f"the category must be one of {', '.join(CATEGORIES)}")
    if f"{PLUGIN}/{meta.get('icon')}" not in files:
        found.append("the icon is missing")
    if "supportsQt6" in meta:
        found.append("supportsQt6 is no longer used, and the site asks for it to go")
    for key in ("repository", "tracker", "homepage"):
        value = meta.get(key, "")
        if not value.startswith("https://") and not re.search(r"\[[A-Z ]+\]", value):
            found.append(f"metadata.txt: {key} must start with https://")
    if meta.get("version", "") + " " not in meta.get("changelog", "") + " ":
        found.append("the changelog in metadata.txt doesn't mention this version")
    return found


def write(files: dict, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16  # an ordinary file, never a program
            archive.writestr(info, data)
    return path.stat().st_size


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--draft", action="store_true",
                        help="build a zip for testing, even with placeholders in metadata.txt")
    parser.add_argument("--out", default=str(ROOT / "dist"))
    args = parser.parse_args(argv)
    files = contents()
    found, waiting = problems(files), []
    if f"{PLUGIN}/metadata.txt" in files:
        waiting = placeholders(metadata(files))
    for line in found:
        print(f"PROBLEM  {line}")
    for line in waiting:
        print(f"WAITING  {line}")
    if found or (waiting and not args.draft):
        print("No zip was made." + ("" if found else " Use --draft for a test zip."))
        return 1
    version = metadata(files)["version"]
    path = Path(args.out) / f"{PLUGIN}-{version}{'-draft' if waiting else ''}.zip"
    size = write(files, path)
    if size > MAX_BYTES:
        path.unlink()
        print(f"PROBLEM  the zip is {size / 1e6:.1f} MB, and the site allows 25 MB")
        return 1
    print(f"{path}: {len(files)} files, {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
