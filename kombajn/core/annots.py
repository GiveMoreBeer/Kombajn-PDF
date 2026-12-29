"""Adnotacje: zakreślenia, notatki, tekst, obrazy, rysunek odręczny."""
from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from datetime import datetime

import pikepdf
from PIL import Image, ImageOps
from pikepdf import Array, Dictionary, Name, String
from reportlab.lib.utils import ImageReader

from . import draw
from .geometry import PageGeometry, Rect, norm

HIDDEN_FROM_USER = {"/Widget", "/Link", "/Popup"}


@dataclass
class AnnotInfo:
    index: int
    kind: str
    rect: Rect
    text: str
    font_size: float = 0.0
    color: tuple[float, float, float] = (0, 0, 0)

    @property
    def resizable(self) -> bool:
        return self.kind == "Stamp"


def _append(pdf, page, annot) -> int:
    if not isinstance(page.obj.get("/Annots"), Array):
        page.obj.Annots = Array()
    page.obj.Annots.append(pdf.make_indirect(annot))
    return len(page.obj.Annots) - 1


def _base(subtype: str, geo: PageGeometry, rect: Rect, form, text: str = "") -> Dictionary:
    d = Dictionary(
        Type=Name.Annot, Subtype=Name("/" + subtype), Rect=Array(geo.rect_to_pdf(rect)),
        F=4, NM=String(str(uuid.uuid4())), Contents=String(text),
        M=String(datetime.now().strftime("D:%Y%m%d%H%M%S")))
    d.AP = Dictionary(N=form)
    return d


def add_highlight(pdf, page_no: int, rects: list[Rect], color=(1, 0.85, 0.1), text="") -> int:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    rects = [norm(r) for r in rects]
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[2] for r in rects), max(r[3] for r in rects)
    w, h = x1 - x0, y1 - y0
    ops = "/GS gs {:.3f} {:.3f} {:.3f} rg\n".format(*color)
    quads = []
    for r in rects:
        ops += f"{r[0]-x0:.2f} {y1-r[3]:.2f} {r[2]-r[0]:.2f} {r[3]-r[1]:.2f} re f\n"
        for x, y in ((r[0], r[1]), (r[2], r[1]), (r[0], r[3]), (r[2], r[3])):
            quads += geo.to_pdf(x, y)
    form = draw.raw_form(pdf, w, h, ops, geo.upright, blend="/Multiply")
    a = _base("Highlight", geo, (x0, y0, x1, y1), form, text)
    a.C, a.QuadPoints = Array(color), Array(quads)
    return _append(pdf, page, a)


def add_ink(pdf, page_no: int, strokes, color=(0.1, 0.2, 0.7), width=2.0) -> int:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    pts = [p for s in strokes for p in s]
    x0, y0 = min(p[0] for p in pts) - width, min(p[1] for p in pts) - width
    x1, y1 = max(p[0] for p in pts) + width, max(p[1] for p in pts) + width
    ops = "/GS gs 1 J 1 j {:.3f} {:.3f} {:.3f} RG {:.2f} w\n".format(*color, width)
    ink = Array()
    for stroke in strokes:
        if len(stroke) == 1:
            stroke = [stroke[0], (stroke[0][0] + 0.1, stroke[0][1])]
        ops += " ".join(f"{x-x0:.2f} {y1-y:.2f} {'l' if i else 'm'}"
                        for i, (x, y) in enumerate(stroke)) + " S\n"
        ink.append(Array([v for p in stroke for v in geo.to_pdf(*p)]))
    form = draw.raw_form(pdf, x1 - x0, y1 - y0, ops, geo.upright)
    a = _base("Ink", geo, (x0, y0, x1, y1), form)
    a.C, a.InkList, a.BS = Array(color), ink, Dictionary(W=width)
    return _append(pdf, page, a)


def add_note(pdf, page_no: int, x: float, y: float, text: str) -> int:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    ops = ("/GS gs 1 0.85 0.2 rg 0.5 0.4 0 RG 1 w 1 1 18 18 re B\n"
           "5 14 m 15 14 l S 5 10 m 15 10 l S 5 6 m 12 6 l S")
    form = draw.raw_form(pdf, 20, 20, ops, geo.upright)
    a = _base("Text", geo, (x, y, x + 20, y + 20), form, text)
    a.Name, a.C, a.F = Name.Note, Array([1, 0.85, 0.2]), 28
    return _append(pdf, page, a)


def _text_form(pdf, geo, text, size, color):
    w, h = draw.text_size(text, size)
    form = draw.make_form(
        pdf, w, h, lambda c: draw.draw_lines(c, text.split("\n"), size, w, h, color), geo.upright)
    return form, w, h


def add_text(pdf, page_no: int, x: float, y: float, text: str, size=12.0, color=(0, 0, 0)) -> int:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    form, w, h = _text_form(pdf, geo, text, size, color)
    a = _base("FreeText", geo, (x, y, x + w, y + h), form, text)
    a.DA = String("/Helv {:g} Tf {:.3f} {:.3f} {:.3f} rg".format(size, *color))
    a.BS = Dictionary(W=0)
    if geo.rotation:
        a.Rotate = geo.rotation
    return _append(pdf, page, a)


