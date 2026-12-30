"""Drobne wspólne elementy."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QFileDialog, QHBoxLayout, QLabel, QLayout, QMessageBox, QPushButton,
                               QToolButton, QWidget)

from . import theme

PDF = "Pliki PDF (*.pdf)"
PDF_IMG = "PDF i obrazy (*.pdf *.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"
IMG = "Obrazy (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"


def settings() -> QSettings:
    return QSettings("KombajnPDF", "KombajnPDF")


def label(text, name="", wrap=False) -> QLabel:
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def button(text, icon="", slot=None, name="", height=0) -> QPushButton:
    b = QPushButton((" " if icon else "") + text)
    b.setObjectName(name)
    if icon:
        b.setIcon(theme.icon(icon))
        b.setIconSize(QSize(20, 20))
    if height:
        b.setStyleSheet(f"min-height:{height - 2}px")
    if slot:
        b.clicked.connect(lambda: slot())
    return b


def tool(icon, tip, slot=None, text="") -> QToolButton:
    b = QToolButton()
    b.setIcon(theme.icon(icon))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tip)
    b.setAccessibleName(text or tip)
    if text:
        b.setText(" " + text)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    if slot:
        b.clicked.connect(lambda: slot())
    return b


def folder() -> str:
    return settings().value("folder", str(Path.home()))


def remember(path) -> None:
    settings().setValue("folder", str(path if Path(path).is_dir() else Path(path).parent))


def ask_open(parent, many=False, flt=PDF, title="Otwórz") -> list[str]:
    if many:
        names, _ = QFileDialog.getOpenFileNames(parent, title, folder(), flt)
    else:
        name, _ = QFileDialog.getOpenFileName(parent, title, folder(), flt)
        names = [name] if name else []
    if names:
        remember(names[0])
    return names


def ask_save(parent, name: str, flt=PDF, title="Zapisz jako") -> str:
    path, _ = QFileDialog.getSaveFileName(parent, title, str(Path(folder()) / name), flt)
    if path:
        ext = flt[flt.index("*.") + 1:].split(")")[0].split()[0]
        if Path(path).suffix.lower() != ext:  # także „Umowa nr 1.2”
            path += ext
            if Path(path).exists() and not confirm(parent, f"Plik {Path(path).name} już istnieje. Zastąpić go?", "Zastąp"):
                return ""
        remember(path)
    return path


def ask_folder(parent, title="Wybierz folder") -> str:
    path = QFileDialog.getExistingDirectory(parent, title, folder())
    if path:
        remember(path)
    return path


def error(parent, text: str) -> None:
    QMessageBox.warning(parent, "Kombajn PDF", text)


def info(parent, text: str) -> None:
    QMessageBox.information(parent, "Kombajn PDF", text)


def confirm(parent, text: str, yes: str, no="Anuluj") -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, "Kombajn PDF", text, parent=parent)
    ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is ok


def plural(n: int, one: str, few: str, many: str) -> str:
    word = one if n == 1 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many
    return f"{n} {word}"


def pages_word(n: int) -> str:
    return plural(n, "strona", "strony", "stron")


def local_files(mime) -> list[str]:
    from ..core.tools import IMAGES
    names = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
    return [n for n in names if Path(n).suffix.lower() in (".pdf", *IMAGES)]


def natural(path) -> list:
    """Skan 2 przed Skan 10."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", Path(path).name.casefold()) if x]


def accept_copy(e) -> None:
    """Przyjmuje upuszczone pliki. Zawsze jako kopię, żeby Eksplorator nie usunął oryginału."""
    e.setDropAction(Qt.DropAction.CopyAction)
    e.accept()


class Colors(QWidget):
    """Próbki kolorów i dowolny kolor."""
    def __init__(self, colors, current, changed):
        super().__init__()
        self.changed, self.buttons = changed, []
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        for name, c in colors:
            b = QPushButton()
            b.setFixedSize(34, 34)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, c=c: self.pick(c))
            self.buttons.append((b, c))
            box.addWidget(b)
        more = QPushButton("…")
        more.setFixedSize(34, 34)
        more.setStyleSheet("padding:0;min-height:0")
        more.setToolTip("Inny kolor")
        more.setAccessibleName("Inny kolor")
        more.clicked.connect(self._other)
        box.addWidget(more)
        box.addStretch()
        self.current = current
        self._paint()

    def pick(self, c):
        self.current = c
        self._paint()
        self.changed(c)

    def _other(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self.current), self, "Wybierz kolor")
        if c.isValid():
            self.pick((c.redF(), c.greenF(), c.blueF()))

    def _paint(self):
        for b, c in self.buttons:
            on = max(abs(x - y) for x, y in zip(c, self.current)) < 0.01
            b.setStyleSheet(f"min-height:0;padding:0;background:{QColor.fromRgbF(*c).name()};"
                            f"border:{'3px solid ' + theme.INK if on else '1px solid #87938D'};")


class Flow(QLayout):
    """Układ zawijający przyciski do następnego wiersza na wąskim ekranie."""
    def __init__(self, parent=None, spacing=3):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)

    def addItem(self, item): self._items.append(item)
    def count(self): return len(self._items)
    def itemAt(self, i): return self._items[i] if 0 <= i < len(self._items) else None
    def takeAt(self, i): return self._items.pop(i) if 0 <= i < len(self._items) else None
    def expandingDirections(self): return Qt.Orientation(0)
    def hasHeightForWidth(self): return True
    def heightForWidth(self, w): return self._do(QRect(0, 0, w, 0), False)
    def sizeHint(self): return self.minimumSize()

    def minimumSize(self):
        m = self.contentsMargins()
        s = QSize()
        for i in self._items:
            s = s.expandedTo(i.minimumSize())
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, True)

    def _do(self, rect, apply):
        m = self.contentsMargins()
        x, y, row = rect.x() + m.left(), rect.y() + m.top(), 0
        for i in self._items:
            s = i.sizeHint()
            if x + s.width() > rect.right() - m.right() and row:
                x, y, row = rect.x() + m.left(), y + row + self.spacing(), 0
            if apply:
                i.setGeometry(QRect(QPoint(x, y), s))
            x += s.width() + self.spacing()
            row = max(row, s.height())
        return y + row - rect.y() + m.bottom()
