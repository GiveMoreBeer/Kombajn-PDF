"""Podgląd i tekst przez PDFium. PDFium nie jest wielowątkowy: każde użycie pod LOCK."""
from __future__ import annotations

import math
import threading

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .geometry import PageGeometry, Rect, norm

LOCK = threading.RLock()


class Renderer:
    def __init__(self, data: bytes):
        with LOCK:
            self._doc = pdfium.PdfDocument(data)
            try:
                self._doc.init_forms()
            except pdfium.PdfiumError:
                pass
            self.count = len(self._doc)
        self._text: dict[int, tuple] = {}

    def close(self) -> None:
        with LOCK:
            if self._doc is not None:
                self._text.clear()
                self._doc.close()
                self._doc = None

    @property
    def closed(self) -> bool:
        return self._doc is None

    def bitmap(self, page_no: int, scale: float, annots=True):
        """Tablica numpy BGRX."""
        with LOCK:
            page = self._doc[page_no]
            bmp = page.render(scale=scale, may_draw_forms=annots, draw_annots=annots,
                              prefer_bgrx=True, force_bitmap_format=raw.FPDFBitmap_BGRx)
            arr = bmp.to_numpy().copy()
            bmp.close()
            page.close()
            return arr

    def _page(self, page_no: int):
        if page_no not in self._text:
            if len(self._text) > 8:
                old = self._text.pop(next(iter(self._text)))
                old[1].close()
                old[0].close()
            page = self._doc[page_no]
            left, bottom, right, top = _visible_box(page)
            geo = PageGeometry((left, bottom, right, top), page.get_rotation())
            self._text[page_no] = (page, page.get_textpage(), geo)
        return self._text[page_no]

    def chars(self, page_no: int) -> list[tuple[str, Rect, int]]:
        """Znak, prostokąt i kierunek pisma na ekranie w ćwierćobrotach (0 = w prawo, 1 = w górę...)."""
        with LOCK:
            _, tp, geo = self._page(page_no)
            turn = geo.rotation // 90
            out = []
            for i in range(tp.count_chars()):
                code = raw.FPDFText_GetUnicode(tp, i)
                try:
                    box = geo.rect_to_view(tp.get_charbox(i, loose=True))
                except pdfium.PdfiumError:
                    box = (0.0, 0.0, 0.0, 0.0)
                out.append((chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else "", box,
                            (round(raw.FPDFText_GetCharAngle(tp, i) / (math.pi / 2)) - turn) % 4))
            return out

    def index_at(self, page_no: int, x: float, y: float, tol: float = 12) -> int:
        with LOCK:
            _, tp, geo = self._page(page_no)
            return tp.get_index(*geo.to_pdf(x, y), tol, tol)

    def range_text(self, page_no: int, start: int, count: int) -> str:
        with LOCK:
            return self._page(page_no)[1].get_text_range(start, count)

    def range_rects(self, page_no: int, start: int, count: int) -> list[Rect]:
        """Prostokąty wierszy obejmujące znaki [start, start+count)."""
        with LOCK:
            _, tp, geo = self._page(page_no)
            boxes = []
            for i in range(start, start + count):
                if raw.FPDFText_IsGenerated(tp, i) == 1:
                    continue
                try:
                    boxes.append(geo.rect_to_view(tp.get_charbox(i, loose=True)))
                except pdfium.PdfiumError:
                    continue
        rects: list[Rect] = []
        for b in boxes:
            if b[2] - b[0] < 0.01 or b[3] - b[1] < 0.01:
                continue
            if rects:
                r = rects[-1]
                overlap = min(r[3], b[3]) - max(r[1], b[1])
                if overlap > 0.5 * min(r[3] - r[1], b[3] - b[1]) and -3 < b[0] - r[2] < 2 * (b[3] - b[1]):
                    rects[-1] = (min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3]))
                    continue
            rects.append(b)
        return rects

    def search(self, page_no: int, text: str) -> list[list[Rect]]:
        with LOCK:
            tp = self._page(page_no)[1]
            finder = tp.search(text)
            hits = []
            while (hit := finder.get_next()) is not None:
                hits.append(hit)
        return [r for r in (self.range_rects(page_no, *h) for h in hits) if r]

    def text(self, page_no: int) -> str:
        with LOCK:
            return self._page(page_no)[1].get_text_range()


def _visible_box(page) -> Rect:
    media, crop = norm(page.get_mediabox()), norm(page.get_cropbox())
    box = (max(media[0], crop[0]), max(media[1], crop[1]), min(media[2], crop[2]), min(media[3], crop[3]))
    return box if box[2] > box[0] and box[3] > box[1] else media
