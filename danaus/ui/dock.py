# SPDX-License-Identifier: GPL-2.0-or-later
"""The main panel: one Make my story button, then the story and its chapters."""

from __future__ import annotations

from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..constants import PRODUCT_NAME
from ..core.model import DRAFT_PENDING, Story
from . import brand
from .arc_widget import ArcWidget
from .brand import tr
from .roles_panel import RolesPanel
from .theme_panel import ThemePanel

BUTTON_STYLE = """
QPushButton {{
  min-height: {height}px; font-size: {size}pt; font-weight: 500; border-radius: 6px;
  padding: 6px 12px; background: {bg}; color: {fg}; border: 1px solid {border};
}}
QPushButton:hover {{ border: 2px solid {ink}; }}
QPushButton:focus {{ outline: none; border: 2px solid {link}; }}
QPushButton:disabled {{ background: {alt}; color: {muted}; border-color: {line}; }}
"""


def _style(bg: str, fg: str, border: str, height: int = 36, size: int = 10) -> str:
    return BUTTON_STYLE.format(
        height=height,
        size=size,
        bg=bg,
        fg=fg,
        border=border,
        ink=brand.ink(),
        link=brand.LINK,
        alt=brand.SURFACE_ALT,
        muted=brand.INK_MUTED,
        line=brand.LINE,
    )


