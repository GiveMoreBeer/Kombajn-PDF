"""Ekran startowy."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import theme
from .widgets import button, label, settings

TILES = [("extract", "Wyodrębnij strony", "extract"), ("zip", "Kompresuj", "compress"), ("topdf", "Obrazy na PDF", "images_to_pdf"),
         ("toimg", "PDF na obrazy", "to_images"), ("form", "Wypełnij formularz", "fill"), ("sign", "Podpisz", "sign"),
         ("redact", "Zaczernij dane", "redact"), ("batch", "Praca na wielu plikach", "batch")]


def recent() -> list[str]:
    v = settings().value("recent", [])
    return [v] if isinstance(v, str) else list(v or [])


def add_recent(path) -> None:
    path = str(Path(path).resolve())
    settings().setValue("recent", [path, *[p for p in recent() if p != path]][:12])


class DropBox(QFrame):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("DropBox{border:2px dashed #87938D;border-radius:10px;}")


class StartScreen(QScrollArea):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host.setObjectName("ground")
        outer = QHBoxLayout(host)
        body = QWidget()
        body.setMaximumWidth(1060)
        outer.addStretch(1)
        outer.addWidget(body, 100)
        outer.addStretch(1)
        box = QVBoxLayout(body)
        box.setContentsMargins(24, 32, 24, 32)
        box.setSpacing(18)
        box.addWidget(label("Co chcesz zrobić?", "h1"))
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self._big("merge", "Połącz pliki", "Złóż kilka PDF-ów w jeden", main.open_merge))
        row.addWidget(self._big("split", "Podziel plik", "Potnij jeden PDF na części", main.open_split))
        box.addLayout(row)
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (ic, text, action) in enumerate(TILES):
            grid.addWidget(button(text, ic, lambda a=action: main.start_task(a), "tile"), i // 4, i % 4)
            grid.setColumnStretch(i % 4, 1)
        box.addLayout(grid)
        low = QHBoxLayout()
        low.setSpacing(16)
        card = QFrame()
        card.setObjectName("card")
        self.list = QVBoxLayout(card)
        self.list.setContentsMargins(20, 16, 20, 12)
        self.list.setSpacing(0)
        low.addWidget(card, 2)
        drop = DropBox()
        d = QVBoxLayout(drop)
        d.setContentsMargins(20, 24, 20, 24)
        d.setSpacing(10)
        d.addStretch()
        t = label("Upuść tu pliki", "h3")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.addWidget(t)
        t = label("Jeden plik otworzy się do edycji.\nKilka plików otworzy łączenie.", "muted")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.addWidget(t)
        d.addWidget(button("Otwórz plik", "open", main.ask_open, height=42), 0, Qt.AlignmentFlag.AlignCenter)
        d.addStretch()
        low.addWidget(drop, 1)
        box.addLayout(low)
        box.addStretch()
        self.setWidget(host)
        self.refresh()

    def _big(self, ic, title, sub, slot) -> QPushButton:
        b = button("", "", slot, "big")
        b.setAccessibleName(f"{title}. {sub}")
        row = QHBoxLayout(b)
        row.setContentsMargins(24, 14, 20, 14)
        row.setSpacing(18)
        pic = QLabel()
        pic.setPixmap(theme.pixmap(ic, 42))
        row.addWidget(pic)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, "h2"))
        col.addWidget(label(sub))
        row.addLayout(col, 1)
        for w in b.findChildren(QLabel):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            w.setStyleSheet("background:transparent" + (";font-size:21px;font-weight:650" if w.objectName() == "h2" else ""))
        return b

    def refresh(self) -> None:
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.list.addWidget(label("Ostatnie pliki", "h3"))
        self.list.addSpacing(8)
        files = [Path(p) for p in recent() if Path(p).exists()][:6]
        for p in files:
            b = button("", "", lambda p=p: self.main.open_file(p), "recent")
            b.setAccessibleName(p.name)
            b.setToolTip(str(p))
            row = QHBoxLayout(b)
            row.setContentsMargins(4, 0, 4, 0)
            name = label(p.name)
            name.setStyleSheet("font-weight:600")
            when = datetime.fromtimestamp(p.stat().st_mtime).strftime("%d.%m.%Y, %H:%M")
            row.addWidget(name, 1)
            row.addWidget(label(p.parent.name, "muted"))
            row.addSpacing(16)
            row.addWidget(label(when, "muted"))
            for w in b.findChildren(QLabel):
                w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.list.addWidget(b)
        if not files:
            self.list.addWidget(label("Tu pojawią się pliki, które otworzysz.", "muted"))
        self.list.addStretch()
