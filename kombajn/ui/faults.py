"""Komunikat o nieoczekiwanym błędzie, który nigdy nie blokuje programu.

Podczas przeciągania system trzyma mysz dla siebie. Okno modalne otwarte w tym czasie nie dostaje kliknięć
i zatrzymuje cały program, dlatego komunikat czeka na koniec przeciągania i nie blokuje głównego okna.
"""
from __future__ import annotations

import sys
import time
import traceback
import weakref

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractItemView, QApplication, QMessageBox

_views: weakref.WeakSet = weakref.WeakSet()


def watch(view) -> None:
    """Zgłasza listę, z której można przeciągać. Nadpisanie startDrag zatrzymałoby na ten czas wątki Pythona."""
    _views.add(view)


def dragging() -> bool:
    return any(v.state() == QAbstractItemView.State.DraggingState for v in list(_views))


def after_drag(fn) -> None:
    """Wykonuje fn dopiero wtedy, gdy przeciąganie się skończy."""
    QTimer.singleShot(30 if dragging() else 0, lambda: after_drag(fn) if dragging() else fn())


class Reporter(QObject):
    caught = Signal(str)

    def __init__(self):
        super().__init__()
        self.box, self._last, self._closed = None, "", 0.0
        # zawsze przez kolejkę: błąd może przyjść z innego wątku albo ze środka obsługi myszy
        self.caught.connect(lambda text: after_drag(lambda: self._show(text)), Qt.ConnectionType.QueuedConnection)

    def _show(self, text: str) -> None:
        if self.box is not None or text == self._last and time.monotonic() - self._closed < 3:
            return  # powtarzający się błąd nie zasypuje ekranu oknami
        self._last = text
        parent = QApplication.activeModalWidget() or QApplication.activeWindow()
        b = self.box = QMessageBox(QMessageBox.Icon.Warning, "Kombajn PDF",
                                   "Wystąpił nieoczekiwany błąd. Możesz zamknąć ten komunikat i pracować dalej. "
                                   "Dla pewności zapisz pracę pod nową nazwą.", QMessageBox.StandardButton.Ok, parent)
        b.setInformativeText(text[-900:])
        b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        b.setModal(False)
        b.finished.connect(self._done)
        b.destroyed.connect(self._done)
        b.show()

    def _done(self) -> None:
        self.box, self._closed = None, time.monotonic()


reporter: Reporter | None = None


def excepthook(kind, value, tb) -> None:
    text = "".join(traceback.format_exception(kind, value, tb))
    if sys.stderr:
        sys.stderr.write(text)
    if reporter is not None and not issubclass(kind, KeyboardInterrupt):
        reporter.caught.emit(text)


def install() -> None:
    global reporter
    reporter = reporter or Reporter()
    sys.excepthook = excepthook
