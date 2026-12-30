"""Studnia: jeden dokument złożony ze stron wielu plików.

Każda strona ma w roboczej kopii znacznik pliku, z którego pochodzi. Dzięki temu pochodzenie przetrwa
zmianę kolejności, obrót i cofanie. Do zapisanego pliku znaczniki nie trafiają.
"""
from __future__ import annotations

from pikepdf import OutlineItem

from .pages import _dest_page, _named_dests, reorder

KEY = "/KombajnPlik"
BASE = 1  # plik, od którego zaczęła się praca


def owners(pdf) -> list[int | None]:
    return [int(p.obj[KEY]) if KEY in p.obj else None for p in pdf.pages]


def add(pdf, sources: list[tuple[int, object]], at: int) -> int:
    """Wstawia pliki przed stroną `at`. Zwraca liczbę dodanych stron."""
    before = len(pdf.pages)
    if not any(owners(pdf)):
        for p in pdf.pages:
            p.obj[KEY] = BASE
    for number, src in sources:
        start = len(pdf.pages)
        pdf.add_pages_from(src)
        for p in list(pdf.pages)[start:]:
            p.obj[KEY] = number
    count = len(pdf.pages) - before
    if at < before:
        order = list(range(before))
        order[at:at] = range(before, before + count)
        reorder(pdf, order)
    return count


def order_by_files(marks: list[int | None], files: list[int]) -> list[int]:
    """Kolejność stron po ułożeniu całych plików. Strony wstawione ręcznie idą za tą, po której stały."""
    groups, last = {f: [] for f in files}, files[0]
    for i, m in enumerate(marks):
        last = m or last
        groups[last].append(i)
    return [i for f in files for i in groups[f]]


def clean(pdf) -> None:
    for p in pdf.pages:
        if KEY in p.obj:
            del p.obj[KEY]


def file_bookmarks(pdf, names: dict[int, str]) -> None:
    """Zakładki każdego pliku trafiają pod zakładkę z jego nazwą."""
    marks = owners(pdf)
    named = _named_dests(pdf)
    numbers = {p.obj.objgen: i for i, p in enumerate(pdf.pages)}
    with pdf.open_outline() as outline:
        tops = {m: OutlineItem(names.get(m, "Plik"), marks.index(m)) for m in dict.fromkeys(marks) if m}
        last = next(iter(tops))
        for item in list(outline.root):
            def page_of(it):
                dest = it.destination if it.destination is not None else (it.action or {}).get("/D")
                page = _dest_page(pdf, dest, named) if dest is not None else None
                if page is not None and page.objgen in numbers:
                    return numbers[page.objgen]
                return next((n for n in map(page_of, it.children) if n is not None), None)
            n = page_of(item)
            last = (marks[n] if n is not None else None) or last
            tops[last].children.append(item)
        outline.root[:] = list(tops.values())
