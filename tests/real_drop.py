"""Upuszcza kolejne pliki z innego programu w różnych miejscach okna, prawdziwą myszą systemu Windows."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
from PySide6.QtCore import QMimeData, QSettings, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDrag  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

say = lambda *a: print(*a, flush=True)

if sys.argv[1] == "zrodlo":  # osobny program, z którego przeciągamy plik
    class Source(QLabel):
        def mouseMoveEvent(self, e):
            m = QMimeData()
            m.setUrls([QUrl.fromLocalFile(sys.argv[2])])
            d = QDrag(self)
            d.setMimeData(m)
            d.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
            os._exit(0)
    app = QApplication([])
    x = Source("PLIK", None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    x.setGeometry(0, 0, 60, 18)
    x.show()
    QTimer.singleShot(300, lambda: Path(sys.argv[2] + ".gotowe").touch())
    QTimer.singleShot(20000, lambda: os._exit(1))
    app.exec()

MOUSE = """
import ctypes, sys, time
u = ctypes.windll.user32
x1, y1, x2, y2 = map(int, sys.argv[1:])
time.sleep(1.5)
u.SetCursorPos(x1, y1)
time.sleep(.3)
u.mouse_event(2, 0, 0, 0, 0)
for k in range(1, 26):
    u.SetCursorPos(x1 + (x2 - x1) * k // 25, y1 + (y2 - y1) * k // 25)
    time.sleep(.04)
time.sleep(.4)
u.mouse_event(4, 0, 0, 0, 0)
"""
from conftest import make_pdf  # noqa: E402
from kombajn.ui import faults, main, theme  # noqa: E402

folder = Path(sys.argv[2])
QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(folder / "cfg"))
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(theme.STYLE)
faults.install()
w = main.MainWindow()
w.resize(1050, 640)
w.move(10, 40)
w.show()
w.raise_()
w.activateWindow()
s = lambda: w.active
PLACES = [("puste pole", lambda: w.start.drop), ("strona dokumentu", lambda: s().view.viewport()),
          ("miniatury", lambda: s().thumbs.viewport()), ("pasek funkcji", lambda: w.rail), ("panel z prawej", lambda: s().panel),
          ("strona dokumentu drugi raz", lambda: s().view.viewport()), ("studnia", lambda: s().grid.viewport()), ("ekran dzielenia", lambda: w.split.board)]
bad, n = [], 0


def step():
    global n
    if n == len(PLACES):
        say("KONIEC OK" if not bad else f"NIE WCZYTANO: {bad}")
        os._exit(0)
    name, place = PLACES[n]
    if name != "puste pole":
        w.open_split() if name == "ekran dzielenia" else w.show_well() if name == "studnia" else w.show_view()
        for _ in range(20):
            app.processEvents()
    f = folder / f"Plik {n}.pdf"
    f.write_bytes(make_pdf(2))
    t = place()
    c = t.mapToGlobal(t.visibleRegion().boundingRect().center())
    r = t.devicePixelRatioF()
    subprocess.Popen([sys.executable, __file__, "zrodlo", str(f)])
    subprocess.Popen([sys.executable, "-c", f"import pathlib, time\nwhile not pathlib.Path({str(f) + '.gotowe'!r}).exists(): time.sleep(.1)\n" + MOUSE, "30", "9", str(int(c.x() * r)), str(int(c.y() * r))])
    until = time.time() + 20

    def check():
        global n
        ok = w.active is not None and (w.active.name == f.name or f.stem in w.active.doc.names.values()) and f.exists()
        if not ok and time.time() < until:
            return QTimer.singleShot(200, check)
        say(name, "wczytany" if ok else "NIE WCZYTANY")
        if not ok:
            bad.append(name)
        n += 1
        QTimer.singleShot(600, step)
    check()


QTimer.singleShot(800, step)
app.exec()
