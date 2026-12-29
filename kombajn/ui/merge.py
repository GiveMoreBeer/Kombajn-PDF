"""Ekran łączenia plików."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QVBoxLayout, QWidget)

from ..core import tools
from ..core.document import PasswordNeeded, save_pdf
from ..core.render import Renderer
from . import theme
from .faults import after_drag, dragging
from .widgets import (PDF_IMG, ask_open, ask_save, button, error, label, local_files, pages_word, plural, tool)
from .worker import run_busy, to_image
from PySide6.QtGui import QPixmap


class Source:
    def __init__(self, path, pdf):
        self.path, self.pdf, self.pages, self.thumbs = Path(path), pdf, len(pdf.pages), []


class FileList(QListWidget):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSpacing(5)

    def startDrag(self, actions):
        with dragging():
            super().startDrag(actions)

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            files = local_files(e.mimeData())
            after_drag(lambda: self.screen.add(files))
            return
        src, pos = self.currentRow(), e.position().toPoint()
        item = self.itemAt(pos)
        dst = self.count() if item is None else self.row(item) + (pos.y() > self.visualItemRect(item).center().y())
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        after_drag(lambda: self.screen.move(src, dst - (dst > src)))


class MergeScreen(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.sources = main, []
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
        row.addWidget(label("Połącz pliki", "h2"))
        row.addWidget(label("Ustaw kolejność od góry do dołu", "muted"))
        row.addStretch()
        row.addWidget(button("Wyczyść", "", self.clear))
        row.addWidget(button("Dodaj pliki", "plus", self.ask))
        box.addWidget(bar)
        split = QHBoxLayout()
        split.setSpacing(0)
        left = QVBoxLayout()
        left.setContentsMargins(18, 14, 18, 18)
        self.list = FileList(self)
        left.addWidget(self.list, 1)
        self.hint = label("Upuść tu pliki PDF lub obrazy", "muted")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setMinimumHeight(64)
        self.hint.setStyleSheet("border:2px dashed #87938D;border-radius:8px")
        left.addWidget(self.hint)
        split.addLayout(left, 1)
        side = QFrame()
        side.setObjectName("panel")
        side.setFixedWidth(290)
        s = QVBoxLayout(side)
        s.setContentsMargins(22, 22, 22, 22)
        s.setSpacing(12)
        s.addWidget(label("Nowy plik", "h3"))
        s.addWidget(label("Nazwa"))
        self.name = QLineEdit("Połączone.pdf")
        self.name.setAccessibleName("Nazwa nowego pliku")
        s.addWidget(self.name)
        self.marks = QCheckBox("Dodaj zakładkę do każdego pliku")
        self.marks.setChecked(True)
        self.same = QCheckBox("Dopasuj strony do jednego\nformatu")
        s.addWidget(self.marks)
        s.addWidget(self.same)
        s.addWidget(label("Pliki źródłowe pozostaną bez zmian.", "muted", True))
        s.addStretch()
        self.go = button("", "", self.run, "primary", 50)
        s.addWidget(self.go)
        split.addWidget(side)
        box.addLayout(split, 1)
        self.setAcceptDrops(True)
        self.rebuild()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        e.acceptProposedAction()
        files = local_files(e.mimeData())
        after_drag(lambda: self.add(files))

    def ask(self) -> None:
        self.add(ask_open(self, True, PDF_IMG, "Wybierz pliki do połączenia"))

    def add(self, paths) -> None:
        failed = []
        for p in paths:
            password = ""
            while True:
                try:
                    self.sources.append(Source(p, run_busy(self, f"Wczytuję {Path(p).name}…",
                                                           lambda: tools.load_as_pdf(p, password))))
                except PasswordNeeded:
                    password = self.main.ask_password(Path(p).name, bool(password))
                    if password:
                        continue
                    failed.append(f"{Path(p).name}: potrzebne jest hasło")
                except Exception as e:
                    failed.append(f"{Path(p).name}: {e}")
                break
        self.rebuild()
        if failed:
            error(self, "Nie udało się dodać:\n\n" + "\n".join(failed))

    def add_document(self, doc, name) -> None:
        """Dodaje otwarty dokument razem z niezapisanymi zmianami."""
        import io
        import pikepdf
        if doc.readonly and not doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie stron.")
        self.sources.append(Source(doc.path or name, pikepdf.open(io.BytesIO(doc.data))))
        self.rebuild()

    def _thumbs(self, src: Source) -> list[QPixmap]:
        if not src.thumbs:
            import io
            from ..core import pages
            buf = io.BytesIO()
            pages.extract(src.pdf, range(min(3, src.pages))).save(buf)
            r = Renderer(buf.getvalue())
            try:
                for i in range(r.count):
                    img = to_image(r.bitmap(i, 0.3))
                    pm = QPixmap.fromImage(img.scaled(104, 132, Qt.AspectRatioMode.KeepAspectRatio,
                                                      Qt.TransformationMode.SmoothTransformation))
                    pm.setDevicePixelRatio(2)
                    src.thumbs.append(pm)
            finally:
                r.close()
        return src.thumbs

    def rebuild(self) -> None:
        self.list.clear()
        for i, src in enumerate(self.sources):
            card = QFrame()
            card.setObjectName("card")
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 8, 12, 8)
            row.setSpacing(12)
            nr = label(str(i + 1), "h2")
            nr.setFixedWidth(30)
            row.addWidget(nr)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addStretch()
            name = label(src.path.name)
            name.setStyleSheet("font-weight:600;font-size:15px")
            name.setToolTip(str(src.path))
            col.addWidget(name)
            col.addWidget(label(pages_word(src.pages), "muted"))
            col.addStretch()
            row.addLayout(col, 1)
            try:
                for pm in self._thumbs(src):
                    pic = QLabel()
                    pic.setPixmap(pm)
                    pic.setStyleSheet("border:1px solid #BCC5C0")
                    row.addWidget(pic)
            except Exception:  # brak podglądu nie blokuje łączenia
                pass
            more = label(f"+ {src.pages - 3}" if src.pages > 3 else "", "muted")
            more.setFixedWidth(46)
            row.addWidget(more)
            up = tool("up", "Przesuń wyżej", lambda i=i: self.move(i, i - 1))
            down = tool("down", "Przesuń niżej", lambda i=i: self.move(i, i + 1))
            up.setEnabled(i > 0)
            down.setEnabled(i < len(self.sources) - 1)
            for b in (up, down, tool("x", "Usuń z listy", lambda i=i: self.remove(i))):
                b.setFixedSize(38, 38)
                row.addWidget(b)
            item = QListWidgetItem()
            item.setSizeHint(QSize(100, 92))
            self.list.addItem(item)
            self.list.setItemWidget(item, card)
        n, total = len(self.sources), sum(s.pages for s in self.sources)
        self.go.setEnabled(n > 1)
        self.go.setText(f"Połącz {plural(n, 'plik', 'pliki', 'plików')} ({pages_word(total)})" if n > 1
                        else "Dodaj co najmniej 2 pliki")
        self.hint.setText("Upuść tu kolejne pliki PDF lub obrazy" if n else "Upuść tu pliki PDF lub obrazy")

    def move(self, a, b) -> None:
        if 0 <= a < len(self.sources) and 0 <= b < len(self.sources) and a != b:
            self.sources.insert(b, self.sources.pop(a))
            self.rebuild()
            self.list.setCurrentRow(b)

    def remove(self, i) -> None:
        self.sources.pop(i).pdf.close()
        self.rebuild()

    def clear(self) -> None:
        self.sources.clear()
        self.rebuild()

    def run(self) -> None:
        name = self.name.text().strip() or "Połączone.pdf"
        path = ask_save(self, name if name.lower().endswith(".pdf") else name + ".pdf")
        if not path:
            return
        src = [(s.path.stem, s.pdf) for s in self.sources]
        marks, same = self.marks.isChecked(), self.same.isChecked()
        try:
            run_busy(self, "Łączę pliki…", lambda: save_pdf(tools.merge(src, bookmarks=marks, same_size=same), path))
        except Exception as e:
            return error(self, f"Nie udało się połączyć plików.\n\n{e}")
        self.clear()
        self.main.open_file(path)
