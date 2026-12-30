"""Robot klika i pisze losowo jak niecierpliwy człowiek. Zgłasza wyjątki, zawieszenia i zepsute wyniki.

python tests/robot/losowy.py ziarno liczba_kroków
"""
import faulthandler
import os
import random
import sys
import tempfile
import time
import traceback
from collections import Counter, deque
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[1])]
import pikepdf  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, QStandardPaths, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDesktopServices, QDropEvent  # noqa: E402
from PySide6.QtPrintSupport import QPrintDialog  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QListWidget,  # noqa: E402
                               QMenu, QMessageBox, QPlainTextEdit, QSlider, QTabBar, QToolButton, QWidget)

import corpus  # noqa: E402
from kombajn.ui import dialogs, document, faults, main, theme  # noqa: E402

seed, steps = int(sys.argv[1]), int(sys.argv[2])
rnd = random.Random(seed)
root = Path(tempfile.mkdtemp(prefix="robot-"))
QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(root / "cfg"))
QStandardPaths.setTestModeEnabled(True)
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(theme.STYLE)
files = corpus.build(root)
out = root / "Wyniki pracy"
out.mkdir()
log, problems, seen_errors, used = deque(maxlen=25), [], Counter(), Counter()
NO, L = Qt.KeyboardModifier.NoModifier, Qt.MouseButton.LeftButton


def problem(text):
    problems.append(text)
    print(f"\n### PROBLEM (ziarno {seed}, krok {n}): {text}\nOstatnie czynności:\n  " + "\n  ".join(log), flush=True)


def hook(kind, value, tb):
    problem("".join(traceback.format_exception(kind, value, tb)))


sys.excepthook = hook
faults.reporter = None


def choose(kind):
    r = rnd.random()
    if r < .2:
        log.append(f"okno plików ({kind}): anuluj")
        return []
    pdfs = [f for f in files.values() if f.suffix == ".pdf"] + list(out.glob("*.pdf"))[:40]
    imgs = [files["zdjecie"], files["logo"], files["zly_obraz"]]
    pool = imgs if kind == "img" else [files["certyfikat"]] if kind == "cert" else pdfs
    got = rnd.sample(pool, min(len(pool), rnd.choice([1, 1, 2, 3])))
    log.append(f"okno plików ({kind}): {[g.name for g in got]}")
    return [str(g) for g in got if g.exists()]


def kind_of(flt):
    return "cert" if "p12" in flt else "img" if "pdf" not in flt else "pdf"


QFileDialog.getOpenFileNames = lambda p, t, d, f: (choose(kind_of(f)), f)
QFileDialog.getOpenFileName = lambda p, t, d, f: ((choose(kind_of(f)) or [""])[0], f)


def save_name(p, t, d, f):
    if rnd.random() < .2:
        log.append("okno zapisu: anuluj")
        return "", f
    path = str(out / (Path(d).name if rnd.random() < .8 else f"Nowa nazwa v1.{rnd.randrange(9)}"))
    log.append(f"okno zapisu: {path}")
    return path, f


QFileDialog.getSaveFileName = save_name
QFileDialog.getExistingDirectory = lambda p, t, d: str(out) if rnd.random() > .2 else ""
QDesktopServices.openUrl = lambda *a: True
QPrintDialog.exec = lambda d: QPrintDialog.DialogCode.Rejected

w = main.MainWindow()
w.resize(rnd.choice([1050, 1280, 1700]), rnd.choice([640, 860, 1000]))
w.show()
TEXTS = ["Zażółć gęślą jaźń", "12345678901", "1-3, 5", "2", "9999", "", "   ", "abc", "Zażółć1", "haslo", "https://example.com", "ŁÓDŹ 2026/12"]


def name_of(x):
    t = x.accessibleName() or (x.text() if hasattr(x, "text") and callable(x.text) else "") or x.objectName()
    return f"{type(x).__name__} „{str(t).strip()[:40]}”"


def type_(x, text):  # QTest nie umie polskich liter
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    for ch in text:
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.sendEvent(x, QKeyEvent(kind, 0, NO, ch))


