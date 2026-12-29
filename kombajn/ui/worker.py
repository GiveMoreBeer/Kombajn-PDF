"""Rysowanie stron w tle i długie operacje."""
from __future__ import annotations

import itertools
import queue

from PySide6.QtCore import QEventLoop, QObject, Qt, QThread, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QProgressBar, QVBoxLayout


def to_image(arr) -> QImage:
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, arr.strides[0], QImage.Format.Format_RGB32).copy()


class RenderWorker(QThread):
    """Jeden wątek, bo PDFium nie jest wielowątkowy. Mniejszy priorytet = wcześniej."""
    done = Signal(object, object)  # klucz, QImage

    def __init__(self, parent=None):
        super().__init__(parent)
        self._queue: queue.PriorityQueue = queue.PriorityQueue()
        self._count = itertools.count()
        self._wanted: set = set()

    def request(self, key, renderer, page: int, scale: float, priority=1) -> None:
        if key in self._wanted:
            return
        self._wanted.add(key)
        # nowsze żądania najpierw: użytkownik zdążył już przewinąć dalej
        self._queue.put((priority, -next(self._count), key, renderer, page, scale))

    def cancel(self, owner) -> None:
        """Klucze to krotki (właściciel, ...)."""
        self._wanted = {k for k in self._wanted if k[0] is not owner}

    def run(self) -> None:
        while True:
            _, _, key, renderer, page, scale = self._queue.get()
            if key is None:
                return
            if key not in self._wanted:
                continue
            try:
                image = to_image(renderer.bitmap(page, scale))
            except Exception:  # dokument zamknięty w międzyczasie albo uszkodzona strona
                image = None
            self._wanted.discard(key)
            if image is not None:
                self.done.emit(key, image)

    def stop(self) -> None:
        self._queue.put((-1, 0, None, None, 0, 0))
        self.wait(5000)


class _Task(QThread):
    progress = Signal(int, int)

    def __init__(self, fn, wants_progress):
        super().__init__()
        self.fn, self.wants, self.result, self.error = fn, wants_progress, None, None

    def run(self):
        try:
            self.result = self.fn(self.progress.emit) if self.wants else self.fn()
        except BaseException as e:
            self.error = e


def run_busy(parent, text: str, fn, progress=False):
    """Wykonuje fn w tle. Okno czekania pojawia się dopiero po 400 ms."""
    task = _Task(fn, progress)
    loop = QEventLoop()
    task.finished.connect(loop.quit)
    dlg = QDialog(parent, Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint)
    dlg.setWindowTitle("Kombajn PDF")
    dlg.setModal(True)
    dlg.reject = lambda: None  # Esc nie przerywa zapisu w połowie
    box = QVBoxLayout(dlg)
    box.setContentsMargins(24, 20, 24, 22)
    box.addWidget(QLabel(text))
    bar = QProgressBar()
    bar.setMinimumWidth(320)
    bar.setRange(0, 0)
    bar.setTextVisible(False)
    box.addWidget(bar)
    task.progress.connect(lambda a, b: (bar.setRange(0, b), bar.setValue(a)))
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        task.start()
        if not task.wait(400):
            dlg.show()
            if task.isRunning():
                loop.exec()
        task.wait()
    finally:
        QApplication.restoreOverrideCursor()
        dlg.done(0)
        dlg.deleteLater()
    if task.error is not None:
        raise task.error
    return task.result