def edit_text(pdf, page_no: int, index: int, text: str, size: float, color) -> None:
    """Zmienia treść notatki albo dodanego tekstu."""
    page = pdf.pages[page_no]
    a = page.obj.Annots[index]
    a.Contents = String(text)
    if a.Subtype == Name.FreeText:
        geo = PageGeometry.of(page)
        x, y, _, _ = geo.rect_to_view(a.Rect)
        form, w, h = _text_form(pdf, geo, text, size, color)
        a.Rect = Array(geo.rect_to_pdf((x, y, x + w, y + h)))
        a.AP = Dictionary(N=form)
        a.DA = String("/Helv {:g} Tf {:.3f} {:.3f} {:.3f} rg".format(size, *color))
        for key in ("/RC", "/DS", "/RD", "/CL"):
            if key in a:
                del a[key]


def load_image(source) -> Image.Image:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(source) if isinstance(source, bytes) else source))
    return img.convert("RGBA" if "A" in img.getbands() or "transparency" in img.info else "RGB")


def add_image(pdf, page_no: int, rect: Rect, image: Image.Image) -> int:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    rect = norm(rect)
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    form = draw.make_form(
        pdf, w, h, lambda c: c.drawImage(ImageReader(image), 0, 0, w, h, mask="auto"), geo.upright)
    return _append(pdf, page, _base("Stamp", geo, rect, form))


def list_annots(pdf, page_no: int) -> list[AnnotInfo]:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    out = []
    annots = page.obj.get("/Annots")
    for i, a in enumerate(annots if isinstance(annots, Array) else []):
        try:
            kind = str(a.Subtype)
            if kind in HIDDEN_FROM_USER or int(a.get("/F", 0)) & 2:
                continue
            info = AnnotInfo(i, kind[1:], geo.rect_to_view(a.Rect), str(a.get("/Contents", "")))
            if kind == "/FreeText":
                da = str(a.get("/DA", ""))
                m = re.search(r"([\d.]+)\s+Tf", da)
                info.font_size = float(m.group(1)) if m and float(m.group(1)) > 0 else 12.0
                m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da)
                if m:
                    info.color = tuple(float(v) for v in m.groups())
            out.append(info)
        except (AttributeError, TypeError, ValueError, KeyError):
            continue  # uszkodzona adnotacja w cudzym pliku
    return out


def move_annot(pdf, page_no: int, index: int, dx: float, dy: float) -> None:
    page = pdf.pages[page_no]
    a = page.obj.Annots[index]
    vx, vy = PageGeometry.of(page).vector_to_pdf(dx, dy)

    def shift(arr):
        return Array([float(v) + (vy if i % 2 else vx) for i, v in enumerate(arr)])

    for key in ("/Rect", "/QuadPoints", "/L", "/Vertices", "/CL"):
        if key in a:
            a[key] = shift(a[key])
    if "/InkList" in a:
        a.InkList = Array([shift(s) for s in a.InkList])


def resize_annot(pdf, page_no: int, index: int, rect: Rect) -> None:
    page = pdf.pages[page_no]
    page.obj.Annots[index].Rect = Array(PageGeometry.of(page).rect_to_pdf(norm(rect)))


def delete_annot(pdf, page_no: int, index: int) -> None:
    page = pdf.pages[page_no]
    remove_annots(pdf, page, {index})


def remove_annots(pdf, page, indexes: set[int]) -> None:
    """Usuwa adnotacje razem z dymkami i odpowiedziami, które się do nich odwołują."""
    annots = page.obj.get("/Annots")
    if not isinstance(annots, Array):
        return
    items = list(annots)
    gone = {items[i].objgen for i in indexes if items[i].is_indirect}
    indexes = set(indexes)
    changed = True
    while changed:
        changed = False
        for i, a in enumerate(items):
            if i in indexes or not isinstance(a, Dictionary):
                continue
            parents = [a.get("/IRT")]
            if a.get("/Subtype") == Name.Popup:
                parents.append(a.get("/Parent"))
            if any(p is not None and p.is_indirect and p.objgen in gone for p in parents):
                indexes.add(i)
                if a.is_indirect:
                    gone.add(a.objgen)
                changed = True
    from .forms import detach_widget
    for i in indexes:
        if isinstance(items[i], Dictionary) and items[i].get("/Subtype") == Name.Widget:
            detach_widget(pdf, items[i])
    page.obj.Annots = Array([a for i, a in enumerate(items) if i not in indexes])


def flatten(pdf: pikepdf.Pdf) -> None:
    """Wtapia adnotacje i pola formularza w treść strony."""
    from .forms import fill_missing_appearances
    fill_missing_appearances(pdf)
    pdf.flatten_annotations("all")
    if "/AcroForm" in pdf.Root:
        del pdf.Root.AcroForm
