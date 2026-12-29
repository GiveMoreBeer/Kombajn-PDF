"""Okna dialogowe narzędzi."""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QPointF, QStandardPaths, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QPlainTextEdit, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

from ..core import annots, compress, content, sign, tools
from ..core.document import Document, write_atomic
from ..core.pages import parse_ranges
from .widgets import (IMG, PDF, Colors, ask_folder, ask_open, button, error, info, label)

COLORS = [("Czarny", (0.0, 0.0, 0.0)), ("Czerwony", (0.8, 0.1, 0.1)), ("Niebieski", (0.1, 0.25, 0.7)), ("Zielony", (0.1, 0.5, 0.2))]
MARKERS = [("Żółty", (1.0, 0.85, 0.3)), ("Zielony", (0.56, 0.86, 0.62)), ("Niebieski", (0.56, 0.8, 1.0)), ("Różowy", (1.0, 0.68, 0.78))]


class Dialog(QDialog):
    def __init__(self, parent, title: str, ok="Zastosuj", width=440):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(22, 20, 22, 18)
        self.outer.setSpacing(12)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.outer.addLayout(self.form)
        self.buttons = QDialogButtonBox()
        self.ok = self.buttons.addButton(ok, QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok.setObjectName("primary")
        self.buttons.addButton("Anuluj", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.try_accept)
        self.buttons.rejected.connect(self.reject)

    def run(self) -> bool:
        self.outer.addWidget(self.buttons)
        return self.exec() == QDialog.DialogCode.Accepted

    def check(self) -> str | None:
        """Zwraca opis błędu albo None."""

    def try_accept(self):
        problem = self.check()
        if problem:
            error(self, problem)
        else:
            self.accept()


class Scope(QWidget):
    """Wybór stron: wszystkie, bieżąca/zaznaczone, zakres."""
    def __init__(self, count, current: list[int]):
        super().__init__()
        self.count, self.current = count, current
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.addItems(["Wszystkie", "Bieżąca" if len(current) == 1 else f"Zaznaczone ({len(current)})", "Zakres"])
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("np. 1-3, 5")
        self.edit.setAccessibleName("Zakres stron")
        self.edit.setVisible(False)
        self.combo.currentIndexChanged.connect(lambda i: self.edit.setVisible(i == 2))
        row.addWidget(self.combo)
        row.addWidget(self.edit, 1)

    def pages(self) -> list[int]:
        i = self.combo.currentIndex()
        if i == 2:
            return sorted({p for part in parse_ranges(self.edit.text(), self.count) for p in part})
        return list(range(self.count)) if i == 0 else self.current

    def problem(self) -> str | None:
        try:
            self.pages()
        except ValueError as e:
            return str(e)


class PasswordDialog(Dialog):
    def __init__(self, parent, name, wrong):
        super().__init__(parent, "Hasło", "Otwórz")
        self.form.addRow(label(("Hasło jest nieprawidłowe. " if wrong else "") + f"Podaj hasło do pliku {name}.", "", True))
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.form.addRow("Hasło", self.edit)


class TextDialog(Dialog):
    def __init__(self, parent, title, text="", size=None, color=None):
        super().__init__(parent, title, "Zapisz")
        self.edit = QPlainTextEdit(text)
        self.edit.setMinimumHeight(120)
        self.edit.setAccessibleName("Treść")
        self.form.addRow(self.edit)
        self.size = QDoubleSpinBox(minimum=4, maximum=200, value=size or 12, decimals=1)
        self.color = color or (0, 0, 0)
        if size:
            self.form.addRow("Rozmiar", self.size)
            self.form.addRow("Kolor", Colors(COLORS, self.color, lambda c: setattr(self, "color", c)))

    def check(self):
        return None if self.edit.toPlainText().strip() else "Wpisz treść."


class WatermarkDialog(Dialog):
    def __init__(self, parent, count, current):
        super().__init__(parent, "Znak wodny")
        self.text = QLineEdit("KOPIA")
        self.form.addRow("Tekst", self.text)
        self.image = None
        self.pick = button("Użyj obrazu zamiast tekstu…", "image", self._image)
        self.form.addRow("", self.pick)
        self.size = QSpinBox(minimum=8, maximum=300, value=72)
        self.form.addRow("Rozmiar tekstu", self.size)
        self.color = (0.8, 0.1, 0.1)
        self.form.addRow("Kolor tekstu", Colors(COLORS, self.color, lambda c: setattr(self, "color", c)))
        self.opacity = QSlider(Qt.Orientation.Horizontal, minimum=5, maximum=100, value=25)
        self.form.addRow("Krycie", self.opacity)
        self.angle = QSpinBox(minimum=-90, maximum=90, value=45)
        self.angle.setSuffix("°")
        self.form.addRow("Obrót", self.angle)
        self.under = QCheckBox("Umieść pod treścią strony")
        self.form.addRow("", self.under)
        self.scope = Scope(count, current)
        self.form.addRow("Strony", self.scope)

    def _image(self):
        names = ask_open(self, flt=IMG, title="Wybierz obraz")
        if names:
            try:
                self.image = annots.load_image(names[0])
                self.pick.setText(Path(names[0]).name)
                self.text.setEnabled(False)
            except Exception:
                error(self, "Nie udało się odczytać obrazu.")

    def check(self):
        return self.scope.problem() or (None if self.image or self.text.text().strip() else "Wpisz tekst albo wybierz obraz.")

    def apply(self, pdf, pages=None):
        content.watermark(pdf, self.scope.pages() if pages is None else pages, self.text.text().strip(), self.image,
                          size=self.size.value(), color=self.color, opacity=self.opacity.value() / 100,
                          angle=self.angle.value(), under=self.under.isChecked())


class HeaderDialog(Dialog):
    SPOTS = [("gl", "Góra, lewa"), ("gs", "Góra, środek"), ("gp", "Góra, prawa"),
             ("dl", "Dół, lewa"), ("ds", "Dół, środek"), ("dp", "Dół, prawa")]

    def __init__(self, parent, count, current, filename, numbering=False):
        super().__init__(parent, "Numeracja stron" if numbering else "Nagłówek i stopka", width=500)
        self.filename, self.numbering, self.edits = filename, numbering, {}
        if numbering:
            self.spot = QComboBox()
            for key, text in self.SPOTS:
                self.spot.addItem(text, key)
            self.spot.setCurrentIndex(4)
            self.style = QComboBox()
            for text, value in (("1", "{strona}"), ("1 / 10", "{strona} / {stron}"), ("Strona 1 z 10", "Strona {strona} z {stron}"), ("– 1 –", "– {strona} –")):
                self.style.addItem(text, value)
            self.form.addRow("Miejsce", self.spot)
            self.form.addRow("Wygląd", self.style)
        else:
            for key, text in self.SPOTS:
                self.edits[key] = QLineEdit()
                self.form.addRow(text, self.edits[key])
            self.form.addRow(label("Możesz użyć: {strona}, {stron}, {data}, {plik}", "muted", True))
        self.first = QSpinBox(minimum=0, maximum=99999, value=1)
        self.form.addRow("Pierwszy numer", self.first)
        self.size = QSpinBox(minimum=5, maximum=40, value=10)
        self.form.addRow("Rozmiar", self.size)
        self.scope = Scope(count, current)
        self.form.addRow("Strony", self.scope)

    def texts(self):
        if self.numbering:
            return {self.spot.currentData(): self.style.currentData()}
        return {k: e.text() for k, e in self.edits.items()}

    def check(self):
        return self.scope.problem() or (None if any(t.strip() for t in self.texts().values()) else "Wpisz tekst w co najmniej jednym polu.")

    def apply(self, pdf, pages=None):
        content.header_footer(pdf, self.scope.pages() if pages is None else pages, self.texts(), size=self.size.value(),
                              first=self.first.value(), date=date.today().strftime("%d.%m.%Y"), filename=self.filename)


class LinkDialog(Dialog):
    def __init__(self, parent, count):
        super().__init__(parent, "Link", "Dodaj")
        self.kind = QComboBox()
        self.kind.addItems(["Adres internetowy", "Strona w tym pliku"])
        self.url = QLineEdit("https://")
        self.page = QSpinBox(minimum=1, maximum=count)
        self.form.addRow("Prowadzi do", self.kind)
        self.form.addRow("Adres", self.url)
        self.form.addRow("Numer strony", self.page)
        self.kind.currentIndexChanged.connect(self._show)
        self._show(0)

    def _show(self, i):
        self.form.setRowVisible(self.url, i == 0)
        self.form.setRowVisible(self.page, i == 1)

    def target(self):
        url = self.url.text().strip()
        if self.kind.currentIndex():
            return {"target": self.page.value() - 1}
        if "@" in url and "/" not in url:
            url = "mailto:" + url
        elif "://" not in url and not url.startswith("mailto:"):
            url = "https://" + url
        return {"url": url}

    def check(self):
        return "Wpisz adres." if self.kind.currentIndex() == 0 and self.url.text().strip() in ("", "https://") else None


class SecurityDialog(Dialog):
    def __init__(self, parent, has_password):
        super().__init__(parent, "Hasło do pliku", "Ustaw")
        self.one, self.two = QLineEdit(), QLineEdit()
        for e in (self.one, self.two):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        self.form.addRow("Nowe hasło", self.one)
        self.form.addRow("Powtórz hasło", self.two)
        self.form.addRow(label("Bez hasła nie da się otworzyć pliku ani go odzyskać. Zapisz je w bezpiecznym miejscu. "
                               "Hasło zacznie działać po zapisaniu pliku.", "muted", True))
        self.remove = False
        if has_password:
            b = self.buttons.addButton("Usuń hasło", QDialogButtonBox.ButtonRole.DestructiveRole)
            b.clicked.connect(self._remove)

    def _remove(self):
        self.remove = True
        self.accept()

    def check(self):
        if not self.one.text():
            return "Wpisz hasło."
        return None if self.one.text() == self.two.text() else "Hasła nie są takie same."


class FieldDialog(Dialog):
    def __init__(self, parent, kind):
        super().__init__(parent, {"text": "Pole tekstowe", "check": "Pole wyboru", "choice": "Lista"}[kind], "Dodaj")
        self.kind = kind
        self.name = QLineEdit({"text": "Tekst", "check": "Zgoda", "choice": "Lista"}[kind])
        self.form.addRow("Nazwa pola", self.name)
        self.multi = QCheckBox("Wiele wierszy")
        self.options = QPlainTextEdit()
        self.options.setPlaceholderText("Jedna odpowiedź w wierszu")
        if kind == "text":
            self.form.addRow("", self.multi)
        if kind == "choice":
            self.form.addRow("Odpowiedzi", self.options)

    def choices(self):
        return [o.strip() for o in self.options.toPlainText().splitlines() if o.strip()]

    def check(self):
        if not self.name.text().strip():
            return "Wpisz nazwę pola."
        return "Wpisz co najmniej jedną odpowiedź." if self.kind == "choice" and not self.choices() else None


# --- podpis odręczny ---------------------------------------------------------
def _signature_file() -> Path:
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)) / "podpis.png"


