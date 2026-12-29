"""Trwałe zaczernianie.

Strona z zaznaczeniem jest budowana od nowa: obraz z zamalowanymi pikselami oraz
niewidoczna warstwa tekstu złożona wyłącznie ze znaków poza zaznaczeniem. Dzięki temu
nic z oryginalnej treści strony (tekst, obrazy, wektory) nie przechodzi do wyniku.
"""
from __future__ import annotations

import io
import math
import zlib

import numpy as np
from PIL import Image
from pikepdf import Array, Dictionary, Name

from . import draw
from .annots import remove_annots
from .geometry import PageGeometry, Rect, intersects, norm
from .render import Renderer

DPI = 200
MAX_PIXELS = 40_000_000
PAGE_KEYS = ("/Thumb", "/PieceInfo", "/Metadata", "/AA", "/B", "/StructParents", "/Tabs", "/Group")


def _image_stream(pdf, img: Image.Image):
    rgb = np.asarray(img)
    spread = rgb.max(axis=2).astype(int) - rgb.min(axis=2)
    gray = int(spread.max()) < 12
    if gray:
        img = img.convert("L")
    flat = zlib.compress(np.asarray(img).tobytes(), 6)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88, subsampling=0)
    jpg = buf.getvalue()
    lossless = len(flat) <= len(jpg) * 1.2
    stream = pdf.make_stream(b"")
    stream.write(flat if lossless else jpg, filter=Name.FlateDecode if lossless else Name.DCTDecode)
    stream.Type, stream.Subtype = Name.XObject, Name.Image
    stream.Width, stream.Height = img.size
    stream.ColorSpace = Name.DeviceGray if gray else Name.DeviceRGB
    stream.BitsPerComponent = 8
    return stream


def _turn(box: Rect, q: int) -> Rect:
    """Prostokąt w układzie obróconym tak, że pismo o kierunku q biegnie w prawo."""
    x0, y0, x1, y1 = box
    return [(x0, y0, x1, y1), (-y1, x0, -y0, x1), (-x1, -y1, -x0, -y0), (y0, -x1, y1, -x0)][q]


def _runs(chars, regions):
    """Łączy pozostałe znaki w słowa leżące w jednym wierszu."""
    run, box = "", None
    direction = 0
    for ch, b, q in chars:
        visible = ch and not ch.isspace() and b[2] - b[0] > 0.01 and b[3] - b[1] > 0.01
        ok = visible and not any(intersects(b, r) for r in regions)
        b = _turn(b, q)
        same = box is not None and q == direction and ok and abs(b[3] - box[3]) < 0.3 * (b[3] - b[1]) \
            and -1 < b[0] - box[2] < 0.6 * (b[3] - b[1])
        if run and not same:
            yield run, box, direction
            run, box = "", None
        if ok:
            run, direction = run + ch, q
            box = b if box is None else (box[0], min(box[1], b[1]), b[2], max(box[3], b[3]))
    if run:
        yield run, box, direction


def redact(pdf, renderer: Renderer, marks: dict[int, list[Rect]]) -> None:
    """`renderer` musi pokazywać ten sam stan dokumentu co `pdf`."""
    marks = {p: [norm(r) for r in rs] for p, rs in marks.items() if rs}
    if not marks:
        return
    for page_no, regions in marks.items():
        page = pdf.pages[page_no]
        geo = PageGeometry.of(page)
        w, h = geo.size
        scale = min(DPI / 72, math.sqrt(MAX_PIXELS / (w * h)))

        arr = renderer.bitmap(page_no, scale, annots=False)[:, :, 2::-1].copy()
        for r in regions:
            x0, y0 = max(0, math.floor(r[0] * scale)), max(0, math.floor(r[1] * scale))
            x1, y1 = math.ceil(r[2] * scale), math.ceil(r[3] * scale)
            if x1 > 0 and y1 > 0:
                arr[y0:y1, x0:x1] = 0
        image = _image_stream(pdf, Image.fromarray(arr))

        chars = renderer.chars(page_no)

        def text_layer(c):
            c.setFont(draw.FONT, 1)
            for run, b, q in _runs(chars, regions):
                size = max(1.0, (b[3] - b[1]) / 1.15)
                natural = draw.text_width(run, size)
                t = c.beginText()
                t.setTextRenderMode(3)
                t.setFont(draw.FONT, size)
                if natural > 0:
                    t.setHorizScale(100 * (b[2] - b[0]) / natural)
                # układ obrócony (oś y w dół) -> układ rysowania (oś y w górę)
                x, y = b[0], b[3] - 0.21 * size
                ux, uy = [(x, y), (y, -x), (-x, -y), (-y, x)][q]
                cos, sin = [(1, 0), (0, 1), (-1, 0), (0, -1)][q]
                t.setTextTransform(cos, sin, -sin, cos, ux, h - uy)
                t.textOut(run)
                c.drawText(t)

        text = draw.make_form(pdf, w, h, text_layer)

        annots = page.obj.get("/Annots", Array())
        hit = set()
        for i, a in enumerate(annots):
            try:
                if any(intersects(geo.rect_to_view(a.Rect), r) for r in regions):
                    hit.add(i)
            except (AttributeError, TypeError, ValueError):
                hit.add(i)
        if hit:
            remove_annots(pdf, page, hit)

        for key in PAGE_KEYS:
            if key in page.obj:
                del page.obj[key]
        a, b, c_, d, e, f = geo.matrix
        # układ widoku z osią y w górę -> układ PDF
        m = (a, b, -c_, -d, c_ * h + e, d * h + f)
        page.obj.Resources = Dictionary(XObject=Dictionary(Im=image, Tx=text))
        page.obj.Contents = pdf.make_stream(
            ("q " + " ".join(f"{v:.4f}" for v in m) +
             f" cm q {w:.4f} 0 0 {h:.4f} 0 0 cm /Im Do Q /Tx Do Q").encode())
        page.obj.MediaBox = Array(geo.box)
        for key in ("/CropBox", "/BleedBox", "/TrimBox", "/ArtBox"):
            if key in page.obj:
                del page.obj[key]
    # te struktury potrafią przechowywać kopię tekstu lub danych formularza
    for key in ("/StructTreeRoot", "/MarkInfo", "/PieceInfo", "/Metadata"):
        if key in pdf.Root:
            del pdf.Root[key]
    if "/AcroForm" in pdf.Root and "/XFA" in pdf.Root.AcroForm:
        del pdf.Root.AcroForm.XFA
    if "/Info" in pdf.trailer:
        del pdf.trailer.Info
