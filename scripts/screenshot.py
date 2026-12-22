# SPDX-License-Identifier: GPL-2.0-or-later
"""Render the panel and dialogs to PNG with widget.grab() (headless).

Run with scripts/qgis-python.bat scripts/screenshot.py [output_dir]
Used for phase reviews and the user guide. It touches no real QGIS profile.
The offscreen renderer picks its own font, so these show layout, not the final look.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

profile = tempfile.mkdtemp(prefix="danaus-shots-")
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = profile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # the offscreen platform has no font folder of its own
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from qgis.core import QgsApplication  # noqa: E402

app = QgsApplication([], True)
app.initQgis()


def grab(widget, path, size=None):
    widget.show()
    if size:
        widget.resize(*size)
    else:
        widget.adjustSize()
    QgsApplication.processEvents()
    widget.grab().save(str(path))
    widget.close()
    print(path)


def sample_story():
    from danaus.core import templates
    from danaus.core.model import MapView, Mood

    story = templates.new_story("groundwater", "Harare wetlands (sample)")
    view = MapView(30.9, -17.9, 31.1, -17.7, "EPSG:4326", 50000)
    moods = [("calm", 0.4, 0.2), ("wonder", 0.3, 0.6), ("tension", -0.4, 0.7),
             ("hope", 0.6, 0.4)]
    for chapter, (name, valence, arousal) in zip(story.chapters, moods):
        chapter.view = view
        chapter.mood = Mood(name, valence, arousal)
    return story


def main(out):
    from danaus.ai import library
    from danaus.core.model import Story
    from danaus.flow import make_story
    from danaus.ui.about import AboutDialog
    from danaus.ui.chapter_editor import ChapterEditor
    from danaus.ui.dock import DanausDock
    from danaus.ui.settings_dialog import SettingsDialog
    from danaus.ui.sound_tab import SoundTab
    from danaus.ui.story_editor import NewStoryDialog
    from danaus.ui.welcome import WelcomeDialog
    from danaus.ui.why_mood import WhyMoodDialog

    out.mkdir(parents=True, exist_ok=True)
    story = sample_story()
    dock = DanausDock()
    dock.add_menu_action("Settings…", lambda: None)
    dock.set_chips(library.chips(library.load()))
    dock.show_story(story)
    dock.show_suggestions(make_story.suggestions(story), True)
    grab(dock, out / "dock.png", (340, 760))
    empty = DanausDock()
    empty.show_story(Story())
    grab(empty, out / "dock-empty.png", (320, 620))
    grab(WelcomeDialog(), out / "welcome.png")
    grab(AboutDialog(), out / "about.png")
    grab(SettingsDialog(), out / "settings.png")
    grab(NewStoryDialog(), out / "new-story.png")
    grab(ChapterEditor(story.chapters[0]), out / "chapter-editor.png", (620, 620))
    grab(WhyMoodDialog(story.chapters[2], story), out / "why-mood.png", (620, 420))
    grab(SoundTab(story.chapters[0], "sn"), out / "sound-tab.png", (620, 560))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "images")
    app.exitQgis()
