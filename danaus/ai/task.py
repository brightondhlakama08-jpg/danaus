# SPDX-License-Identifier: GPL-2.0-or-later
"""Background tasks for the assistant. QGIS keeps running while they work."""

from __future__ import annotations

from qgis.core import QgsBlockingNetworkRequest, QgsFeedback, QgsTask
from qgis.PyQt.QtCore import QByteArray, QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkRequest

from ..core import log
from . import client, context


def qgis_transport(timeout_s: int):
    """A transport built on QGIS networking, so proxy settings apply."""

    def transport(url, headers, body, feedback):
        request = QNetworkRequest(QUrl(url))
        for name, value in headers.items():
            request.setRawHeader(name.encode("ascii"), value.encode("utf-8"))
        if hasattr(request, "setTransferTimeout"):
            request.setTransferTimeout(timeout_s * 1000)
        blocking = QgsBlockingNetworkRequest()
        code = blocking.post(request, QByteArray(body), True, feedback)
        reply = blocking.reply()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if code == QgsBlockingNetworkRequest.ErrorCode.TimeoutError:
            raise client.AiError(client.TIMEOUT)
        if not status:
            if "timed out" in blocking.errorMessage().lower():
                raise client.AiError(client.TIMEOUT)
            return 0, {}, b""
        reply_headers = {
            bytes(name).decode("latin-1").lower(): bytes(reply.rawHeader(name)).decode("latin-1")
            for name in reply.rawHeaderList()
        }
        return int(status), reply_headers, bytes(reply.content())

    return transport


class AiTask(QgsTask):
    """Prepare the context if needed, then send one request.

    Connect to finished_ok and failed. Both fire on the main thread.
    """

    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str, str)  # kind, message

    def __init__(self, description, make_request, key, transport):
        super().__init__(description, QgsTask.Flag.CanCancel)
        self.make_request = make_request  # called inside the task, returns a client.Request
        self.key = key
        self.transport = transport
        self.feedback = QgsFeedback()
        self.result_data = None
        self.error = None

    def run(self):
        try:
            request = self.make_request(self.feedback)
            self.result_data = client.send(request, self.key, self.transport, self.feedback)
            return True
        except client.AiError as exc:
            self.error = exc
            return False
        except Exception as exc:  # noqa: BLE001 (a task must never crash QGIS)
            log.error(f"AI task failed: {exc!r}")
            self.error = client.AiError(client.BUSY, str(exc))
            return False

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def finished(self, ok):
        if ok:
            self.finished_ok.emit(self.result_data)
            return
        error = self.error or client.AiError(client.CANCELLED)
        self.failed.emit(error.kind, str(error))


class ContextTask(QgsTask):
    """Compute the context for the preview without blocking QGIS."""

    ready = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, snapshot, privacy):
        super().__init__("Reading project data", QgsTask.Flag.CanCancel)
        self.snapshot = snapshot
        self.privacy = privacy
        self.feedback = QgsFeedback()
        self.text = ""
        self.error = ""

    def run(self):
        try:
            self.text = context.render(context.compute(self.snapshot, self.privacy, self.feedback))
            return not self.feedback.isCanceled()
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            log.error(f"Context task failed: {exc!r}")
            return False

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def finished(self, ok):
        if ok:
            self.ready.emit(self.text)
        else:
            self.failed.emit(self.error)
