"""Ekran dzielenia pliku."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QListWidget, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from ..core import content, pages, tools
from ..core.geometry import PageGeometry
from . import theme
from .widgets import ask_folder, button, confirm, error, label, plural
from .worker import run_busy

TINTS = [("#FFF0BF", "#C99700"), ("#D3DEE6", "#35607D")]


class CutBoard(QWidget):
    """Strony z nożyczkami pomiędzy nimi. Rysuje tylko widoczny fragment."""
    toggled = Signal(int)
    PAGE, CUT, PAD = QSize(104, 142), 42, 18

    def __init__(self, worker):
        super().__init__()
        self.worker, self.doc, self.images, self.part_of, self.cuts, self.focus = worker, None, {}, [], set(), 1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Strony dokumentu. Strzałki wybierają miejsce, spacja dodaje lub usuwa cięcie.")
        worker.done.connect(self._arrived)

    def set_document(self, doc):
        self.worker.cancel(self)
        self.doc, self.images = doc, {}
        self.sizes = [PageGeometry.of(p).size for p in doc.pdf.pages]
        self.updateGeometry()
        self._fit()

    def show_parts(self, parts):
        self.part_of = [None] * len(self.sizes)
        for i, part in enumerate(parts):
            for p in part:
                self.part_of[p] = i
        self.cuts = {i + 1 for i in range(len(self.sizes) - 1) if self.part_of[i] != self.part_of[i + 1]}
        self.update()

    def _cell(self):
        return QSize(self.PAGE.width() + 20 + self.CUT, self.PAGE.height() + 66)

    def _columns(self):
        return max(1, (self.width() - 2 * self.PAD) // self._cell().width())

    def _fit(self):
        if self.doc:
            rows = -(-len(self.sizes) // self._columns())
            self.setMinimumHeight(rows * self._cell().height() + 2 * self.PAD)

    def resizeEvent(self, e):
        self._fit()

    def _rect(self, i) -> QRect:
        c = self._cell()
        return QRect(self.PAD + i % self._columns() * c.width(), self.PAD + i // self._columns() * c.height(),
                     self.PAGE.width() + 20, self.PAGE.height() + 52)

    def _button(self, i) -> QRect:
        r = self._rect(i)
        return QRect(r.right() + 6, r.center().y() - 16, 32, 32)

    def paintEvent(self, e):
        if not self.doc:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        c, n = self._cell(), len(self.sizes)
        first = max(0, (e.rect().top() - self.PAD) // c.height()) * self._columns()
        last = min(n, ((e.rect().bottom() - self.PAD) // c.height() + 1) * self._columns())
        dpr = self.devicePixelRatioF()
        for i in range(first, last):
            r, part = self._rect(i), self.part_of[i] if i < len(self.part_of) else None
            bg, edge = TINTS[part % 2] if part is not None else ("#F6F8F6", "#AEB8B2")
            p.fillRect(r, QColor(bg))
            p.fillRect(QRect(r.x(), r.y(), r.width(), 4), QColor(edge))
            w, h = self.sizes[i]
            k = min(self.PAGE.width() / w, self.PAGE.height() / h)
            pr = QRectF(r.center().x() - w * k / 2, r.y() + 10 + (self.PAGE.height() - h * k) / 2, w * k, h * k)
            p.fillRect(pr, Qt.GlobalColor.white)
            if i in self.images:
                p.drawPixmap(pr, self.images[i], QRectF(self.images[i].rect()))
            else:
                self.worker.request((self, id(self.doc.renderer), i), self.doc.renderer, i, k * dpr, 1)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor("#AEB8B2"))
            p.drawRect(pr)
            p.setPen(QColor(theme.INK))
            p.drawText(QRect(r.x(), r.bottom() - 40, r.width(), 18), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            f = p.font()
            f.setBold(True)
            f.setPixelSize(12)
            p.save()
            p.setFont(f)
            p.drawText(QRect(r.x(), r.bottom() - 22, r.width(), 18), Qt.AlignmentFlag.AlignCenter,
                       f"Plik {part + 1}" if part is not None else "pominięta")
            p.restore()
            if i < n - 1:
                b, on = self._button(i), i + 1 in self.cuts
                p.setPen(QColor("#1F6FB2") if self.hasFocus() and self.focus == i + 1 else QColor("#87938D"))
                p.setBrush(QColor(theme.INK if on else "white"))
                p.drawEllipse(b)
                p.drawPixmap(b.x() + 7, b.y() + 7, theme.pixmap("cut", 18, theme.YELLOW if on else theme.INK))
                if self.hasFocus() and self.focus == i + 1:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(b.adjusted(-3, -3, 3, 3))

    def _arrived(self, key, image):
        if key[0] is self and self.doc and key[1] == id(self.doc.renderer):
            self.images[key[2]] = QPixmap.fromImage(image)
            self.update(self._rect(key[2]))

    def _hit(self, pos: QPoint):
        return next((i + 1 for i in range(len(self.sizes) - 1) if self._button(i).adjusted(-5, -8, 5, 8).contains(pos)), None)

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.doc and self._hit(e.position().toPoint())
                       else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, e):
        hit = self._hit(e.position().toPoint()) if self.doc else None
        if hit:
            self.focus = hit
            self.toggled.emit(hit)

    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: self._columns(), Qt.Key.Key_Up: -self._columns()}.get(e.key())
        if step and self.doc:
            self.focus = max(1, min(len(self.sizes) - 1, self.focus + step))
            self.update()
        elif e.key() == Qt.Key.Key_Space and self.doc and len(self.sizes) > 1:
            self.toggled.emit(self.focus)
        else:
            super().keyPressEvent(e)


class SplitScreen(QWidget):
    MODES = [("cuts", "W miejscach cięcia"), ("every", "Co kilka stron"), ("marks", "Według zakładek"),
             ("single", "Każda strona osobno"), ("ranges", "Wybrane zakresy")]

    def __init__(self, main):
        super().__init__()
        self.main, self.doc, self.stem, self.cuts, self.mode = main, None, "", set(), "cuts"
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(22, 12, 22, 12)
        row.setSpacing(14)
        self.title = label("Podziel plik", "h2")
        row.addWidget(self.title)
        row.addWidget(label("Kliknij nożyczki między stronami, żeby dodać lub usunąć cięcie", "muted"))
        row.addStretch()
        row.addWidget(button("Inny plik", "open", lambda: main.open_split(ask=True)))
        box.addWidget(bar)
        split = QHBoxLayout()
        split.setSpacing(0)
        self.board = CutBoard(main.worker)
        self.board.toggled.connect(self.toggle)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.board)
        self.board.setObjectName("ground")
        split.addWidget(area, 1)
        side = QFrame()
        side.setObjectName("panel")
        side.setFixedWidth(290)
        s = QVBoxLayout(side)
        s.setContentsMargins(22, 20, 22, 22)
        s.setSpacing(8)
        s.addWidget(label("Sposób podziału", "h3"))
        self.group = QButtonGroup(self)
        self.buttons = {}
        self.every = QSpinBox(minimum=1, maximum=9999, value=2)
        self.every.setPrefix("co ")
        self.every.setSuffix(" str.")
        self.every.valueChanged.connect(self.update_parts)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("np. 1-3, 5, 8-")
        self.ranges.setAccessibleName("Zakresy stron")
        self.ranges.textChanged.connect(self.update_parts)
        for key, text in self.MODES:
            b = button(text, "", lambda k=key: self.set_mode(k), "choice")
            b.setCheckable(True)
            self.group.addButton(b)
            self.buttons[key] = b
            s.addWidget(b)
            if key == "every":
                s.addWidget(self.every)
            if key == "ranges":
                s.addWidget(self.ranges)
        s.addSpacing(8)
        s.addWidget(label("Powstaną", "h3"))
        self.list = QListWidget()
        self.list.setStyleSheet("background:white")
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        s.addWidget(self.list, 1)
        self.note = label("", "muted", True)
        s.addWidget(self.note)
        self.go = button("", "", self.run, "primary", 50)
        s.addWidget(self.go)
        split.addWidget(side)
        box.addLayout(split, 1)

    def set_document(self, doc, name: str, owned: bool) -> None:
        self.release()
        self.doc, self.stem, self.owned, self.cuts = doc, Path(name).stem, owned, set()
        self.title.setText(f"Podziel: {name}" if len(name) < 45 else f"Podziel: {name[:42]}…")
        if doc.foreign:  # studnia dzieli się z powrotem na pliki
            own = [o for o in doc.owners]
            for i, o in enumerate(own):
                own[i] = o or (own[i - 1] if i else None)
            self.starts = [i for i in range(1, len(own)) if own[i] != own[i - 1]]
        else:
            self.starts = sorted({b.page for b in content.bookmarks(doc.pdf) if b.page})
        self.buttons["marks"].setText("Według plików" if doc.foreign else "Według zakładek")
        self.buttons["marks"].setEnabled(bool(self.starts))
        self.buttons["marks"].setToolTip("" if self.starts else "Ten plik nie ma zakładek")
        self.board.set_document(doc)
        self.set_mode("cuts")

    def release(self) -> None:
        if self.doc is not None and self.owned:
            self.main.worker.cancel(self.board)
            self.doc.close()
        self.doc = self.board.doc = None

    def set_mode(self, mode) -> None:
        self.mode = mode
        self.buttons[mode].setChecked(True)
        self.every.setVisible(mode == "every")
        self.ranges.setVisible(mode == "ranges")
        self.update_parts()

    def toggle(self, i) -> None:
        self.cuts = set(self.board.cuts) ^ {i}
        self.set_mode("cuts")

    def parts(self) -> list[list[int]]:
        n = self.doc.page_count
        if self.mode == "ranges":
            return pages.parse_ranges(self.ranges.text(), n)
        cuts = {"cuts": self.cuts, "single": range(1, n), "marks": self.starts,
                "every": range(self.every.value(), n, self.every.value())}[self.mode]
        edges = [0, *sorted(cuts), n]
        return [list(range(a, b)) for a, b in zip(edges, edges[1:]) if b > a]

    def update_parts(self) -> None:
        if self.doc is None:
            return
        self.note.setText("")
        try:
            parts = self.parts()
        except ValueError as e:
            parts = []
            if self.ranges.text().strip():
                self.note.setText(str(e))
        self.board.show_parts(parts)
        self.list.clear()
        for i, p in enumerate(parts[:500]):
            self.list.addItem(f"Część {i+1}:  str. {p[0]+1}" + (f"–{p[-1]+1}" if len(p) > 1 else ""))
        ok = len(parts) > 1 or self.mode == "ranges" and len(parts) == 1
        self.go.setEnabled(ok)
        self.go.setText(f"Zapisz {plural(len(parts), 'plik', 'pliki', 'plików')}" if ok else "Wybierz miejsce cięcia")

    def run(self) -> None:
        if self.doc.readonly and not self.doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie stron.")
        folder = ask_folder(self, "Gdzie zapisać części?")
        if not folder:
            return
        parts = self.parts()
        try:
            out = run_busy(self, "Dzielę plik…", lambda progress: tools.split(
                self.doc.pdf, parts, Path(folder), self.stem, progress), progress=True)
        except Exception as e:
            return error(self, f"Nie udało się podzielić pliku.\n\n{e}")
        if confirm(self, f"Zapisano {plural(len(out), 'plik', 'pliki', 'plików')} w folderze:\n{folder}",
                   "Pokaż folder", "Zamknij"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
