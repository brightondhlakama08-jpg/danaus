# SPDX-License-Identifier: GPL-2.0-or-later
"""Try themes on the story before choosing one. Nothing in the project changes.

Where QGIS has a working QtWebEngine, the real story page shows here. Elsewhere
this window shows the map in the theme, and the full story opens in the browser.
QGIS 4.0.3 for Windows ships QtWebEngine, but its sandboxed page process can't
find its DLLs and crashes. The sandbox stays on; the preview falls back instead.
"""

from __future__ import annotations

import copy
import shutil
import tempfile
from pathlib import Path

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QPixmap
from qgis.PyQt.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
)

from ..core import log
from ..export import render
from ..export.exporter import ExportJob, ExportOptions
from ..themes import styles
from ..themes.library import ThemeLibrary
from .brand import tr
from .theme_combo import choose
from .theme_panel import ThemeTiles


def make_web_view(on_crash):
    """A web view for local story pages, or None where QGIS has no QtWebEngine.

    on_crash is called if the page's process dies, which can only be seen after loading.
    """
    try:
        from qgis.PyQt.QtWebEngineWidgets import QWebEngineView

        try:
            from qgis.PyQt.QtWebEngineCore import QWebEnginePage
        except ImportError:  # Qt5 keeps it in the widgets module
            from qgis.PyQt.QtWebEngineWidgets import QWebEnginePage
    except ImportError:
        return None

    class StoryPage(QWebEnginePage):
        def acceptNavigationRequest(self, url, kind, main_frame):  # noqa: N802 (Qt name)
            if url.scheme() in ("http", "https", "mailto"):
                QDesktopServices.openUrl(url)  # links belong in the user's own browser
                return False
            return True

    try:
        view = QWebEngineView()
        page = StoryPage(view)
        normal = QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus
        page.renderProcessTerminated.connect(
            lambda status, _code: None if status == normal else on_crash())
        view.setPage(page)
    except RuntimeError as exc:
        log.warning(f"The preview can't use QtWebEngine: {exc}")
        return None
    return view


