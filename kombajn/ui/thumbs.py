"""Lista miniatur: w panelu bocznym i jako siatka stron."""
from __future__ import annotations

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QApplication, QListView, QListWidget, QListWidgetItem

from ..core.geometry import PageGeometry
from .faults import after_drag, watch
from .widgets import accept_copy, local_files

# kolory plików w studni; dobrane tak, żeby sąsiednie dało się odróżnić także bez rozpoznawania barw
FILE_COLORS = ["#35607D", "#D98E04", "#4F7F52", "#A3456B", "#6B5BA8", "#1D8A99", "#9A5A2C", "#5F6B66"]


def file_color(number: int) -> QColor:
    return QColor(FILE_COLORS[(number - 1) % len(FILE_COLORS)])


class ThumbList(QListWidget):
    reordered = Signal(list)
    files_dropped = Signal(list, int)  # pliki i miejsce: przed którą stroną

    def __init__(self, worker, width: int, grid: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("thumbs")
        self.worker, self.box, self.grid = worker, QSize(width, int(width * 1.36)), grid
        self.renderer, self._sizes, self._drop, self.owners = None, [], None, []
        self._drawn = []  # nie w danych elementów: Windows odczytuje je przy przeciąganiu
        self.setIconSize(self.box)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight if grid else QListView.Flow.TopToBottom)
        self.setWrapping(grid)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSpacing(10 if grid else 4)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        watch(self)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)  # setMovement(Static) to wyłącza i stron nie dało się przestawić myszą
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(30)
        self._timer = QTimer(self, singleShot=True, interval=40)
        self._timer.timeout.connect(self._request)
        self.verticalScrollBar().valueChanged.connect(lambda: self._timer.start())
        worker.done.connect(self._arrived)

    def set_document(self, doc) -> None:
        self.worker.cancel(self)
        self.renderer = doc.renderer
        self.owners = doc.owners if doc.foreign else []
        names = doc.names
        keep = sorted(i.row() for i in self.selectedIndexes())
        self._sizes = [PageGeometry.of(p).size for p in doc.pdf.pages]
        self.blockSignals(True)
        cell = QSize(self.box.width() + 22, self.box.height() + 46)
        while self.count() > len(self._sizes):
            self.takeItem(self.count() - 1)
        blank = QPixmap(self.box)
        blank.fill(Qt.GlobalColor.transparent)
        while self.count() < len(self._sizes):
            item = QListWidgetItem(QIcon(blank), str(self.count() + 1))
            item.setSizeHint(cell)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.addItem(item)
        self._drawn = [False] * self.count()
        for i in range(self.count()):
            o = self.owners[i] if self.owners else None
            self.item(i).setToolTip(names.get(o, "") if o else "Ctrl lub Shift zaznacza więcej stron")
        for i in keep:
            if i < self.count():
                self.item(i).setSelected(True)
        self.blockSignals(False)
        self._timer.start()

    def resize_box(self, width: int) -> None:
        """Rozmiar miniatur w studni."""
        width = max(90, min(420, width))
        if width == self.box.width():
            return
        self.worker.cancel(self)
        self.box = QSize(width, int(width * 1.36))
        self.setIconSize(self.box)
        for i in range(self.count()):
            self.item(i).setSizeHint(QSize(self.box.width() + 22, self.box.height() + 46))
        self._drawn = [False] * self.count()
        self.doItemsLayout()
        self._timer.start()

    def pages(self) -> list[int]:
        return sorted(i.row() for i in self.selectedIndexes())

    def select(self, pages) -> None:
        chosen = QItemSelection()
        for i in pages:
            if 0 <= i < self.count():
                index = self.model().index(i, 0)
                chosen.select(index, index)
        self.selectionModel().select(chosen, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _request(self) -> None:
        if self.renderer is None or not self.isVisible():
            return
        area = self.viewport().rect().adjusted(0, -200, 0, 300)
        dpr = self.devicePixelRatioF()
        seen = False
        for i in range(self.count()):
            item = self.item(i)
            if not self.visualItemRect(item).intersects(area):
                if seen:
                    break
                continue
            seen = True
            if self._drawn[i]:
                continue
            w, h = self._sizes[i]
            scale = min(self.box.width() / w, self.box.height() / h) * dpr
            self.worker.request((self, id(self.renderer), i), self.renderer, i, scale, 2)

    def _arrived(self, key, image) -> None:
        if key[0] is not self or key[1] != id(self.renderer) or key[2] >= self.count():
            return
        dpr = self.devicePixelRatioF()
        pm = QPixmap(self.box * dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        x, y = (pm.width() - image.width()) // 2, (pm.height() - image.height()) // 2
        p.drawImage(x, y, image)
        p.setPen(QColor("#AEB8B2"))
        p.drawRect(x, y, image.width() - 1, image.height() - 1)
        p.end()
        pm.setDevicePixelRatio(dpr)
        icon = QIcon(pm)
        icon.addPixmap(pm, QIcon.Mode.Selected)  # bez przyciemniania zaznaczonej strony
        item = self.item(key[2])
        item.setIcon(icon)
        self._drawn[key[2]] = True

    def showEvent(self, e):
        super().showEvent(e)
        self._timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._timer.start()

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        K = Qt.Key
        if self.currentItem() and e.key() in (K.Key_Home, K.Key_End, K.Key_Up, K.Key_Down, K.Key_Left, K.Key_Right, K.Key_PageUp, K.Key_PageDown):
            self.scrollToItem(self.currentItem())  # także gdy bieżąca strona się nie zmieniła

    # --- przeciąganie stron ----------------------------------------------
    def _slot(self, pos) -> int:
        index = self.indexAt(pos)
        if not index.isValid():
            for i in range(self.count()):
                r = self.visualItemRect(self.item(i))
                if r.top() - 8 <= pos.y() <= r.bottom() + 8 and pos.x() < r.center().x() or r.top() > pos.y():
                    return i
            return self.count()
        r = self.visualRect(index)
        after = pos.x() > r.center().x() if self.grid else pos.y() > r.center().y()
        return index.row() + after

    def dragEnterEvent(self, e):
        files = e.mimeData().hasUrls() and local_files(e.mimeData()) and not QApplication.activeModalWidget()
        e.acceptProposedAction() if e.source() is self or files else e.ignore()

    def dragMoveEvent(self, e):
        files = e.source() is not self
        if files and not e.mimeData().hasUrls():
            return e.ignore()
        super().dragMoveEvent(e)  # przewijanie przy krawędzi
        self._drop = self._slot(e.position().toPoint())
        self.viewport().update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._drop = None
        self.viewport().update()

    def dropEvent(self, e):
        slot, self._drop = self._slot(e.position().toPoint()), None
        self.viewport().update()
        if e.source() is not self:
            files = local_files(e.mimeData())
            accept_copy(e)
            QTimer.singleShot(0, lambda: self.files_dropped.emit(files, slot))
            return
        moving = self.pages()
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        order = [i for i in range(slot) if i not in moving] + moving + \
                [i for i in range(slot, self.count()) if i not in moving]
        if moving and order != list(range(self.count())):
            after_drag(lambda: self.reordered.emit(order))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.owners:
            p = QPainter(self.viewport())
            for i in range(self.count()):
                r = self.visualItemRect(self.item(i))
                if r.top() > e.rect().bottom():
                    break
                if r.bottom() >= e.rect().top() and self.owners[i]:
                    p.fillRect(QRect(r.left() + 8, r.bottom() - 6, r.width() - 16, 4), file_color(self.owners[i]))
            p.end()
        if self._drop is not None and self.count():
            last = self._drop >= self.count()
            r: QRect = self.visualItemRect(self.item(min(self._drop, self.count() - 1)))
            p = QPainter(self.viewport())
            p.setPen(QPen(QColor("#1F6FB2"), 4))
            if self.grid:
                x = r.right() + 5 if last else r.left() - 5
                p.drawLine(x, r.top(), x, r.bottom())
            else:
                y = r.bottom() + 2 if last else r.top() - 2
                p.drawLine(r.left(), y, r.right(), y)
