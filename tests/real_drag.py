"""Przeciąga miniaturę strony prawdziwą myszą systemu Windows i wywołuje przy tym błąd."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
from PySide6.QtCore import QPoint, QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from conftest import make_pdf  # noqa: E402
from kombajn.ui import faults, main, theme  # noqa: E402

how, folder = sys.argv[1], Path(sys.argv[2])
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


MOUSE = """
import ctypes, sys, time
u = ctypes.windll.user32
x1, y1, x2, y2 = map(int, sys.argv[1:])
time.sleep(1)
u.SetCursorPos(x1, y1)
time.sleep(.3)
u.mouse_event(2, 0, 0, 0, 0)
n = 30 if (x1, y1) != (x2, y2) else 1
for k in range(1, n + 1):
    u.SetCursorPos(x1 + (x2 - x1) * k // n, y1 + (y2 - y1) * k // n)
    time.sleep(.04)
time.sleep(.5)
u.mouse_event(4, 0, 0, 0, 0)
"""


def mouse(a, b):  # osobny proces, żeby zawieszony program nie zatrzymał myszy
    subprocess.Popen([sys.executable, "-c", MOUSE, *map(str, (*a, *b))])


def go():
    mouse(native(s.thumbs.viewport(), s.thumbs.visualItemRect(s.thumbs.item(0)).center()), native(w.finder, QPoint(-80, 10)))


seen = []


def look():
    boxes = [x for x in app.topLevelWidgets() if isinstance(x, QMessageBox) and x.isVisible()]
    if boxes and not seen:
        say("komunikat widoczny")
        seen.append(time.time())
        ok = boxes[0].button(QMessageBox.StandardButton.Ok)
        at = native(ok, ok.rect().center())
        mouse(at, at)
    elif seen and not boxes:
        say("komunikat zamknięty kliknięciem")
        say("KONIEC OK" if s.save() or not s.doc.modified else "NIE MOŻNA ZAPISAĆ")
        os._exit(0)
    elif seen and time.time() > seen[0] + 8:
        say("KOMUNIKAT NIE DAŁ SIĘ ZAMKNĄĆ")
        os._exit(1)


timer = QTimer(interval=100)
timer.timeout.connect(look)
timer.start()
QTimer.singleShot(1200, go)
app.exec()