class DanausDock(QgsDockWidget):
    makeStoryRequested = pyqtSignal()  # noqa: N815
    cancelRequested = pyqtSignal()  # noqa: N815
    chipClicked = pyqtSignal(str)  # noqa: N815 (prompt id)
    reviewRequested = pyqtSignal()  # noqa: N815
    addChapterRequested = pyqtSignal()  # noqa: N815
    publishRequested = pyqtSignal()  # noqa: N815
    editChapterRequested = pyqtSignal(str)  # noqa: N815
    goToChapterRequested = pyqtSignal(str)  # noqa: N815
    whyMoodRequested = pyqtSignal(str)  # noqa: N815
    recaptureRequested = pyqtSignal(str)  # noqa: N815
    duplicateRequested = pyqtSignal(str)  # noqa: N815
    deleteRequested = pyqtSignal(str)  # noqa: N815
    moveRequested = pyqtSignal(str, int)  # noqa: N815 (chapter id, -1 up or +1 down)
    titleEdited = pyqtSignal(str)  # noqa: N815
    chaptersReordered = pyqtSignal(list)  # noqa: N815 (new order of chapter ids)

    def __init__(self, parent=None):
        super().__init__(tr(PRODUCT_NAME), parent)
        self.setObjectName("DanausDock")
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.addWidget(brand.Wordmark(130, tagline=False), 1)
        self.more_button = QToolButton()
        self.more_button.setText(tr("More"))
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.more_menu = QMenu(self.more_button)
        self.more_button.setMenu(self.more_menu)
        self.more_button.setAccessibleName(tr("More options"))
        top.addWidget(self.more_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)

        self.make_button = QPushButton(tr("Make my story"))
        self.make_button.setStyleSheet(
            _style(brand.GOLD, brand.CHARCOAL, brand.GOLD, height=52, size=13)
        )
        self.make_button.setToolTip(tr("Build a draft story from the layers on your map"))
        self.make_button.clicked.connect(self.makeStoryRequested)
        layout.addWidget(self.make_button)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(8)
        self.progress.hide()
        layout.addWidget(self.progress)
        progress_row = QHBoxLayout()
        self.progress_label = QLabel()
        self.progress_label.setAccessibleName(tr("Progress"))
        self.progress_label.setWordWrap(True)
        self.cancel_button = QToolButton()
        self.cancel_button.setText(tr("Cancel"))
        self.cancel_button.clicked.connect(self.cancelRequested)
        self.cancel_button.hide()
        progress_row.addWidget(self.progress_label, 1)
        progress_row.addWidget(self.cancel_button)
        layout.addLayout(progress_row)

        self.chip_grid = QGridLayout()
        self.chip_grid.setSpacing(4)
        layout.addLayout(self.chip_grid)
        self.chips = []

        self.arc = ArcWidget()
        self.arc.hide()
        layout.addWidget(self.arc)

        self.roles = RolesPanel()
        layout.addWidget(self.roles)

        self.theme = ThemePanel(library=self.roles.library)
        layout.addWidget(self.theme)

        title_label = QLabel(tr("Story title"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText(tr("Give your story a title"))
        self.title_edit.editingFinished.connect(
            lambda: self.titleEdited.emit(self.title_edit.text().strip())
        )
        title_label.setBuddy(self.title_edit)
        layout.addWidget(title_label)
        layout.addWidget(self.title_edit)

        heading = QHBoxLayout()
        chapters_label = QLabel(tr("Chapters"))
        heading.addWidget(chapters_label, 1)
        self.chapter_button = QToolButton()
        self.chapter_button.setText(tr("Chapter"))
        self.chapter_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.chapter_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.chapter_button.setAccessibleName(tr("Actions for the selected chapter"))
        self.chapter_menu = self._build_chapter_menu()
        self.chapter_button.setMenu(self.chapter_menu)
        heading.addWidget(self.chapter_button)
        layout.addLayout(heading)

        self.chapter_list = QListWidget()
        self.chapter_list.setAccessibleName(tr("Chapters"))
        self.chapter_list.setWordWrap(True)
        self.chapter_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chapter_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.chapter_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.chapter_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.chapter_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chapter_list.customContextMenuRequested.connect(self._context_menu)
        self.chapter_list.itemActivated.connect(
            lambda item: self.editChapterRequested.emit(item.data(Qt.ItemDataRole.UserRole))
        )
        self.chapter_list.itemSelectionChanged.connect(self._selection_changed)
        self.chapter_list.model().rowsMoved.connect(self._rows_moved)
        chapters_label.setBuddy(self.chapter_list)
        layout.addWidget(self.chapter_list, 1)

        self.suggestions = QListWidget()
        self.suggestions.setAccessibleName(tr("Suggestions"))
        self.suggestions.setWordWrap(True)
        self.suggestions.setMaximumHeight(92)
        self.suggestions.hide()
        layout.addWidget(self.suggestions)
        self.review_button = QPushButton(tr("Review drafts"))
        self.review_button.clicked.connect(self.reviewRequested)
        self.review_button.hide()
        layout.addWidget(self.review_button)

        self.empty_hint = QLabel(
            tr(
                "No chapters yet. Click Make my story, or move the map to a view "
                "and click Add chapter."
            )
        )
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setStyleSheet(f"color: {brand.muted()};")
        layout.addWidget(self.empty_hint)

        row = QHBoxLayout()
        self.add_button = QPushButton(tr("Add chapter"))
        self.add_button.setStyleSheet(_style(brand.SURFACE, brand.CHARCOAL, brand.CHARCOAL))
        self.add_button.setToolTip(tr("Add a chapter from the current map view"))
        self.add_button.clicked.connect(self.addChapterRequested)
        self.publish_button = QPushButton(tr("Publish"))
        self.publish_button.setStyleSheet(_style(brand.CHARCOAL, brand.SURFACE, brand.ink()))
        self.publish_button.setToolTip(tr("Save your story as a file that works offline"))
        self.publish_button.clicked.connect(self.publishRequested)
        row.addWidget(self.add_button)
        row.addWidget(self.publish_button)
        layout.addLayout(row)

        # The panel grows with layers and chapters, so it scrolls on small screens.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        self.setWidget(scroll)
        self._selection_changed()

    def _build_chapter_menu(self) -> QMenu:
        menu = QMenu(self)
        for text, signal in (
            (tr("Edit…"), self.editChapterRequested),
            (tr("Show on the map"), self.goToChapterRequested),
            (tr("Why this mood?"), self.whyMoodRequested),
            (tr("Recapture the map view"), self.recaptureRequested),
            (tr("Duplicate"), self.duplicateRequested),
        ):
            menu.addAction(text).triggered.connect(lambda _=False, s=signal: self._emit(s))
        menu.addSeparator()
        menu.addAction(tr("Move up")).triggered.connect(lambda: self._move(-1))
        menu.addAction(tr("Move down")).triggered.connect(lambda: self._move(1))
        menu.addSeparator()
        menu.addAction(tr("Delete")).triggered.connect(
            lambda: self._emit(self.deleteRequested)
        )
        return menu

    def _emit(self, signal) -> None:
        chapter_id = self.selected_chapter_id()
        if chapter_id:
            signal.emit(chapter_id)

    def _move(self, step: int) -> None:
        chapter_id = self.selected_chapter_id()
        if chapter_id:
            self.moveRequested.emit(chapter_id, step)

    def _context_menu(self, point) -> None:
        if self.chapter_list.itemAt(point):
            self.chapter_menu.exec(self.chapter_list.viewport().mapToGlobal(point))

    def _selection_changed(self) -> None:
        self.chapter_button.setEnabled(bool(self.selected_chapter_id()))

    def set_chips(self, prompts: list) -> None:
        """Show prompts as chips: an icon, a short label and a tooltip."""
        for chip in self.chips:
            self.chip_grid.removeWidget(chip)
            chip.deleteLater()
        self.chips = []
        for i, prompt in enumerate(prompts):
            chip = QToolButton()
            chip.setText(tr(prompt["title"]))
            chip.setIcon(brand.line_icon(prompt["icon"]))
            chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            chip.setToolTip(tr(prompt["description"]))
            chip.setAccessibleDescription(tr(prompt["description"]))
            chip.clicked.connect(lambda _=False, pid=prompt["id"]: self.chipClicked.emit(pid))
            chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.chip_grid.addWidget(chip, i // 2, i % 2)
            self.chips.append(chip)

    def show_progress(self, text: str, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.progress.show()
        self.cancel_button.show()
        self.progress_label.setText(text)
        self.progress_label.show()
        self.make_button.setEnabled(False)
        for chip in self.chips:
            chip.setEnabled(False)

    def hide_progress(self, text: str = "") -> None:
        self.progress.hide()
        self.cancel_button.hide()
        self.progress_label.setText(text)
        self.progress_label.setVisible(bool(text))
        self.make_button.setEnabled(True)
        for chip in self.chips:
            chip.setEnabled(True)

    def show_suggestions(self, items: list, drafts_waiting: bool) -> None:
        self.suggestions.clear()
        self.suggestions.addItems([tr(i) for i in items])
        self.suggestions.setVisible(bool(items))
        self.review_button.setVisible(drafts_waiting)

    def add_menu_action(self, text: str, slot, separator_before: bool = False):
        if separator_before:
            self.more_menu.addSeparator()
        action = self.more_menu.addAction(text)
        action.triggered.connect(slot)
        return action

    def show_story(self, story: Story, select_id: str = "") -> None:
        if not self.title_edit.hasFocus():
            self.title_edit.setText(story.intro.title)
        self.chapter_list.blockSignals(True)
        self.chapter_list.clear()
        for n, chapter in enumerate(story.chapters, 1):
            name = chapter.title or tr("Untitled chapter")
            flags = []
            if chapter.mood.name:
                flags.append(tr(chapter.mood.name))
            if any(d.status == DRAFT_PENDING for d in chapter.drafts):
                flags.append(tr("draft to review"))
            if not chapter.view.is_set:
                flags.append(tr("no map view"))
            text = f"{n}. {name}" + (f"  ({', '.join(flags)})" if flags else "")
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, chapter.id)
            self.chapter_list.addItem(item)
            if chapter.id == select_id:
                self.chapter_list.setCurrentItem(item)
        self.chapter_list.blockSignals(False)
        self.empty_hint.setVisible(not story.chapters)
        self.arc.set_story(story)
        self.theme.show_story(story)
        self._selection_changed()

    def selected_chapter_id(self) -> str:
        item = self.chapter_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else ""

    def _rows_moved(self, *args) -> None:
        ids = [
            self.chapter_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.chapter_list.count())
        ]
        self.chaptersReordered.emit(ids)