class MapPicture(QLabel):
    """A picture that keeps its shape as the window changes size."""

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(320, 200)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setAccessibleName(tr("Your map in this theme"))
        self.full = QPixmap()

    def show_picture(self, data: bytes) -> None:
        self.full = QPixmap()
        self.full.loadFromData(data)
        self._fit()

    def resizeEvent(self, event):  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if not self.full.isNull():
            ratio = self.devicePixelRatioF()
            fitted = self.full.scaled(self.size() * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
            fitted.setDevicePixelRatio(ratio)
            self.setPixmap(fitted)


class ThemePreviewDialog(QDialog):
    def __init__(self, story, map_view, parent=None, project=None, library=None,
                 web_view=make_web_view):
        """map_view is the current map, shown when the story has no chapter to show."""
        super().__init__(parent)
        self.story = story
        self.project = project or QgsProject.instance()
        self.library = library or ThemeLibrary()
        self.map_view = next((c.view for c in story.chapters if c.view.is_set), map_view)
        self.theme_id = ""
        self.folder = Path(tempfile.mkdtemp(prefix="danaus-themes-"))
        self.keep_folder = False
        self.pages = {}  # theme id: finished page
        self.pictures = {}  # theme id: JPEG bytes
        self.job = None
        self.queue = None
        self.turn = 0  # goes up with every click, so late results are ignored
        self.open_when_ready = False
        self.setWindowTitle(tr("Preview themes"))
        self.resize(1080, 680)

        layout = QHBoxLayout(self)
        self.tiles = ThemeTiles(self.library, columns=1, width=168)
        self.tiles.picked.connect(self.show_theme)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.tiles.grid.setContentsMargins(0, 0, 6, 0)
        self.tiles.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(self.tiles)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(218)
        layout.addWidget(scroll)

        right = QVBoxLayout()
        self.about = QLabel()
        self.about.setWordWrap(True)
        right.addWidget(self.about)
        self.stack = QStackedWidget()
        self.picture = MapPicture()
        self.stack.addWidget(self.picture)
        self.problems = story.problems()
        self.web = None if self.problems else web_view(self._web_crashed)
        if self.web is not None:
            self.stack.addWidget(self.web)
        right.addWidget(self.stack, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName(tr("Status"))
        right.addWidget(self.status)
        row = QHBoxLayout()
        self.browser_button = QPushButton(tr("Open in browser"))
        self.browser_button.setEnabled(not self.problems)
        self.browser_button.clicked.connect(self.open_in_browser)
        self.use_button = QPushButton(tr("Use this theme"))
        self.use_button.setDefault(True)
        self.use_button.clicked.connect(self.accept)
        close = QPushButton(tr("Cancel"))
        close.clicked.connect(self.reject)
        row.addWidget(self.browser_button)
        row.addStretch(1)
        row.addWidget(self.use_button)
        row.addWidget(close)
        right.addLayout(row)
        layout.addLayout(right, 1)
        self.finished.connect(self._tidy)
        self.show_theme(self.library.get(story.theme_id, story.theme_version).id)

    # Showing a theme -----------------------------------------------------

    def show_theme(self, theme_id: str) -> None:
        self.turn += 1
        self.open_when_ready = False
        self._stop()
        self.theme_id = theme_id
        self.tiles.set_current(theme_id)
        theme = self.library.get(theme_id)
        self.about.setText(tr(theme.data.get("description", theme.name)))
        if self.web is None:
            self._show_picture(theme)
        else:
            self._show_page(theme)

    def _stop(self) -> None:
        if self.job is not None:
            self.job.cancel()
        if self.queue is not None:
            self.queue.cancel()
        self.job = self.queue = None

    def _picture_note(self) -> str:
        if self.problems:
            return tr("This is your map in the theme. To see the whole story, first: {}").format(
                " ".join(tr(p) for p in self.problems))
        return tr("This is your map in the theme. Open it in your browser to see the whole "
                  "story.")

    def _show_picture(self, theme) -> None:
        self.stack.setCurrentWidget(self.picture)
        note = self._picture_note()
        if not self.map_view.is_set or not self.map_view.layers:
            self.picture.setText(tr("Add layers to your map to see them in this theme."))
            self.status.setText("")
            return
        if theme.id in self.pictures:
            self.picture.show_picture(self.pictures[theme.id])
            self.status.setText(note)
            return
        self.status.setText(tr("Drawing your map…"))
        found = [self.project.mapLayer(i) for i in self.map_view.layers]
        copies = styles.styled_copies(theme, [lyr for lyr in found if lyr is not None])
        settings = render.settings_for(
            self.map_view, self.project, "", styles.style_overrides(copies))
        turn = self.turn

        def drawn(_key, data):
            if turn == self.turn:
                self.pictures[theme.id] = data
                self.picture.show_picture(data)
                self.status.setText(note)

        self.queue = render.RenderQueue([(theme.id, settings)], self)
        self.queue.rendered.connect(drawn)
        self.queue.start()

    def _show_page(self, theme) -> None:
        if theme.id in self.pages:
            self._page_ready(theme.id, self.pages[theme.id])
        else:
            self._build_page(theme)

    def _web_crashed(self) -> None:
        """Use the map picture from now on, rather than leave a blank page."""
        if self.web is None:
            return  # the engine retries, so this can arrive twice
        log.warning("The web view stopped, so theme previews show the map instead.")
        self.web.hide()
        self.web = None
        self._show_picture(self.library.get(self.theme_id))

    def _build_page(self, theme) -> None:
        story = copy.deepcopy(self.story)
        choose(story, theme.id, self.library)
        options = ExportOptions(str(self.folder / f"{theme.id}.html"), force=True,
                                with_sound=False, try_theme=theme)
        turn = self.turn
        self.job = ExportJob(story, options, self.project, self)

        def current(slot):
            return lambda *args: slot(*args) if turn == self.turn else None

        def failed(message):
            self.job = None
            self.status.setText(tr(message))

        self.job.progress.connect(current(lambda text, *_: self.status.setText(tr(text))))
        self.job.finished.connect(
            current(lambda result: self._page_ready(theme.id, result.path)))
        self.job.failed.connect(current(failed))
        self.job.start()

    def _page_ready(self, theme_id: str, path: str) -> None:
        self.job = None
        self.pages[theme_id] = path
        if self.web is not None:
            self.web.load(QUrl.fromLocalFile(path))
            self.stack.setCurrentWidget(self.web)
            self.status.setText(
                tr("This preview leaves out sound and uses pictures of your maps."))
        else:
            self.status.setText(self._picture_note())
        if self.open_when_ready:
            self.open_when_ready = False
            self._open(path)

    def open_in_browser(self) -> None:
        if self.theme_id in self.pages:
            self._open(self.pages[self.theme_id])
            return
        self.open_when_ready = True
        if self.job is None:
            self._build_page(self.library.get(self.theme_id))

    def _open(self, path: str) -> None:
        self.keep_folder = True  # the browser may still be reading it
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _tidy(self, *args) -> None:
        self.turn += 1
        self._stop()
        if not self.keep_folder:
            shutil.rmtree(self.folder, ignore_errors=True)
