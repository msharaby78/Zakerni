"""Single-instance enforcement with a Windows mutex and a portable lock fallback."""

import logging
from pathlib import Path
import tempfile

from PySide6.QtCore import QObject, QLockFile, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

try:
    import win32api
    import win32event
    import winerror
except ImportError:  # Enables CI/tests and a safe fallback on non-Windows platforms.
    win32api = win32event = winerror = None

logger = logging.getLogger("zakerni.instance")


class SingleInstanceGuard(QObject):
    """Ensure one copy runs and notify it when a duplicate launch occurs."""

    activation_requested = Signal()

    def __init__(self, app_id: str = "Zakerni_SingleInstance_v1", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.app_id = app_id
        self._mutex = None
        self._file_lock: QLockFile | None = None
        self._server: QLocalServer | None = None
        self.is_primary = False

    def acquire_or_notify(self) -> bool:
        """Return True for the primary instance, otherwise notify it and return False."""
        if win32event is not None and win32api is not None and winerror is not None:
            return self._acquire_windows_mutex()
        return self._acquire_portable_lock()

    def _acquire_windows_mutex(self) -> bool:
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

    def _acquire_portable_lock(self) -> bool:
        lock_path = Path(tempfile.gettempdir()) / f"{self.app_id}.lock"
        self._file_lock = QLockFile(str(lock_path))
        self._file_lock.setStaleLockTime(0)
        if not self._file_lock.tryLock(0):
            self._notify_existing()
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
        if self._mutex is not None and win32api is not None:
            try:
                win32api.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None
        if self._file_lock is not None:
            if self._file_lock.isLocked():
                self._file_lock.unlock()
            self._file_lock = None
