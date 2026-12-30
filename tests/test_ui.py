"""Sprawdza program tak, jak używa go człowiek: myszą i klawiaturą."""
import io
import time

import pikepdf
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import make_pdf
from test_more import make_p12
from kombajn.core import annots, content, forms
from kombajn.core.document import Document
from kombajn.core.geometry import PageGeometry
from kombajn.ui import dialogs, document, main, split, theme, view, widgets


@pytest.fixture(scope="session")
def app():
    a = QApplication.instance() or QApplication([])
    a.setApplicationName("KombajnTest")
    a.setStyle("Fusion")
    a.setStyleSheet(theme.STYLE)
    return a


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / "cfg"))
    shown = []
    for m in (document, main, split, dialogs):
        for name in ("error", "info"):
            if hasattr(m, name):
                monkeypatch.setattr(m, name, lambda p, t, n=name: shown.append((n, t)))
        if hasattr(m, "confirm"):
            monkeypatch.setattr(m, "confirm", lambda *a, **k: True)
    crashes = []
    monkeypatch.setattr("sys.excepthook", lambda *a: crashes.append(a))
    w = main.MainWindow()
    w.shown = shown
    w.show()
    yield w
    for s in w.documents():
        s.doc._saved = s.doc.data
        s.doc.path = s.doc.path or tmp_path / "x.pdf"
    w.close()
    assert not crashes, crashes


def wait(app_ms=60):
    end = time.time() + app_ms / 1000
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.003)


def open_(win, tmp_path, data=None, name="Plik.pdf"):
    p = tmp_path / name
    p.write_bytes(data or make_pdf(3, form=True))
    s = win.open_file(p)
    wait(120)
    return s


def at(s, page, x, y) -> QPoint:
    return s.view.mapFromScene(s.view.items_[page].mapToScene(x, y))


def drag(s, page, a, b):
    vp = s.view.viewport()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=at(s, page, *a))
    for k in (0.3, 0.7, 1):
        pt = at(s, page, a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtCore import QEvent
        QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(pt), vp.mapToGlobal(QPointF(pt)),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=at(s, page, *b))
    wait()


def kinds(s, page=0):
    return [a.kind for a in annots.list_annots(s.doc.pdf, page)]


def test_comment_tools(win, tmp_path, monkeypatch):
    s = open_(win, tmp_path)
    r = s.doc.renderer.search(0, "PESEL")[0][0]
    s.run_tool("mark")
    drag(s, 0, (r[0] + 1, (r[1] + r[3]) / 2), (r[2] - 1, (r[1] + r[3]) / 2))
    s.run_tool("shape")
    for shape in ("rect", "oval", "line", "arrow"):
        s.view.shape = shape
        drag(s, 0, (60, 20), (120, 60))
    s.run_tool("ink")
    drag(s, 0, (200, 20), (260, 60))
    s.run_tool("stamp")
    drag(s, 0, (300, 40), (300, 40))
    monkeypatch.setattr(dialogs.TextDialog, "run", lambda d: d.edit.setPlainText("Uwaga ż") or True)
    s.run_tool("note")
    drag(s, 0, (300, 80), (300, 80))
    assert kinds(s) == ["Highlight", "Square", "Circle", "Line", "Line", "Ink", "Stamp", "Text"]
    mark = annots.list_annots(s.doc.pdf, 0)[0].rect
    assert mark == pytest.approx(r, abs=3)
    for _ in range(8):
        s.undo()
    assert not kinds(s) and not s.doc.modified and not win.shown


def test_text_select_move_delete(win, tmp_path):
    s = open_(win, tmp_path)
    s.run_tool("text")
    drag(s, 0, (60, 30), (60, 30))
    QTest.keyClicks(s.view._editor[0], "Dopisane")
    s.view.close_editor(True)
    wait()
    assert kinds(s) == ["FreeText"]
    s.set_tool(None)
    drag(s, 0, (75, 40), (125, 60))
    a = annots.list_annots(s.doc.pdf, 0)[0]
    assert a.rect[0] == pytest.approx(110, abs=1.5) and a.rect[1] == pytest.approx(50, abs=1.5)
    assert s.view.selected == (0, a.index)
    QTest.keyClick(s.view, Qt.Key.Key_Delete)
    assert not kinds(s)


