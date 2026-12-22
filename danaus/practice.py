# SPDX-License-Identifier: GPL-2.0-or-later
"""Find the Rukato practice pack that a trainee has downloaded, and unzip it safely."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PROJECT = "rukato_practice.qgz"
PACK = "Rukato_practice_pack"
# The pack is about 1 MB with 30 files. These stop a wrong or damaged zip from filling the disk.
MAX_BYTES = 200 * 1024 * 1024
MAX_FILES = 2000

# Where the project sits when the pack is unzipped by hand: some tools add a folder of their own.
PLACES = (PROJECT, f"{PACK}*/{PROJECT}", f"{PACK}*/{PACK}/{PROJECT}")


class PackError(ValueError):
    """The zip can't be used. The message is for the user."""


def is_ours(path: Path) -> bool:
    return path.is_file() and path.name == PROJECT


def find(folders: list, last: str = "") -> tuple:
    """(project, zip): the last one opened, or the newest in the folders. Either can be None."""
    if last and is_ours(Path(last)):
        return Path(last), None
    projects, zips = [], []
    for folder in dict.fromkeys(Path(f) for f in folders if f):
        try:
            for place in PLACES:
                projects += folder.glob(place)
            zips += folder.glob(f"{PACK}*.zip")
        except OSError:
            continue  # a folder this person can't read
    return _newest(projects), _newest(zips)


def _newest(paths: list) -> Path | None:
    found = []
    for path in paths:
        try:
            found.append((path.stat().st_mtime, str(path)))
        except OSError:
            continue
    return Path(max(found)[1]) if found else None


def unzip(archive: Path) -> Path:
    """Unzip the pack beside its zip and return the project. Nothing there is replaced."""
    archive = Path(archive)
    try:
        with zipfile.ZipFile(archive) as pack:
            items = [i for i in pack.infolist() if not i.is_dir()]
            _check(items)
            target = _free_name(archive.parent / archive.stem)
            # Beside the target, so finishing is one rename and a failure leaves nothing behind.
            work = Path(tempfile.mkdtemp(prefix=".danaus-", dir=archive.parent))
            try:
                for item in items:
                    out = work / PurePosixPath(item.filename)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with pack.open(item) as source, out.open("wb") as copy:
                        shutil.copyfileobj(source, copy)
                work.rename(target)
            except BaseException:
                shutil.rmtree(work, ignore_errors=True)
                raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise PackError("This zip is damaged. Please download it again.") from exc
    except OSError as exc:
        raise PackError(
            "The pack couldn't be unzipped here. Unzip it yourself, then choose "
            f"{PROJECT}.") from exc
    return next(p for p in sorted(target.rglob(PROJECT)))


def _check(items: list) -> None:
    if not any(PurePosixPath(i.filename).name == PROJECT for i in items):
        raise PackError("This isn't the Rukato practice pack.")
    for item in items:
        path = PurePosixPath(item.filename)
        if path.is_absolute() or ".." in path.parts or ":" in item.filename \
                or "\\" in item.filename:
            raise PackError("This zip isn't safe to open.")
    if len(items) > MAX_FILES or sum(i.file_size for i in items) > MAX_BYTES:
        raise PackError("This zip is far too large to be the practice pack.")


def _free_name(path: Path) -> Path:
    out, n = path, 2
    while out.exists():
        out, n = path.with_name(f"{path.name} ({n})"), n + 1
    return out
