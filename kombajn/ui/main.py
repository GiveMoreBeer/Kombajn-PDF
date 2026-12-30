"""Okno główne."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCompleter, QFrame, QHBoxLayout, QLineEdit, QMainWindow, QMenu,
                               QPushButton, QStackedWidget, QTabBar, QVBoxLayout, QWidget)

from .. import __version__
from ..core import tools
from ..core.document import Document, PasswordNeeded, Restricted, save_pdf
from . import dialogs as dlg
from . import faults, theme
from .document import TOOLS, DocumentScreen
from .split import SplitScreen
from .start import Rail, StartScreen, add_recent
from .widgets import IMG, PDF_IMG, accept_copy, natural, ask_open, ask_save, error, info, local_files, plural, settings, tool
from .worker import RenderWorker, run_busy

ABOUT = f"""Kombajn PDF {__version__}

Działa offline: pliki nie opuszczają tego komputera.

Program korzysta z wolnego oprogramowania: PDFium (BSD/Apache 2.0), pikepdf i qpdf (MPL 2.0, Apache 2.0), Qt i PySide6 (LGPL 3), \
ReportLab (BSD), pyHanko (MIT), Pillow, NumPy oraz czcionek Liberation (SIL OFL).

Pełne teksty licencji są w folderze „licencje” obok programu."""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kombajn PDF")
        self.setAcceptDrops(True)
        self.setMinimumSize(1050, 600)
        self.resize(1280, 860)
        self.worker = RenderWorker(self)
        self.worker.start()
        host = QWidget()
        box = QVBoxLayout(host)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        head = QFrame()
        head.setObjectName("header")
        head.setFixedHeight(46)
        row = QHBoxLayout(head)
        row.setContentsMargins(6, 0, 12, 0)
        row.setSpacing(6)
        logo = QPushButton(" Kombajn PDF")
        logo.setObjectName("logo")
        logo.setIcon(theme.app_icon())
        logo.setToolTip("Nowa studnia albo osobny plik")
        logo.clicked.connect(self.show_start)
        row.addWidget(logo)
        self.tabs = QTabBar()
        self.tabs.setMovable(True)
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabBarClicked.connect(self._tab_changed)
        row.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignBottom)
        self.b_new = tool("plus", "Nowa studnia albo osobny plik", self.show_start)
        self.b_new.setIcon(theme.icon("plus", 20, "#FFFFFF"))
        self.b_new.setStyleSheet("QToolButton:hover{background:#34403A}")
        row.addWidget(self.b_new)
        row.addStretch(1)
        self.finder = QLineEdit()
        self.finder.setObjectName("finder")
        self.finder.setPlaceholderText("Znajdź funkcję (Ctrl+K)")
        self.finder.setAccessibleName("Znajdź funkcję")
        self.finder.setFixedWidth(230)
        row.addWidget(self.finder)
        about = tool("note", "O programie", lambda: info(self, ABOUT))
        about.setIcon(theme.icon("note", 20, "#FFFFFF"))
        about.setStyleSheet("QToolButton:hover{background:#34403A}")
        row.addWidget(about)
        box.addWidget(head)
        middle = QHBoxLayout()
        middle.setSpacing(0)
        self.rail = Rail(self)
        middle.addWidget(self.rail)
        self.stack = QStackedWidget()
        self.stack.currentChanged.connect(self._screen_changed)
        middle.addWidget(self.stack, 1)
        box.addLayout(middle, 1)
        self.setCentralWidget(host)
        self.start, self.split = StartScreen(self), SplitScreen(self)
        for w in (self.start, self.split):
            self.stack.addWidget(w)
        self._finder()
        for keys, slot in (("Ctrl+O", self.ask_open), ("Ctrl+K", self.finder.setFocus), ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex()))):
            QShortcut(QKeySequence(keys), self, slot)
        g = settings().value("geometry")
        if g:
            self.restoreGeometry(g)
        self.show_start()

    # --- wyszukiwarka funkcji -------------------------------------------------
    def _finder(self):
        self._finding = False
        self.actions_ = {"Dodaj pliki do studni": self.ask_add, "Podziel plik": self.open_split, "Otwórz plik": self.ask_open,
                         "Obrazy na PDF": lambda: self.start_task("images_to_pdf")}
        words = {"Dodaj pliki do studni": "połącz scal złącz merge", "Podziel plik": "potnij rozdziel split", "Otwórz plik": "", "Obrazy na PDF": "zdjęcia jpg png skan"}
        for tid, (tab, t) in TOOLS.items():
            self.actions_[t.name] = lambda tid=tid: self.start_task(tid)
            words[t.name] = t.words + " " + t.hint
        rows = [f"{name}  ·  {words[name].strip()}" if words[name].strip() else name for name in self.actions_]
        c = QCompleter(QStringListModel(rows, self), self)
        c.setFilterMode(Qt.MatchFlag.MatchContains)
        c.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        c.setMaxVisibleItems(12)
        c.popup().setMinimumWidth(460)
        c.activated.connect(self._found)
        self.finder.setCompleter(c)
        self.finder.returnPressed.connect(lambda: c.completionCount() and self.finder.text() and self._found(c.currentCompletion()))

    def _found(self, row):
        if self._finding:  # Enter na liście zgłasza się dwa razy
            return
        self._finding = True
        QTimer.singleShot(0, lambda: setattr(self, "_finding", False))
        fn = self.actions_.get(row.split("  ·  ")[0])
        QTimer.singleShot(0, self.finder.clear)
        if fn:
            QTimer.singleShot(0, fn)

    # --- ekrany -----------------------------------------------------------------
    @property
    def screen_(self) -> DocumentScreen | None:
        w = self.stack.currentWidget()
        return w if isinstance(w, DocumentScreen) else None

    @property
    def active(self) -> DocumentScreen | None:
        """Dokument z wybranej zakładki, także gdy widać łączenie lub dzielenie."""
        w = self.tabs.tabData(self.tabs.currentIndex())
        return w if isinstance(w, DocumentScreen) else None

    def _in_tabs(self) -> list[QWidget]:
        return [self.tabs.tabData(i) for i in range(self.tabs.count())]

    def documents(self) -> list[DocumentScreen]:
        return [w for w in self._in_tabs() if isinstance(w, DocumentScreen)]

    def _add_tab(self, i, w, name) -> None:
        self.tabs.blockSignals(True)
        i = self.tabs.insertTab(i, name)
        self.tabs.setTabData(i, w)
        x = tool("x", f"Zamknij {name}", lambda: self.close_tab(self._in_tabs().index(w)))
        x.setIcon(theme.icon("x", 14, "#87938D"))
        x.setFixedSize(24, 24)
        x.setStyleSheet("padding:0;border:0;border-radius:4px")
        self.tabs.setTabButton(i, QTabBar.ButtonPosition.RightSide, x)
        self.tabs.blockSignals(False)

    def show_start(self) -> None:
        """Zakładka z dużym polem na plik. Wczytany plik zajmuje jej miejsce."""
        if self.start not in self._in_tabs():
            self._add_tab(self.tabs.count(), self.start, "Studnia")
        self.start.refresh()
        self.show_screen(self.start)

    def show_screen(self, s) -> None:
        self.tabs.setCurrentIndex(self._in_tabs().index(s))
        self.stack.setCurrentWidget(s)
        self._screen_changed()

    def show_well(self) -> None:
        s = self.active
        if s is None:
            return self.show_start()
        self.show_screen(s)
        s.set_tab(0)

    def show_view(self) -> None:
        s = self.active
        if s is not None:
            page = s.grid.pages()
            self.show_screen(s)
            s.set_tab(s.view_tab)
            if page:
                s.view.go_to(page[0])

    def place_changed(self) -> None:
        w = self.stack.currentWidget()
        s = self.active
        self.rail.places["view"].setEnabled(s is not None)
        self.rail.mark("split" if w is self.split else
                       "view" if s is not None and s.center.currentWidget() is s.view else "well")

    def _screen_changed(self) -> None:
        self.place_changed()
        alone = self._in_tabs() == [self.start]
        if self.start in self._in_tabs():
            x = self.tabs.tabButton(self._in_tabs().index(self.start), QTabBar.ButtonPosition.RightSide)
            x.setVisible(not alone)
        self.b_new.setVisible(self.start not in self._in_tabs())

    def _tab_changed(self, i) -> None:
        if i >= 0 and self.tabs.tabData(i) is not None:
            self.stack.setCurrentWidget(self.tabs.tabData(i))

    def retitle(self, s) -> None:
        docs = self._in_tabs()
        if s in docs:
            i = docs.index(s)
            self.tabs.setTabText(i, ("• " if s.doc.modified else "") + s.name.replace("&", "&&"))
            self.tabs.setTabToolTip(i, str(s.doc.path or s.name))

    def close_tab(self, i) -> bool:
        if i < 0:
            return True
        s = self.tabs.tabData(i)
        if s is self.start:
            if self.documents():
                self.tabs.removeTab(i)
                self._tab_changed(self.tabs.currentIndex())
                self._screen_changed()
            return True
        if not s.can_close():
            return False
        if self.split.doc is s.doc:
            self.split.release()
        self.tabs.removeTab(self._in_tabs().index(s))
        self.stack.removeWidget(s)
        s.release()
        s.deleteLater()
        if self.tabs.count():
            self._tab_changed(self.tabs.currentIndex())
            self._screen_changed()
        else:
            self.show_start()
        return True

    # --- pliki --------------------------------------------------------------------
    def ask_password(self, name, wrong=False) -> str:
        d = dlg.PasswordDialog(self, name, wrong)
        return d.edit.text() if d.run() else ""

    def _load(self, path, fn):
        """fn(hasło) z pytaniem o hasło w razie potrzeby. None, gdy się nie uda."""
        password = ""
        while True:
            try:
                return run_busy(self, f"Otwieram {Path(path).name}…", lambda: fn(password))
            except PasswordNeeded:
                password = self.ask_password(Path(path).name, bool(password))
                if not password:
                    return None
            except (Restricted, ValueError) as e:
                error(self, str(e))
                return None
            except FileNotFoundError:
                error(self, f"Nie ma już takiego pliku:\n{path}")
                return None
            except Exception as e:
                error(self, f"Nie udało się otworzyć pliku {Path(path).name}. Może być uszkodzony.\n\n{e}")
                return None

    def load_source(self, path):
        return self._load(path, lambda pw: tools.load_as_pdf(path, pw))

    def ask_open(self) -> None:
        self.open_new(ask_open(self, True, PDF_IMG))

    def ask_add(self) -> None:
        s = self.active
        if s is None:
            return self.ask_open()
        self.show_well()
        s.ask_files()

    def open_new(self, files) -> DocumentScreen | None:
        """Pierwszy plik zaczyna nową studnię, następne do niej trafiają."""
        s, rest = None, list(files)
        while rest and s is None:
            s = self.open_file(rest.pop(0), well=True)
        if s and rest:
            s.add_files(rest)
        return s

    def open_file(self, path, well=False) -> DocumentScreen | None:
        path = Path(path)
        for s in self.documents():
            if s.doc.path and not s.doc.needs_name and s.doc.path.resolve() == path.resolve():
                if s.doc.modified:
                    self.show_screen(s)
                    return s
                self.close_tab(self._in_tabs().index(s))  # plik mógł się zmienić na dysku
                break
        if path.suffix.lower() in tools.IMAGES:
            src = self.load_source(path)
            if src is None:
                return None
            import io
            buf = io.BytesIO()
            src.save(buf)
            doc, name = Document(buf.getvalue()), path.stem + ".pdf"
        else:
            doc, name = self._load(path, lambda pw: Document.open(path, pw)), path.name
            if doc is None:
                return None
            add_recent(path)
        s = DocumentScreen(self, doc, name)
        self.stack.addWidget(s)
        old = self._in_tabs()
        i = old.index(self.start) if self.start in old else len(old)
        self._add_tab(i, s, name)
        if self.start in old:  # dokument zostaje w tej samej zakładce, w której był wczytany
            self.tabs.setCurrentIndex(i)
            self.tabs.removeTab(i + 1)
        self.retitle(s)
        self.show_screen(s)
        if well:
            s.set_tab(0)
        (s.grid if well else s.view).setFocus()
        return s

    def saved(self, path) -> None:
        add_recent(path)

    # --- zadania --------------------------------------------------------------------
    def open_split(self, screen=None, ask=False) -> None:
        if screen is None and not ask:
            screen = self.active
        if screen is not None:
            self.split.set_document(screen.doc, screen.name, False)
        else:
            names = ask_open(self, title="Wybierz plik do podziału")
            if not names:
                return
            doc = self._load(names[0], lambda pw: Document.open(names[0], pw))
            if doc is None:
                return
            self.split.set_document(doc, Path(names[0]).name, True)
        self.stack.setCurrentWidget(self.split)

    def open_batch(self) -> None:
        d = dlg.BatchDialog(self)
        if not d.run():
            return
        files = d.files()
        try:
            errors = run_busy(self, "Pracuję na plikach…", lambda pr: tools.batch(files, d.operation, Path(d.folder), pr), True)
        except Exception as e:
            return error(self, str(e))
        text = f"Gotowe: {plural(len(files) - len(errors), 'plik', 'pliki', 'plików')} z {len(files)}.\n{d.folder}"
        if errors:
            text += "\n\nNie udało się:\n" + "\n".join(f"{p.name}: {e}" for p, e in errors[:15])
        info(self, text)

    def start_task(self, task: str) -> None:
        if task == "batch":
            return self.open_batch()
        if task == "images_to_pdf":
            names = ask_open(self, True, IMG, "Wybierz obrazy")
            if not names:
                return
            self.open_new(names)
            return
        s = self.active
        if s is not None:
            self.show_screen(s)
        else:
            names = ask_open(self)
            s = self.open_file(names[0]) if names else None
        if s is None:
            return
        if task == "extract" and len(s.selected_pages()) > 1:
            return s.do_extract()
        if task == "extract":
            s.set_tab(0)
            s.message.setText("Zaznacz strony, a potem kliknij Wydziel.")
            if s.doc.page_count > 1 and len(s.grid.pages()) <= 1:
                return
        s.run_tool(task)

    # --- przeciąganie plików na okno ---------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and local_files(e.mimeData()) and not QApplication.activeModalWidget():
            self.start.highlight(True)
            if self.screen_:
                self.screen_.message.setText("Upuść, żeby dodać na końcu studni. Na pasku zakładek: otwórz osobno.")
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.start.highlight(False)
        if self.screen_:
            self.screen_.update_state()

    def dropEvent(self, e):
        self.start.highlight(False)
        files = local_files(e.mimeData())
        accept_copy(e)
        apart = e.position().y() < self.centralWidget().layout().itemAt(0).widget().height()  # pasek zakładek
        QTimer.singleShot(0, lambda: self.open_many(files, apart))

    def open_many(self, files, apart=False) -> None:
        """Pliki upuszczone na okno: do otwartej studni albo do nowej."""
        files = sorted(files, key=natural)  # Eksplorator podaje je w przypadkowej kolejności
        s = self.active
        if self.stack.currentWidget() is self.split:
            s = self.open_new(files)
            if s:
                self.open_split(s)
        elif s is not None and not apart and not s.doc.readonly:
            s.add_files(files)
        else:
            self.open_new(files)

    def closeEvent(self, e):
        for s in list(self.documents()):
            if s.doc.modified or s.doc.path is None:
                if not self.close_tab(self._in_tabs().index(s)):
                    return e.ignore()
        settings().setValue("geometry", self.saveGeometry())
        self.split.release()
        for s in self.documents():
            s.release()
        self.worker.stop()
        e.accept()


def selftest(folder: str) -> int:
    """Sprawdzenie gotowego programu po zbudowaniu: `KombajnPDF --selftest folder`."""
    import time
    import traceback
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(0.005)
    try:
        import pikepdf
        from ..core import annots, forms, redact, sign  # noqa: F401  (czy moduły są w paczce)
        pdf = pikepdf.new()
        for _ in range(4):
            pdf.add_blank_page(page_size=(595, 842))
        for i in range(4):
            annots.add_text(pdf, i, 70, 80, f"Strona {i + 1}: zażółć gęślą jaźń", 18)
        forms.create_field(pdf, 0, "text", (70, 140, 300, 164), "Imię")
        save_pdf(pdf, out / "Próba.pdf")
        w = MainWindow()
        w.resize(1280, 840)
        w.show()
        wait(700)
        w.grab().save(str(out / "start.png"))
        s = w.open_file(out / "Próba.pdf")
        s.edit("t", lambda p: forms.set_field(p, 0, 1, "Łucja"))
        wait(1200)
        w.grab().save(str(out / "dokument.png"))
        s.set_tab(0)
        wait(900)
        w.grab().save(str(out / "strony.png"))
        s.edit("flat", annots.flatten)
        renderer = s.doc.renderer
        s.edit("r", lambda p: redact.redact(p, renderer, {0: [renderer.search(0, "gęślą")[0][0]]}))
        assert "gęślą" not in s.doc.renderer.text(0) and "Łucja" in s.doc.renderer.text(0)
        assert s.save()
        w.close()
        (out / "wynik.txt").write_text("OK", encoding="utf-8")
        return 0
    except BaseException:
        (out / "wynik.txt").write_text(traceback.format_exc(), encoding="utf-8")
        return 1


def run(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    app = QApplication(argv[:1])
    app.setApplicationName("KombajnPDF")
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyleSheet(theme.STYLE)
    app.setWindowIcon(theme.app_icon())
    if "--selftest" in argv:
        return selftest(argv[argv.index("--selftest") + 1])
    faults.install()
    w = MainWindow()
    w.show()
    if "--starttest" in argv:  # pomiar czasu: zamknij zaraz po narysowaniu okna
        QTimer.singleShot(0, w.close)
        return app.exec()
    files = [a for a in argv[1:] if not a.startswith("--")]
    if files:
        QTimer.singleShot(0, lambda: w.open_new(files) if len(files) > 1 or "--merge" in argv else w.open_file(files[0]))
    return app.exec()
