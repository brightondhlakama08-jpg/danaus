# SPDX-License-Identifier: GPL-2.0-or-later
"""Build danaus/audio/library from files a person downloaded into sound_sources/.

Run: python scripts/build_sound_library.py
For each sound it takes the first LENGTH seconds, fades the ends so it loops
gently, sets the loudness, encodes small AAC and writes the manifest. Files not
downloaded yet are listed and skipped, so the library can grow.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sound_sources"
OUT = ROOT / "danaus" / "audio" / "library"
SPEC = json.loads((ROOT / "scripts" / "sound_sources.json").read_text(encoding="utf-8"))
LENGTH = 30
FADE = 2
BITRATE = "48k"
LOUDNESS = "loudnorm=I=-23:TP=-2:LRA=11"


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    links = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    for path in links.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(path)
    raise SystemExit("ffmpeg not found")


def encode(args: list, target: Path, seconds: float) -> None:
    fade = f"afade=t=in:d={FADE},afade=t=out:st={seconds - FADE}:d={FADE},{LOUDNESS}"
    subprocess.run(  # noqa: S603 (fixed arguments)
        [ffmpeg(), "-y", "-v", "error", *args, "-t", str(seconds), "-af", fade, "-ac", "1",
         "-ar", "44100", "-c:a", "aac", "-b:a", BITRATE, str(target)],
        check=True,
    )


def find_source(number: int):
    for suffix in (".mp3", ".ogg", ".wav", ".flac", ".m4a"):
        for name in (f"{number:04d}{suffix}", f"{number}{suffix}"):
            if (SOURCES / name).exists():
                return SOURCES / name
    return None


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest, missing = [], []
    for sound in SPEC["sounds"]:
        source = find_source(sound["number"])
        target = OUT / f"{sound['id']}.m4a"
        if source is None:
            missing.append(f"{sound['number']:04d}: {sound['page']}")
            continue
        encode(["-i", str(source)], target, LENGTH)
        manifest.append({
            "id": sound["id"], "title": sound["title"], "file": target.name,
            "tags": sound["tags"], "source": sound["page"], "author": sound["author"],
            "place": sound["place"], "note": sound.get("note", ""), "licence": SPEC["licence"],
            "bytes": target.stat().st_size,
        })
    for sound in SPEC["generated"]:
        target = OUT / f"{sound['id']}.m4a"
        noise = ["-f", "lavfi", "-i", f"anoisesrc=d={LENGTH}:c=pink:a=0.02:s=44100:seed=7"]
        encode(noise, target, LENGTH)
        manifest.append({
            "id": sound["id"], "title": sound["title"], "file": target.name,
            "tags": sound["tags"], "source": "generated", "author": "AFINA",
            "place": "generated", "note": sound["note"], "licence": SPEC["licence"],
            "bytes": target.stat().st_size,
        })
    (OUT / "manifest.json").write_text(
        json.dumps({"version": 1, "licence_url": SPEC["licence_url"], "sounds": manifest},
                   indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"{len(manifest)} sounds, {sum(s['bytes'] for s in manifest) / 1024:.0f} KB")
    if missing:
        print("Still to download by hand:", *missing, sep="\n  ")
    sys.exit(0)


if __name__ == "__main__":
    main()
