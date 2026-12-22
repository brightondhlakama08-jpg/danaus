# SPDX-License-Identifier: GPL-2.0-or-later
"""Put the story online at an AFINA link, update it, or take it down.

Nothing is uploaded until Publish is pressed. The server says what the account may do, and is
asked before anything is built, so nobody waits for an upload that would be refused.
"""

from __future__ import annotations

import copy

from qgis.core import QgsProject
from qgis.PyQt.QtCore import QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..account import api, moments
from ..audio.encode import find_ffmpeg
from ..constants import PRODUCT_NAME
from ..export.hosted import HostedJob
from ..field import consent
from .account_window import AccountWindow
from .brand import tr
from .labels import plain, size_text

ONLINE = 2


class OnlineDialog(AccountWindow):
    TITLE = "Publish online"
    CLOSED_TITLE = "Free links aren't open yet"
    CLOSED = ("AFINA will host your story and give you a link to share. It needs an AFINA "
              "account, and accounts aren't open yet. You can save your story and put it on your "
              "own website today.")

    badgeChanged = pyqtSignal(bool)  # noqa: N815 (the server took the story with this choice)

    def __init__(self, story, parent=None, project=None, settings=None, transport=None,
                 map_mode="image", with_sound=True):
        super().__init__(parent, settings, transport)
        self.story = copy.deepcopy(story)
        self.project = project or QgsProject.instance()
        self.map_mode = map_mode
        self.with_sound = with_sound
        self.job = None
        self.online = {}  # the server's record of this story, or empty
        self.hosted = None  # kept so that a retry sends the same thing
        self.resize(520, 420)
        self.open_window(self._online_page)

    def home(self) -> None:
        self._go(ONLINE)
        self._show_online()
        self._call(api.story(self.story.id), self._found, self._not_found)

    def label_for(self, name: str) -> str:
        chapter = self.story.chapter(name)
        return chapter.title if chapter else ""

    # The page --------------------------------------------------------------------------------

    def _online_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        self.name = plain(self.story.intro.title, bold=True)
        column.addWidget(self.name)
        self.where = plain()
        column.addWidget(self.where)
        self.link_box = QWidget()
        links = QVBoxLayout(self.link_box)
        links.setContentsMargins(0, 0, 0, 0)
        self.address = QLineEdit()
        self.address.setReadOnly(True)
        self.address.setAccessibleName(tr("Link to your story"))
        links.addWidget(self.address)
        row = QHBoxLayout()
        self.copy_button = self._button(tr("Copy link"), self._copy)
        self.open_button = self._button(tr("Open it"), self._open)
        self.stats_button = self._button(tr("Reader statistics"), lambda: self.open_link(
            moments.STATISTICS, story=self.story.id))
        self.invite_button = self._button(tr("Invite an editor…"), lambda: self.open_link(
            moments.EDITOR, story=self.story.id))
        for button in (self.stats_button, self.invite_button):
            button.setToolTip(tr("Opens the AFINA website in your browser"))
        for button in (self.copy_button, self.open_button, self.stats_button, self.invite_button):
            row.addWidget(button)
        row.addStretch(1)
        links.addLayout(row)
        column.addWidget(self.link_box)

        self.badge = QCheckBox(
            tr("Show “Made with {name}” at the end").format(name=PRODUCT_NAME))
        self.badge.setChecked(self.story.show_footer)
        column.addWidget(self.badge)
        self.protect = QCheckBox(tr("Ask readers for a password"))
        column.addWidget(self.protect)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setAccessibleName(tr("Password for readers"))
        self.password.setMaxLength(100)
        self.password.setEnabled(False)
        self.protect.toggled.connect(self.password.setEnabled)
        column.addWidget(self.password)
        self.password_note = plain(tr(
            "Tell readers the password yourself. It isn't kept on this computer."), muted=True)
        column.addWidget(self.password_note)
        self.sends = plain(tr(
            "Publish sends the finished story: words, pictures, maps, sound and theme. Your "
            "private notes, unaccepted AI drafts and project file stay here."), muted=True)
        column.addWidget(self.sends)
        column.addStretch(1)
        row = QHBoxLayout()
        self.down_button = self._button(tr("Take it offline…"), self.take_down)
        row.addWidget(self.down_button)
        row.addStretch(1)
        self.publish_button = self._button(tr("Publish"), self.publish)
        self.publish_button.setDefault(True)
        row.addWidget(self.publish_button)
        column.addLayout(row)
        return page

    def _show_online(self) -> None:
        on = bool(self.online)
        self.link_box.setVisible(on)
        self.down_button.setVisible(on)
        self.publish_button.setText(tr("Update it") if on else tr("Publish"))
        if on:
            self.address.setText(self.online["url"])
            self.where.setText(tr("Online since {date}. Updating keeps the same link.").format(
                date=str(self.online.get("published_at") or "")[:10])
                if self.online.get("published_at") else tr("Online. Updating keeps the same link."))
        else:
            self.where.setText(tr("Not online yet. Anyone with the link will be able to read it."))
        has_password = bool(self.online.get("password_set"))
        self.password.setPlaceholderText(
            tr("Leave empty to keep the password it has") if has_password else
            tr("At least 6 characters"))

    def _found(self, reply: dict) -> None:
        self._record(reply)
        if self.online:
            self.badge.setChecked(bool(self.online.get("badge", True)))
            self.protect.setChecked(bool(self.online.get("password_set")))
        self._show_online()

    def _record(self, reply: dict) -> None:
        found = reply if reply.get("online") and api.is_safe_address(reply.get("url")) else {}
        self.online = found

    def _not_found(self, error) -> None:
        if error.kind == api.NOT_FOUND:
            self.online = {}
            self._show_online()
        else:
            self._failed(error)

    # Publishing --------------------------------------------------------------------------------

    def _password(self) -> dict | None:
        """What to do about the password, or None when it still needs typing."""
        if not self.protect.isChecked():
            return {"mode": "none"}
        text = self.password.text()
        if not text and self.online.get("password_set"):
            return {"mode": "keep"}
        return {"mode": "set", "value": text} if len(text) >= 6 else None

    def publish(self) -> None:
        if self.task is not None or self.job is not None:
            return
        problems = self.story.problems() + consent.problems(
            self.story, consent.for_project(self.project))
        if problems:
            self.status.setText("\n".join(tr(p) for p in problems))
            return
        password = self._password()
        if password is None:
            self.status.setText(tr("Type a password of at least 6 characters."))
            self.password.setFocus()
            return
        question = {
            "id": self.story.id, "badge": self.badge.isChecked(),
            "password": password["mode"] != "none", "theme": self.story.theme_id,
            "replaces_version": self.online.get("version"),
        }
        self._call(api.check_story(question), lambda reply: self._build(reply, password),
                   self._refused)

    def _refused(self, error) -> None:
        """The badge has a free way on. Dropping a password would let anyone read the story,
        so that is never offered: the user unticks it themselves."""
        if error.kind == api.PLAN and error.feature == moments.NO_BADGE:
            self.status.clear()
            if self.offer_plan(error, tr("Publish with the badge")):
                self.badge.setChecked(True)
                self.publish()
            return
        self._failed(error)

    def _build(self, limits: dict, password: dict) -> None:
        self.story.show_footer = self.badge.isChecked()
        job = HostedJob(self.story, self.project, self.map_mode, self.with_sound,
                        find_ffmpeg(self.settings.ffmpeg_path), self)
        self._busy(tr("Building your story on this computer…"))

        def end(then, value):
            if self.job is not job:
                return
            self.job = None
            self._idle()
            then(value)

        def built(_result):
            hosted = job.hosted
            limit = limits.get("max_bytes")
            if isinstance(limit, int) and hosted.bytes > limit:
                self.status.setText(tr(
                    "Your story is {size}, over the limit of {limit}. Leave out sound, use "
                    "pictures of your maps, or use smaller photos.").format(
                        size=size_text(hosted.bytes), limit=size_text(limit)))
                return
            hosted.payload.update(
                badge=self.badge.isChecked(), password=password,
                replaces_version=self.online.get("version"))
            self._send(hosted)

        job.progress.connect(lambda text, _done, _total: self.status.setText(tr(text)))
        job.finished.connect(lambda result: end(built, result))
        job.failed.connect(lambda text: end(self.status.setText, tr(text)))
        self.job = job
        job.start()

    def _send(self, hosted) -> None:
        self.hosted = hosted

        def done(reply):
            self.hosted = None
            self._record(reply)
            if not self.online:
                self._failed(api.ApiError(api.UNEXPECTED))
                return
            self.password.clear()
            self._show_online()
            self.badgeChanged.emit(hosted.payload["badge"])
            self.status.setText("\n".join(
                p for p in (tr("Your story is online. Copy the link to share it."),
                            tr(hosted.note)) if p))

        def failed(error):
            if error.kind in (api.OFFLINE, api.TIMEOUT, api.BUSY):
                self._failed(error)
                self._offer_retry(hosted)
                return
            self.hosted = None
            self._refused(error)

        self._call(api.publish(hosted.payload, hosted.key), done, failed,
                   tr("Uploading {}…").format(size_text(hosted.bytes)))

    def _offer_retry(self, hosted) -> None:
        """Send the same upload again: the key means it can never publish twice."""
        words = self.status.text()
        answer = QMessageBox.question(
            self, self.windowTitle(), f"{words}\n\n" + tr("Try again now?"))
        if answer == QMessageBox.StandardButton.Yes:
            self._send(hosted)
        else:
            self.hosted = None

    # Afterwards ----------------------------------------------------------------------------------

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.address.text())
        self.status.setText(tr("Link copied."))

    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl(self.address.text()))

    def take_down(self) -> None:
        answer = QMessageBox.question(
            self, tr("Take it offline"),
            tr("Take this story offline? The link stops working for everyone. Your story stays "
               "in this project, and you can publish it again."))
        if answer != QMessageBox.StandardButton.Yes:
            return

        def done(_reply):
            self.online = {}
            self.protect.setChecked(False)
            self._show_online()
            self.status.setText(tr("Your story is offline."))

        self._call(api.unpublish(self.story.id), done)

    def done(self, result) -> None:
        job, self.job = self.job, None
        if job is not None:
            job.cancel()
        super().done(result)
