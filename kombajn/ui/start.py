"""Pusta studnia z polem na pliki oraz stały pasek najważniejszych funkcji."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme
from .widgets import button, label, settings

TASKS = [("extract", "Wydziel strony", "extract"), ("zip", "Kompresuj", "compress"), ("topdf", "Obrazy na PDF", "images_to_pdf"),
         ("toimg", "PDF na obrazy", "to_images"), ("form", "Wypełnij formularz", "fill"), ("sign", "Podpisz", "sign"),
         ("redact", "Zaczernij dane", "redact"), ("batch", "Wiele plików", "batch")]


def recent() -> list[str]:
    v = settings().value("recent", [])
    return [v] if isinstance(v, str) else list(v or [])


def add_recent(path) -> None:
    path = os.path.abspath(path)
    settings().setValue("recent", [path, *[p for p in recent() if p != path]][:12])


def recent_files(limit=4) -> list[tuple[Path, float]]:
    """Istniejące pliki z datą zmiany. Odłączony dysk sieciowy nie może wstrzymać startu programu."""
    found = {}

    def look(p):
        try:
            found[p] = p.stat().st_mtime
        except OSError:
            pass
    paths = [Path(p) for p in recent()]
    threads = [threading.Thread(target=look, args=(p,), daemon=True) for p in paths]
    for t in threads:
        t.start()
    end = time.monotonic() + 0.4
    for t in threads:
        t.join(max(0, end - time.monotonic()))
    return [(p, found[p]) for p in paths if p in found][:limit]


def see_through(w: QWidget) -> None:
    """Kliknięcie w napis na przycisku ma trafić w przycisk."""
    for x in w.findChildren(QLabel):
        x.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class Rail(QFrame):
    """Funkcje z boku, widoczne przed wczytaniem pliku i po nim."""
    def __init__(self, main):
        super().__init__()
        self.setObjectName("rail")
        self.setFixedWidth(196)
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 12, 10, 12)
        box.setSpacing(4)
        self.group = QButtonGroup(self)
        self.places = {}
        for key, text, ic, slot, name in (("well", "Studnia", "merge", main.show_well, "main"),
                                          ("view", "Podgląd stron", "copytext", main.show_view, ""),
                                          ("split", "Podziel plik", "split", main.open_split, "main")):
            b = button(text, ic, None, name)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, s=slot: (s(), main._screen_changed()))
            self.group.addButton(b)
            self.places[key] = b
            box.addWidget(b)
            box.addSpacing(4)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{theme.LINE}")
        box.addWidget(line)
        box.addSpacing(4)
        for ic, text, action in TASKS:
            box.addWidget(button(text, ic, lambda a=action: main.start_task(a)))
        box.addStretch()

    def mark(self, key: str) -> None:
        self.places[key].setChecked(True)


class StartScreen(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 28, 28, 24)
        box.setSpacing(18)
        self.drop = QPushButton()
        self.drop.setObjectName("drop")
        self.drop.setAccessibleName("Wrzuć tu pliki PDF albo kliknij, żeby je wybrać")
        self.drop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.drop.clicked.connect(lambda: main.ask_open())
        self.drop.setMinimumHeight(260)
        self.drop.setSizePolicy(self.sizePolicy())
        d = QVBoxLayout(self.drop)
        d.setSpacing(8)
        d.addStretch()
        pic = QLabel()
        pic.setPixmap(theme.pixmap("open", 84, theme.MUTED))
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.addWidget(pic)
        for text, name in (("Wrzuć tu pliki PDF", "h1"), ("albo kliknij, żeby je wybrać", ""),
                           ("Możesz dokładać kolejne, układać strony i zapisać całość jako jeden PDF.", "muted")):
            t = label(text, name)
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.addWidget(t)
        d.addStretch()
        see_through(self.drop)
        box.addWidget(self.drop, 1)
        self.card = QFrame()
        self.card.setObjectName("card")
        self.list = QVBoxLayout(self.card)
        self.list.setContentsMargins(20, 14, 20, 8)
        self.list.setSpacing(0)
        box.addWidget(self.card)

    def highlight(self, on: bool) -> None:
        self.drop.setProperty("over", on)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)

    def refresh(self) -> None:
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        files = recent_files()
        self.card.setVisible(bool(files))
        self.list.addWidget(label("Ostatnie pliki", "h3"))
        self.list.addSpacing(6)
        for p, changed in files:
            b = button("", "", lambda p=p: self.main.open_file(p), "recent")
            b.setAccessibleName(p.name)
            b.setToolTip(str(p))
            row = QHBoxLayout(b)
            row.setContentsMargins(4, 0, 4, 0)
            name = label(p.name)
            name.setStyleSheet("font-weight:600")
            when = datetime.fromtimestamp(changed).strftime("%d.%m.%Y, %H:%M")
            row.addWidget(name, 1)
            row.addWidget(label(p.parent.name, "muted"))
            row.addSpacing(16)
            row.addWidget(label(when, "muted"))
            see_through(b)
            self.list.addWidget(b)