def test_fill_form_by_keyboard(win, tmp_path):
    s = open_(win, tmp_path)
    fs = forms.list_fields(s.doc.pdf, 0)
    mid = lambda f: ((f.rect[0] + f.rect[2]) / 2, (f.rect[1] + f.rect[3]) / 2)
    s.run_tool("fill")
    drag(s, 0, mid(fs[0]), mid(fs[0]))
    QTest.keyClicks(s.view._editor[0], "Anna")
    QTest.keyClick(s.view._editor[0], Qt.Key.Key_Return)
    wait()
    drag(s, 0, mid(fs[1]), mid(fs[1]))
    assert [f.value for f in forms.list_fields(s.doc.pdf, 0)][:2] == ["Anna", "1"]
    # wpisany tekst nie ginie, gdy od razu zapiszemy
    drag(s, 0, mid(fs[0]), mid(fs[0]))
    QTest.keyClicks(s.view._editor[0], "Ewa")
    assert s.save()
    assert forms.list_fields(pikepdf.open(s.doc.path), 0)[0].value == "Ewa"


def test_redaction_flow(win, tmp_path):
    s = open_(win, tmp_path)
    s.show_find()
    s.find_edit.setText("12345678901")
    s._search()
    assert len(s.view.hits) == 3
    s._mark_hits()
    assert sum(map(len, s.view.marks.values())) == 3
    s._apply_redaction()
    assert not any("12345678901" in s.doc.renderer.text(i) for i in range(3)) and not s.view.marks
    assert all("PESEL" in s.doc.renderer.text(i) for i in range(3))


def test_pages(win, tmp_path, monkeypatch):
    s = open_(win, tmp_path)
    s.set_tab(0)
    s.grid.select([0])
    s.run_tool("rotate")
    assert s.doc.pdf.pages[0].rotation == 90
    s.grid.reordered.emit([2, 0, 1])
    assert "Strona 3" in s.doc.renderer.text(0)
    s.grid.select([0])
    s.run_tool("delete")
    assert s.doc.page_count == 2 and s.view.items_[1].number == 1
    monkeypatch.setattr(dialogs.Dialog, "run", lambda d: True)
    s.run_tool("crop")
    wait(80)
    s.view.go_to(1)
    drag(s, 1, (20, 20), (220, 200))
    assert PageGeometry.of(s.doc.pdf.pages[1]).size == pytest.approx((200, 180), abs=2)


def test_dialog_tools(win, tmp_path, monkeypatch):
    s = open_(win, tmp_path)
    monkeypatch.setattr(dialogs.Dialog, "run", lambda d: d.check() is None)
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(document, "ask_folder", lambda *a: str(out))
    monkeypatch.setattr(document, "ask_save", lambda p, name, *a: str(out / name))
    for t in ("watermark", "number", "to_images", "get_text", "metadata", "compress", "uncrop", "flatten", "extract"):
        s.run_tool(t)
        wait(20)
    assert len(list(out.glob("*.png"))) == 3 and (out / "Plik.txt").exists() and (out / "Plik - strony.pdf").exists()
    assert not [t for k, t in win.shown if k == "error"]
    assert "KOPIA" in s.doc.renderer.text(0)
    Image.new("RGB", (400, 200), "blue").save(tmp_path / "logo.png")
    monkeypatch.setattr(document, "ask_open", lambda *a, **k: [str(tmp_path / "logo.png")])
    s.run_tool("image")
    assert kinds(s) == ["Stamp"] and s.view.selected == (0, 0)
    a = annots.list_annots(s.doc.pdf, 0)[0].rect
    drag(s, 0, (a[2], a[3]), (a[2] - 60, a[3] - 30))
    b = annots.list_annots(s.doc.pdf, 0)[0].rect
    assert b[2] - b[0] == pytest.approx(a[2] - a[0] - 60, abs=4)
    s.run_tool("field_text")
    drag(s, 0, (20, 20), (150, 45))
    s.run_tool("field_check")
    drag(s, 0, (20, 60), (20, 60))
    assert [f.kind for f in forms.list_fields(s.doc.pdf, 0)] == ["text", "check"]


