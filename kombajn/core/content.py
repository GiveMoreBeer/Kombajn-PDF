"""Treść dodawana do wielu stron, linki, zakładki, kształty, pieczątki, kadrowanie."""
from __future__ import annotations

import math
from dataclasses import dataclass

import pikepdf
from pikepdf import Array, Dictionary, Name, OutlineItem, String

from . import draw
from .annots import _append, _base
from .geometry import PageGeometry, Rect, norm
from .pages import _dest_page, _named_dests


def _overlay(page, form, under=False) -> None:
    """Rysuje Form XObject o rozmiarze widocznej strony, prosto względem widoku."""
    geo = PageGeometry.of(page)
    a, b, c, d, e, f = geo.matrix
    h = geo.size[1]
    name = page.add_resource(form, Name.XObject)
    ops = f"q {a:.4f} {b:.4f} {-c:.4f} {-d:.4f} {c*h+e:.4f} {d*h+f:.4f} cm {name} Do Q".encode()
    if under:
        page.contents_add(ops, prepend=True)
    else:
        page.contents_add(b"q", prepend=True)
        page.contents_add(b"Q " + ops)


def watermark(pdf, pages: list[int], text="", image=None, *, size=60.0, color=(0.6, 0.6, 0.6),
              opacity=0.35, angle=45.0, under=False) -> None:
    cache = {}
    for i in pages:
        page = pdf.pages[i]
        w, h = PageGeometry.of(page).size
        key = round(w), round(h)
        if key not in cache:
            def paint(c):
                from reportlab.lib.utils import ImageReader
                c.setFillAlpha(opacity)
                c.translate(w / 2, h / 2)
                c.rotate(angle)
                if image is not None:
                    k = min(w * 0.6 / image.width, h * 0.6 / image.height)
                    iw, ih = image.width * k, image.height * k
                    c.drawImage(ImageReader(image), -iw / 2, -ih / 2, iw, ih, mask="auto")
                else:
                    fit = min(1.0, 0.95 * math.hypot(w, h) * 0.8 / max(1, draw.text_width(text, size, draw.FONT_BOLD)))
                    c.setFillColorRGB(*color)
                    c.setFont(draw.FONT_BOLD, size * fit)
                    c.drawCentredString(0, -size * fit * 0.35, text)
            cache[key] = draw.make_form(pdf, w, h, paint)
        _overlay(page, cache[key], under)


def header_footer(pdf, pages: list[int], texts: dict[str, str], *, size=10.0, margin=28.0,
                  first=1, total: int | None = None, date="", filename="") -> None:
    """texts: klucze 'gl','gs','gp','dl','ds','dp' (góra/dół, lewa/środek/prawa)."""
    total = total if total is not None else first + len(pages) - 1
    for n, i in enumerate(pages):
        page = pdf.pages[i]
        w, h = PageGeometry.of(page).size

        def paint(c):
            c.setFont(draw.FONT, size)
            for key, text in texts.items():
                if not text:
                    continue
                for tag, value in (("{strona}", first + n), ("{stron}", total), ("{data}", date), ("{plik}", filename)):
                    text = text.replace(tag, str(value))
                y = h - margin if key[0] == "g" else margin - size * 0.7
                if key[1] == "l":
                    c.drawString(margin, y, text)
                elif key[1] == "p":
                    c.drawRightString(w - margin, y, text)
                else:
                    c.drawCentredString(w / 2, y, text)
        _overlay(page, draw.make_form(pdf, w, h, paint))


def crop(pdf, pages: list[int], rect: Rect) -> None:
    """Przycina do prostokąta w układzie widoku. Treść poza nim jest ukryta, nie usunięta."""
    for i in pages:
        page = pdf.pages[i]
        geo = PageGeometry.of(page)
        w, h = geo.size
        r = norm(rect)
        r = max(0, r[0]), max(0, r[1]), min(w, r[2]), min(h, r[3])
        if r[2] - r[0] >= 10 and r[3] - r[1] >= 10:
            page.cropbox = Array(geo.rect_to_pdf(r))


def uncrop(pdf, pages: list[int]) -> None:
    for i in pages:
        page = pdf.pages[i]
        page.cropbox = Array([float(v) for v in page.mediabox])


# --- linki ---------------------------------------------------------------
def add_link(pdf, page_no: int, rect: Rect, url: str = "", target: int | None = None) -> int:
    page = pdf.pages[page_no]
    a = Dictionary(Type=Name.Annot, Subtype=Name.Link, F=4, Border=Array([0, 0, 0]),
                   Rect=Array(PageGeometry.of(page).rect_to_pdf(norm(rect))))
    if target is not None:
        a.Dest = Array([pdf.pages[target].obj, Name.Fit])
    else:
        a.A = Dictionary(S=Name.URI, URI=String(url))
    return _append(pdf, page, a)


def link_target(pdf, page_no: int, index: int) -> tuple[str, str | int] | None:
    """('url', adres) albo ('page', numer)."""
    a = pdf.pages[page_no].obj.Annots[index]
    action = a.get("/A")
    dest = a.get("/Dest")
    if action is not None:
        if action.get("/S") == Name.URI:
            return "url", str(action.get("/URI", ""))
        dest = action.get("/D") if action.get("/S") == Name.GoTo else None
    if dest is not None:
        page = _dest_page(pdf, dest, _named_dests(pdf))
        for i, p in enumerate(pdf.pages):
            if page is not None and p.obj.objgen == page.objgen:
                return "page", i
    return None


# --- zakładki ------------------------------------------------------------
@dataclass
class Bookmark:
    title: str
    page: int | None
    path: tuple[int, ...]
    children: list["Bookmark"]


