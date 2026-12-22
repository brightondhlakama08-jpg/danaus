# SPDX-License-Identifier: GPL-2.0-or-later
"""Send AFINA requests through QGIS networking, in the background."""

from __future__ import annotations

from qgis.core import QgsBlockingNetworkRequest, QgsFeedback, QgsTask
from qgis.PyQt.QtCore import QByteArray, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkRequest

from ..core import log
from .api import OFFLINE, TIMEOUT, UNEXPECTED, ApiError

SHOW_UPLOAD = 200_000  # bytes; smaller requests are over before a bar could move


def qgis_transport(timeout_s: int):
    """A transport that follows the proxy settings in QGIS."""

    def transport(method, url, headers, body, feedback):
        request = QNetworkRequest(QUrl(url))
        for name, value in headers.items():
            request.setRawHeader(name.encode("ascii"), value.encode("utf-8"))
        # Qt would copy the token to wherever a redirect points. QGIS follows without it.
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        if hasattr(request, "setTransferTimeout"):
            request.setTransferTimeout(timeout_s * 1000)
        blocking = QgsBlockingNetworkRequest()
        if feedback is not None and len(body) > SHOW_UPLOAD:
            blocking.uploadProgress.connect(
                lambda sent, total: total > 0 and feedback.setProgress(100 * sent / total))
        if method == "GET":
            code = blocking.get(request, True, feedback)
        else:
            code = blocking.post(request, QByteArray(body), True, feedback)
        reply = blocking.reply()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if code == QgsBlockingNetworkRequest.ErrorCode.TimeoutError or (
                not status and "timed out" in blocking.errorMessage().lower()):
            raise ApiError(TIMEOUT)
        if not status:
            return 0, {}, b""
        return int(status), {}, bytes(reply.content())

    return transport


class ApiTask(QgsTask):
    """Send one call. Both signals fire on the main thread."""

    succeeded = pyqtSignal(object)  # the reply, a dict
    failed = pyqtSignal(object)  # an ApiError

    def __init__(self, api, call):
        super().__init__("Talking to AFINA", QgsTask.Flag.CanCancel)
        self.api = api
        self.call = call
        self.feedback = QgsFeedback()
        self.feedback.progressChanged.connect(self.setProgress)
        self.reply = None
        self.error = None

    def run(self):
        try:
            self.reply = self.api.send(self.call, self.feedback)
            return True
        except ApiError as exc:
            self.error = exc
        except Exception as exc:  # noqa: BLE001 (a task must never crash QGIS)
            log.error(f"AFINA request failed: {exc!r}")
            self.error = ApiError(UNEXPECTED)
        return False

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def finished(self, ok):
        if ok:
            self.succeeded.emit(self.reply)
        else:
            self.failed.emit(self.error or ApiError(OFFLINE))
