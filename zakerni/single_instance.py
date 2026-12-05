"""Single-instance enforcement and activation signaling on Windows."""

import logging
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
import win32api
import win32event
import winerror

logger = logging.getLogger("zakerni.instance")


class SingleInstanceGuard(QObject):
    """Ensure only one copy of Zakerni runs and notify it on duplicate launch."""

    activation_requested = Signal()

    def __init__(self, app_id: str = "Zakerni_SingleInstance_v1", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.app_id = app_id
        self._mutex = None
        self._server: QLocalServer | None = None
        self.is_primary = False

    def acquire_or_notify(self) -> bool:
        """Return True if this process is the primary instance; False if another is already running."""
        mutex_name = f"Local\\{self.app_id}_Mutex"
        self._mutex = win32event.CreateMutex(None, False, mutex_name)
        last_err = win32api.GetLastError()
        if last_err == winerror.ERROR_ALREADY_EXISTS:
            self._notify_existing()
            self.release()
            self.is_primary = False
            return False

        self.is_primary = True
        self._start_server()
        return True

    def _start_server(self) -> None:
        QLocalServer.removeServer(self.app_id)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)
        if not self._server.listen(self.app_id):
            logger.warning("Failed to listen on QLocalServer %s: %s", self.app_id, self._server.errorString())

    def _on_connection(self) -> None:
        if not self._server:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock:
                sock.waitForReadyRead(200)
                sock.close()
                sock.deleteLater()
                self.activation_requested.emit()

    def _notify_existing(self) -> None:
        sock = QLocalSocket()
        sock.connectToServer(self.app_id)
        if sock.waitForConnected(500):
            sock.write(b"SHOW")
            sock.flush()
            sock.waitForBytesWritten(300)
            sock.disconnectFromServer()

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
        if self._mutex is not None:
            try:
                win32api.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None
