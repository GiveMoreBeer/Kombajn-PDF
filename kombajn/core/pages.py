"""Operacje na stronach i łączenie plików."""
from __future__ import annotations

import pikepdf
from pikepdf import Array, Dictionary, Name, OutlineItem, String

from .annots import remove_annots
from .geometry import PageGeometry


def rotate(pdf, pages: list[int], angle: int) -> None:
    for i in pages:
        pdf.pages[i].rotate(angle, relative=True)


def reorder(pdf, order: list[int]) -> None:
    if sorted(order) != list(range(len(pdf.pages))):
        raise ValueError("Nieprawidłowa kolejność stron.")
    objs = [pdf.pages[i].obj for i in order]
    # po usunięciu i dodaniu qpdf przebudowuje drzewo i zachowuje te same obiekty stron
    while len(pdf.pages):
        del pdf.pages[0]
    for obj in objs:
        pdf.pages.append(pikepdf.Page(obj))


def _dest_page(pdf, dest, named):
    if isinstance(dest, (String, Name, str)):
        dest = named.get(str(dest))
    if isinstance(dest, Dictionary):
        dest = dest.get("/D")
    if isinstance(dest, Array) and len(dest) and isinstance(dest[0], Dictionary):
        return dest[0]
    return None


def _named_dests(pdf) -> dict:
    out = {}
    for k, v in pdf.Root.get("/Dests", Dictionary()).items():
        out[str(k)] = v
    names = pdf.Root.get("/Names", Dictionary())
    if "/Dests" in names:
        for k, v in pikepdf.NameTree(names.Dests).items():
            out[str(k)] = v
    return out


def delete(pdf, pages: list[int]) -> None:
    """Usuwa strony i wszystko, co mogłoby zatrzymać ich treść w pliku."""
    gone = sorted(set(pages), reverse=True)
    if len(gone) >= len(pdf.pages):
        raise ValueError("Dokument musi mieć co najmniej jedną stronę.")
    removed = []
    for i in gone:
        page = pdf.pages[i]
        remove_annots(pdf, page, set(range(len(page.obj.get("/Annots", Array())))))
        removed.append(page.obj)
        del pdf.pages[i]
    ids = {o.objgen for o in removed}

    if "/Outlines" in pdf.Root:
        named = _named_dests(pdf)

        def keep(items: list[OutlineItem]) -> list[OutlineItem]:
            out = []
            for item in items:
                item.children[:] = keep(item.children)
                dest = item.destination
                if dest is None and item.action is not None:
                    dest = item.action.get("/D")
                target = _dest_page(pdf, dest, named) if dest is not None else None
                if target is not None and target.is_indirect and target.objgen in ids:
                    if not item.children:
                        continue
                    item.destination, item.action = None, None
                out.append(item)
            return out

        with pdf.open_outline() as outline:
            outline.root[:] = keep(outline.root)
    # linki z innych stron nadal wskazują na ten obiekt, więc opróżniamy go
    for obj in removed:
        for key in list(obj.keys()):
            del obj[key]


def extract(pdf, pages: list[int]) -> pikepdf.Pdf:
    out = pikepdf.new()
    out.add_pages_from(pdf, pages)
    return out


def insert_pdf(pdf, src: pikepdf.Pdf, at: int) -> int:
    """Wstawia wszystkie strony `src` przed stroną `at`. Zwraca ich liczbę."""
    before, count = len(pdf.pages), len(src.pages)
    pdf.add_pages_from(src)
    if at < before:
        order = list(range(before))
        order[at:at] = range(before, before + count)
        reorder(pdf, order)
    return count


def insert_blank(pdf, at: int) -> None:
    size = PageGeometry.of(pdf.pages[max(0, min(at - 1, len(pdf.pages) - 1))]).size
    before = len(pdf.pages)
    pdf.add_blank_page(page_size=size)
    order = list(range(before))
    order.insert(at, before)
    reorder(pdf, order)


def image_page(image) -> pikepdf.Pdf:
    """Jednostronicowy PDF z obrazem dopasowanym do A4."""
    from .draw import make_form
    from reportlab.lib.utils import ImageReader
    a4 = (595.28, 841.89)
    if image.width > image.height:
        a4 = a4[::-1]
    scale = min(a4[0] / image.width, a4[1] / image.height, 72 / 96)
    w, h = image.width * scale, image.height * scale
    out = pikepdf.new()
    page = out.add_blank_page(page_size=a4)
    form = make_form(out, *a4, lambda c: c.drawImage(
        ImageReader(image), (a4[0] - w) / 2, (a4[1] - h) / 2, w, h, mask="auto"))
    page.obj.Resources = Dictionary(XObject=Dictionary(Im=form))
    page.obj.Contents = out.make_stream(b"/Im Do")
    return out


def parse_ranges(text: str, count: int) -> list[list[int]]:
    """'1-3, 5, 8-' -> [[0,1,2],[4],[7,...]]"""
    out = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            first, sep, last = part.partition("-")
            a = int(first) if first.strip() else 1
            b = int(last) if last.strip() else (count if sep else a)
        except ValueError:
            raise ValueError(f"Nie rozumiem zakresu „{part}”.") from None
        if not 1 <= a <= b <= count:
            raise ValueError(f"Zakres „{part}” wykracza poza dokument (1–{count}).")
        out.append(list(range(a - 1, b)))
    if not out:
        raise ValueError("Podaj co najmniej jeden zakres stron.")
    return out
