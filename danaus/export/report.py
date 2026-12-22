# SPDX-License-Identifier: GPL-2.0-or-later
"""Save a story as a PDF report, one page per chapter, laid out by the theme's .qpt.

Everything happens on this computer. AI drafts that nobody accepted stay out, because
only accepted text is ever in the fields read here.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsExpressionContextUtils,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLegendRenderer,
    QgsPrintLayout,
    QgsProject,
    QgsPropertyCollection,
    QgsReadWriteContext,
    QgsRectangle,
    QgsRenderContext,
)
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QMarginsF,
    QObject,
    QRectF,
    QSizeF,
    Qt,
    QTimer,
    pyqtSignal,
)
from qgis.PyQt.QtGui import QFont, QFontMetricsF, QPageSize, QPainter, QPdfWriter
from qgis.PyQt.QtXml import QDomDocument

from ..constants import PRODUCT_NAME, TRANSLATION_CONTEXT
from ..core import log, story_format
from ..core.model import LAYOUT_SWIPE
from ..core.sanitize import clean_html
from ..field import consent
from ..themes import fonts
from ..themes.layout_units import mm
from ..themes.library import ThemeLibrary
from . import render
from .exporter import ExportResult

DPI = 300
PX_PER_MM = 100  # text is measured on a fine grid, so rounding doesn't add up
SAFETY = 1.08  # QGIS spaces lines a little differently from the measuring font
VARIABLES = ("title", "subtitle", "chapter_title", "chapter_text", "footer")
MAP_ITEMS = ("map", "legend", "north", "scalebar")
LEGEND_BOTTOM = 192.0
LEGEND_MAX = 90.0
LEGEND_SIZES = (9, 8, 7, 6)  # points; a long legend is set smaller
_SAFE_EXPRESSION = re.compile(r"^\s*@danaus_\w+\s*$")
_PICTURE_FOLDERS = (":/",)


def tr(text: str) -> str:
    return QCoreApplication.translate(TRANSLATION_CONTEXT, text)


@dataclass
class Page:
    title: str
    text: str = ""
    view: object = None  # a MapView; without one, this is a page of words
    map_theme: str = ""
    legend: bool = False
    picture: str = ""
    caption: str = ""
    continued: bool = False


# Words ------------------------------------------------------------------------------------

class _Plain(HTMLParser):
    BLOCKS = {"p", "h2", "h3", "h4", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.lists = []

    def handle_starttag(self, tag, attrs):
        if tag in ("ul", "ol"):
            self.lists.append(0 if tag == "ol" else None)
        elif tag == "li":
            mark = "•"
            if self.lists and self.lists[-1] is not None:
                self.lists[-1] += 1
                mark = f"{self.lists[-1]}."
            self.out.append(f"\n{mark} ")
        elif tag == "br":
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        if tag in self.BLOCKS:
            self.out.append("\n\n")

    def handle_data(self, data):
        self.out.append(re.sub(r"\s+", " ", data))


def plain_text(body: str) -> str:
    """Story HTML as plain paragraphs, with lists kept as lists."""
    parser = _Plain()
    parser.feed(clean_html(body or ""))
    parser.close()
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", "".join(parser.out))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def text_height(text: str, font: QFont, size_pt: float, width_mm: float) -> float:
    """How tall this text is, in millimetres, wrapped to a width."""
    measuring = QFont(font)
    measuring.setPixelSize(max(1, round(size_pt * 25.4 / 72 * PX_PER_MM)))
    box = QFontMetricsF(measuring).boundingRect(
        QRectF(0, 0, width_mm * PX_PER_MM, 1e7), int(Qt.TextFlag.TextWordWrap), text)
    return box.height() / PX_PER_MM * SAFETY


def split_text(text: str, fits) -> tuple:
    """(the start that fits, the rest), cut between words and preferably between paragraphs."""
    if not text or fits(text):
        return text, ""
    cuts = [m.start() for m in re.finditer(r"\s+", text)]
    low, high = 0, len(cuts)
    while low < high:
        middle = (low + high) // 2
        if fits(text[:cuts[middle]]):
            low = middle + 1
        else:
            high = middle
    if low == 0:
        return "", text
    cut = cuts[low - 1]
    paragraph = text.rfind("\n\n", 0, cut)
    if paragraph > cut * 0.7:
        cut = paragraph
    return text[:cut].rstrip(), text[cut:].lstrip()


# Pages ------------------------------------------------------------------------------------

def pages_for(story) -> list:
    pages = []
    for number, chapter in enumerate(story.chapters, 1):
        if not chapter.view.is_set:
            continue
        title = chapter.title or tr("Chapter {}").format(number)
        parts = [chapter.place_name, plain_text(chapter.body_html)]
        if chapter.facts:
            parts.append(tr("Facts") + "\n" + "\n".join(f"• {fact}" for fact in chapter.facts))
        if chapter.map_caption:
            parts.append(tr("Map: {}").format(chapter.map_caption))
        text = "\n\n".join(p.strip() for p in parts if p and p.strip())
        if chapter.layout == LAYOUT_SWIPE:
            pages.append(Page(f"{title}: {chapter.swipe_theme_before}", text, chapter.view,
                              chapter.swipe_theme_before, chapter.show_legend))
            pages.append(Page(f"{title}: {chapter.swipe_theme_after}", "", chapter.view,
                              chapter.swipe_theme_after, chapter.show_legend))
        else:
            pages.append(Page(title, text, chapter.view, chapter.view.theme,
                              chapter.show_legend))
        if chapter.image.path:
            caption = " · ".join(p for p in (chapter.image.caption, chapter.image.credit) if p)
            pages.append(Page(title, "", picture=chapter.image.path,
                              caption=caption or chapter.image.alt))
    closing = story.closing
    if closing.enabled:
        parts = [closing.credits, closing.data_sources, closing.contact]
        text = "\n\n".join(plain_text(p) if "<" in p else p.strip() for p in parts if p.strip())
        if text:
            pages.append(Page(closing.title or tr("Sources and credits"), text))
    return pages


# The theme's layout -----------------------------------------------------------------------

def make_safe(layout) -> None:
    """Drop anything in a downloaded template that could run or fetch something.

    Text may only show this story's own values. Pictures must be QGIS's own.
    """
    for item in layout.items():
        if not hasattr(item, "setDataDefinedProperties"):
            continue
        item.setDataDefinedProperties(QgsPropertyCollection())
        if isinstance(item, QgsLayoutItemLabel):
            modes = getattr(QgsLayoutItemLabel, "Mode", QgsLayoutItemLabel)
            item.setMode(modes.ModeFont)
            item.setText(re.sub(
                r"\[%(.*?)%\]",
                lambda m: m.group(0) if _SAFE_EXPRESSION.match(m.group(1)) else "",
                item.text(), flags=re.S))
        elif (isinstance(item, QgsLayoutItemPicture)
                and not item.picturePath().startswith(_PICTURE_FOLDERS)):
            item.setPicturePath("")


def load_layout(project, template: Path) -> QgsPrintLayout:
    document = QDomDocument()
    document.setContent(template.read_text(encoding="utf-8"))
    layout = QgsPrintLayout(project)
    _items, ok = layout.loadFromTemplate(document, QgsReadWriteContext())
    if not ok or layout.pageCollection().pageCount() == 0:
        raise ValueError("The theme's page layout can't be read.")
    make_safe(layout)
    context = layout.renderContext()
    context.setDpi(DPI)
    context.setTextRenderFormat(_real_text())  # so the PDF can be searched and read aloud
    return layout


def _legend_parts() -> tuple:
    """Title, group, layer name and class label. QGIS 4 moved the names."""
    from qgis.core import QgsLegendStyle

    kinds = getattr(Qgis, "LegendComponent", None) or getattr(
        QgsLegendStyle, "Style", QgsLegendStyle)
    return (kinds.Title, kinds.Group, kinds.Subgroup, kinds.SymbolLabel)


def _real_text():
    formats = getattr(Qgis, "TextRenderFormat", None)
    if formats is not None:
        return formats.AlwaysText
    return QgsRenderContext.TextFormatAlwaysText


def _place(item, x: float, y: float, width: float, height: float) -> None:
    item.attemptMove(QgsLayoutPoint(x, y, mm()))
    item.attemptResize(QgsLayoutSize(width, height, mm()))


class ReportJob(QObject):
    """Draw the report a page at a time, so QGIS stays responsive and Cancel works."""

    progress = pyqtSignal(str, int, int)
    finished = pyqtSignal(object)  # ExportResult
    failed = pyqtSignal(str)

    def __init__(self, story, path: str, project=None, library=None, parent=None):
        super().__init__(parent)
        self.story = story
        self.path = Path(path)
        self.project = project or QgsProject.instance()
        self.library = library or ThemeLibrary()
        self.cancelled = False
        self.pages = []
        self.done = 0
        self.writer = self.painter = None
        self.temporary = ""

    def start(self) -> None:
        self.refusals = consent.for_project(self.project)
        problems = self.story.problems() + consent.problems(self.story, self.refusals)
        if problems:
            self.failed.emit("\n".join(problems))
            return
        self.theme, self.data, _overrides = story_format.story_theme(self.story, self.library)
        source = self.theme
        if not (self.data.get("print") or {}).get("qpt"):
            source = self.library.default()
        self.template = source.path(source.data["print"]["qpt"])
        fonts.load(source)
        fonts.load(self.theme)
        self.pages = pages_for(self.story)
        QTimer.singleShot(0, self._step)

    def cancel(self) -> None:
        self.cancelled = True

    def _step(self) -> None:
        if self.cancelled:
            self._stop("The export was cancelled.")
            return
        if self.done >= len(self.pages):
            self._finish()
            return
        self.progress.emit("Laying out the pages", self.done, len(self.pages))
        try:
            self._draw(self.pages[self.done])
        except (OSError, ValueError, RuntimeError) as exc:
            log.error(f"The PDF report failed: {exc!r}")
            self._stop(f"Couldn't write the report. {exc}")
            return
        self.done += 1
        QTimer.singleShot(0, self._step)

    # One page ------------------------------------------------------------

    def _draw(self, page: Page) -> None:
        layout = load_layout(self.project, self.template)
        if page.view is not None:
            self._map_page(layout, page)
        else:
            self._text_page(layout, page)
        # Text that doesn't fit goes on a page of its own, straight after this one.
        text_item = layout.itemById("chapter_text")
        shown, rest = page.text, ""
        if text_item is not None:
            shown, rest = self._fit(text_item, page.text)
        if rest and (shown or page.view is not None):
            title = page.title if page.continued else tr("{} (continued)").format(page.title)
            following = Page(title, rest, continued=True)
            self.pages.insert(self.done + 1, following)
        elif rest:
            shown = rest  # one word too tall for a page: show what there is
        values = {
            "title": self.story.intro.title,
            "subtitle": self.story.intro.subtitle,
            "chapter_title": page.title,
            "chapter_text": shown,
            "footer": self._footer(),
        }
        for name in VARIABLES:
            QgsExpressionContextUtils.setLayoutVariable(layout, f"danaus_{name}", values[name])
        layout.refresh()
        self._paint(layout)

    def _footer(self) -> str:
        intro = self.story.intro
        parts = [intro.author, intro.date or date.today().isoformat()]
        if self.story.licence:
            parts.append(self.story.licence)
        if self.story.show_footer:
            parts.append(tr("Made with {name}").format(name=PRODUCT_NAME))
        parts.append(tr("Page {}").format(self.done + 1))
        return " · ".join(p for p in parts if p)

    def _fit(self, item, text: str) -> tuple:
        size = item.sizeWithUnits()
        margin = max(item.marginX(), item.marginY(), 0)
        style = item.textFormat()
        width, height = size.width() - 2 * margin, size.height() - 2 * margin
        return split_text(text, lambda part: text_height(
            part, style.font(), style.size(), width) <= height)

    def _map_page(self, layout, page: Page) -> None:
        view = page.view
        map_item = layout.itemById("map")
        if isinstance(map_item, QgsLayoutItemMap):
            map_item.setCrs(QgsCoordinateReferenceSystem(view.crs))
            if page.map_theme and self.project.mapThemeCollection().hasMapTheme(page.map_theme):
                map_item.setFollowVisibilityPreset(True)
                map_item.setFollowVisibilityPresetName(page.map_theme)
            else:
                map_item.setKeepLayerSet(True)
                map_item.setLayers(
                    render.settings_for(view, self.project, page.map_theme).layers())
            map_item.setMapRotation(view.rotation)
            map_item.zoomToExtent(QgsRectangle(view.xmin, view.ymin, view.xmax, view.ymax))
        scale = layout.itemById("scalebar")
        if isinstance(scale, QgsLayoutItemScaleBar):
            size = scale.textFormat()
            scale.applyDefaultSize()
            scale.setTextFormat(size)
            scale.update()
        self._legend(layout, page, map_item)

    def _legend(self, layout, page: Page, map_item) -> None:
        legend = layout.itemById("legend")
        if not isinstance(legend, QgsLayoutItemLegend):
            return
        text_item = layout.itemById("chapter_text")
        if not page.legend:
            layout.removeLayoutItem(legend)
            self._stretch(text_item, LEGEND_BOTTOM)
            return
        legend.setAutoUpdateModel(False)
        root = legend.model().rootGroup()
        root.clear()
        if isinstance(map_item, QgsLayoutItemMap):
            legend.setLinkedMap(map_item)
        for layer in render.settings_for(page.view, self.project, page.map_theme).layers():
            root.addLayer(layer)
        for size in LEGEND_SIZES:
            self._legend_text(legend, text_item, size)
            box = QgsLegendRenderer(legend.model(), legend.legendSettings()).minimumSize()
            if box.height() <= LEGEND_MAX:
                break
        x = legend.positionWithUnits().x()
        top = LEGEND_BOTTOM - min(box.height(), LEGEND_MAX)
        legend.attemptMove(QgsLayoutPoint(x, top, mm()))
        legend.attemptResize(QgsLayoutSize(box.width(), box.height(), mm()))
        self._stretch(text_item, top - 3)

    @staticmethod
    def _legend_text(legend, text_item, size: float) -> None:
        """The legend in the report's own font, at this size in points."""
        kinds = _legend_parts()
        for kind in kinds:
            style = legend.style(kind)
            text = text_item.textFormat() if text_item is not None else style.textFormat()
            text.setSize(size)
            if kind != kinds[-1]:  # layer names stand out from their classes
                font = text.font()
                font.setBold(True)
                text.setFont(font)
            style.setTextFormat(text)
            legend.setStyle(kind, style)

    @staticmethod
    def _stretch(item, bottom: float) -> None:
        """Let the chapter's text reach down to here."""
        if item is not None:
            spot, size = item.positionWithUnits(), item.sizeWithUnits()
            item.attemptResize(QgsLayoutSize(size.width(), max(20.0, bottom - spot.y()), mm()))

    def _text_page(self, layout, page: Page) -> None:
        """Words, or a photo, across the page the map would have filled."""
        for name in MAP_ITEMS:
            item = layout.itemById(name)
            if item is not None:
                layout.removeLayoutItem(item)
        paper = layout.pageCollection().page(0).pageSize()
        title, text = layout.itemById("chapter_title"), layout.itemById("chapter_text")
        wide = min(170.0, paper.width() - 20)  # lines longer than this are hard to follow
        if title is not None:
            _place(title, 10, 32, paper.width() - 20, 10)
        if text is not None:
            _place(text, 10, 44, wide, LEGEND_BOTTOM - 44)
        if page.picture:
            self.refusals.check(page.picture)
            picture = QgsLayoutItemPicture(layout)
            modes = getattr(QgsLayoutItemPicture, "ResizeMode", QgsLayoutItemPicture)
            picture.setResizeMode(modes.Zoom)
            picture.setPicturePath(os.path.abspath(page.picture))
            layout.addLayoutItem(picture)
            _place(picture, 10, 44, paper.width() - 20, 132)
            if text is not None:
                _place(text, 10, 179, paper.width() - 20, 14)
                page.text = page.caption

    # The file ------------------------------------------------------------

    def _paint(self, layout) -> None:
        paper = layout.pageCollection().page(0).pageSize()
        if self.writer is None:
            handle, self.temporary = tempfile.mkstemp(prefix="danaus-", suffix=".pdf")
            os.close(handle)
            self.writer = QPdfWriter(self.temporary)
            self.writer.setResolution(DPI)
            self.writer.setTitle(self.story.intro.title)
            self.writer.setCreator(PRODUCT_NAME)
            self._page_size(paper)
            self.painter = QPainter(self.writer)
            if not self.painter.isActive():
                raise OSError("The file can't be written.")
        else:
            self._page_size(paper)
            self.writer.newPage()
        QgsLayoutExporter(layout).renderPage(self.painter, 0)

    def _page_size(self, paper) -> None:
        units = getattr(QPageSize, "Unit", QPageSize)
        self.writer.setPageSize(QPageSize(QSizeF(paper.width(), paper.height()),
                                          units.Millimeter))
        self.writer.setPageMargins(QMarginsF(0, 0, 0, 0))

    def _close(self) -> None:
        if self.painter is not None:
            self.painter.end()
        self.painter = self.writer = None

    def _stop(self, message: str) -> None:
        self._close()
        if self.temporary:
            Path(self.temporary).unlink(missing_ok=True)
        self.failed.emit(message)

    def _finish(self) -> None:
        """Move the finished file into place, so a half-made report never replaces a good one."""
        import shutil

        self._close()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(self.temporary, self.path)
        except OSError as exc:
            self._stop(f"Couldn't write the report. {exc}")
            return
        self.finished.emit(ExportResult(str(self.path), self.path.stat().st_size))
