"""Po dowolnym błędzie komunikat da się zamknąć, a praca trwa dalej."""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_ui import app, open_, wait, win  # noqa: F401
from kombajn.core import annots
from kombajn.ui import faults


@pytest.fixture
def report(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(faults, "reporter", faults.Reporter())
    yield faults.reporter
    if faults.reporter.box:
        faults.reporter.box.close()


def fail(text="próba"):
    try:
        raise ValueError(text)
    except ValueError:
        faults.excepthook(*sys.exc_info())


def test_message_closes_and_work_can_be_saved(win, tmp_path, report):  # noqa: F811
    s = open_(win, tmp_path)
    s.edit("t", lambda p: annots.add_text(p, 0, 50, 50, "Praca", 12))
    for _ in range(5):
        fail()
    wait(100)
    assert report.box.isVisible() and not report.box.isModal() and "próba" in report.box.informativeText()
    assert s.save()  # główne okno działa także przy otwartym komunikacie
    QTest.mouseClick(report.box.button(QMessageBox.StandardButton.Ok), Qt.MouseButton.LeftButton)
    wait(100)
    assert report.box is None
    fail("inny")
    wait(100)
    assert "inny" in report.box.informativeText()


def test_message_waits_for_end_of_drag(win, tmp_path, report):  # noqa: F811
    lst = open_(win, tmp_path).thumbs
    lst.setState(lst.State.DraggingState)
    fail()
    wait(150)
    assert report.box is None
    lst.setState(lst.State.NoState)
    wait(150)
    assert report.box.isVisible()


def test_error_in_another_thread(app, report):  # noqa: F811
    t = threading.Thread(target=fail)
    t.start()
    t.join()
    wait(100)
    assert report.box.isVisible()


@pytest.mark.xdist_group("mysz")
@pytest.mark.skipif(sys.platform != "win32", reason="prawdziwe przeciąganie sprawdzamy na Windows")
def test_real_mouse_drag(tmp_path):
    """„stary” to poprzednia obsługa błędów, dla porównania."""
    out = {how: run_drag(how, tmp_path) for how in ("nowy", "stary")}  # po kolei, bo mysz jest jedna
    assert "KONIEC OK" in out["nowy"]


@pytest.mark.xdist_group("mysz")
@pytest.mark.skipif(sys.platform != "win32", reason="prawdziwe przeciąganie sprawdzamy na Windows")
def test_real_file_drop(tmp_path):
    assert "KONIEC OK" in run_drag("pliki", tmp_path, "real_drop.py", 120)


def run_drag(how, tmp_path, script="real_drag.py", limit=30):
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    p = subprocess.Popen([sys.executable, str(Path(__file__).with_name(script)), how, str(tmp_path)],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    try:
        out, _ = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        p.kill()
        out = p.communicate()[0] + "\nZAWIESZONY"
    print(how, out)
    Path(f"przeciaganie-{how}.txt").write_text(out, encoding="utf-8")
    return out
