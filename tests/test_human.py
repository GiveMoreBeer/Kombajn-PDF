"""Zachowania, na których człowiek się potyka, a skrypt zwykle nie."""
import os
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from conftest import make_pdf
from test_ui import app, drag, kinds, open_, wait, win  # noqa: F401
from kombajn.core import annots
from kombajn.core.document import Document
from kombajn.ui import dialogs, start, widgets

ESC, ENTER = Qt.Key.Key_Escape, Qt.Key.Key_Return


def test_escape_abandons_typing(win, tmp_path):  # noqa: F811
    s = open_(win, tmp_path)
    win.activateWindow()
    s.run_tool("text")
    drag(s, 0, (60, 30), (60, 30))
    QTest.keyClicks(s.view._editor[0], "Pomylka")
    QTest.keyClick(s.view._editor[0], ESC)
    wait()
    assert s.view._editor is None and not kinds(s) and not s.doc.modified
    drag(s, 0, (60, 30), (60, 30))
    QTest.keyClicks(s.view._editor[0], "Pomylka")
    s.escape()  # skrót okna ma pierwszeństwo przed polem
    assert not kinds(s)


@pytest.mark.parametrize("down", [True, False])
def test_finder_runs_function_once(win, tmp_path, down, monkeypatch):  # noqa: F811
    s = open_(win, tmp_path)
    calls = []
    monkeypatch.setattr(type(s), "do_watermark", lambda self: calls.append(1))
    win.activateWindow()
    win.finder.setFocus()
    QTest.keyClicks(win.finder, "wodny")
    wait(100)
    popup = win.finder.completer().popup()
    if down:
        QTest.keyClick(popup, Qt.Key.Key_Down)
    QTest.keyClick(popup if popup.isVisible() else win.finder, ENTER)
    wait(150)
    assert calls == [1] and win.finder.text() == ""


def test_marks_do_not_move_to_other_page(win, tmp_path):  # noqa: F811
    """Zaznaczenie do zaczernienia nie może po zmianie kolejności stron wskazywać innych danych."""
    s = open_(win, tmp_path)
    s.view.marks = {0: [(10, 10, 50, 50)]}
    s.thumbs.select([0])
    s._reorder([1, 0, 2])
    assert not s.view.marks
    s.view.marks = {0: [(10, 10, 50, 50)]}
    s.undo()
    assert not s.view.marks
    s.view.marks = {0: [(10, 10, 50, 50)]}
    s.edit("Notatka", lambda p: annots.add_note(p, 0, 50, 50, "x"))
    assert s.view.marks  # zwykła zmiana na stronie niczego nie przesuwa


def test_undo_while_dragging(win, tmp_path):  # noqa: F811
    s = open_(win, tmp_path)
    s.edit("t", lambda p: annots.add_text(p, 0, 50, 50, "Praca", 20))
    s.set_tool(None)
    vp = s.view.viewport()
    p = s.view.mapFromScene(s.view.items_[0].mapToScene(60, 62))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=p)
    assert s.view._drag and s.view.selected
    s.undo()
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=p + QPoint(40, 40))
    assert not kinds(s)


def test_file_is_refused_while_a_window_is_open(win, tmp_path):  # noqa: F811
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.pdf"))])
    got = []

    def look():
        d = QApplication.activeModalWidget()
        e = QDragEnterEvent(QPointF(100, 100).toPoint(), Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        e.ignore()
        win.dragEnterEvent(e)
        got.append(e.isAccepted())
        d.reject()
    QTimer.singleShot(100, look)
    dialogs.TextDialog(win, "Próba").run()
    assert got == [False]


def test_name_with_dots_gets_extension(app, tmp_path, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(widgets, "confirm", lambda *a, **k: asked.append(1) or False)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "Umowa nr 1.2"), ""))
    assert widgets.ask_save(None, "x.pdf").endswith("Umowa nr 1.2.pdf") and not asked
    (tmp_path / "Umowa nr 1.2.pdf").write_bytes(b"x")
    assert widgets.ask_save(None, "x.pdf") == "" and asked  # nie nadpisuje po cichu