def bookmarks(pdf) -> list[Bookmark]:
    if "/Outlines" not in pdf.Root:
        return []
    named = _named_dests(pdf)
    numbers = {p.obj.objgen: i for i, p in enumerate(pdf.pages)}

    def walk(items, path):
        out = []
        for i, item in enumerate(items):
            dest = item.destination
            if dest is None and item.action is not None:
                dest = item.action.get("/D")
            page = _dest_page(pdf, dest, named) if dest is not None else None
            out.append(Bookmark(item.title, numbers.get(page.objgen) if page is not None else None,
                                (*path, i), walk(item.children, (*path, i))))
        return out
    return walk(pdf.open_outline().root, ())  # bez `with`, które zapisałoby spis od nowa


def add_bookmark(pdf, title: str, page_no: int) -> None:
    with pdf.open_outline() as outline:
        outline.root.append(OutlineItem(title, page_no))


def _siblings(outline, path):
    items = outline.root
    for i in path[:-1]:
        items = items[i].children
    return items


def rename_bookmark(pdf, path, title: str) -> None:
    with pdf.open_outline() as outline:
        _siblings(outline, path)[path[-1]].title = title


def delete_bookmark(pdf, path) -> None:
    with pdf.open_outline() as outline:
        del _siblings(outline, path)[path[-1]]


# --- kształty i pieczątki ------------------------------------------------
def add_shape(pdf, page_no: int, kind: str, p0, p1, color=(0.8, 0.1, 0.1), width=2.0) -> int:
    """kind: rect, oval, line, arrow"""
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    pad = width / 2 + (width * 4 + 4 if kind == "arrow" else 0.5)
    x0, y0, x1, y1 = norm((*p0, *p1))
    box = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    w, h = box[2] - box[0], box[3] - box[1]
    ops = "/GS gs {:.3f} {:.3f} {:.3f} RG {:.3f} {:.3f} {:.3f} rg {:.2f} w 1 J 1 j\n".format(*color, *color, width)
    if kind == "rect":
        ops += f"{pad:.2f} {pad:.2f} {w-2*pad:.2f} {h-2*pad:.2f} re S"
    elif kind == "oval":
        rx, ry, cx, cy, k = w / 2 - pad, h / 2 - pad, w / 2, h / 2, 0.5523
        ops += (f"{cx+rx:.2f} {cy:.2f} m {cx+rx:.2f} {cy+k*ry:.2f} {cx+k*rx:.2f} {cy+ry:.2f} {cx:.2f} {cy+ry:.2f} c "
                f"{cx-k*rx:.2f} {cy+ry:.2f} {cx-rx:.2f} {cy+k*ry:.2f} {cx-rx:.2f} {cy:.2f} c "
                f"{cx-rx:.2f} {cy-k*ry:.2f} {cx-k*rx:.2f} {cy-ry:.2f} {cx:.2f} {cy-ry:.2f} c "
                f"{cx+k*rx:.2f} {cy-ry:.2f} {cx+rx:.2f} {cy-k*ry:.2f} {cx+rx:.2f} {cy:.2f} c S")
    else:
        ax, ay, bx, by = p0[0] - box[0], box[3] - p0[1], p1[0] - box[0], box[3] - p1[1]
        ex, ey = bx, by
        if kind == "arrow":
            t, s = math.atan2(by - ay, bx - ax), width * 3 + 5
            ex, ey = bx - s * 0.7 * math.cos(t), by - s * 0.7 * math.sin(t)
            q = [(bx - s * math.cos(t + v), by - s * math.sin(t + v)) for v in (0.45, -0.45)]
            ops += f"{bx:.2f} {by:.2f} m {q[0][0]:.2f} {q[0][1]:.2f} l {q[1][0]:.2f} {q[1][1]:.2f} l f "
        ops += f"{ax:.2f} {ay:.2f} m {ex:.2f} {ey:.2f} l S"
    form = draw.raw_form(pdf, w, h, ops, geo.upright)
    a = _base({"rect": "Square", "oval": "Circle"}.get(kind, "Line"), geo, box, form)
    a.C, a.BS = Array(color), Dictionary(W=width)
    if kind in ("line", "arrow"):
        a.L = Array([*geo.to_pdf(*p0), *geo.to_pdf(*p1)])
        a.LE = Array([Name("/None"), Name.ClosedArrow if kind == "arrow" else Name("/None")])
    return _append(pdf, page, a)


def add_stamp(pdf, page_no: int, x: float, y: float, text: str, color=(0.75, 0.1, 0.1), size=20.0) -> int:
    """Pieczątka tekstowa wyśrodkowana w punkcie."""
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    w, h = draw.text_width(text, size, draw.FONT_BOLD) + size * 1.4, size * 1.9

    def paint(c):
        c.setStrokeColorRGB(*color)
        c.setFillColorRGB(*color)
        c.setLineWidth(size * 0.12)
        c.roundRect(size * .1, size * .1, w - size * .2, h - size * .2, size * .3)
        c.setFont(draw.FONT_BOLD, size)
        c.drawCentredString(w / 2, h / 2 - size * 0.35, text)
    form = draw.make_form(pdf, w, h, paint, geo.upright)
    return _append(pdf, page, _base("Stamp", geo, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), form, text))


def strip_metadata(pdf: pikepdf.Pdf) -> None:
    if "/Info" in pdf.trailer:
        del pdf.trailer.Info
    for obj in pdf.objects:
        if isinstance(obj, (Dictionary, pikepdf.Stream)):
            for key in ("/Metadata", "/PieceInfo", "/Thumb", "/LastModified"):
                if key in obj:
                    del obj[key]
            if obj.get("/Type") == Name.Annot or "/Subtype" in obj and "/Rect" in obj:
                if obj.get("/Subtype") != Name.Widget and "/T" in obj:
                    del obj.T  # autor komentarza
