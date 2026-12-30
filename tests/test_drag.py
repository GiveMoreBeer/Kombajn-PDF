"""Przeciąganie plików i stron oraz pierwsza zakładka."""
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import make_pdf
from test_ui import app, drag as ui_drag, open_, wait, win  # noqa: F401
from kombajn.core.document import Document
from kombajn.ui import document, main


def drop(win, *paths):  # noqa: F811
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    win.dropEvent(QDropEvent(QPointF(400, 300), Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    wait(250)


def names(win):  # noqa: F811
    return [win.tabs.tabText(i) for i in range(win.tabs.count())]


def test_page_thumbnails_can_be_dragged(win, tmp_path):  # noqa: F811
    """Windows odczytuje dane przeciąganych stron. Wcześniej kończyło się to błędem."""
    s = open_(win, tmp_path)
    for lst, tab in ((s.thumbs, 2), (s.grid, 0)):
        s.set_tab(tab)
        wait(400)
        assert all(lst._drawn) and lst.viewport().acceptDrops()
        lst.select([0, 2])
        mime = lst.mimeData(lst.selectedItems())
        for f in mime.formats():
            mime.data(f)
        assert not mime.hasUrls()


def test_file_takes_the_first_tab(win, tmp_path):  # noqa: F811
    a, b = tmp_path / "A.pdf", tmp_path / "B.pdf"
    a.write_bytes(make_pdf(2))
    b.write_bytes(make_pdf(2))
    assert names(win) == ["Wczytaj plik"] and win.stack.currentWidget() is win.start
    assert win.b_new.isHidden() and win.tabs.tabButton(0, win.tabs.ButtonPosition.RightSide).isHidden()
    drop(win, a)
    assert names(win) == ["A.pdf"] and win.screen_ is win.active and win.rail.isVisible()
    drop(win, b)
    assert names(win) == ["A.pdf", "B.pdf"] and win.active.name == "B.pdf"
    win.b_new.click()
    assert names(win)[-1] == "Wczytaj plik" and win.stack.currentWidget() is win.start and win.active is None
    win.close_tab(2)
    assert names(win) == ["A.pdf", "B.pdf"] and win.screen_ is win.active
    win.close_tab(1)
    win.close_tab(0)
    assert names(win) == ["Wczytaj plik"]
    win.close_tab(0)
    assert names(win) == ["Wczytaj plik"] and win.stack.currentWidget() is win.start


def test_side_functions_use_the_open_file(win, tmp_path, monkeypatch):  # noqa: F811
    s = open_(win, tmp_path)
    monkeypatch.setattr(main, "ask_open", lambda *a, **k: 1 / 0)  # nie pyta drugi raz o plik
    places = win.rail.places
    QTest.mouseClick(places["split"], Qt.MouseButton.LeftButton)
    assert win.stack.currentWidget() is win.split and win.split.doc is s.doc and places["split"].isChecked()
    QTest.mouseClick(places["merge"], Qt.MouseButton.LeftButton)
    assert len(win.merge.sources) == 1 and places["merge"].isChecked()
    win.start_task("redact")
    assert win.screen_ is s and s.tool.id == "redact" and places["work"].isChecked()


def test_cancelled_choice_keeps_the_screen(win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "ask_open", lambda *a, **k: [])
    QTest.mouseClick(win.rail.places["split"], Qt.MouseButton.LeftButton)
    win.start_task("sign")
    assert win.stack.currentWidget() is win.start and win.rail.places["work"].isChecked()


def test_many_files_go_to_merge(win, tmp_path):  # noqa: F811
    files = [tmp_path / f"{n}.pdf" for n in "AB"]
    for f in files:
        f.write_bytes(make_pdf(1))
    drop(win, *files)
    assert win.stack.currentWidget() is win.merge and len(win.merge.sources) == 2
    win.rail.places["work"].click()
    assert win.stack.currentWidget() is win.start


def test_text_field_stays_open_when_toolbar_wraps(win, tmp_path):  # noqa: F811
    """Na węższym oknie pasek narzędzi zajmuje dwa wiersze i podgląd zmienia wysokość."""
    s = open_(win, tmp_path)
    win.resize(1050, 700)
    wait(200)
    s.run_tool("text")
    ui_drag(s, 0, (60, 30), (60, 30))
    assert s.view._editor
    s.view.close_editor(False)


def hover_and_drop(win, target, path):  # noqa: F811
    """Tak jak system: najpierw wejście nad widżet pod kursorem, potem upuszczenie tam, gdzie zostało przyjęte."""
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(path))])
    mid = target.rect().center()
    e = QDragEnterEvent(mid, Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    e.ignore()
    w = target
    while w is not None:  # QApplication szuka w górę pierwszego, który przyjmie
        if w.acceptDrops():
            QApplication.sendEvent(w, e)
            if e.isAccepted():
                break
        w = w.parentWidget()
    assert w is not None, "nikt nie przyjął pliku"
    pos = w.mapFromGlobal(target.mapToGlobal(mid))
    move = QDragMoveEvent(pos, Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    move.accept()
    QApplication.sendEvent(w, move)
    assert move.isAccepted(), f"{w} przyjął plik, a potem go odrzucił"
    d = QDropEvent(QPointF(pos), Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(w, d)
    wait(250)


def test_next_files_can_be_dropped_anywhere(win, tmp_path):  # noqa: F811
    s = open_(win, tmp_path)
    places = [lambda: s.view.viewport(), lambda: s.thumbs.viewport(), lambda: s.tree.viewport(), lambda: s.panel,
              lambda: s.tools, lambda: win.rail, lambda: win.finder, lambda: s.page_box, lambda: s.grid.viewport()]
    for i, place in enumerate(places):
        win.show_screen(s)
        s.set_tab(0 if i == len(places) - 1 else 2)
        p = tmp_path / f"Nowy{i}.pdf"
        p.write_bytes(make_pdf(1))
        hover_and_drop(win, place(), p)
        assert win.active.name == p.name, i
    assert len(win.documents()) == len(places) + 1


def test_file_dropped_on_split_screen_is_split(win, tmp_path):  # noqa: F811
    win.open_split(open_(win, tmp_path))
    p = tmp_path / "Inny.pdf"
    p.write_bytes(make_pdf(4))
    hover_and_drop(win, win.split.board, p)
    assert win.stack.currentWidget() is win.split and win.split.doc is win.active.doc and win.split.doc.page_count == 4


def click_page(s, i, key=Qt.KeyboardModifier.NoModifier):
    r = s.thumbs.visualItemRect(s.thumbs.item(i))
    QTest.mouseClick(s.thumbs.viewport(), Qt.MouseButton.LeftButton, key, r.center())
    wait(40)


def test_extract_pages_selected_in_side_panel(win, tmp_path, monkeypatch):  # noqa: F811
    s = open_(win, tmp_path, make_pdf(5))
    win.resize(1280, 1100)
    wait(100)
    out = tmp_path / "wynik.pdf"
    monkeypatch.setattr(document, "ask_save", lambda *a: str(out))
    ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier

    def texts():
        d = Document.open(out)
        got = [d.renderer.text(i).split("\n")[0].strip() for i in range(d.page_count)]
        d.close()
        out.unlink()
        return [next(k for k in range(1, 6) if f"Strona {k}" in t) for t in got]
    click_page(s, 2)
    assert s.pick_bar.isHidden()
    click_page(s, 0, ctrl)  # najpierw 3, potem 1: kolejność ma być z dokumentu
    assert s.thumbs.pages() == [0, 2] and s.pick_bar.isVisible()
    s.view.verticalScrollBar().setValue(s.view.verticalScrollBar().maximum())  # przewijanie nie gubi zaznaczenia
    wait(40)
    assert s.thumbs.pages() == [0, 2]
    s.pick_button.click()
    assert texts() == [1, 3]
    win.start_task("extract")
    assert texts() == [1, 3]
    s.run_tool("extract")
    assert texts() == [1, 3] and s.grid.pages() == [0, 2]
    s.set_tab(2)
    click_page(s, 0)
    click_page(s, 2, shift)
    assert s.thumbs.pages() == [0, 1, 2]
    s.pick_button.click()
    assert texts() == [1, 2, 3]
    click_page(s, 1)
    assert s.thumbs.pages() == [1] and s.pick_bar.isHidden() and s.view.current == 1
