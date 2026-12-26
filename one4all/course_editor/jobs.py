"""Run preview and export off the UI thread."""

from __future__ import annotations

from collections.abc import Callable

from one4all.qt import QObject, QThread, Signal


class BackgroundJob(QObject):
    """Call *work* on a worker thread and emit the result on the GUI thread."""

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, work: Callable[[], object], parent: QObject | None = None):
        super().__init__(parent)
        self._work = work
        self._thread = QThread(self)
        self._worker = _Worker(work)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._done)
        self._worker.failed.connect(self._fail)

    def start(self) -> None:
        self._thread.start()

    def wait(self, timeout_ms: int = 30_000) -> bool:
        return self._thread.wait(timeout_ms)

    def _done(self, result: object) -> None:
        self._thread.quit()
        self.finished.emit(result)

    def _fail(self, message: str) -> None:
        self._thread.quit()
        self.failed.emit(message)


class _Worker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, work: Callable[[], object]):
        super().__init__()
        self._work = work

    def run(self) -> None:
        try:
            self.finished.emit(self._work())
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            # Quit from the worker thread so a GUI thread blocked in wait()
            # does not have to process the finished signal first.
            QThread.currentThread().quit()
