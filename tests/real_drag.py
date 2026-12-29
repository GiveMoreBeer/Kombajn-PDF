"""Przeciąga miniaturę strony prawdziwą myszą systemu Windows i wywołuje przy tym błąd."""
import ctypes
import sys
import threading
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
from PySide6.QtCore import QPoint, QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from conftest import make_pdf  # noqa: E402
from kombajn.ui import faults, main, theme  # noqa: E402

how, folder = sys.argv[1], Path(sys.argv[2])
user = ctypes.windll.user32
say = lambda *a: print(*a, flush=True)
QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(folder))
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(theme.STYLE)
faults.install()
if how == "stary":
    def old(kind, value, tb):
        say("błąd", value)
        QMessageBox.warning(None, "Kombajn PDF", str(value))
    sys.excepthook = old
errors = []


class Window(main.MainWindow):
    def dragEnterEvent(self, e):
        errors.append(1)
        say("wejście w okno podczas przeciągania")
        raise ValueError("błąd na próbę")


w = Window()
w.resize(1100, 700)
w.move(20, 20)
w.show()
w.raise_()
w.activateWindow()
(folder / "a.pdf").write_bytes(make_pdf(3))
s = w.open_file(folder / "a.pdf")


def native(widget, pos):
    p = widget.mapToGlobal(pos)
    r = widget.devicePixelRatioF()
    return int(p.x() * r), int(p.y() * r)


def click(x, y):
    user.SetCursorPos(x, y)
    time.sleep(0.2)
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.1)
    user.mouse_event(4, 0, 0, 0, 0)


def go():
    a = native(s.thumbs.viewport(), s.thumbs.visualItemRect(s.thumbs.item(0)).center())
    b = native(w.finder, QPoint(-80, 10))

    def mouse():
        user.SetCursorPos(*a)
        time.sleep(0.3)
        user.mouse_event(2, 0, 0, 0, 0)
        for k in range(1, 31):
            user.SetCursorPos(a[0] + (b[0] - a[0]) * k // 30, a[1] + (b[1] - a[1]) * k // 30)
            time.sleep(0.04)
        user.mouse_event(4, 0, 0, 0, 0)
        time.sleep(1.5)
        say("mysz puszczona, błędów:", len(errors))
    threading.Thread(target=mouse, daemon=True).start()


def find_box():
    boxes = [x for x in app.topLevelWidgets() if isinstance(x, QMessageBox) and x.isVisible()]
    if not boxes:
        return QTimer.singleShot(100, find_box) if time.time() < stop else (say("BRAK KOMUNIKATU"), app.exit(1))
    ok = boxes[0].button(QMessageBox.StandardButton.Ok)
    say("komunikat widoczny")
    at = native(ok, ok.rect().center())
    threading.Thread(target=lambda: (time.sleep(2.5), click(*at)), daemon=True).start()
    QTimer.singleShot(4500, lambda: closed(boxes[0]))


def closed(b):
    try:
        still = b.isVisible()
    except RuntimeError:
        still = False
    say("KOMUNIKAT NIE DAŁ SIĘ ZAMKNĄĆ" if still else "komunikat zamknięty kliknięciem")
    if not still and errors:
        say("KONIEC OK")
    import os
    os._exit(0)


stop = time.time() + 15
QTimer.singleShot(1200, go)
QTimer.singleShot(1500, find_box)
app.exec()
