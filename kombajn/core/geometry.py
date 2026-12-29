"""Przeliczanie współrzędnych.

Cała aplikacja używa współrzędnych widoku: punkty, początek w lewym górnym rogu
strony takiej, jaką widzi użytkownik (po obrocie i kadrowaniu).
"""
from __future__ import annotations

from dataclasses import dataclass

Rect = tuple[float, float, float, float]


def norm(r) -> Rect:
    x0, y0, x1, y1 = (float(v) for v in r)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def intersects(a: Rect, b: Rect, eps: float = 0.01) -> bool:
    return a[0] < b[2] - eps and b[0] < a[2] - eps and a[1] < b[3] - eps and b[1] < a[3] - eps


@dataclass(frozen=True)
class PageGeometry:
    box: Rect  # widoczny obszar w układzie PDF
    rotation: int

    @classmethod
    def of(cls, page) -> "PageGeometry":
        """page: pikepdf.Page"""
        media = norm(page.mediabox)
        crop = norm(page.cropbox)
        box = (max(media[0], crop[0]), max(media[1], crop[1]),
               min(media[2], crop[2]), min(media[3], crop[3]))
        if box[2] <= box[0] or box[3] <= box[1]:
            box = media
        return cls(box, int(page.rotation) % 360)

    @property
    def size(self) -> tuple[float, float]:
        w, h = self.box[2] - self.box[0], self.box[3] - self.box[1]
        return (h, w) if self.rotation in (90, 270) else (w, h)

    @property
    def matrix(self) -> tuple[float, float, float, float, float, float]:
        """Macierz widok -> PDF."""
        l, b, r, t = self.box
        return {
            0: (1, 0, 0, -1, l, t),
            90: (0, 1, 1, 0, l, b),
            180: (-1, 0, 0, 1, r, b),
            270: (0, -1, -1, 0, r, t),
        }[self.rotation]

    def to_pdf(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = self.matrix
        return a * x + c * y + e, b * x + d * y + f

    def to_view(self, x: float, y: float) -> tuple[float, float]:
        a, b, c, d, e, f = self.matrix
        x, y = float(x) - e, float(y) - f
        det = a * d - b * c
        return (d * x - c * y) / det, (a * y - b * x) / det

    def vector_to_pdf(self, dx: float, dy: float) -> tuple[float, float]:
        a, b, c, d, _, _ = self.matrix
        return a * dx + c * dy, b * dx + d * dy

    def rect_to_pdf(self, r) -> Rect:
        return norm((*self.to_pdf(r[0], r[1]), *self.to_pdf(r[2], r[3])))

    def rect_to_view(self, r) -> Rect:
        return norm((*self.to_view(r[0], r[1]), *self.to_view(r[2], r[3])))

    @property
    def upright(self) -> list[float]:
        """Macierz obracająca treść (oś y w górę) tak, by na ekranie stała prosto."""
        a, b, c, d, _, _ = self.matrix
        return [a, b, -c, -d, 0, 0]