def reachable(root_, x):
    """Czy kliknięcie w środek naprawdę trafia w ten widżet."""
    if not x.isVisible() or not x.isEnabled() or x.visibleRegion().isEmpty():
        return None
    c = x.visibleRegion().boundingRect().center()
    top = root_.childAt(x.mapTo(root_, c))
    return c if top is x or top is not None and x.isAncestorOf(top) else None


def press(x, pos=None, mod=NO, double=False):
    pos = pos or x.rect().center()
    (QTest.mouseDClick if double else QTest.mouseClick)(x, L, mod, pos)


def drag(x, a, b, mod=NO):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    QTest.mousePress(x, L, mod, a)
    for k in (.25, .5, .75, 1):
        q = QPointF(a + (b - a) * k)
        QApplication.sendEvent(x, QMouseEvent(QEvent.Type.MouseMove, q, x.mapToGlobal(q), Qt.MouseButton.NoButton, L, mod))
    QTest.mouseRelease(x, L, mod, b)


def spot(x):
    return QPoint(rnd.randrange(max(1, x.width())), rnd.randrange(max(1, x.height())))


def in_dialog(d):
    if isinstance(d, QMessageBox):
        text = d.text()
        key = text.split("\n")[0][:70]
        seen_errors[key] += 1
        if text.startswith(("Nie udało się", "Drukowanie")) and "otworzyć pliku" not in text and "odczytać obrazu" not in text and "dodać" not in text and "certyfikatu" not in text:
            problem("komunikat: " + text)
        b = rnd.choice(d.buttons())
        log.append(f"komunikat „{key}” → {b.text()}")
        return press(b)
    kids = [x for x in d.findChildren(QWidget) if reachable(d, x)]
    fields = [x for x in kids if isinstance(x, (QLineEdit, QPlainTextEdit, QComboBox, QAbstractSpinBox, QSlider, dialogs.Pad, QListWidget))]
    if fields and rnd.random() < .55:
        x = rnd.choice(fields)
        log.append(f"okno „{d.windowTitle()}”: {name_of(x)}")
        if isinstance(x, QComboBox):
            x.setCurrentIndex(rnd.randrange(max(1, x.count())))
        elif isinstance(x, dialogs.Pad):
            drag(x, spot(x), spot(x))
        elif isinstance(x, QSlider):
            x.setValue(rnd.randint(x.minimum(), x.maximum()))
        elif isinstance(x, QListWidget):
            press(x.viewport(), spot(x.viewport()))
        else:
            x.setFocus()
            x.selectAll()
            t = rnd.choice(TEXTS)
            type_(x, t)
            log.append(f"   wpisano „{t}”")
        return
    if rnd.random() < .1:
        log.append(f"okno „{d.windowTitle()}”: Esc")
        return QTest.keyClick(d, Qt.Key.Key_Escape)
    buttons = [x for x in kids if isinstance(x, QAbstractButton)]
    primary = [b for b in buttons if b.objectName() == "primary"]
    if buttons:
        b = rnd.choice(primary if primary and rnd.random() < .5 else buttons)
        log.append(f"okno „{d.windowTitle()}”: {name_of(b)}")
        press(b)


def in_menu(m):
    if rnd.random() < .2 or not isinstance(m, QMenu) or not m.actions():
        log.append("menu: Esc")
        return QTest.keyClick(m, Qt.Key.Key_Escape)
    a = rnd.choice(m.actions())
    log.append(f"menu: {a.text()}")
    press(m, m.actionGeometry(a).center())


def check(s):
    """Stan programu ma się zgadzać z plikiem."""
    if s.doc.page_count != s.doc.renderer.count or len(s.view.items_) != s.doc.page_count or s.thumbs.count() != s.doc.page_count:
        problem(f"liczba stron się nie zgadza: {s.doc.page_count}, {s.doc.renderer.count}, {len(s.view.items_)}, {s.thumbs.count()}")
    if s.thumbs.pages() != s.grid.pages():
        problem("różne zaznaczenie w pasku i siatce")
    if len(s.doc.owners) != s.doc.page_count or any(o and o not in s.doc.names for o in s.doc.owners if s.doc.foreign):
        problem(f"strony bez znanego pliku: {s.doc.owners} {s.doc.names}")