def test_certificate(win, tmp_path, monkeypatch):
    s = open_(win, tmp_path, make_pdf(1))
    (tmp_path / "c.p12").write_bytes(make_p12())

    def run(d):
        d.path = str(tmp_path / "c.p12")
        d.password.setText("haslo")
        return d.check() is None
    monkeypatch.setattr(dialogs.CertificateDialog, "run", run)
    monkeypatch.setattr(document, "ask_save", lambda *a: str(tmp_path / "podpisany.pdf"))
    s.run_tool("cert")
    drag(s, 0, (60, 20), (220, 70))
    assert len(win.documents()) == 2 and win.screen_.doc.signed and not win.shown


def test_well_and_split(win, tmp_path, monkeypatch):
    s = open_(win, tmp_path)
    (tmp_path / "Drugi.pdf").write_bytes(make_pdf(2, "Drugi"))
    before = s.doc.path.read_bytes()
    s.add_files([str(tmp_path / "Drugi.pdf")])
    s.move_file(2, -1)
    monkeypatch.setattr(document, "ask_save", lambda *a: str(tmp_path / "Razem.pdf"))
    assert s.save()
    assert (tmp_path / "Plik.pdf").read_bytes() == before
    new = win.screen_
    assert new.name == "Razem.pdf" and new.doc.page_count == 5 and "Drugi 1" in new.doc.renderer.text(0)
    win.open_split(new)
    b = win.split.board
    QTest.mouseClick(b, Qt.MouseButton.LeftButton, pos=b._button(1).center())
    assert [len(p) for p in win.split.parts()] == [2, 3]
    monkeypatch.setattr(split, "ask_folder", lambda *a: str(tmp_path))
    monkeypatch.setattr(split.QDesktopServices, "openUrl", lambda *a: True)
    win.split.run()
    assert len(list(tmp_path.glob("Razem - część *.pdf"))) == 2
    win.split.set_mode("marks")
    assert [len(p) for p in win.split.parts()] == [2, 3]
    win.close_tab(win.documents().index(new))
    assert win.split.doc is None and not win.shown


def test_password_file_and_damaged_file(win, tmp_path, monkeypatch):
    d = Document(make_pdf(1))
    d.set_password("abc")
    d.save(tmp_path / "h.pdf")
    answers = iter(["zle", "abc"])
    monkeypatch.setattr(win, "ask_password", lambda *a: next(answers))
    assert win.open_file(tmp_path / "h.pdf") is not None
    (tmp_path / "zly.pdf").write_bytes(b"%PDF-1.4 smieci")
    assert win.open_file(tmp_path / "zly.pdf") is None
    assert win.shown[-1][0] == "error"


def test_finder_and_every_tab(win, tmp_path):
    s = open_(win, tmp_path)
    for i in range(6):
        s.set_tab(i)
        wait(10)
    win.finder.setText("przytnij")
    win.finder.completer().setCompletionPrefix("przytnij")
    win._found(win.finder.completer().currentCompletion())
    wait(50)
    assert s.tool.id == "crop"


def test_print_to_pdf(win, tmp_path):
    s = open_(win, tmp_path)
    p = QPrinter(QPrinter.PrinterMode.HighResolution)
    p.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    p.setOutputFileName(str(tmp_path / "druk.pdf"))
    s.paint_pages(p, 0, 2)
    d = Document.open(tmp_path / "druk.pdf")
    assert d.page_count == 3 and d.renderer.bitmap(0, 1)[:, :, 0].min() < 120
    d.close()
