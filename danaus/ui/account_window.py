# SPDX-License-Identifier: GPL-2.0-or-later
"""The part shared by every window that needs an AFINA account: signing in, talking to the
server in the background, and one calm message when something needs a plan."""

from __future__ import annotations

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..account import api
from ..account.task import ApiTask, qgis_transport
from ..core import secrets, tasks
from ..core.settings import Settings
from .brand import tr
from .labels import plain
from .upgrade_dialog import UpgradeDialog

NOT_OPEN, SIGN_IN = range(2)  # a subclass's own pages follow


class AccountWindow(QDialog):
    TITLE = ""
    CLOSED_TITLE = "AFINA accounts aren't open yet"
    CLOSED = "This needs an AFINA account, and accounts aren't open yet."

    def __init__(self, parent=None, settings=None, transport=None):
        super().__init__(parent)
        self.settings = settings or Settings()
        self.api = api.Api(self.settings.afina_api_url,
                           transport or qgis_transport(self.settings.timeout_s))
        self.task = None

    # For subclasses ----------------------------------------------------------------------

    def home(self) -> None:
        """Show the first page for someone who is signed in."""
        raise NotImplementedError

    def label_for(self, name: str) -> str:
        """The words on screen for a field the server names in an error."""
        return ""

    def before_sign_out(self) -> None:
        """Keep anything that would be lost."""

    # Building ------------------------------------------------------------------------------

    def open_window(self, *pages) -> None:
        """Lay the window out and start. pages are functions that build a subclass's pages."""
        self.setWindowTitle(tr(self.TITLE))
        layout = QVBoxLayout(self)
        self.pages = QStackedWidget()
        for build in (self._not_open_page, self._sign_in_page, *pages):
            self.pages.addWidget(build())
        layout.addWidget(self.pages, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = plain()
        self.status.setAccessibleName(tr("Status"))
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.sign_out_button = self._button(tr("Sign out"), self.sign_out)
        row.addWidget(self.sign_out_button)
        row.addStretch(1)
        self.close_button = self._button(tr("Close"), self.reject)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self._start()

    def _button(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _=False: slot())
        return button

    def _start(self) -> None:
        if not self.api.is_set_up:
            self._go(NOT_OPEN)
            return
        try:
            self.api.token = secrets.read(secrets.ACCOUNT, self.settings)
        except secrets.SecretStoreError as exc:
            self.status.setText(tr(str(exc)))
        if self.api.token:
            self.home()
        else:
            self._go(SIGN_IN)

    def _go(self, page: int) -> None:
        self.pages.setCurrentIndex(page)
        self.sign_out_button.setVisible(bool(self.api.token))

    # Talking to the server -----------------------------------------------------------------

    def _call(self, call, on_reply, on_error=None, busy: str = "") -> None:
        if self.task is not None:
            return
        self._busy(busy or tr("Talking to AFINA…"))
        task = ApiTask(self.api, call)

        def finish(handle, value):
            if self.task is not task:
                return  # the window moved on
            self.task = None
            self._idle()
            handle(value)

        task.succeeded.connect(lambda reply: finish(on_reply, reply))
        task.failed.connect(lambda error: finish(on_error or self._failed, error))
        task.progressChanged.connect(self._progress)
        self.task = task
        tasks.start(task)

    def _busy(self, text: str) -> None:
        self.status.setText(text)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.pages.setEnabled(False)
        self.sign_out_button.setEnabled(False)

    def _idle(self) -> None:
        self.status.clear()
        self.progress.hide()
        self.pages.setEnabled(True)
        self.sign_out_button.setEnabled(True)

    def _failed(self, error) -> None:
        if error.kind == api.SIGNED_OUT and self.api.token:
            self._forget_token()
            self._go(SIGN_IN)
        if error.kind == api.PLAN:
            self.status.clear()
            self.offer_plan(error)
            return
        self.status.setText(self._words(error))

    def _progress(self, percent: float) -> None:
        """Requests that send little have no progress to show, so the bar just moves."""
        if self.task is not None and 0 < percent < 100:
            self.progress.setRange(0, 100)
            self.progress.setValue(round(percent))
        else:
            self.progress.setRange(0, 0)

    def offer_plan(self, error, instead: str = "") -> bool:
        """The server says this needs a plan. True if the user takes the free way instead."""
        dialog = UpgradeDialog(error, self.api.pricing_url, self, instead)
        dialog.exec()
        dialog.deleteLater()
        return dialog.use_instead

    def open_link(self, to: str, **about) -> None:
        """A page on the AFINA website that the server makes for this account."""
        self._call(api.link(to, **about), lambda reply: self.open_reply(
            reply, tr("It's open in your browser.")))

    def open_reply(self, reply: dict, said: str) -> None:
        url = str(reply.get("url") or "")
        if not api.is_safe_address(url):
            self._failed(api.ApiError(api.UNEXPECTED))
            return
        QDesktopServices.openUrl(QUrl(url))
        self.status.setText(said)

    def _words(self, error) -> str:
        lines = [str(error) if error.from_server else tr(str(error))]
        for name, message in error.fields:
            label = self.label_for(name)
            lines.append(f"{label or name}: {message}")
        return "\n".join(lines)

    # Signing in ------------------------------------------------------------------------------

    def _not_open_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(plain(tr(self.CLOSED_TITLE), bold=True))
        column.addWidget(plain(tr(self.CLOSED)))
        column.addWidget(plain(tr(
            "Everything else works without one: you can build, check and export stories now."),
            muted=True))
        column.addStretch(1)
        return page

    def _sign_in_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(plain(tr("Sign in to your AFINA account"), bold=True))
        column.addWidget(plain(tr("We'll email you a code to use once. There is no password.")))
        form = QFormLayout()
        self.email = QLineEdit()
        self.email.setPlaceholderText("name@example.org")
        self.email.returnPressed.connect(self.ask_code)
        form.addRow(tr("Email"), self.email)
        self.code_button = self._button(tr("Email me a code"), self.ask_code)
        form.addRow("", self.code_button)
        self.code = QLineEdit()
        self.code.setMaxLength(12)
        self.code.setEnabled(False)
        self.code.returnPressed.connect(self.sign_in)
        form.addRow(tr("Code"), self.code)
        self.sign_in_button = self._button(tr("Sign in"), self.sign_in)
        self.sign_in_button.setEnabled(False)
        form.addRow("", self.sign_in_button)
        column.addLayout(form)
        column.addWidget(plain(tr(
            "Your sign-in is kept in the QGIS Authentication Manager, never in the project. QGIS "
            "may ask for its master password."), muted=True))
        column.addStretch(1)
        return page

    def ask_code(self) -> None:
        email = self.email.text().strip()
        if "@" not in email[1:-1]:
            self.status.setText(tr("Type your email address."))
            return

        def sent(_reply):
            self.code.setEnabled(True)
            self.sign_in_button.setEnabled(True)
            self.code.setFocus()
            self.status.setText(tr("Check your email for the code. It works for 10 minutes."))

        self._call(api.request_code(email), sent)

    def sign_in(self) -> None:
        code = self.code.text().replace(" ", "")
        if not code:
            self.status.setText(tr("Type the code from the email."))
            return

        def done(reply):
            token = reply.get("token")
            if not isinstance(token, str) or not token.strip():
                self._failed(api.ApiError(api.UNEXPECTED))
                return
            try:
                secrets.store(secrets.ACCOUNT, token, self.settings)
            except secrets.SecretStoreError as exc:
                self.status.setText(tr(str(exc)))
                return
            self.api.token = token.strip()
            self.code.clear()
            self.sign_out_button.show()
            self.home()

        self._call(api.exchange_code(self.email.text().strip(), code), done)

    def _forget_token(self) -> None:
        self.api.token = None  # signed out
        self.code.clear()
        try:
            secrets.remove(secrets.ACCOUNT, self.settings)
        except secrets.SecretStoreError as exc:
            self.status.setText(tr(str(exc)))

    def sign_out(self) -> None:
        """End the token on the server, and forget it here even if the server can't be reached."""
        self.before_sign_out()

        def done(_result):
            self._forget_token()
            self._go(SIGN_IN)
            self.status.setText(tr("You're signed out."))

        self._call(api.sign_out(), done, done)

    # Closing -------------------------------------------------------------------------------

    def done(self, result) -> None:
        task, self.task = self.task, None
        if task is not None:
            task.cancel()
        super().done(result)