def saved_ok():
    for f in sorted(out.glob("*.pdf"), key=lambda f: f.stat().st_mtime)[-3:]:
        try:
            with pikepdf.open(f) as p:
                bad = p.check_pdf_syntax() if hasattr(p, "check_pdf_syntax") else p.check()
                if bad:
                    problem(f"zapisany plik {f.name} ma błędy: {bad[:3]}")
        except pikepdf.PasswordError:
            pass
        except Exception as e:
            problem(f"zapisany plik {f.name} nie otwiera się: {e}")
    for f in root.rglob(".kombajn-*"):
        problem(f"plik tymczasowy został: {f}")


def act():
    s = w.screen_
    r = rnd.random()
    if s:
        check(s)
        v, vp = s.view, s.view.viewport()
        if r < .28 and s.center.currentWidget() is v:
            if rnd.random() < .5:
                a, b = spot(vp), spot(vp)
                log.append(f"przeciągnięcie po stronie ({s.tool.id if s.tool else 'wybór'})")
                return drag(vp, a, b)
            log.append(f"kliknięcie strony ({s.tool.id if s.tool else 'wybór'})")
            return press(vp, spot(vp), double=rnd.random() < .25)
        if r < .34:
            lst = rnd.choice([x for x in (s.thumbs, s.grid) if x.isVisible()] or [s.thumbs])
            if lst.isVisible() and lst.count():
                mod = rnd.choice([NO, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier])
                it = lst.itemAt(spot(lst.viewport()))
                if it:
                    log.append(f"miniatura {lst.row(it) + 1} {mod}")
                    return press(lst.viewport(), lst.visualItemRect(it).center(), mod, rnd.random() < .2)
        if r < .37 and s.doc.page_count > 1:
            order = list(range(s.doc.page_count))
            a = rnd.randrange(len(order))
            order.insert(rnd.randrange(len(order)), order.pop(a))
            log.append("zmiana kolejności stron")
            s.thumbs.select([a])
            return s.thumbs.reordered.emit(order)
        if r < .40:
            t = rnd.choice([x for x in (s.thumbs, s.grid, s.tree) if x.isVisible()] or [s.thumbs])
            if t.isVisible():
                log.append("menu prawym przyciskiem")
                return t.customContextMenuRequested.emit(spot(t.viewport()))
        if v._editor and r < .6:
            t = rnd.choice(TEXTS)
            ed = v._editor[0]
            log.append(f"pisanie w polu na stronie „{t}”")
            if not isinstance(ed, QComboBox):
                type_(ed, t)
            return QTest.keyClick(ed, rnd.choice([Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Tab, Qt.Key.Key_A]))
        if r < .52:
            key, mod = rnd.choice([(Qt.Key.Key_Z, 1), (Qt.Key.Key_Z, 1), (Qt.Key.Key_Y, 1), (Qt.Key.Key_S, 1), (Qt.Key.Key_F, 1), (Qt.Key.Key_C, 1),
                                   (Qt.Key.Key_Delete, 0), (Qt.Key.Key_Escape, 0), (Qt.Key.Key_PageDown, 0), (Qt.Key.Key_PageUp, 0),
                                   (Qt.Key.Key_End, 0), (Qt.Key.Key_Home, 0), (Qt.Key.Key_Plus, 1), (Qt.Key.Key_Minus, 1), (Qt.Key.Key_W, 1),
                                   (Qt.Key.Key_F3, 0), (Qt.Key.Key_Return, 0), (Qt.Key.Key_A, 1)])
            log.append(f"klawisz {'Ctrl+' if mod else ''}{key.name[4:]}")
            target = app.focusWidget() or v
            return QTest.keyClick(target, key, Qt.KeyboardModifier.ControlModifier if mod else NO)
    if r < .56:
        got = [str(files[k]) for k in rnd.sample(list(files), rnd.choice([1, 1, 1, 2]))]
        log.append(f"upuszczenie plików {[Path(g).name for g in got]}")
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(g) for g in got])
        act.keep = m
        if s and s.grid.isVisible() and rnd.random() < .7:
            log.append("   między strony w studni")
            return s.grid.dropEvent(QDropEvent(QPointF(spot(s.grid.viewport())), Qt.DropAction.CopyAction, m, L, NO))
        return w.dropEvent(QDropEvent(QPointF(300, 300), Qt.DropAction.CopyAction, m, L, NO))
    if r < .59:
        log.append("zmiana rozmiaru okna")
        return w.resize(rnd.randint(1050, 1800), rnd.randint(600, 1000))
    if r < .62:
        log.append("wyszukiwarka funkcji")
        w.finder.setFocus()
        w.finder.clear()
        type_(w.finder, rnd.choice(["num", "obró", "znak", "podpis", "scal", "xyz"]))
        QTest.keyClick(w.finder, Qt.Key.Key_Down)
        return QTest.keyClick(app.activePopupWidget() or w.finder, Qt.Key.Key_Return)
    if r < .65 and w.tabs.count():
        i = rnd.randrange(w.tabs.count())
        log.append(f"zakładka {w.tabs.tabText(i)}")
        return press(w.tabs, w.tabs.tabRect(i).center() - QPoint(12, 0))
    kids = [x for x in w.findChildren(QWidget) if isinstance(x, (QAbstractButton, QLineEdit, QAbstractSpinBox, QSlider, QComboBox)) and reachable(w, x)]
    kids = [x for x in kids if not (isinstance(x, QLineEdit) and isinstance(x.parent(), QAbstractSpinBox))]
    kids.sort(key=lambda x: used[name_of(x)] + rnd.random() * 3)  # najpierw rzadko klikane
    if kids:
        x = kids[0]
        used[name_of(x)] += 1
        log.append(f"kliknięcie: {name_of(x)}")
        if isinstance(x, (QLineEdit, QAbstractSpinBox)):
            x.setFocus()
            x.selectAll()
            type_(x, rnd.choice(TEXTS))
            return QTest.keyClick(x, Qt.Key.Key_Return)
        press(x, double=rnd.random() < .1)


