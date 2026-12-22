# SPDX-License-Identifier: GPL-2.0-or-later
"""Tracks, captions, suggestions and real encoding (skipped if ffmpeg is missing)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from danaus.audio import encode, library, recorder, suggest, tracks
from danaus.core.model import EMOTION_FACTS, AudioTrack, Chapter, Story

ROOT = Path(__file__).resolve().parent.parent


def find_dev_ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    packages = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    return next((str(p) for p in packages.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe")), "")


FFMPEG = find_dev_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg isn't installed")
SOUNDS = [
    {"id": "river", "tags": ["river", "stream"], "licence": "CC0-1.0"},
    {"id": "city", "tags": ["built", "city"], "licence": "CC0-1.0"},
    {"id": "night_insects", "tags": ["night"], "licence": "CC0-1.0"},
]


def tone(path, seconds=2, freq=440):
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency={freq}:duration={seconds}", str(path)],
        check=True,
    )
    return str(path)


def test_a_chapter_has_at_most_one_track_of_each_kind():
    chapter = Chapter()
    tracks.set_track(chapter, AudioTrack(kind="ambience", path="a.mp3"))
    tracks.set_track(chapter, AudioTrack(kind="ambience", path="b.mp3"))
    tracks.set_track(chapter, AudioTrack(kind="narration", path="c.mp3"))
    assert len(chapter.audio) == 2
    assert tracks.track(chapter, "ambience").path == "b.mp3"
    tracks.remove_track(chapter, "ambience")
    assert tracks.track(chapter, "ambience") is None
    with pytest.raises(ValueError):
        tracks.set_track(chapter, AudioTrack(kind="sfx"))


@pytest.mark.parametrize("name", ["a.mp3", "b.OGG", "c.wav", "d.m4a"])
def test_import_accepts_the_four_formats(name):
    tracks.check_import(name)


def test_import_refuses_others():
    with pytest.raises(ValueError, match="MP3"):
        tracks.check_import("clip.exe")


def test_captions_are_valid_webvtt_timed_by_words():
    vtt = tracks.captions("One two three. Four!", 8.0)
    lines = vtt.splitlines()
    assert lines[0] == "WEBVTT"
    assert "00:00:00.000 --> 00:00:06.000" in lines
    assert "00:00:06.000 --> 00:00:08.000" in lines
    assert "One two three." in lines and "Four!" in lines


def test_empty_script_has_no_captions():
    assert tracks.captions("   ") == ""


def test_transcript_comes_from_the_accepted_script_only():
    chapter = Chapter(narration_script="The river runs. It is low.")
    tracks.set_track(chapter, AudioTrack(kind="narration", path="v.mp3"))
    tracks.attach_script(chapter, 4.0)
    narration = tracks.track(chapter, "narration")
    assert narration.transcript == "The river runs. It is low."
    assert narration.captions.startswith("WEBVTT")


def test_suggestions_read_layers_and_titles():
    story = Story()
    assert suggest.suggest_ambience(Chapter(title="The stream"), story, [], SOUNDS)["id"] == "river"
    assert suggest.suggest_ambience(Chapter(), story, ["Built up 2020"], SOUNDS)["id"] == "city"


def test_a_night_chapter_prefers_insects():
    chapter = Chapter(title="The river at night")
    assert suggest.suggest_ambience(chapter, Story(), [], SOUNDS)["id"] == "night_insects"


def test_no_match_suggests_nothing_rather_than_guessing():
    assert suggest.suggest_ambience(Chapter(title="Boreholes"), Story(), [], SOUNDS) is None


def test_facts_mode_suggests_no_sound():
    story = Story(emotion_mode=EMOTION_FACTS)
    assert suggest.suggest_ambience(Chapter(title="The river"), story, [], SOUNDS) is None


def test_suggestions_keep_a_track_the_author_chose():
    mine = AudioTrack(kind="ambience", path="mine.mp3")
    story = Story(chapters=[Chapter(title="The river", audio=[mine]), Chapter(title="The river")])
    assert suggest.apply_suggestions(story, lambda c: [], SOUNDS) == 1
    assert story.chapters[0].audio[0].path == "mine.mp3"
    assert story.chapters[1].audio[0].path == "library:river"


def test_every_source_is_cc0_and_documented():
    spec = json.loads((ROOT / "scripts" / "sound_sources.json").read_text(encoding="utf-8"))
    assert spec["licence"] == "CC0-1.0"
    guide = (ROOT / "docs" / "sound-library.md").read_text(encoding="utf-8")
    assert "Never script" in guide
    for sound in spec["sounds"]:
        assert sound["page"].startswith("https://bigsoundbank.com/")
        assert "/UPLOAD/" not in sound["page"]
        assert sound["page"] in guide and sound["author"]


def test_nothing_scripts_a_download_from_the_sound_site():
    script = (ROOT / "scripts" / "build_sound_library.py").read_text(encoding="utf-8")
    assert not re.search(r"urllib|requests|curl|wget|/UPLOAD/", script)


def test_library_lists_only_files_that_exist():
    for sound in library.sounds():
        assert Path(library.path_of(sound)).exists()
        assert sound["licence"] == "CC0-1.0" and sound["source"] and sound["author"]


def test_resolve_passes_imported_paths_through():
    assert library.resolve(AudioTrack(path="C:/voice.mp3")) == "C:/voice.mp3"
    assert library.resolve(AudioTrack(path="library:not-there")) == ""


def test_without_ffmpeg_the_path_is_empty(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert encode.find_ffmpeg("") == ""
    assert encode.find_ffmpeg("C:/nope/ffmpeg.exe") == ""


def test_recording_check_never_crashes(qgis_app):
    assert recorder.available() in (True, False)


def test_gain_is_limited():
    assert encode.gain_db(-26) == 10
    assert encode.gain_db(-60) == 12
    assert encode.gain_db(0) == -16
    assert encode.gain_db(None) == 0


@needs_ffmpeg
def test_encode_makes_small_mono_aac(tmp_path):
    source = tone(tmp_path / "in.wav", 3)
    target = tmp_path / "out.m4a"
    encode.encode(FFMPEG, source, str(target), "narration")
    assert target.stat().st_size < Path(source).stat().st_size
    assert encode.duration_seconds(FFMPEG, str(target)) == pytest.approx(3, abs=0.2)


@needs_ffmpeg
def test_measure_loudness(tmp_path):
    lufs = encode.measure_lufs(FFMPEG, tone(tmp_path / "in.wav", 3))
    assert lufs is not None and -40 < lufs < 0


@needs_ffmpeg
def test_a_file_named_like_an_option_stays_a_file(tmp_path):
    source = tmp_path / "-rf.wav"
    tone(source, 1)
    target = tmp_path / "out.m4a"
    encode.encode(FFMPEG, str(source), str(target), "ambience")
    assert target.exists()


@needs_ffmpeg
def test_a_broken_file_raises_a_readable_error(tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_text("not audio")
    with pytest.raises(encode.EncodeError):
        encode.encode(FFMPEG, str(bad), str(tmp_path / "o.m4a"), "ambience")


# The Sound tab -----------------------------------------------------------------


def test_sound_tab_saves_tracks_script_and_captions(qgis_parent):
    from danaus.ui.sound_tab import SoundTab

    chapter = Chapter()
    tab = SoundTab(chapter, "en", qgis_parent)
    tab.rows["narration"].set_file("C:/voice.mp3")
    tab.script.setPlainText("The river is low.")
    tab.save()
    narration = tracks.track(chapter, "narration")
    assert narration.path == "C:/voice.mp3"
    assert narration.transcript == "The river is low."
    assert chapter.narration_script == "The river is low."
    assert narration.captions.startswith("WEBVTT")


def test_mute_volume_and_remove(qgis_parent):
    from danaus.ui.sound_tab import SoundTab

    chapter = Chapter(audio=[AudioTrack(kind="ambience", path="a.mp3", volume=0.5)])
    tab = SoundTab(chapter, "en", qgis_parent)
    row = tab.rows["ambience"]
    assert row.volume.value() == 50
    row.mute.setChecked(True)
    row.volume.setValue(30)
    tab.save()
    assert chapter.audio[0].muted and chapter.audio[0].volume == 0.3
    tab = SoundTab(chapter, "en", qgis_parent)
    tab.rows["ambience"]._remove()
    tab.save()
    assert chapter.audio == []


def test_shona_and_ndebele_recommend_human_voices(qgis_parent):
    from danaus.ui.sound_tab import SoundTab

    assert SoundTab(Chapter(), "en", qgis_parent).advice.isHidden()
    assert not SoundTab(Chapter(), "sn", qgis_parent).advice.isHidden()
    assert "human voice" in tracks.HUMAN_VOICE_ADVICE


def test_no_microphone_or_library_still_works(qgis_parent, monkeypatch):
    from danaus.ui import sound_tab

    monkeypatch.setattr(recorder, "available", lambda: False)
    monkeypatch.setattr(library, "sounds", lambda: [])
    tab = sound_tab.SoundTab(Chapter(), "en", qgis_parent)
    assert tab.rows["narration"].record is None
    assert tab.rows["ambience"].library is None
    assert tab.rows["narration"].choose.isEnabled()


# Export ------------------------------------------------------------------------


def run_export(story, path, project, **kw):
    import time

    from qgis.core import QgsApplication

    from danaus.export.exporter import ExportJob, ExportOptions

    out, bad = [], []
    job = ExportJob(story, ExportOptions(str(path), **kw), project)
    job.finished.connect(out.append)
    job.failed.connect(bad.append)
    job.start()
    end = time.time() + 20
    while not (out or bad) and time.time() < end:
        QgsApplication.processEvents()
        time.sleep(0.01)
    assert out, bad
    return out[0]


def sound_story(voice):
    from danaus.core.model import Intro, MapView

    view = MapView(0.0, 0.0, 1.0, 1.0, "EPSG:4326", 1000)
    chapter = Chapter(
        id="a", title="One", view=view, narration_script="Hello there.", notes="PRIVATE",
        audio=[AudioTrack(kind="narration", path=voice)],
    )
    tracks.attach_script(chapter, 2.0)
    return Story(intro=Intro(title="Sound"), chapters=[chapter])


def read_doc(path):
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(re.search(r'id="danaus-story">(.*?)</script>', text, re.S).group(1))


@needs_ffmpeg
def test_export_encodes_and_evens_out_sound(project, tmp_path):
    from .test_export import check_schema

    voice = tone(tmp_path / "v.wav", 2)
    result = run_export(sound_story(voice), tmp_path / "s.html", project, ffmpeg=FFMPEG)
    doc = read_doc(result.path)
    check_schema(doc)
    entry = doc["chapters"][0]["audio"][0]
    assert entry["kind"] == "narration" and entry["loop"] is False
    assert entry["gainDb"] != 0
    assert entry["transcript"] == "Hello there." and entry["captions"].startswith("WEBVTT")
    asset = next(a for a in doc["assets"] if a["id"] == entry["asset"])
    assert asset["mime"] == "audio/mp4" and asset["data"].startswith("data:audio/mp4")


@needs_ffmpeg
def test_without_ffmpeg_files_stay_as_they_are_with_a_warning(project, tmp_path):
    voice = tone(tmp_path / "v.wav", 1)
    result = run_export(sound_story(voice), tmp_path / "s.html", project)
    assert "ffmpeg isn't installed" in result.message
    assert read_doc(result.path)["chapters"][0]["audio"][0]["gainDb"] == 0


@needs_ffmpeg
def test_low_data_export_has_no_sound(project, tmp_path):
    voice = tone(tmp_path / "v.wav", 1)
    result = run_export(sound_story(voice), tmp_path / "s.html", project, with_sound=False)
    doc = read_doc(result.path)
    assert "audio" not in doc["chapters"][0]
    assert not any(a["mime"].startswith("audio/") for a in doc["assets"])


@needs_ffmpeg
def test_muted_tracks_stay_out_of_the_file(project, tmp_path):
    voice = tone(tmp_path / "v.wav", 1)
    story = sound_story(voice)
    story.chapters[0].audio[0].muted = True
    doc = read_doc(run_export(story, tmp_path / "s.html", project, ffmpeg=FFMPEG).path)
    assert "audio" not in doc["chapters"][0]


def test_a_missing_sound_is_named_not_fatal(project, tmp_path):
    result = run_export(sound_story("C:/gone/voice.mp3"), tmp_path / "s.html", project)
    assert "voice.mp3" in result.message and result.path
    assert "PRIVATE" not in Path(result.path).read_text(encoding="utf-8")


def test_opening_and_closing_tracks_round_trip():
    from danaus.core import storage

    story = Story(opening_audio=AudioTrack(kind="music", path="o.mp3"))
    assert storage.loads(storage.dumps(story)).opening_audio.path == "o.mp3"
