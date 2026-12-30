"""Podgląd dokumentu i praca myszą na stronie."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QGraphicsItem, QGraphicsScene, QGraphicsView, QLineEdit, QPlainTextEdit)

from ..core import annots, forms
from ..core.geometry import PageGeometry, norm

GAP, MAX_PIXELS = 14, 24_000_000
TEXT_MODES = {"select", "mark"}
RECT_MODES = {"redact", "link", "crop", "field_text", "field_choice", "field_check", "cert", "shape"}
CLICK_MODES = {"note", "text", "stamp", "sign", "image"}


class PageItem(QGraphicsItem):
    def __init__(self, view, number, size):
        super().__init__()
        self.view, self.number, self.size = view, number, size
        self.image, self.key = None, None

    def boundingRect(self):
        return QRectF(-1, -1, self.size[0] + 2, self.size[1] + 2)

    def paint(self, p, option, widget=None):
        r = QRectF(0, 0, *self.size)
        p.fillRect(r, Qt.GlobalColor.white)
        scale = self.view.render_scale(self.size)
        key = (self.view, id(self.view.renderer), self.number, round(scale, 3))
        if key != self.key:
            self.view.worker.request(key, self.view.renderer, self.number, scale, 0)
        if self.image is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(r, self.image)
        pen = QPen(QColor("#B4BDB8"))
        pen.setCosmetic(True)
        p.setPen(pen)
        p.drawRect(r)


class PageView(QGraphicsView):
    page_changed = Signal(int)
    zoom_changed = Signal(float)
    finished = Signal(str, int, object)     # narzędzie, strona, dane (prostokąt/punkt/linie)
    annot_moved = Signal(int, int, float, float)
    annot_resized = Signal(int, int, object)
    annot_edit = Signal(int, int)
    annot_delete = Signal(int, int)
    field_set = Signal(int, int, str)
    text_entered = Signal(int, float, float, str)
    selection_changed = Signal()

    def __init__(self, worker, parent=None):
        super().__init__(parent)
        self.worker = worker
        self.setScene(QGraphicsScene(self))
        self.setAcceptDrops(False)  # inaczej podgląd przechwytuje pliki przeciągane na okno i je odrzuca
        self.viewport().setAcceptDrops(False)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.doc = self.renderer = None
        self.items_: list[PageItem] = []
        self.annots: dict[int, list] = {}
        self.fields: dict[int, list] = {}
        self.mode, self.fit = "select", True
        self.shape, self.color, self.size, self.width_ = "rect", (0.8, 0.1, 0.1), 12, 2.0
        self.marks: dict[int, list] = {}
        self.hits: list[tuple[int, list]] = []
        self.hit = -1
        self.selected: tuple[int, int] | None = None
        self.text_sel: tuple[int, int, int] | None = None
        self._drag, self._editor, self._current = None, None, 0
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        worker.done.connect(self._arrived)

    # --- dokument ---------------------------------------------------------
    def set_document(self, doc) -> None:
        self.close_editor(False)
        self._drag = None
        self.worker.cancel(self)
        self.doc, self.renderer = doc, doc.renderer
        self.annots.clear()
        self.fields.clear()
        self.text_sel = None
        sizes = [PageGeometry.of(p).size for p in doc.pdf.pages]
        if [i.size for i in self.items_] != sizes:
            pos = self.verticalScrollBar().value()
            self.scene().clear()
            self.items_ = []
            y, width = GAP, max(s[0] for s in sizes)
            for n, s in enumerate(sizes):
                item = PageItem(self, n, s)
                item.setPos((width - s[0]) / 2, y)
                self.scene().addItem(item)
                self.items_.append(item)
                y += s[1] + GAP
            self._current = min(self._current, len(sizes) - 1)
            self.scene().setSceneRect(-GAP, 0, width + 2 * GAP, y)
            if self.fit:
                self.fit_width()
            self.verticalScrollBar().setValue(pos)
        if self.selected and self.annot(*self.selected) is None:
            self.selected = None
        self.marks = {p: r for p, r in self.marks.items() if p < len(sizes)}
        self.scene().update()
        self.viewport().update()

    def page_annots(self, n) -> list:
        if n >= len(self.items_):
            return []
        if n not in self.annots and self.doc.busy:
            return []
        if n not in self.annots:
            self.annots[n] = annots.list_annots(self.doc.pdf, n)
        return self.annots[n]

    def page_fields(self, n) -> list:
        if n not in self.fields and self.doc.busy:
            return []
        if n not in self.fields:
            self.fields[n] = forms.list_fields(self.doc.pdf, n)
        return self.fields[n]

    def annot(self, n, index):
        return next((a for a in self.page_annots(n) if a.index == index), None)

    def _arrived(self, key, image) -> None:
        if key[0] is self and key[1] == id(self.renderer) and key[2] < len(self.items_):
            item = self.items_[key[2]]
            item.image, item.key = image, key
            item.update()

    def render_scale(self, size) -> float:
        s = self.transform().m11() * self.devicePixelRatioF()
        return min(s, (MAX_PIXELS / (size[0] * size[1])) ** 0.5)

    # --- przewijanie i powiększenie ----------------------------------------
    @property
    def zoom(self) -> float:
        return self.transform().m11() * 72 / 96

    def set_zoom(self, z: float, fit=False) -> None:
        z = max(0.1, min(8.0, z))
        self.fit = fit
        if abs(z - self.zoom) < 1e-6:  # zmieniła się tylko wysokość okna: nie przerywaj pisania
            return
        self.close_editor(True)
        self.resetTransform()
        self.scale(z * 96 / 72, z * 96 / 72)
        self.zoom_changed.emit(z)

    def fit_width(self) -> None:
        if self.items_:
            w = max(i.size[0] for i in self.items_) + 2 * GAP
            room = self.width() - self.verticalScrollBar().sizeHint().width() - 6
            self.set_zoom(min(1.6, room / w * 72 / 96), fit=True)

    def fit_page(self) -> None:
        if self.items_:
            s = self.items_[self._current].size
            self.set_zoom(min((self.width() - 30) / (s[0] + 2 * GAP), (self.height() - 8) / (s[1] + GAP)) * 72 / 96)
            self.go_to(self._current)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_zoom(self.zoom * 1.15 ** (e.angleDelta().y() / 120))
            e.accept()
        else:
            self.close_editor(True)
            super().wheelEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit:
            self.fit_width()

    def showEvent(self, e):
        super().showEvent(e)
        if self.fit:
            QTimer.singleShot(0, self.fit_width)

    def go_to(self, n: int, rect=None) -> None:
        if not 0 <= n < len(self.items_):
            return
        item = self.items_[n]
        if rect is not None:
            r = item.mapRectToScene(QRectF(QPointF(rect[0], rect[1]), QPointF(rect[2], rect[3])))
            self.ensureVisible(r, 60, 120)
        else:
            y = self.mapFromScene(item.scenePos()).y() + self.verticalScrollBar().value()
            self.verticalScrollBar().setValue(int(y - 6))
        self._set_current(n)

    def _scrolled(self) -> None:
        y = self.mapToScene(self.viewport().rect().center()).y()
        self._set_current(next((i.number for i in self.items_ if y < i.y() + i.size[1] + GAP), len(self.items_) - 1))

    def _set_current(self, n):
        if n != self._current and n >= 0:
            self._current = n
            self.page_changed.emit(n)

    @property
    def current(self) -> int:
        return min(self._current, max(0, len(self.items_) - 1))

    def visible_center(self) -> tuple[int, float, float]:
        n = self.current
        item = self.items_[n]
        p = item.mapFromScene(self.mapToScene(self.viewport().rect().center()))
        return n, min(max(p.x(), 0), item.size[0]), min(max(p.y(), 0), item.size[1])

    # --- mysz ---------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        self.close_editor(True)
        self.mode, self._drag = mode, None
        if mode != "select":
            self.selected = self.text_sel = None
            self.selection_changed.emit()
        self.viewport().setCursor(
            Qt.CursorShape.ArrowCursor if mode == "select" else
            Qt.CursorShape.IBeamCursor if mode in ("mark", "text") else Qt.CursorShape.CrossCursor)
        self.viewport().update()

    def _locate(self, pos, page=None):
        pt = self.mapToScene(pos)
        items = self.items_ if page is None else [self.items_[page]]
        for item in items:
            p = item.mapFromScene(pt)
            if page is not None or (0 <= p.x() <= item.size[0] and 0 <= p.y() <= item.size[1]):
                return item.number, min(max(p.x(), 0), item.size[0]), min(max(p.y(), 0), item.size[1])
        return None

    def _handle(self):
        """Uchwyt zmiany rozmiaru zaznaczonego elementu, w pikselach okna."""
        a = self.annot(*self.selected) if self.selected else None
        if a is None or not a.resizable:
            return None
        c = self.mapFromScene(self.items_[self.selected[0]].mapToScene(a.rect[2], a.rect[3]))
        return QRectF(c.x() - 7, c.y() - 7, 14, 14)

    @staticmethod
    def _inside(r, x, y, pad=1.5):
        return r[0] - pad <= x <= r[2] + pad and r[1] - pad <= y <= r[3] + pad

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.items_:
            return super().mousePressEvent(e)
        self.close_editor(True)
        self.setFocus()
        at = self._locate(e.position().toPoint())
        if at is None:
            self.selected = self.text_sel = None
            self.selection_changed.emit()
            self.viewport().update()
            return
        n, x, y = at
        if self.mode == "select":
            handle = self._handle()
            if handle is not None and handle.contains(e.position()):
                self._drag = {"kind": "resize", "page": self.selected[0], "start": (x, y), "now": (x, y)}
                return
            field = next((f for f in reversed(self.page_fields(n)) if self._inside(f.rect, x, y)), None)
            if field and field.kind != "signature":
                return self._fill(n, field)
            hit = next((a for a in reversed(self.page_annots(n)) if self._inside(a.rect, x, y)), None)
            self.text_sel = None
            self.selected = (n, hit.index) if hit else None
            self.selection_changed.emit()
            if hit and not self.doc.readonly:
                self._drag = {"kind": "move", "page": n, "start": (x, y), "now": (x, y)}
            elif not hit:
                self._start_text(n, x, y)
        elif self.mode == "mark":
            self._start_text(n, x, y)
        elif self.mode == "ink":
            self._drag = {"kind": "ink", "page": n, "points": [(x, y)]}
        elif self.mode in RECT_MODES:
            self._drag = {"kind": "rect", "page": n, "start": (x, y), "now": (x, y)}
        elif self.mode == "text":
            self.open_text(n, x, y)
        elif self.mode in CLICK_MODES:
            self.finished.emit(self.mode, n, (x, y))
        self.viewport().update()

    def _start_text(self, n, x, y):
        i = self.renderer.index_at(n, x, y)
        self._drag = {"kind": "text", "page": n, "first": i, "start": (x, y)}

    def mouseMoveEvent(self, e):
        d = self._drag
        if d is None:
            if self.mode == "select" and self.items_:
                at = self._locate(e.position().toPoint())
                handle = self._handle()
                shape, tip = Qt.CursorShape.ArrowCursor, ""
                if handle is not None and handle.contains(e.position()):
                    shape = Qt.CursorShape.SizeFDiagCursor
                elif at:
                    n, x, y = at
                    if any(self._inside(f.rect, x, y) for f in self.page_fields(n)):
                        shape = Qt.CursorShape.PointingHandCursor
                    else:
                        a = next((a for a in reversed(self.page_annots(n)) if self._inside(a.rect, x, y)), None)
                        if a:
                            shape, tip = Qt.CursorShape.SizeAllCursor, a.text if a.kind not in ("FreeText", "Stamp") else ""
                self.viewport().setCursor(shape)
                self.viewport().setToolTip(tip)
            return super().mouseMoveEvent(e)
        n, x, y = self._locate(e.position().toPoint(), d["page"])
        if d["kind"] == "ink":
            last = d["points"][-1]
            if abs(last[0] - x) + abs(last[1] - y) > 0.7:
                d["points"].append((x, y))
        elif d["kind"] == "text":
            i = self.renderer.index_at(n, x, y, 30)
            if i is not None and d["first"] is None:
                d["first"] = i
            if i is not None:
                a, b = sorted((d["first"], i))
                self.text_sel = (n, a, b - a + 1)
        else:
            d["now"] = (x, y)
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        if d is None:
            return super().mouseReleaseEvent(e)
        n = d["page"]
        if d["kind"] == "ink":
            self.finished.emit("ink", n, [d["points"]])
        elif d["kind"] == "text":
            if self.mode == "mark" and self.text_sel:
                rects = self.renderer.range_rects(*self.text_sel)
                self.text_sel = None
                if rects:
                    self.finished.emit("mark", n, rects)
            self.selection_changed.emit()
        else:
            (x0, y0), (x1, y1) = d["start"], d["now"]
            moved = abs(x1 - x0) + abs(y1 - y0) > 2
            if d["kind"] == "move" and moved and self.selected:
                self.annot_moved.emit(n, self.selected[1], x1 - x0, y1 - y0)
            elif d["kind"] == "resize" and moved:
                self.annot_resized.emit(n, self.selected[1], self._resized(d))
            elif d["kind"] == "rect":
                if self.mode == "field_check" and not moved:
                    x1, y1 = x0 + 14, y0 + 14
                    moved = True
                if moved and (self.mode == "shape" or abs(x1 - x0) > 3 and abs(y1 - y0) > 3):
                    data = ((x0, y0), (x1, y1)) if self.mode == "shape" else norm((x0, y0, x1, y1))
                    self.finished.emit(self.mode, n, data)
        self.viewport().update()

    def _resized(self, d):
        a = self.annot(*self.selected)
        x0, y0, x1, y1 = a.rect
        k = max(0.05, max((d["now"][0] - x0) / (x1 - x0), (d["now"][1] - y0) / (y1 - y0)))
        return x0, y0, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k

    def mouseDoubleClickEvent(self, e):
        at = self._locate(e.position().toPoint()) if self.items_ else None
        if self.mode != "select" or at is None:
            return
        self._drag = None
        n, x, y = at
        if self.selected:
            self.annot_edit.emit(*self.selected)
            return
        i = self.renderer.index_at(n, x, y)
        if i is not None:
            chars = self.renderer.chars(n)
            a = b = i
            while a > 0 and chars[a - 1][0].isalnum():
                a -= 1
            while b < len(chars) - 1 and chars[b + 1][0].isalnum():
                b += 1
            self.text_sel = (n, a, b - a + 1)
            self.selection_changed.emit()
            self.viewport().update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete and self.selected:
            self.annot_delete.emit(*self.selected)
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.selected:
            self.annot_edit.emit(*self.selected)
        elif e.key() in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
            self.go_to(self.current + (1 if e.key() == Qt.Key.Key_PageDown else -1))
        elif e.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.go_to(0 if e.key() == Qt.Key.Key_Home else len(self.items_) - 1)
        elif e.key() == Qt.Key.Key_Tab:
            super().keyPressEvent(e)
        else:
            super().keyPressEvent(e)

    def selected_text(self) -> str:
        return self.renderer.range_text(*self.text_sel) if self.text_sel else ""

    # --- edytory na stronie ---------------------------------------------------
    def _place(self, widget, n, rect):
        a = self.mapFromScene(self.items_[n].mapToScene(rect[0], rect[1]))
        b = self.mapFromScene(self.items_[n].mapToScene(rect[2], rect[3]))
        widget.setGeometry(a.x(), a.y(), max(40, b.x() - a.x()), max(20, b.y() - a.y()))

    def open_text(self, n, x, y) -> None:
        ed = QPlainTextEdit(self.viewport())
        px = max(8, int(self.size * self.transform().m11()))
        ed.setStyleSheet(f"font-family:'Segoe UI','Liberation Sans'; font-size:{px}px; padding:0; min-height:0;"
                         "border:2px solid #1F6FB2; background:rgba(255,255,255,235);")
        c = self.mapFromScene(self.items_[n].mapToScene(x, y))
        ed.setGeometry(c.x(), c.y(), max(180, min(420, self.viewport().width() - c.x() - 10)), int(px * 3.6))
        self._editor = (ed, lambda: self.text_entered.emit(n, x, y, ed.toPlainText().rstrip()) if ed.toPlainText().strip() else None)
        ed.installEventFilter(self)
        ed.show()
        ed.setFocus()

    def _fill(self, n, f):
        if f.readonly or self.doc.readonly or f.kind == "button":
            return
        if f.kind in ("check", "radio"):
            self.field_set.emit(n, f.index, "" if f.value and f.kind == "check" else "1")
            return
        scale = self.transform().m11()
        style = f"font-size:{max(9, int(min(12, (f.rect[3]-f.rect[1])*0.7)*scale))}px; padding:0 2px; min-height:0; border-radius:0;"
        if f.kind == "choice":
            ed = QComboBox(self.viewport())
            ed.setEditable(f.editable_choice)
            for value, label in f.options:
                ed.addItem(label, value)
            i = ed.findData(f.value)
            ed.setCurrentIndex(i)
            if i < 0 and f.editable_choice:
                ed.setEditText(f.value)
            get = lambda: ed.currentData() if ed.currentIndex() >= 0 and ed.currentText() == ed.itemText(ed.currentIndex()) else ed.currentText()
            ed.activated.connect(lambda: self.close_editor(True))
        elif f.multiline:
            ed = QPlainTextEdit(f.value.replace("\r", "\n"), self.viewport())
            get = ed.toPlainText
        else:
            ed = QLineEdit(f.value, self.viewport())
            if f.max_len:
                ed.setMaxLength(f.max_len)
            if f.password:
                ed.setEchoMode(QLineEdit.EchoMode.Password)
            get = ed.text
            ed.selectAll()
        ed.setStyleSheet(style)
        self._place(ed, n, f.rect)
        self._editor = (ed, lambda: self.field_set.emit(n, f.index, get()) if get() != f.value else None)
        self._field = (n, f.index)
        ed.installEventFilter(self)
        ed.show()
        ed.setFocus()
        if f.kind == "choice":
            QTimer.singleShot(0, ed.showPopup)

    def eventFilter(self, obj, e):
        if self._editor and obj is self._editor[0]:
            t = e.type()
            if t == e.Type.KeyPress:
                if e.key() == Qt.Key.Key_Escape:
                    self.close_editor(False)
                    return True
                multi = isinstance(obj, QPlainTextEdit)
                if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                        not multi or e.modifiers() & Qt.KeyboardModifier.ControlModifier):
                    self.close_editor(True)
                    return True
                if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and self.mode == "select":
                    where = self._field
                    self.close_editor(True)
                    self._next_field(where, -1 if e.key() == Qt.Key.Key_Backtab else 1)
                    return True
            elif t == e.Type.FocusOut and e.reason() not in (
                    Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
                QTimer.singleShot(0, lambda o=obj: self._editor and self._editor[0] is o and self.close_editor(True))
        return super().eventFilter(obj, e)

    def _next_field(self, where, step):
        every = [(n, f) for n in range(len(self.items_)) for f in self.page_fields(n)
                 if f.kind in ("text", "choice") and not f.readonly]
        pos = next((i for i, (n, f) in enumerate(every) if (n, f.index) == where), None)
        if pos is not None and 0 <= pos + step < len(every):
            n, f = every[pos + step]
            self.go_to(n, f.rect)
            self._fill(n, f)

    def close_editor(self, accept: bool) -> None:
        if self._editor:
            ed, commit = self._editor
            self._editor = None
            ed.removeEventFilter(self)
            ed.hide()
            if accept:
                commit()
            ed.deleteLater()

    # --- rysowanie nakładek ----------------------------------------------------
    def drawForeground(self, p, rect):
        if not self.items_:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for item in self.items_:
            if not item.sceneBoundingRect().intersects(rect):
                continue
            n = item.number
            p.save()
            p.translate(item.pos())
            q = lambda r: QRectF(QPointF(r[0], r[1]), QPointF(r[2], r[3]))
            if self.mode == "select" or self.mode.startswith("field"):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(70, 130, 200, 38))
                for f in self.page_fields(n):
                    if not f.readonly:
                        p.drawRect(q(f.rect))
            for i, (page, rects) in enumerate(self.hits):
                if page == n:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 130, 0, 130) if i == self.hit else QColor(255, 210, 0, 90))
                    for r in rects:
                        p.drawRect(q(r))
            for r in self.marks.get(n, []):
                p.setPen(self._pen("#B00020", 2))
                p.setBrush(QColor(0, 0, 0, 110))
                p.drawRect(q(r))
            if self.text_sel and self.text_sel[0] == n:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 216, 77, 120) if self.mode == "mark" else QColor(31, 111, 178, 80))
                for r in self.renderer.range_rects(*self.text_sel):
                    p.drawRect(q(r))
            d = self._drag if self._drag and self._drag["page"] == n else None
            if self.selected and self.selected[0] == n:
                a = self.annot(*self.selected)
                if a:
                    r = a.rect
                    if d and d["kind"] == "move":
                        dx, dy = d["now"][0] - d["start"][0], d["now"][1] - d["start"][1]
                        r = (r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy)
                    elif d and d["kind"] == "resize":
                        r = self._resized(d)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(self._pen("#1F6FB2", 2, True))
                    p.drawRect(q(r))
                    if a.resizable:
                        k = 5 / self.transform().m11()
                        p.setPen(self._pen("#1F6FB2", 2))
                        p.setBrush(Qt.GlobalColor.white)
                        p.drawRect(QRectF(r[2] - k, r[3] - k, 2 * k, 2 * k))
            if d and d["kind"] == "ink":
                p.setPen(QPen(QColor.fromRgbF(*self.color), self.width_, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolyline(QPolygonF([QPointF(*pt) for pt in d["points"]]))
            if d and d["kind"] == "rect":
                a, b = QPointF(*d["start"]), QPointF(*d["now"])
                r = QRectF(a, b).normalized()
                if self.mode == "shape":
                    p.setPen(QPen(QColor.fromRgbF(*self.color), self.width_))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    {"rect": lambda: p.drawRect(r), "oval": lambda: p.drawEllipse(r)}.get(
                        self.shape, lambda: p.drawLine(a, b))()
                elif self.mode == "crop":
                    path = QPainterPath()
                    path.addRect(QRectF(0, 0, *item.size))
                    path.addRect(r)
                    p.fillPath(path, QColor(0, 0, 0, 110))
                else:
                    p.setPen(self._pen("#1F6FB2", 2, True))
                    p.setBrush(QColor(0, 0, 0, 110) if self.mode == "redact" else QColor(31, 111, 178, 40))
                    p.drawRect(r)
            p.restore()

    @staticmethod
    def _pen(color, width, dashed=False):
        pen = QPen(QColor(color), width, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        return pen
