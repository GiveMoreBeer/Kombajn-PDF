"""Przeciąganie plików i stron oraz pierwsza zakładka."""
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest

from conftest import make_pdf
from test_ui import app, drag as ui_drag, open_, wait, win  # noqa: F401
from kombajn.ui import main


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
        assert all(lst._drawn)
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
