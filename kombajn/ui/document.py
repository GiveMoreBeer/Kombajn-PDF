"""Ekran otwartego dokumentu: zakładki, narzędzia, podgląd, panel."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter, QShortcut
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLineEdit, QMenu, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QTabWidget, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import annots, compress, content, forms, pages, redact, sign, tools, well
from ..core.document import Document, Restricted, save_pdf, write_atomic
from ..core.geometry import PageGeometry
from . import dialogs as dlg
from . import theme
from .thumbs import ThumbList, file_color
from .view import PageView
from .widgets import (IMG, PDF_IMG, Colors, Flow, ask_folder, ask_open, ask_save, button, confirm, error, info, label,
                      plural, tool)
from .worker import run_busy, to_image


@dataclass(frozen=True)
class Tool:
    id: str
    icon: str
    name: str
    hint: str
    mode: bool = False   # True: praca myszą na stronie, False: działa od razu
    words: str = ""      # dodatkowe słowa dla wyszukiwarki


TABS: list[tuple[str, list[list[Tool]]]] = [
    ("Studnia", [[
        Tool("insert", "plus", "Wstaw", "Dodaj pustą stronę, obraz lub strony z innego pliku.", words="dodaj stronę pusta"),
        Tool("delete", "trash", "Usuń", "Usuń zaznaczone strony."),
        Tool("extract", "extract", "Wydziel", "Zapisz zaznaczone strony jako osobny plik.", words="wyodrębnij wytnij wybierz strony"),
        Tool("rotate_left", "undo", "Obróć w lewo", "Obróć zaznaczone strony o 90° w lewo."),
        Tool("rotate", "rotate", "Obróć w prawo", "Obróć zaznaczone strony o 90° w prawo."),
        Tool("crop", "crop", "Kadruj", "Zaznacz obszar, który ma zostać widoczny.", True, "przytnij marginesy"),
        Tool("uncrop", "fit", "Cofnij kadr", "Przywróć pełny rozmiar zaznaczonych stron."),
        Tool("same_size", "width", "Jeden format", "Dopasuj wszystkie strony do formatu pierwszej strony.", words="rozmiar a4 dopasuj")]]),
    ("Edycja", [[
        Tool("text", "text", "Tekst", "Kliknij miejsce na stronie i zacznij pisać. Kliknięcie obok kończy pisanie.", True, "dodaj napis"),
        Tool("image", "image", "Obraz", "Wybierz obraz, potem ustaw go na stronie i zmień rozmiar.", words="zdjęcie logo grafika"),
        Tool("link", "link", "Link", "Zaznacz obszar, który ma być klikalny.", True, "odnośnik"),
        Tool("bookmark", "bookmark", "Zakładka", "Dodaj bieżącą stronę do spisu zakładek.", words="spis treści")], [
        Tool("watermark", "water", "Znak wodny", "Tekst lub obraz na wybranych stronach."),
        Tool("header", "header", "Nagłówek i stopka", "Stały tekst na górze i dole stron."),
        Tool("number", "num", "Numeracja", "Ponumeruj strony.", words="numery stron")]]),
    ("Komentarze", [[
        Tool("mark", "mark", "Zakreśl", "Przeciągnij po tekście.", True, "podkreśl marker"),
        Tool("note", "note", "Notatka", "Kliknij miejsce, w którym ma być uwaga.", True, "komentarz")], [
        Tool("shape", "shape", "Kształty", "Przeciągnij, aby narysować kształt.", True, "prostokąt elipsa linia strzałka"),
        Tool("ink", "pen", "Rysuj", "Rysuj myszą, piórem lub palcem.", True, "ołówek"),
        Tool("stamp", "stamp", "Pieczątka", "Kliknij miejsce, w którym ma stanąć pieczątka.", True, "stempel")]]),
    ("Formularz", [[
        Tool("fill", "form", "Wypełnij", "Kliknij niebieskie pole i wpisz dane. Tab przechodzi do następnego.", True)], [
        Tool("field_text", "text", "Pole tekstowe", "Przeciągnij, aby narysować pole.", True, "utwórz formularz"),
        Tool("field_check", "check", "Pole wyboru", "Kliknij miejsce na kwadrat wyboru.", True, "checkbox"),
        Tool("field_choice", "list", "Lista", "Przeciągnij, aby narysować listę.", True, "rozwijana")], [
        Tool("flatten", "flat", "Spłaszcz", "Zamień pola i komentarze na zwykłą treść strony.")]]),
    ("Podpis i ochrona", [[
        Tool("sign", "sign", "Podpis odręczny", "Narysuj podpis, a potem ustaw go na stronie.", words="podpisz"),
        Tool("cert", "cert", "Podpis certyfikatem", "Zaznacz miejsce na podpis. Potrzebny jest plik .p12 lub .pfx.", True, "elektroniczny kwalifikowany")], [
        Tool("password", "lock", "Hasło", "Zaszyfruj plik hasłem.", words="szyfrowanie zabezpiecz"),
        Tool("redact", "redact", "Zaczernij", "Zaznacz dane, które mają trwale zniknąć, a potem zastosuj.", True, "anonimizacja rodo cenzura"),
        Tool("metadata", "meta", "Usuń metadane", "Usuń autora, daty i ukryte informacje.")]]),
    ("Narzędzia", [[
        Tool("compress", "zip", "Kompresuj", "Zmniejsz rozmiar pliku.", words="zmniejsz")], [
        Tool("to_images", "toimg", "Strony na obrazy", "Zapisz strony jako PNG lub JPG.", words="eksport jpg png"),
        Tool("get_text", "copytext", "Wyciągnij tekst", "Zapisz cały tekst do pliku.", words="eksport txt"),
        Tool("get_images", "grab", "Wyciągnij grafiki", "Zapisz wszystkie obrazy z dokumentu.")], [
        Tool("batch", "batch", "Wiele plików", "Wykonaj tę samą operację na wielu plikach.", words="seryjna wsadowa")]]),
]
TOOLS = {t.id: (i, t) for i, (_, groups) in enumerate(TABS) for g in groups for t in g}
# po tych zmianach zaznaczenia do zaczernienia wskazywałyby inne miejsca
MOVES_PAGES = {"Zmiana kolejności stron", "Obrót", "Usunięcie stron", "Pusta strona", "Dodanie plików", "Jeden format", "Kadrowanie", "Cofnięcie kadru"}
SHAPES = [("Prostokąt", "rect"), ("Elipsa", "oval"), ("Linia", "line"), ("Strzałka", "arrow")]
STAMPS = ["ZATWIERDZONO", "OPŁACONO", "KOPIA", "PILNE", "DO POPRAWY", "POUFNE", "ZA ZGODNOŚĆ Z ORYGINAŁEM"]


class DocumentScreen(QWidget):
    def __init__(self, main, doc: Document, name: str):
        super().__init__()
        self.main, self.doc, self.base = main, doc, name
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.tool: Tool | None = None
        self.tab = 0
        self.look = {"mark": dlg.MARKERS[0][1], "shape": (0.8, 0.1, 0.1), "ink": (0.1, 0.25, 0.7), "text": (0.0, 0.0, 0.0), "stamp": (0.8, 0.1, 0.1)}
        self.thick = {"shape": 2, "ink": 2}
        self.stamp_text, self.signature = STAMPS[0], None
        self._warned_signed, self._files_at, self.view_tab = False, 0, 2
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self._bar())
        self.tools = QFrame()
        self.tools.setObjectName("tools")
        self.tool_flow = Flow(self.tools)
        self.tool_flow.setContentsMargins(12, 6, 12, 6)
        box.addWidget(self.tools)
        box.addWidget(self._find_bar())
        middle = QHBoxLayout()
        middle.setSpacing(0)
        self.side = QTabWidget()
        self.side.setFixedWidth(156)
        self.side.setDocumentMode(True)
        self.thumbs = ThumbList(main.worker, 96, False)
        self.tree = QTreeWidget()
        self.tree.setObjectName("list")
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemClicked.connect(lambda i: i.data(0, Qt.ItemDataRole.UserRole + 1) is not None
                                      and self.view.go_to(i.data(0, Qt.ItemDataRole.UserRole + 1)))
        self.thumbs.setToolTip("Ctrl lub Shift zaznacza więcej stron")
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.thumbs, 1)
        self.pick_bar = QFrame()
        self.pick_bar.setObjectName("pick")
        low = QVBoxLayout(self.pick_bar)
        low.setContentsMargins(8, 8, 8, 8)
        low.setSpacing(6)
        self.pick_info = label("", "", True)
        self.pick_button = button("Wydziel", "extract", lambda: self.do_extract(self.thumbs.pages()), "primary")
        low.addWidget(self.pick_info)
        low.addWidget(self.pick_button)
        self.pick_bar.hide()
        col.addWidget(self.pick_bar)
        self.side.addTab(host, "Strony")
        self.side.addTab(self.tree, "Zakładki")
        middle.addWidget(self.side)
        self.center = QStackedWidget()
        self.view = PageView(main.worker)
        self.grid = ThumbList(main.worker, 140, True)
        self.view.setAccessibleName("Podgląd dokumentu")
        self.thumbs.setAccessibleName("Miniatury")
        self.grid.setAccessibleName("Siatka stron")
        self.center.addWidget(self.view)
        self.center.addWidget(self.grid)
        middle.addWidget(self.center, 1)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(246)
        self.panel_box = QVBoxLayout(self.panel)
        self.panel_box.setContentsMargins(18, 18, 18, 18)
        self.panel_box.setSpacing(10)
        middle.addWidget(self.panel)
        box.addLayout(middle, 1)
        box.addWidget(self._status())
        self._connect()
        self.set_tab(2)
        self.refresh()

    @property
    def name(self) -> str:
        """Nazwa na zakładce i w oknach zapisu. Całość z kilku plików nie udaje pliku źródłowego."""
        return "Połączone.pdf" if self.doc.foreign and self.doc.needs_name else self.base

    # --- budowa okna ------------------------------------------------------------
    def _bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 0, 12, 0)
        row.setSpacing(1)
        self.b_save = tool("save", "Zapisz (Ctrl+S)", self.save)
        self.b_undo = tool("undo", "Cofnij (Ctrl+Z)", self.undo)
        self.b_redo = tool("redo", "Ponów (Ctrl+Y)", self.redo)
        for b in (self.b_save, tool("saveas", "Zapisz jako… (Ctrl+Shift+S)", self.save_as), self.b_undo, self.b_redo,
                  tool("print", "Drukuj (Ctrl+P)", self.print_), tool("search", "Szukaj w dokumencie (Ctrl+F)", self.show_find)):
            row.addWidget(b)
        row.addSpacing(8)
        self.tab_group = QButtonGroup(self)
        for i, (name, _) in enumerate(TABS):
            b = QToolButton()
            b.setObjectName("tab")
            b.setText(name)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.set_tab(i))
            self.tab_group.addButton(b, i)
            row.addWidget(b)
        row.addStretch()
        return bar

    def _find_bar(self) -> QFrame:
        self.find = QFrame()
        self.find.setObjectName("bar")
        row = QHBoxLayout(self.find)
        row.setContentsMargins(14, 6, 14, 6)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Szukaj w dokumencie")
        self.find_edit.setMaximumWidth(340)
        self.find_edit.returnPressed.connect(lambda: self.next_hit(1))
        self.find_edit.textChanged.connect(lambda: self._find_timer.start())
        self.find_info = label("", "muted")
        self.find_mark = button("Zaznacz wszystkie do zaczernienia", "redact", self._mark_hits)
        for w in (self.find_edit, tool("up", "Poprzedni", lambda: self.next_hit(-1)), tool("down", "Następny", lambda: self.next_hit(1)),
                  self.find_info):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.find_mark)
        row.addWidget(tool("x", "Zamknij", self.hide_find))
        self._find_timer = QTimer(self, singleShot=True, interval=250)
        self._find_timer.timeout.connect(self._search)
        self.find.hide()
        return self.find

    def _status(self) -> QFrame:
        s = QFrame()
        s.setObjectName("status")
        row = QHBoxLayout(s)
        row.setContentsMargins(14, 2, 10, 2)
        self.page_box = QSpinBox(minimum=1)
        self.page_box.setPrefix("Strona ")
        self.page_box.setMinimumHeight(28)
        self.page_box.setKeyboardTracking(False)
        self.page_box.setAccessibleName("Numer strony")
        self.page_box.valueChanged.connect(lambda v: self.view.go_to(v - 1))
        self.count = label("")
        self.message = label("", "muted")
        self.zoom = label("100%")
        self.zoom.setFixedWidth(46)
        row.addWidget(self.page_box)
        row.addWidget(self.count)
        row.addSpacing(20)
        row.addWidget(self.message, 1)
        self.view_only = [tool("fit", "Cała strona", lambda: self.view.fit_page()), tool("width", "Dopasuj szerokość", lambda: self.view.fit_width()),
                          self.zoom, self.page_box, self.count]
        for w in (*self.view_only[:2],
                  tool("minus", "Pomniejsz (Ctrl+−)", lambda: self._zoom(1 / 1.2)), self.zoom,
                  tool("plus", "Powiększ (Ctrl++)", lambda: self._zoom(1.2))):
            row.addWidget(w)
        return s

    def _zoom(self, k: float) -> None:
        if self.center.currentWidget() is self.grid:
            self.grid.resize_box(round(self.grid.box.width() * k))
        else:
            self.view.set_zoom(self.view.zoom * k)

    def _connect(self) -> None:
        v = self.view
        v.page_changed.connect(self._page_changed)
        v.zoom_changed.connect(lambda z: self.zoom.setText(f"{round(z*100)}%"))
        v.finished.connect(self._finished)
        v.annot_moved.connect(lambda n, i, dx, dy: self.edit("Przesunięcie", lambda p: annots.move_annot(p, n, i, dx, dy)))
        v.annot_resized.connect(lambda n, i, r: self.edit("Zmiana rozmiaru", lambda p: annots.resize_annot(p, n, i, r)))
        v.annot_delete.connect(self._delete_annot)
        v.annot_edit.connect(self._edit_annot)
        v.field_set.connect(lambda n, i, val: self.edit("Wypełnienie pola", lambda p: forms.set_field(p, n, i, val)))
        v.text_entered.connect(self._text_entered)
        v.selection_changed.connect(self.show_panel)
        for lst in (self.thumbs, self.grid):
            lst.reordered.connect(self._reorder)
            lst.files_dropped.connect(self.add_files)
            lst.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            lst.customContextMenuRequested.connect(lambda pos, w=lst: self._page_menu(w, pos))
        self.thumbs.itemClicked.connect(lambda i: i.isSelected() and self.view.go_to(self.thumbs.row(i)))
        self.thumbs.itemSelectionChanged.connect(lambda: self._picked(self.thumbs, self.grid))
        self.grid.itemSelectionChanged.connect(lambda: self._picked(self.grid, self.thumbs))
        self.grid.itemSelectionChanged.connect(self.show_panel)
        self.grid.itemDoubleClicked.connect(lambda i: (self.set_tab(2), self.view.go_to(self.grid.row(i))))
        for keys, slot in (("Ctrl+S", self.save), ("Ctrl+Shift+S", self.save_as), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
                           ("Ctrl+Shift+Z", self.redo), ("Ctrl+P", self.print_), ("Ctrl+F", self.show_find), ("Escape", self.escape),
                           ("Ctrl+C", self.copy), ("Ctrl++", lambda: self._zoom(1.2)), ("Ctrl+=", lambda: self._zoom(1.2)),
                           ("Ctrl+-", lambda: self._zoom(1 / 1.2)), ("Ctrl+0", lambda: v.set_zoom(1.0)), ("F3", lambda: self.next_hit(1))):
            QShortcut(QKeySequence(keys), self, slot, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        d = QShortcut(QKeySequence("Delete"), self.grid, lambda: self.run_tool("delete"))
        d.setContext(Qt.ShortcutContext.WidgetShortcut)

    # --- stan ---------------------------------------------------------------------
    def refresh(self) -> None:
        self.thumbs.set_document(self.doc)
        self.grid.set_document(self.doc)
        self.view.set_document(self.doc)
        n = self.doc.page_count
        self.page_box.blockSignals(True)
        self.page_box.setMaximum(n)
        self.page_box.setValue(self.view.current + 1)
        self.page_box.blockSignals(False)
        self.count.setText(f"z {n}")
        if not self.thumbs.pages():
            self.thumbs.select([self.view.current])
        self._picked(self.thumbs, self.grid)
        self._tree()
        self._hits_clear()
        self.update_state()
        self.show_panel()

    def update_state(self) -> None:
        self.b_undo.setEnabled(self.doc.undo_label is not None)
        self.b_redo.setEnabled(self.doc.redo_label is not None)
        self.b_undo.setToolTip(f"Cofnij: {self.doc.undo_label} (Ctrl+Z)" if self.doc.undo_label else "Cofnij (Ctrl+Z)")
        self.b_save.setEnabled(self.doc.modified or self.doc.needs_name)
        if self.doc.readonly:
            self.message.setText("Autor pliku zablokował zmiany. Możesz go tylko czytać.")
        elif self.doc.repaired:
            self.message.setText("Plik był uszkodzony. Pokazuję strony, które udało się odzyskać.")
        elif self.doc.encrypted:
            self.message.setText("Plik z hasłem")
        elif self.doc.signed:
            self.message.setText("Plik podpisany certyfikatem")
        else:
            self.message.setText("")
        self.main.retitle(self)

    def edit(self, what: str, fn, busy: str = "", change=None) -> bool:
        """Zmienia dokument, z możliwością cofnięcia."""
        change = change or (lambda: self.doc.edit(what, fn))
        if self.doc.signed and not self._warned_signed:
            if not confirm(self, "Ten plik jest podpisany certyfikatem. Zmiana unieważni podpis.", "Zmień mimo to"):
                self.refresh()
                return False
            self._warned_signed = True
        try:
            if busy:
                self._result = run_busy(self, busy, change)
            else:
                self._result = change()
        except (Restricted, ValueError) as e:
            error(self, str(e))
            self.refresh()
            return False
        except Exception as e:
            error(self, f"Nie udało się wykonać operacji „{what}”. Dokument pozostał bez zmian.\n\n{e}")
            self.refresh()
            return False
        if what in MOVES_PAGES:
            self.view.marks.clear()
        self.refresh()
        return True

    def undo(self) -> None:
        self.view.close_editor(False)
        self.view.marks.clear()
        if self.doc.undo_label:
            self.doc.undo()
            self.refresh()

    def redo(self) -> None:
        self.view.close_editor(False)
        self.view.marks.clear()
        if self.doc.redo_label:
            self.doc.redo()
            self.refresh()

    def escape(self) -> None:
        if self.view._editor:  # Esc porzuca wpisywany tekst
            self.view.close_editor(False)
        elif self.find.isVisible():
            self.hide_find()
        elif self.view.marks:
            self.set_tool(None)
        else:
            self.set_tool(None)
            self.view.selected = self.view.text_sel = None
            self.view.viewport().update()
            self.show_panel()

    # --- zakładki i narzędzia --------------------------------------------------------
    def set_tab(self, i: int) -> None:
        self.tab = i
        self.view_tab = i or self.view_tab
        self.tab_group.button(i).setChecked(True)
        while self.tool_flow.count():
            old = self.tool_flow.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.tool_buttons = {}
        for g, group in enumerate(TABS[i][1]):
            if g:
                line = QFrame()
                line.setFixedSize(13, 36)
                line.setStyleSheet(f"border:0;border-left:1px solid {theme.LINE};margin-left:6px")
                self.tool_flow.addWidget(line)
            for t in group:
                b = tool(t.icon, t.hint, lambda t=t: self.run_tool(t.id), t.name)
                b.setMinimumHeight(38)
                b.setCheckable(t.mode)
                self.tool_buttons[t.id] = b
                self.tool_flow.addWidget(b)
                b.show()
        self.set_tool(None)
        self.tools.updateGeometry()

    def set_tool(self, t: Tool | None) -> None:
        self.tool = t
        for key, b in self.tool_buttons.items():
            if b.isCheckable():
                b.setChecked(t is not None and key == t.id)
        show_grid = self.tab == 0 and t is None
        page = self.view.current
        self.center.setCurrentWidget(self.grid if show_grid else self.view)
        self.side.setVisible(not show_grid)
        if show_grid and not self.grid.pages():
            self.grid.select([page])
            self.grid.scrollToItem(self.grid.item(page)) if self.grid.item(page) else None
        mode = t.id if t else "select"
        self._sync_look(mode)
        self.view.set_mode("select" if mode == "fill" else mode)
        for w in self.view_only:
            w.setVisible(not show_grid)
        self.show_panel()
        self.main.place_changed()

    def _sync_look(self, mode):
        self.view.color = self.look.get(mode, self.view.color)
        self.view.width_ = float(self.thick.get(mode, 2))

    def selected_pages(self) -> list[int]:
        """Zaznaczone strony, zawsze w kolejności z dokumentu."""
        chosen = self.thumbs.pages()
        if len(chosen) > 1 or chosen and self.center.currentWidget() is self.grid:
            return chosen
        return [self.view.current]

    def run_tool(self, tool_id: str) -> None:
        tab, t = TOOLS[tool_id]
        if tab != self.tab:
            self.set_tab(tab)
        self.view.close_editor(True)
        if t.mode:
            if self.doc.readonly:
                self.set_tool(None)
                return error(self, "Autor pliku zablokował zmiany. Otwórz go ponownie z hasłem właściciela.")
            if self.tool is t:
                return self.set_tool(None)
            if tool_id == "crop" and self.grid.pages():
                self.view.go_to(self.grid.pages()[0])
            return self.set_tool(t)
        self.set_tool(None)
        getattr(self, "do_" + tool_id)()

    # --- panel z prawej ---------------------------------------------------------------
    def show_panel(self) -> None:
        box = self.panel_box
        while box.count():
            item = box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        t = self.tool
        if t:
            box.addWidget(label(t.name, "h3"))
            box.addWidget(label(t.hint, "", True))
            if t.id in self.look:
                box.addWidget(label("Kolor"))
                box.addWidget(Colors(dlg.MARKERS if t.id == "mark" else dlg.COLORS, self.look[t.id],
                                     lambda c, k=t.id: (self.look.__setitem__(k, c), self._sync_look(k))))
            if t.id == "shape":
                combo = QComboBox()
                for text, key in SHAPES:
                    combo.addItem(text, key)
                combo.setCurrentIndex([k for _, k in SHAPES].index(self.view.shape))
                combo.currentIndexChanged.connect(lambda: setattr(self.view, "shape", combo.currentData()))
                box.addWidget(label("Kształt"))
                box.addWidget(combo)
            if t.id in self.thick:
                sl = QSlider(Qt.Orientation.Horizontal, minimum=1, maximum=12, value=self.thick[t.id])
                sl.setAccessibleName("Grubość")
                sl.valueChanged.connect(lambda v, k=t.id: (self.thick.__setitem__(k, v), self._sync_look(k)))
                box.addWidget(label("Grubość"))
                box.addWidget(sl)
            if t.id == "text":
                sp = QSpinBox(minimum=4, maximum=200, value=self.view.size)
                sp.setMinimumHeight(32)
                sp.valueChanged.connect(lambda v: setattr(self.view, "size", v))
                box.addWidget(label("Rozmiar"))
                box.addWidget(sp)
            if t.id == "stamp":
                combo = QComboBox()
                combo.setEditable(True)
                combo.addItems(STAMPS)
                combo.setEditText(self.stamp_text)
                combo.editTextChanged.connect(lambda s: setattr(self, "stamp_text", s))
                box.addWidget(label("Treść (możesz wpisać własną)", "", True))
                box.addWidget(combo)
            if t.id == "redact":
                n = sum(map(len, self.view.marks.values()))
                box.addWidget(label(f"Zaznaczono: {plural(n, 'miejsce', 'miejsca', 'miejsc')}"))
                b = button("Zaczernij na stałe", "", self._apply_redaction, "primary", 44)
                b.setEnabled(n > 0)
                box.addWidget(b)
                c = button("Wyczyść zaznaczenia", "", self._clear_marks)
                c.setEnabled(n > 0)
                box.addWidget(c)
                box.addWidget(label("Zaczernione strony staną się obrazem, a pozostały tekst da się nadal zaznaczać. "
                                    "Usunięte zostaną też metadane. Zakładki i załączniki sprawdź osobno.", "muted", True))
            if t.id == "fill" and not any(self.view.page_fields(i) for i in range(self.doc.page_count)):
                box.addWidget(label("Ten plik nie ma pól formularza. Możesz dopisać dane narzędziem Tekst w zakładce Edycja.", "muted", True))
        elif self.view.selected and self.center.currentWidget() is self.view:
            a = self.view.annot(*self.view.selected)
            if a:
                names = {"Highlight": "Zakreślenie", "Ink": "Rysunek", "Text": "Notatka", "FreeText": "Tekst", "Stamp": "Obraz lub pieczątka", "Link": "Link"}
                box.addWidget(label(names.get(a.kind, "Kształt"), "h3"))
                if a.kind == "Text" and a.text:
                    box.addWidget(label(a.text[:600], "", True))
                box.addWidget(label("Przeciągnij, aby przesunąć." + (" Róg zmienia rozmiar." if a.resizable else ""), "muted", True))
                where = self.view.selected
                if a.kind in ("Text", "FreeText", "Highlight"):
                    box.addWidget(button("Edytuj treść" if a.kind != "Highlight" else "Komentarz", "edit", lambda: self._edit_annot(*where)))
                if a.kind == "Link":
                    box.addWidget(button("Otwórz link", "link", lambda: self._edit_annot(*where)))
                box.addWidget(button("Usuń", "trash", lambda: self._delete_annot(*where)))
        elif self.view.text_sel and self.center.currentWidget() is self.view:
            box.addWidget(label("Zaznaczony tekst", "h3"))
            box.addWidget(button("Kopiuj", "copytext", self.copy))
            box.addWidget(button("Zakreśl", "mark", self._mark_selection))
        elif self.center.currentWidget() is self.grid:
            return self._well_panel(box)
        else:
            box.addWidget(label(TABS[self.tab][0], "h3"))
            box.addWidget(label("Wybierz narzędzie powyżej albo kliknij element na stronie.", "", True))
        box.addStretch()

    # --- zdarzenia z podglądu ------------------------------------------------------------
    def _page_changed(self, n):
        self.page_box.blockSignals(True)
        self.page_box.setValue(n + 1)
        self.page_box.blockSignals(False)
        if len(self.thumbs.pages()) > 1:
            return  # przewijanie nie gubi zaznaczonych stron
        self.thumbs.select([n])
        if self.thumbs.item(n):
            self.thumbs.scrollToItem(self.thumbs.item(n))

    def _finished(self, mode, n, data) -> None:
        if mode == "mark":
            self.edit("Zakreślenie", lambda p: annots.add_highlight(p, n, data, self.look["mark"]))
        elif mode == "ink":
            self.edit("Rysunek", lambda p: annots.add_ink(p, n, data, self.look["ink"], self.thick["ink"]))
        elif mode == "shape":
            self.edit("Kształt", lambda p: content.add_shape(p, n, self.view.shape, *data, self.look["shape"], self.thick["shape"]))
        elif mode == "note":
            d = dlg.TextDialog(self, "Notatka")
            if d.run():
                self.edit("Notatka", lambda p: annots.add_note(p, n, data[0] - 4, data[1] - 16, d.edit.toPlainText().strip()))
        elif mode == "stamp" and self.stamp_text.strip():
            self.edit("Pieczątka", lambda p: content.add_stamp(p, n, *data, self.stamp_text.strip(), self.look["stamp"]))
        elif mode == "redact":
            self.view.marks.setdefault(n, []).append(data)
            self.show_panel()
        elif mode == "link":
            d = dlg.LinkDialog(self, self.doc.page_count)
            if d.run():
                self.edit("Link", lambda p: content.add_link(p, n, data, **d.target()))
        elif mode == "crop":
            d = dlg.Dialog(self, "Kadrowanie", "Przytnij")
            scope = dlg.Scope(self.doc.page_count, [n])
            scope.combo.setCurrentIndex(1)
            d.form.addRow("Strony", scope)
            d.form.addRow(label("Obszar poza kadrem zostanie ukryty, ale nadal będzie w pliku. Dane do usunięcia zaczernij.", "muted", True))
            d.check = scope.problem
            if d.run():
                self.edit("Kadrowanie", lambda p: content.crop(p, scope.pages(), data))
                self.set_tool(None)
        elif mode.startswith("field_"):
            d = dlg.FieldDialog(self, mode[6:])
            if d.run():
                r = data
                if mode == "field_check":  # kwadrat
                    s = max(8, min(r[2] - r[0], r[3] - r[1]))
                    r = (r[0], r[1], r[0] + s, r[1] + s)
                self.edit("Nowe pole", lambda p: forms.create_field(p, n, d.kind, r, d.name.text(), options=d.choices(), multiline=d.multi.isChecked()))
        elif mode == "cert":
            self._certificate(n, data)

    def _text_entered(self, n, x, y, text):
        self.edit("Tekst", lambda p: annots.add_text(p, n, x, y, text, self.view.size, self.look["text"]))

    def _delete_annot(self, n, i):
        self.view.selected = None
        self.edit("Usunięcie elementu", lambda p: annots.delete_annot(p, n, i))

    def _edit_annot(self, n, i):
        a = self.view.annot(n, i)
        if a is None:
            return
        if a.kind == "Link":
            target = content.link_target(self.doc.pdf, n, i)
            if target and target[0] == "page":
                self.view.go_to(target[1])
            elif target and target[1].lower().startswith(("http://", "https://", "mailto:")):
                if confirm(self, f"Otworzyć ten adres w przeglądarce?\n\n{target[1][:300]}", "Otwórz"):
                    QDesktopServices.openUrl(QUrl(target[1]))
        elif a.kind in ("Text", "FreeText", "Highlight"):
            free = a.kind == "FreeText"
            d = dlg.TextDialog(self, "Tekst" if free else "Komentarz", a.text.replace("\r", "\n"), a.font_size if free else None, a.color)
            if d.run():
                self.edit("Zmiana treści", lambda p: annots.edit_text(p, n, i, d.edit.toPlainText().rstrip(), d.size.value(), d.color))

    def _mark_selection(self):
        n, a, c = self.view.text_sel
        rects = self.view.renderer.range_rects(n, a, c)
        if rects:
            self.edit("Zakreślenie", lambda p: annots.add_highlight(p, n, rects, self.look["mark"]))

    def copy(self) -> None:
        text = self.view.selected_text()
        if text and not self.doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie treści.")
        if text:
            QGuiApplication.clipboard().setText(text.replace("\r\n", "\n"))

    def _picked(self, source, other) -> None:
        """Pasek boczny i siatka stron mają wspólne zaznaczenie."""
        chosen = source.pages()
        if other.pages() != chosen:
            other.blockSignals(True)
            other.select(chosen)
            other.blockSignals(False)
            other.viewport().update()
        self.pick_bar.setVisible(len(chosen) > 1)
        text = ", ".join(str(i + 1) for i in chosen[:12]) + ("…" if len(chosen) > 12 else "")
        self.pick_info.setText(f"Zaznaczone: {text}")

    # --- strony -----------------------------------------------------------------------------
    def _reorder(self, order):
        moved = self.thumbs.pages()
        if self.edit("Zmiana kolejności stron", lambda p: pages.reorder(p, order)):
            self.grid.select([order.index(i) for i in moved])

    def _page_menu(self, widget, pos):
        if not widget.pages():
            return
        chosen = widget.pages()
        m = QMenu(self)
        for tid in ("rotate_left", "rotate", "extract", "delete"):
            t = TOOLS[tid][1]
            m.addAction(theme.icon(t.icon), t.name, lambda tid=tid: getattr(self, "do_" + tid)(chosen))
        m.addAction(theme.icon("plus"), "Wstaw po tej stronie…", lambda: self.do_insert(chosen))
        m.exec(widget.viewport().mapToGlobal(pos))

    def do_rotate(self, which=None):
        which = which or self.selected_pages()
        self.edit("Obrót", lambda p: pages.rotate(p, which, 90))

    def do_rotate_left(self, which=None):
        which = which or self.selected_pages()
        self.edit("Obrót", lambda p: pages.rotate(p, which, -90))

    def do_delete(self, which=None):
        which = which or self.selected_pages()
        if len(which) >= self.doc.page_count:
            return error(self, "Dokument musi mieć co najmniej jedną stronę.")
        if self.edit("Usunięcie stron", lambda p: pages.delete(p, which)):
            self.grid.select([min(which[0], self.doc.page_count - 1)])

    def do_extract(self, which=None):
        which = which or self.selected_pages()
        if not self.doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie stron.")
        path = ask_save(self, f"{Path(self.name).stem} - strony.pdf")
        if path:
            try:
                save_pdf(pages.extract(self.doc.pdf, which), path)
            except Exception as e:
                return error(self, f"Nie udało się zapisać pliku.\n\n{e}")
            info(self, f"Zapisano {plural(len(which), 'stronę', 'strony', 'stron')}:\n{path}")

    def do_insert(self, which=None):
        at = (which or self.selected_pages())[-1] + 1
        m = QMenu(self)
        blank = m.addAction(f"Pusta strona po stronie {at}")
        files = m.addAction(f"Strony z pliku lub obrazy po stronie {at}…")
        b = self.tool_buttons.get("insert")
        got = m.exec(b.mapToGlobal(b.rect().bottomLeft()) if b else self.cursor().pos())
        if got is blank:
            self.edit("Pusta strona", lambda p: pages.insert_blank(p, at))
        elif got is files:
            self.ask_files(at)

    # --- studnia ------------------------------------------------------------------------------
    def ask_files(self, at=None) -> None:
        self.add_files(ask_open(self, True, PDF_IMG, "Dodaj pliki do studni"), at)

    def add_files(self, names, at=None) -> bool:
        """Dokłada pliki przed stroną `at`, a bez niej na końcu."""
        if not names:
            return False
        if self.doc.readonly:
            error(self, "Autor tego pliku zablokował zmiany, więc nie można nic do niego dołożyć. Otwórz pliki przyciskiem „+”.")
            return False
        sources = [(Path(n), src) for n in names if (src := self.main.load_source(n)) is not None]
        if not sources:
            return False
        at = self.doc.page_count if at is None else at
        count = sum(len(src.pages) for _, src in sources)
        if not self.edit("Dodanie plików", None, "Dodaję pliki…", lambda: self.doc.add_files(sources, at, self.base)):
            return False
        self.set_tab(0)
        self.grid.select([at])
        self.grid.scrollToItem(self.grid.item(at))
        self.message.setText(f"Dodano {plural(count, 'stronę', 'strony', 'stron')}. Ctrl+Z cofa.")
        return True

    def do_same_size(self):
        size = PageGeometry.of(self.doc.pdf.pages[0]).size
        self.edit("Jeden format", lambda p: tools.fit_pages(p, size), "Dopasowuję strony…")

    def _file_list(self) -> list[tuple[int, list[int]]]:
        """Pliki w kolejności pierwszego wystąpienia, z numerami stron."""
        out = {}
        for i, o in enumerate(self.doc.owners):
            if o:
                out.setdefault(o, []).append(i)
        return list(out.items())

    def move_file(self, number, step) -> None:
        order = [n for n, _ in self._file_list()]
        i = order.index(number)
        if 0 <= i + step < len(order):
            order.insert(i + step, order.pop(i))
            new = well.order_by_files(self.doc.owners, order)
            if self.edit("Zmiana kolejności stron", lambda p: pages.reorder(p, new)):
                self.grid.select([k for k, o in enumerate(self.doc.owners) if o == number])

    def remove_file(self, number) -> None:
        which = [i for i, o in enumerate(self.doc.owners) if o == number]
        self.do_delete(which)

    def _well_panel(self, box) -> None:
        n, files = len(self.grid.pages()), self._file_list() if self.doc.foreign else []
        title = f"{plural(len(files), 'plik', 'pliki', 'plików')}, " if files else ""
        box.addWidget(label(title + plural(self.doc.page_count, "strona", "strony", "stron"), "h3", True))
        if files:
            host = QWidget()
            host.setObjectName("files")
            col = QVBoxLayout(host)
            col.setContentsMargins(0, 0, 6, 0)
            col.setSpacing(8)
            for k, (number, own) in enumerate(files):
                col.addWidget(self._file_row(number, own, k > 0, k < len(files) - 1))
            col.addStretch()
            area = QScrollArea()
            area.setObjectName("files")
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(host)
            area.verticalScrollBar().rangeChanged.connect(lambda *_: area.verticalScrollBar().setValue(self._files_at))
            area.verticalScrollBar().sliderMoved.connect(lambda v: setattr(self, "_files_at", v))
            box.addWidget(area, 1)
        box.addWidget(button("Dodaj pliki", "plus", self.ask_files))
        if n:
            pick = button(f"Wydziel zaznaczone ({n})", "extract", lambda: self.do_extract(self.grid.pages()))
            pick.setToolTip("Zapisz zaznaczone strony jako osobny PDF. W studni też zostaną.")
            box.addWidget(pick)
        if not files:
            box.addWidget(label("Upuść kolejne pliki między strony albo gdziekolwiek, żeby dodać je na końcu. "
                                "Ctrl i Shift zaznaczają wiele stron.", "muted", True))
            box.addStretch()
        else:
            marks = QCheckBox("Zakładka dla każdego pliku")
            marks.setChecked(self.doc.file_bookmarks)
            marks.toggled.connect(lambda on: setattr(self.doc, "file_bookmarks", on))
            box.addWidget(marks)
        save = button("Zapisz jako jeden PDF" if files else "Zapisz", "save", self.save, "primary", 48)
        save.setEnabled(self.doc.modified or self.doc.needs_name)
        box.addWidget(save)

    def _file_row(self, number, own, up, down) -> QFrame:
        row = QFrame()
        row.setObjectName("filerow")
        grid = QGridLayout(row)
        grid.setContentsMargins(8, 6, 4, 4)
        grid.setHorizontalSpacing(2)
        grid.setVerticalSpacing(0)
        swatch = QFrame()
        swatch.setFixedSize(8, 34)
        swatch.setStyleSheet(f"background:{file_color(number).name()};border-radius:2px")
        grid.addWidget(swatch, 0, 0, 2, 1)
        grid.setColumnMinimumWidth(0, 14)
        name = self.doc.names.get(number, "Plik")
        pick = QPushButton()
        pick.setObjectName("filename")
        pick.setText(self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 140).replace("&", "&&"))
        pick.setToolTip(f"{name}\nKliknij, żeby zaznaczyć strony tego pliku.")
        pick.setAccessibleName(f"Zaznacz strony: {name}")
        pick.clicked.connect(lambda: (self.grid.select(own), self.grid.scrollToItem(self.grid.item(own[0]))))
        grid.addWidget(pick, 0, 1, 1, 5)
        grid.addWidget(label(plural(len(own), "strona", "strony", "stron"), "muted"), 1, 1)
        grid.setColumnStretch(1, 1)
        for c, (ic, tip, slot, on) in enumerate((("up", "Przesuń plik wyżej", lambda: self.move_file(number, -1), up),
                                                 ("down", "Przesuń plik niżej", lambda: self.move_file(number, 1), down),
                                                 ("x", "Usuń plik ze studni", lambda: self.remove_file(number), True))):
            b = tool(ic, tip, slot)
            b.setIconSize(QSize(16, 16))
            b.setFixedSize(28, 26)
            b.setStyleSheet("padding:0")
            b.setEnabled(on)
            grid.addWidget(b, 1, 2 + c)
        return row

    def do_uncrop(self):
        which = self.selected_pages()
        self.edit("Cofnięcie kadru", lambda p: content.uncrop(p, which))

    # --- edycja ---------------------------------------------------------------------------------
    def _place_image(self, img, what, width=None, at=None):
        n, x, y = at or self.view.visible_center()
        pw, ph = PageGeometry.of(self.doc.pdf.pages[n]).size
        w = min(width or img.width * 72 / 150, pw * 0.7)
        h = w * img.height / img.width
        if h > ph * 0.7:
            w, h = w * ph * 0.7 / h, ph * 0.7
        x, y = max(0, min(pw - w, x - w / 2)), max(0, min(ph - h, y - h / 2))
        if self.edit(what, lambda p: annots.add_image(p, n, (x, y, x + w, y + h), img)):
            self.view.selected = (n, self._result)
            self.view.viewport().update()
            self.show_panel()

    def do_image(self):
        for name in ask_open(self, flt=IMG, title="Wybierz obraz"):
            try:
                img = annots.load_image(name)
            except Exception:
                return error(self, "Nie udało się odczytać obrazu.")
            self._place_image(img, "Obraz")

    def do_sign(self):
        d = dlg.SignatureDialog(self)
        if d.run():
            self._place_image(d.image, "Podpis odręczny", 150)

    def do_bookmark(self):
        text, ok = QInputDialog.getText(self, "Zakładka", f"Nazwa zakładki do strony {self.view.current + 1}:", text=f"Strona {self.view.current + 1}")
        if ok and text.strip():
            n = self.view.current
            if self.edit("Zakładka", lambda p: content.add_bookmark(p, text.strip(), n)):
                self.side.setCurrentWidget(self.tree)

    def do_watermark(self):
        d = dlg.WatermarkDialog(self, self.doc.page_count, self.selected_pages())
        if d.run():
            self.edit("Znak wodny", d.apply, "Dodaję znak wodny…")

    def do_header(self, numbering=False):
        d = dlg.HeaderDialog(self, self.doc.page_count, self.selected_pages(), self.name, numbering)
        if d.run():
            self.edit("Numeracja" if numbering else "Nagłówek i stopka", d.apply, "Dodaję tekst na strony…")

    def do_number(self):
        self.do_header(True)

    # --- zakładki w panelu bocznym -----------------------------------------------------------------
    def _tree(self):
        self.tree.clear()

        def add(parent, marks):
            for b in marks:
                item = QTreeWidgetItem(parent, [b.title])
                item.setToolTip(0, b.title)
                item.setData(0, Qt.ItemDataRole.UserRole, b.path)
                item.setData(0, Qt.ItemDataRole.UserRole + 1, b.page)
                add(item, b.children)
        try:
            marks = content.bookmarks(self.doc.pdf)
        except Exception:  # uszkodzony spis zakładek nie blokuje otwarcia pliku
            marks = []
        add(self.tree, marks)

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        path = tuple(item.data(0, Qt.ItemDataRole.UserRole))
        m = QMenu(self)
        ren, rem = m.addAction("Zmień nazwę…"), m.addAction("Usuń zakładkę")
        got = m.exec(self.tree.viewport().mapToGlobal(pos))
        if got is ren:
            text, ok = QInputDialog.getText(self, "Zakładka", "Nazwa:", text=item.text(0))
            if ok and text.strip():
                self.edit("Nazwa zakładki", lambda p: content.rename_bookmark(p, path, text.strip()))
        elif got is rem:
            self.edit("Usunięcie zakładki", lambda p: content.delete_bookmark(p, path))

    # --- formularz, ochrona -------------------------------------------------------------------------
    def do_flatten(self):
        if confirm(self, "Pola formularza i komentarze staną się zwykłą treścią strony. Nie będzie można ich zmieniać.", "Spłaszcz"):
            self.edit("Spłaszczenie", annots.flatten, "Spłaszczam…")

    def do_password(self):
        d = dlg.SecurityDialog(self, self.doc.encrypted)
        if d.run():
            try:
                self.doc.set_password("" if d.remove else d.one.text())
            except Restricted as e:
                return error(self, str(e))
            self.update_state()

    def do_metadata(self):
        if self.edit("Usunięcie metadanych", content.strip_metadata):
            info(self, "Metadane usunięte. Zapisz plik, aby zachować zmianę.")

    def _clear_marks(self):
        self.view.marks.clear()
        self.view.viewport().update()
        self.show_panel()

    def _apply_redaction(self):
        n = sum(map(len, self.view.marks.values()))
        if not confirm(self, f"Dane w {plural(n, 'miejscu', 'miejscach', 'miejscach')} zostaną trwale usunięte. "
                             "Do czasu zamknięcia pliku możesz to jeszcze cofnąć.", "Zaczernij"):
            return
        marks = {p: list(r) for p, r in self.view.marks.items()}
        renderer = self.doc.renderer
        if self.edit("Zaczernienie", lambda p: redact.redact(p, renderer, marks), "Zaczerniam…"):
            self._clear_marks()

    def _certificate(self, n, rect):
        if self.doc.encrypted:
            return error(self, "Najpierw usuń hasło z pliku. Podpisywanie zaszyfrowanych plików nie jest obsługiwane.")
        d = dlg.CertificateDialog(self)
        if not d.run():
            return
        path = ask_save(self, f"{Path(self.name).stem} - podpisany.pdf")
        if not path:
            return
        geo = PageGeometry.of(self.doc.pdf.pages[n])
        try:
            # wcześniejszy podpis przetrwa tylko dopisanie do niezmienionego pliku
            data = self.doc.source if self.doc.signed and not self.doc.modified else self.doc.to_bytes()
            out = run_busy(self, "Podpisuję…", lambda: sign.sign(
                data, d.signer, page_no=n, geo=geo, rect=rect, reason=d.reason.text().strip()))
            write_atomic(Path(path), out)
        except Exception as e:
            return error(self, f"Nie udało się podpisać pliku.\n\n{e}")
        self.set_tool(None)
        self.main.open_file(path)

    # --- narzędzia ------------------------------------------------------------------------------------
    def do_compress(self):
        before = len(self.doc.to_bytes())
        d = dlg.CompressDialog(self, before)
        if d.run():
            level = d.level.currentData()
            if self.edit("Kompresja", lambda p: compress.compress(p, level), "Zmniejszam plik…"):
                after = len(self.doc.to_bytes())
                if after < before * 0.99:
                    info(self, f"Rozmiar: {dlg.human(before)} → {dlg.human(after)}.\nZapisz plik, aby zachować zmianę.")
                else:
                    self.undo()
                    info(self, "Tego pliku nie da się już wyraźnie zmniejszyć. Pozostał bez zmian.")

    def do_to_images(self):
        d = dlg.ImagesDialog(self, self.doc.page_count, self.selected_pages())
        if d.run():
            folder = ask_folder(self, "Gdzie zapisać obrazy?")
            if folder:
                which, fmt, dpi = d.scope.pages(), d.fmt.currentData(), d.dpi.currentData()
                self._save_many(folder, "Zapisuję obrazy…", lambda pr: tools.page_images(
                    self.doc.renderer, which, Path(folder), Path(self.name).stem, fmt, dpi, pr), True)

    def do_get_images(self):
        if not self.doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie treści.")
        folder = ask_folder(self, "Gdzie zapisać grafiki?")
        if folder:
            self._save_many(folder, "Wyciągam grafiki…", lambda: tools.extract_images(self.doc.pdf, Path(folder), Path(self.name).stem))

    def _save_many(self, folder, text, fn, progress=False):
        try:
            out = run_busy(self, text, fn, progress)
        except Exception as e:
            return error(self, f"Nie udało się zapisać plików.\n\n{e}")
        if not out:
            return info(self, "W tym pliku nie ma grafik, które da się zapisać.")
        if confirm(self, f"Zapisano {plural(len(out), 'plik', 'pliki', 'plików')} w folderze:\n{folder}", "Pokaż folder", "Zamknij"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def do_get_text(self):
        if not self.doc.can_copy:
            return error(self, "Autor pliku zablokował kopiowanie treści.")
        text = run_busy(self, "Odczytuję tekst…", lambda: tools.text(self.doc.renderer))
        if not text.strip():
            return info(self, "W tym pliku nie ma tekstu. To prawdopodobnie skan.")
        path = ask_save(self, Path(self.name).stem + ".txt", "Pliki tekstowe (*.txt)")
        if path:
            try:
                write_atomic(Path(path), text.encode("utf-8-sig"))
            except OSError as e:
                error(self, f"Nie udało się zapisać pliku.\n\n{e}")

    def do_batch(self):
        self.main.open_batch()

    # --- wyszukiwanie -------------------------------------------------------------------------------------
    def show_find(self):
        if self.center.currentWidget() is self.grid:
            self.set_tab(2)
        self.find.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()
        self._search()

    def hide_find(self):
        self.find.hide()
        self._hits_clear()
        self.view.setFocus()

    def _hits_clear(self):
        self.view.hits, self.view.hit = [], -1
        self.view.viewport().update()
        if self.find.isVisible():
            self._find_timer.start()

    def _search(self):
        text = self.find_edit.text().strip()
        self.view.hits, self.view.hit = [], -1
        if len(text) >= 2 and self.find.isVisible():
            r = self.doc.renderer
            self.view.hits = run_busy(self, "Szukam…", lambda: [(n, h) for n in range(r.count) for h in r.search(n, text)])
            if self.view.hits:
                cur = self.view.current
                self.view.hit = next((i for i, h in enumerate(self.view.hits) if h[0] >= cur), 0) - 1
                self.next_hit(1)
        self._hit_info(text)
        self.view.viewport().update()

    def _hit_info(self, text=None):
        n = len(self.view.hits)
        self.find_info.setText(f"{self.view.hit + 1} z {n}" if n else "Nie znaleziono" if text else "")
        self.find_mark.setVisible(n > 0 and not self.doc.readonly)

    def next_hit(self, step):
        if self.view.hits:
            self.view.hit = (self.view.hit + step) % len(self.view.hits)
            page, rects = self.view.hits[self.view.hit]
            self.view.go_to(page, rects[0])
            self.view.viewport().update()
            self._hit_info(self.find_edit.text())

    def _mark_hits(self):
        hits = list(self.view.hits)
        self.set_tab(4)
        self.run_tool("redact")
        for n, rects in hits:
            self.view.marks.setdefault(n, []).extend(r for r in rects if r not in self.view.marks.get(n, []))
        self.view.viewport().update()
        self.show_panel()

    # --- plik ----------------------------------------------------------------------------------------------
    def save(self) -> bool:
        self.view.close_editor(True)
        if self.doc.needs_name:  # pliki źródłowe pozostają bez zmian
            return self.save_as()
        return self._write(self.doc.path)

    def save_as(self) -> bool:
        self.view.close_editor(True)
        path = ask_save(self, self.name if self.name.lower().endswith(".pdf") else self.name + ".pdf")
        return bool(path) and self._write(Path(path))

    def _write(self, path) -> bool:
        if self.view.marks and not confirm(self, "Zaznaczone miejsca nie zostały jeszcze zaczernione. Dane nadal są w pliku.", "Zapisz mimo to"):
            return False
        try:
            run_busy(self, "Zapisuję…", lambda: self.doc.save(path))
        except PermissionError:
            error(self, "Nie można zapisać w tym miejscu. Plik może być otwarty w innym programie. Użyj „Zapisz jako”.")
            return False
        except Exception as e:
            error(self, f"Nie udało się zapisać pliku. Poprzednia wersja jest nienaruszona.\n\n{e}")
            return False
        self.base = Path(path).name
        self.main.saved(path)
        self.update_state()
        self.show_panel()
        self.message.setText(f"Zapisano: {self.base}")
        return True

    def can_close(self) -> bool:
        self.view.close_editor(True)
        if not self.doc.modified and self.doc.path is not None:
            return True
        self.main.show_screen(self)
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(QMessageBox.Icon.Question, "Kombajn PDF", f"Zapisać zmiany w pliku {self.name}?", parent=self)
        yes = box.addButton("Zapisz", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("Nie zapisuj", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Anuluj", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return self.save() if box.clickedButton() is yes else box.clickedButton() is no

    def release(self) -> None:
        for w in (self.view, self.thumbs, self.grid):
            self.main.worker.cancel(w)
        self.doc.close()

    def print_(self) -> None:
        if not self.doc.can_print:
            return error(self, "Autor pliku zablokował drukowanie.")
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(self.name)
        n = self.doc.page_count
        printer.setFromTo(1, n)
        d = QPrintDialog(printer, self)
        d.setMinMax(1, n)
        if d.exec() != QPrintDialog.DialogCode.Accepted:
            return
        first, last = printer.fromPage() or 1, printer.toPage() or n
        if printer.printRange() == QPrinter.PrintRange.CurrentPage:
            first = last = self.view.current + 1
        try:
            run_busy(self, "Drukuję…", lambda pr: self.paint_pages(printer, first - 1, last - 1, pr), True)
        except Exception as e:
            error(self, f"Drukowanie nie powiodło się.\n\n{e}")

    def paint_pages(self, printer, first, last, progress=None) -> None:
        p = QPainter()
        if not p.begin(printer):
            raise RuntimeError("Drukarka nie odpowiada.")
        try:
            for k, i in enumerate(range(first, last + 1)):
                if k:
                    printer.newPage()
                area = QRectF(p.viewport())
                w, h = PageGeometry.of(self.doc.pdf.pages[i]).size
                turn = (w > h) != (area.width() > area.height())
                pw, ph = (h, w) if turn else (w, h)
                dpi = min(300, printer.resolution())
                img: QImage = to_image(self.doc.renderer.bitmap(i, min(dpi / 72, (40e6 / (w * h)) ** .5)))
                k_ = min(area.width() / pw, area.height() / ph, printer.resolution() / 72 * 1.0)
                p.save()
                p.translate(area.width() / 2, area.height() / 2)
                if turn:
                    p.rotate(90)
                p.drawImage(QRectF(-w * k_ / 2, -h * k_ / 2, w * k_, h * k_), img)
                p.restore()
                if progress:
                    progress(k + 1, last - first + 1)
        finally:
            p.end()
