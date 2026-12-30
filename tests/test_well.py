"""Studnia: wiele plików w jednym dokumencie."""
import io

import pikepdf
import pytest

from conftest import make_pdf
from kombajn.core import annots, content, forms, pages, redact, tools, well
from kombajn.core.document import Document, save_pdf


def pdf(n, name, **k):
    return pikepdf.open(io.BytesIO(make_pdf(n, name, **k)))


def texts(d):
    return [" ".join(d.renderer.text(i).split()[:2]) for i in range(d.page_count)]


@pytest.fixture
def full(tmp_path):
    (tmp_path / "A.pdf").write_bytes(make_pdf(2, "A", form=True))
    d = Document.open(tmp_path / "A.pdf")
    d.add_files([(tmp_path / "B.pdf", pdf(3, "B")), (tmp_path / "C.pdf", pdf(1, "C", form=True))], 1, "A.pdf")
    yield d
    d.close()


def test_files_between_pages(full):
    assert texts(full) == ["A 1", "B 1", "B 2", "B 3", "C 1", "A 2"]
    assert full.owners == [1, 2, 2, 2, 3, 1] and full.foreign and full.needs_name
    full.undo()
    assert texts(full) == ["A 1", "A 2"] and not full.foreign and not full.needs_name
    full.redo()
    assert full.owners == [1, 2, 2, 2, 3, 1]


def test_origin_survives_editing(full):
    full.edit("", lambda p: pages.rotate(p, [1], 90))
    full.edit("", lambda p: pages.reorder(p, [5, 0, 1, 2, 3, 4]))
    full.edit("", lambda p: pages.insert_blank(p, 3))
    r = full.renderer
    full.edit("", lambda p: redact.redact(p, r, {2: [(40, 90, 300, 130)]}))
    full.edit("", lambda p: annots.add_note(p, 0, 50, 50, "x"))
    assert full.owners == [1, 1, 2, None, 2, 2, 3]
    full.edit("", lambda p: pages.delete(p, [2, 4, 5]))
    assert full.owners == [1, 1, None, 3]


def test_saved_result(full, tmp_path):
    before = (tmp_path / "A.pdf").read_bytes()
    full.edit("", lambda p: pages.reorder(p, [4, 0, 1, 2, 3, 5]))
    full.save(tmp_path / "Razem.pdf")
    assert (tmp_path / "A.pdf").read_bytes() == before and not full.needs_name and not full.modified
    raw = pikepdf.open(tmp_path / "Razem.pdf")
    assert not any(well.KEY in p.obj for p in raw.pages)
    marks = content.bookmarks(raw)
    assert [(b.title, b.page, [(c.title, c.page) for c in b.children]) for b in marks] == [
        ("C", 0, [("C 1", 0)]), ("A", 1, [("A 1", 1), ("A 2", 5)]), ("B", 2, [("B 1", 2), ("B 2", 3), ("B 3", 4)])]
    assert sum(len(forms.list_fields(raw, i)) for i in range(6)) == 10  # oba formularze
    raw.close()  # Windows nie pozwala zastąpić otwartego pliku
    full.file_bookmarks = False
    full.save()
    assert len(content.bookmarks(pikepdf.open(tmp_path / "Razem.pdf"))) == 6


def test_first_file_is_safe_even_when_its_pages_are_gone(full):
    full.edit("", lambda p: pages.delete(p, [0, 5]))
    assert full.needs_name


def test_extract_and_split_leave_no_marks(full, tmp_path):
    save_pdf(pages.extract(full.pdf, [1, 4]), tmp_path / "w.pdf")
    tools.split(full.pdf, [[0, 1], [2, 3]], tmp_path, "cz")
    for f in ("w.pdf", *[p.name for p in tmp_path.glob("cz*")]):
        assert not any(well.KEY in p.obj for p in pikepdf.open(tmp_path / f).pages)
    assert full.owners[1] == 2  # w studni zostają


def test_order_of_whole_files():
    assert well.order_by_files([1, 2, 2, None, 3, 1], [3, 1, 2]) == [4, 0, 5, 1, 2, 3]


def test_many_additions_and_password(tmp_path):
    d = Document(make_pdf(1, "Z"))
    for i in range(12):
        d.add_files([(tmp_path / f"{i}.pdf", pdf(2, f"P{i}"))], d.page_count, "Z.pdf")
    d.set_password("ą")
    d.save(tmp_path / "r.pdf")
    e = Document.open(tmp_path / "r.pdf", "ą")
    assert e.page_count == 25 and [b.title for b in content.bookmarks(e.pdf)] == ["Z", *map(str, range(12))]