n, depth, slow = 0, 0, []


def tick():
    global n, depth
    QTimer.singleShot(12, tick)  # nowy zegar za każdym razem, bo okna mają własne pętle zdarzeń
    if n >= steps:
        d = app.activeModalWidget()
        if d:
            return d.reject() if isinstance(d, QDialog) else d.close()
        p = app.activePopupWidget()
        if p:
            return p.close()
        if depth == 0:
            finish()
        return
    n += 1
    depth += 1
    faulthandler.dump_traceback_later(90, exit=True)
    t = time.time()
    try:
        popup, modal = app.activePopupWidget(), app.activeModalWidget()
        if popup:
            in_menu(popup) if isinstance(popup, QMenu) else (log.append("lista: Enter"), QTest.keyClick(popup, rnd.choice([Qt.Key.Key_Return, Qt.Key.Key_Escape])))
        elif modal:
            in_dialog(modal) if modal.windowTitle() != "Kombajn PDF" or isinstance(modal, QMessageBox) else None
        else:
            act()
            if n % 40 == 0:
                saved_ok()
    except Exception:
        problem("błąd robota lub programu:\n" + traceback.format_exc())
    finally:
        depth -= 1
        took = time.time() - t
        if took > 3 and depth == 0:
            slow.append((round(took, 1), log[-1]))


def finish():
    faulthandler.cancel_dump_traceback_later()
    saved_ok()
    print(f"ziarno {seed}: {n} kroków, problemów {len(problems)}, wolne {slow[:5]}")
    print("komunikaty:", dict(seen_errors.most_common(40)))
    sys.stdout.flush()
    os._exit(1 if problems else 0)


QTimer.singleShot(200, tick)
app.exec()
