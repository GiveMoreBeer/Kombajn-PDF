"""Pomocniczo: co dzieje się w programie przy przeciąganiu miniatury prawdziwą myszą."""
import os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parents[2])]
from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QApplication
os.environ["QT_QPA_PLATFORM"] = "windows"
from conftest import make_pdf
os.environ["QT_QPA_PLATFORM"] = "windows"
from kombajn.ui import faults, main, theme, thumbs
say = lambda *a: print(*a, flush=True)
app = QApplication([]); app.setStyle("Fusion"); app.setStyleSheet(theme.STYLE)
for name in ("dragEnterEvent", "dragLeaveEvent", "dropEvent"):
    def wrap(old=getattr(thumbs.ThumbList, name), name=name):
        def f(self, e):
            old(self, e)
            say(name, e.isAccepted(), getattr(e, "source", lambda: None)(), "strony", self.pages(), "stan", self.state())
        return f
    setattr(thumbs.ThumbList, name, wrap())
w = main.MainWindow(); w.resize(1050, 700); w.move(0, 0); w.show(); w.raise_(); w.activateWindow()
p = Path(tempfile.mkdtemp()) / "a.pdf"; p.write_bytes(make_pdf(4))
s = w.open_file(p)
s.thumbs.reordered.connect(lambda o: say("reordered", o))
MOUSE = """
import ctypes, sys, time
u = ctypes.windll.user32
x1, y1, x2, y2 = map(int, sys.argv[1:])
time.sleep(1); u.SetCursorPos(x1, y1); time.sleep(.3); u.mouse_event(2,0,0,0,0); time.sleep(.3)
for k in range(1, 26):
    u.SetCursorPos(x1 + (x2 - x1) * k // 25, y1 + (y2 - y1) * k // 25); time.sleep(.03)
time.sleep(.3); u.mouse_event(4,0,0,0,0)
"""
def go():
    t = s.thumbs
    a, b = t.visualItemRect(t.item(0)), t.visualItemRect(t.item(1))
    a, b = t.viewport().mapToGlobal(a.center()), t.viewport().mapToGlobal(QPoint(b.center().x(), b.bottom() - 12))
    subprocess.Popen([sys.executable, "-c", MOUSE, *map(str, (a.x(), a.y(), b.x(), b.y()))])
def end():
    say("koniec, stan", s.thumbs.state(), "cofnij:", s.doc.undo_label, s.doc.renderer.text(0)[:8])
    os._exit(0)
QTimer.singleShot(1000, go); QTimer.singleShot(5500, end)
app.exec()