def test_folder_with_dot_is_remembered(app, tmp_path):  # noqa: F811
    d = tmp_path / "Rok 12.2026"
    d.mkdir()
    widgets.remember(d)
    assert Path(widgets.folder()) == d


def test_lost_network_drive_does_not_block_start(win, monkeypatch):  # noqa: F811
    real = Path.stat
    monkeypatch.setattr(start, "recent", lambda: ["//serwer/a.pdf"])

    def slow(self, **k):
        if "serwer" in str(self):
            time.sleep(3)
        return real(self, **k)
    monkeypatch.setattr(Path, "stat", slow)
    monkeypatch.setattr(Path, "exists", lambda self, **k: bool(slow(self)) if "serwer" in str(self) else os.path.exists(self))
    t = time.time()
    win.start.refresh()
    assert time.time() - t < 1


def test_page_is_not_read_while_it_changes(win, tmp_path):  # noqa: F811
    """Okno odmalowuje się w trakcie długiej operacji, która w innym wątku zmienia ten sam plik."""
    s = open_(win, tmp_path)
    main_thread, bad = threading.get_ident(), []
    real = annots.list_annots

    def spy(pdf, n):
        if s.doc.busy and threading.get_ident() == main_thread:
            bad.append(n)
        return real(pdf, n)
    annots.list_annots = spy
    try:
        s.view.annots.clear()
        QTimer.singleShot(0, lambda: (s.view.annots.clear(), s.view.viewport().repaint()))
        s.edit("długa", lambda p: time.sleep(0.8), "Pracuję…")
    finally:
        annots.list_annots = real
    assert not bad


def test_readonly_target_leaves_no_temporary_file(tmp_path):
    d = Document(make_pdf(1))
    p = tmp_path / "Tylko do odczytu.pdf"
    p.write_bytes(b"x")
    p.chmod(0o444)
    try:
        d.save(p)
    except OSError:
        pass
    assert [f.name for f in tmp_path.iterdir()] == [p.name]
    p.chmod(0o666)
    d.close()


def test_cancelled_windows_change_nothing(win, tmp_path, monkeypatch):  # noqa: F811
    s = open_(win, tmp_path)
    monkeypatch.setattr(dialogs.Dialog, "run", lambda d: False)
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: ([], ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: ("", ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: "")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    for t in ("watermark", "header", "number", "image", "bookmark", "sign", "password", "compress", "to_images", "get_text", "get_images", "extract", "batch"):
        s.run_tool(t)
    for t in ("note", "link", "crop", "cert", "field_text", "field_check", "field_choice"):
        s.run_tool(t)
        drag(s, 0, (40, 30), (160, 60))
    assert not s.doc.modified and not s.save_as() and not win.shown


@pytest.mark.parametrize("part", [10, 40, 66, 98])
def test_truncated_file_can_be_saved_and_reopened(tmp_path, part):
    data = make_pdf(3)
    try:
        d = Document(data[:len(data) * part // 100])
    except ValueError:
        return
    assert d.repaired
    d.edit("", lambda p: annots.add_text(p, 0, 50, 50, "Dopisek", 14))
    d.save(tmp_path / "a.pdf")
    again = Document.open(tmp_path / "a.pdf")
    assert again.page_count == d.page_count and not again.repaired
    again.close()
    d.close()


@pytest.mark.parametrize("kw", [{"user": "ą1", "owner": "ą1"}, {"user": "", "owner": "x"}])
def test_every_kind_of_password_file_saves(tmp_path, kw):
    d = Document(make_pdf(2))
    d.set_password(kw["user"], kw["owner"])
    d.save(tmp_path / "a.pdf")
    e = Document.open(tmp_path / "a.pdf", kw["owner"])
    e.edit("", lambda p: annots.add_note(p, 0, 50, 50, "x"))
    e.save()
    Document.open(tmp_path / "a.pdf", kw["user"]).close()