class Pad(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(520, 190)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.strokes, self.image, self.color = [], None, QColor(20, 40, 120)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.white)
        p.setPen(QColor("#87938D"))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.drawLine(30, 140, self.width() - 30, 140)
        if self.image is not None:
            q = QImage(self.image.tobytes("raw", "RGBA"), *self.image.size, self.image.width * 4, QImage.Format.Format_RGBA8888)
            q = q.scaled(480, 170, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawImage((self.width() - q.width()) // 2, (self.height() - q.height()) // 2, q)
        self._draw(p)

    def _draw(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for s in self.strokes:
            p.drawPolyline(s) if len(s) > 1 else p.drawPoint(s[0])

    def mousePressEvent(self, e):
        self.image = None
        self.strokes.append([QPointF(e.position())])
        self.update()

    def mouseMoveEvent(self, e):
        if self.strokes and e.buttons():
            self.strokes[-1].append(QPointF(e.position()))
            self.update()

    def result(self) -> Image.Image | None:
        if self.image is not None:
            return self.image
        if not self.strokes:
            return None
        k = 4
        img = QImage(self.width() * k, self.height() * k, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.scale(k, k)
        self._draw(p)
        p.end()
        buf = QBuffer()
        buf.open(QBuffer.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        out = Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")
        return out.crop(out.getbbox())


def ink_only(img: Image.Image) -> Image.Image:
    """Ze zdjęcia podpisu na kartce zostawia sam atrament."""
    img = img.convert("RGBA")
    img.thumbnail((1600, 1600))
    if img.getchannel("A").getextrema()[0] < 250:
        return img.crop(img.getbbox())
    gray = img.convert("L")
    paper = sorted(gray.resize((64, 64)).getdata())[int(64 * 64 * .7)]
    alpha = gray.point(lambda v: max(0, min(255, int((paper * 0.85 - v) * 255 / max(1, paper * 0.35)))))
    img.putalpha(alpha)
    box = alpha.getbbox()
    return img.crop(box) if box else img


class SignatureDialog(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Podpis odręczny", "Użyj podpisu", 560)
        self.outer.insertWidget(0, label("Podpisz się myszą, piórem lub palcem", "muted"))
        self.pad = Pad()
        self.outer.insertWidget(1, self.pad)
        row = QHBoxLayout()
        row.addWidget(button("Wyczyść", "", self._clear))
        row.addWidget(button("Wczytaj zdjęcie podpisu…", "image", self._load))
        row.addStretch()
        self.outer.insertLayout(2, row)
        self.keep = QCheckBox("Zapamiętaj podpis na tym komputerze")
        self.outer.insertWidget(3, self.keep)
        f = _signature_file()
        if f.exists():
            try:
                self.pad.image = Image.open(io.BytesIO(f.read_bytes())).convert("RGBA")
                self.keep.setChecked(True)
            except OSError:
                pass

    def _clear(self):
        self.pad.strokes, self.pad.image = [], None
        self.pad.update()

    def _load(self):
        names = ask_open(self, flt=IMG, title="Zdjęcie podpisu")
        if names:
            try:
                self.pad.strokes, self.pad.image = [], ink_only(annots.load_image(names[0]))
                self.pad.update()
            except Exception:
                error(self, "Nie udało się odczytać obrazu.")

    def check(self):
        self.image = self.pad.result()
        if self.image is None:
            return "Najpierw narysuj podpis."
        f = _signature_file()
        try:
            if self.keep.isChecked():
                f.parent.mkdir(parents=True, exist_ok=True)
                buf = io.BytesIO()
                self.image.save(buf, "PNG")
                write_atomic(f, buf.getvalue())
            elif f.exists():
                f.unlink()
        except OSError:
            pass


class CertificateDialog(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Podpis certyfikatem", "Podpisz i zapisz…", 500)
        self.signer, self.path = None, ""
        self.pick = button("Wybierz plik .p12 lub .pfx…", "cert", self._pick)
        self.form.addRow("Certyfikat", self.pick)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.form.addRow("Hasło certyfikatu", self.password)
        self.reason = QLineEdit()
        self.form.addRow("Powód (opcjonalnie)", self.reason)
        self.form.addRow(label("Podpis powstaje na tym komputerze, bez znacznika czasu z internetu. "
                               "Każda późniejsza zmiana pliku unieważni podpis.", "muted", True))

    def _pick(self):
        names = ask_open(self, flt="Certyfikaty (*.p12 *.pfx)", title="Wybierz certyfikat")
        if names:
            self.path = names[0]
            self.pick.setText(Path(self.path).name)

    def check(self):
        if not self.path:
            return "Wybierz plik certyfikatu."
        try:
            self.signer = sign.load(Path(self.path).read_bytes(), self.password.text())
        except (sign.BadCertificate, OSError) as e:
            return str(e)
        if sign.expired(self.signer):
            return "Ten certyfikat jest nieważny: minął jego termin albo jeszcze się nie zaczął."


class CompressDialog(Dialog):
    LEVELS = [("medium", "Zalecana: dobra jakość na ekranie i w druku biurowym"),
              ("strong", "Mocna: najmniejszy plik, słabsze zdjęcia"),
              ("light", "Bez utraty jakości: niewielki zysk")]

    def __init__(self, parent, size):
        super().__init__(parent, "Kompresja", "Zmniejsz")
        self.level = QComboBox()
        for key, text in self.LEVELS:
            self.level.addItem(text, key)
        if size:
            self.form.addRow(label(f"Obecny rozmiar: {human(size)}"))
        self.form.addRow("Poziom", self.level)


class ImagesDialog(Dialog):
    def __init__(self, parent, count, current):
        super().__init__(parent, "Strony na obrazy", "Zapisz…")
        self.fmt = QComboBox()
        self.fmt.addItem("PNG (bez utraty jakości)", "png")
        self.fmt.addItem("JPG (mniejsze pliki)", "jpg")
        self.dpi = QComboBox()
        for text, v in (("150 dpi, na ekran", 150), ("300 dpi, do druku", 300), ("96 dpi, najmniejsze", 96), ("600 dpi, największe", 600)):
            self.dpi.addItem(text, v)
        self.scope = Scope(count, current)
        self.form.addRow("Format", self.fmt)
        self.form.addRow("Jakość", self.dpi)
        self.form.addRow("Strony", self.scope)

    def check(self):
        return self.scope.problem()


def human(n: int) -> str:
    return f"{n/1024/1024:.1f} MB".replace(".", ",") if n >= 1024 * 1024 else f"{max(1, round(n/1024))} KB"


class BatchDialog(Dialog):
    """Ta sama operacja na wielu plikach. Oryginały pozostają bez zmian."""
    OPS = [("compress", "Kompresuj"), ("watermark", "Dodaj znak wodny"), ("number", "Ponumeruj strony"),
           ("password", "Ustaw hasło"), ("metadata", "Usuń metadane"), ("rotate", "Obróć strony w prawo"),
           ("images", "Zapisz strony jako obrazy"), ("text", "Wyciągnij tekst")]

    def __init__(self, parent):
        super().__init__(parent, "Praca na wielu plikach", "Wykonaj", 560)
        self.setAcceptDrops(True)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setMinimumHeight(170)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.outer.insertWidget(0, self.list)
        row = QHBoxLayout()
        row.addWidget(button("Dodaj pliki", "plus", lambda: self.add(ask_open(self, True, PDF, "Wybierz pliki"))))
        row.addWidget(button("Usuń zaznaczone", "", lambda: [self.list.takeItem(self.list.row(i)) for i in self.list.selectedItems()]))
        row.addStretch()
        self.outer.insertLayout(1, row)
        self.op = QComboBox()
        for key, text in self.OPS:
            self.op.addItem(text, key)
        self.form.addRow("Operacja", self.op)
        self.folder = ""
        self.where = button("Wybierz folder…", "open", self._folder)
        self.form.addRow("Zapisz w", self.where)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add([u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(".pdf")])

    def add(self, names):
        have = self.files()
        self.list.addItems([n for n in names if n not in have])

    def files(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def _folder(self):
        f = ask_folder(self, "Gdzie zapisać wyniki?")
        if f:
            self.folder = f
            self.where.setText(f)

    def check(self):
        if not self.files():
            return "Dodaj co najmniej jeden plik."
        if not self.folder:
            return "Wybierz folder na wyniki."
        self.operation = self._prepare(self.op.currentData())
        return None if self.operation else "Nie wybrano ustawień operacji."

    def _prepare(self, op):
        def saving(change, suffix):
            def run(doc: Document, folder, stem):
                change(doc)
                doc.save(tools.unique(folder / f"{stem} - {suffix}.pdf"))
            return run

        def every(doc):
            return list(range(doc.page_count))
        if op == "compress":
            d = CompressDialog(self, 0)
            if d.run():
                level = d.level.currentData()
                return saving(lambda doc: doc.edit("", lambda p: compress.compress(p, level)), "mniejszy")
        elif op == "watermark":
            d = WatermarkDialog(self, 1, [0])
            d.form.setRowVisible(d.scope, False)
            if d.run():
                return saving(lambda doc: doc.edit("", lambda p: d.apply(p, every(doc))), "znak wodny")
        elif op == "number":
            d = HeaderDialog(self, 1, [0], "", True)
            d.form.setRowVisible(d.scope, False)
            if d.run():
                return saving(lambda doc: doc.edit("", lambda p: d.apply(p, every(doc))), "numeracja")
        elif op == "password":
            d = SecurityDialog(self, False)
            if d.run():
                pw = d.one.text()
                return saving(lambda doc: doc.set_password(pw), "z hasłem")
        elif op == "metadata":
            return saving(lambda doc: doc.edit("", content.strip_metadata), "bez metadanych")
        elif op == "rotate":
            from ..core.pages import rotate
            return saving(lambda doc: doc.edit("", lambda p: rotate(p, every(doc), 90)), "obrócony")
        elif op == "images":
            d = ImagesDialog(self, 1, [0])
            d.form.setRowVisible(d.scope, False)
            if d.run():
                fmt, dpi = d.fmt.currentData(), d.dpi.currentData()
                return lambda doc, folder, stem: tools.page_images(doc.renderer, every(doc), folder, stem, fmt, dpi)
        elif op == "text":
            def text(doc, folder, stem):
                if not doc.can_copy:
                    raise ValueError("autor zablokował kopiowanie treści")
                write_atomic(tools.unique(folder / f"{stem}.txt"), tools.text(doc.renderer).encode("utf-8-sig"))
            return text
        return None


__all__ = [n for n in dir() if n.endswith("Dialog")] + ["human", "COLORS", "MARKERS", "info"]
