import io

import numpy as np
import pikepdf
import pytest
from PIL import Image

from conftest import make_pdf
from kombajn.core import annots, compress, forms, pages, redact
from kombajn.core.document import Document, PasswordNeeded, Restricted

ROTATIONS = [0, 90, 180, 270]


def everything(data: bytes) -> bytes:
    """Cała rozpakowana zawartość pliku, do szukania pozostałości."""
    buf = io.BytesIO()
    with pikepdf.open(io.BytesIO(data)) as pdf:
        pdf.save(buf, qdf=True, object_stream_mode=pikepdf.ObjectStreamMode.disable,
                 stream_decode_level=pikepdf.StreamDecodeLevel.generalized)
    return buf.getvalue()


def find(doc, page, text):
    hits = doc.renderer.search(page, text)
    assert hits, text
    return hits[0][0]


@pytest.mark.parametrize("rot", ROTATIONS)
@pytest.mark.parametrize("crop", [False, True])
def test_view_coordinates_match_picture(rot, crop):
    d = Document(make_pdf(1, rotate=rot, crop=crop))
    r = find(d, 0, "PESEL")
    arr = d.renderer.bitmap(0, 2)[:, :, 0]
    y, x = np.where(arr < 100)
    inside = arr[int(r[1] * 2):int(r[3] * 2), int(r[0] * 2):int(r[2] * 2)]
    assert (inside < 100).sum() > 50
    # dodany tekst ma być prosty i w podanym miejscu, niezależnie od obrotu
    d.edit("t", lambda p: annots.add_text(p, 0, 30, 40, "XXXXXXXXXX", 20))
    arr2 = d.renderer.bitmap(0, 2)[:, :, 0]
    ys, xs = np.where(arr2.astype(int) - arr < -80)
    assert 55 < xs.min() < 75 and 75 < ys.min() < 100
    assert xs.max() - xs.min() > 3 * (ys.max() - ys.min())
    a = annots.list_annots(d.pdf, 0)[0]
    assert a.text == "XXXXXXXXXX" and abs(a.rect[0] - 30) < 0.1 and abs(a.rect[1] - 40) < 0.1


@pytest.mark.parametrize("rot", ROTATIONS)
def test_annotations_move_and_delete(rot):
    d = Document(make_pdf(1, rotate=rot))
    d.edit("h", lambda p: annots.add_highlight(p, 0, [find(d, 0, "PESEL")]))
    d.edit("i", lambda p: annots.add_ink(p, 0, [[(20, 20), (60, 50)]]))
    d.edit("n", lambda p: annots.add_note(p, 0, 100, 100, "Żółta uwaga"))
    d.edit("s", lambda p: annots.add_image(p, 0, (10, 10, 60, 40), Image.new("RGBA", (50, 30), (255, 0, 0, 128))))
    assert [a.kind for a in annots.list_annots(d.pdf, 0)] == ["Highlight", "Ink", "Text", "Stamp"]
    before = annots.list_annots(d.pdf, 0)[1].rect
    d.edit("m", lambda p: annots.move_annot(p, 0, 1, 15, 25))
    after = annots.list_annots(d.pdf, 0)[1].rect
    assert after == pytest.approx([before[0] + 15, before[1] + 25, before[2] + 15, before[3] + 25], abs=0.1)
    d.edit("d", lambda p: annots.delete_annot(p, 0, 0))
    assert len(annots.list_annots(d.pdf, 0)) == 3
    d.undo()
    assert len(annots.list_annots(d.pdf, 0)) == 4


def test_undo_redo_and_failed_edit(doc):
    before = doc.data
    with pytest.raises(ZeroDivisionError):
        doc.edit("x", lambda p: (pages.rotate(p, [0], 90), 1 / 0))
    assert doc.data == before and doc.pdf.pages[0].rotation == 0
    doc.edit("obrót", lambda p: pages.rotate(p, [0], 90))
    assert doc.modified and doc.pdf.pages[0].rotation == 90
    doc.undo()
    assert not doc.modified and doc.pdf.pages[0].rotation == 0
    doc.redo()
    assert doc.pdf.pages[0].rotation == 90


def test_reorder_insert(doc):
    doc.edit("r", lambda p: pages.reorder(p, [2, 0, 1]))
    assert [doc.renderer.text(i)[:8] for i in range(3)] == ["Strona 3", "Strona 1", "Strona 2"]
    src = pikepdf.open(io.BytesIO(make_pdf(2, "Obcy")))
    doc.edit("i", lambda p: pages.insert_pdf(p, src, 1))
    assert [doc.renderer.text(i)[:6] for i in range(5)] == ["Strona", "Obcy 1", "Obcy 2", "Strona", "Strona"]
    doc.edit("b", lambda p: pages.insert_blank(p, 0))
    assert doc.page_count == 6 and not doc.renderer.text(0).strip()


def test_delete_leaves_nothing():
    d = Document(make_pdf(3, "Tajna", form=True))
    d.edit("v", lambda p: forms.set_field(p, 0, 0, "SekretnaWartosc"))
    d.edit("d", lambda p: pages.delete(p, [0]))
    out = everything(d.to_bytes())
    assert d.page_count == 2 and b"SekretnaWartosc" not in out
    with d.pdf.open_outline() as o:
        assert [i.title for i in o.root] == ["Tajna 2", "Tajna 3"]
    with pytest.raises(ValueError):
        d.edit("d", lambda p: pages.delete(p, [0, 1]))


def test_extract_and_ranges(doc):
    assert pages.parse_ranges("1-2, 3", 3) == [[0, 1], [2]]
    assert pages.parse_ranges("2-", 3) == [[1, 2]]
    for bad in ("0", "4", "2-1", "a", ""):
        with pytest.raises(ValueError):
            pages.parse_ranges(bad, 3)
    out = pages.extract(doc.pdf, [1])
    assert len(out.pages) == 1


def test_merge_keeps_both_forms():
    a, b = (pikepdf.open(io.BytesIO(make_pdf(1, form=True))) for _ in range(2))
    pages.insert_pdf(a, b, 1)
    forms.set_field(a, 0, 0, "pierwszy")
    assert [forms.list_fields(a, i)[0].value for i in (0, 1)] == ["pierwszy", ""]


@pytest.mark.parametrize("rot", ROTATIONS)
def test_form_filling(rot):
    d = Document(make_pdf(1, form=True, rotate=rot))
    f = {(x.name, x.index): x for x in forms.list_fields(d.pdf, 0)}
    assert [x.kind for x in f.values()] == ["text", "check", "choice", "radio", "radio"]
    d.edit("t", lambda p: forms.set_field(p, 0, 0, "Żaneta Łącka"))
    d.edit("c", lambda p: forms.set_field(p, 0, 1, "1"))
    d.edit("m", lambda p: forms.set_field(p, 0, 2, "Łódź"))
    d.edit("r", lambda p: forms.set_field(p, 0, 3, "1"))
    d.edit("r", lambda p: forms.set_field(p, 0, 4, "1"))
    assert [x.value for x in forms.list_fields(d.pdf, 0)] == ["Żaneta Łącka", "1", "Łódź", "", "1"]
    d.edit("f", annots.flatten)
    assert not forms.list_fields(d.pdf, 0) and "/AcroForm" not in d.pdf.Root
    assert "Żaneta Łącka" in d.renderer.text(0) and "Łódź" in d.renderer.text(0)


@pytest.mark.parametrize("rot", ROTATIONS)
@pytest.mark.parametrize("crop", [False, True])
def test_redaction_removes_content(rot, crop):
    d = Document(make_pdf(2, rotate=rot, crop=crop, form=True))
    d.edit("v", lambda p: forms.set_field(p, 0, 0, "UkrytePole"))
    target = find(d, 0, "12345678901")
    field = forms.list_fields(d.pdf, 0)[0].rect
    d.edit("n", lambda p: annots.add_note(p, 0, target[0], target[1], "UkrytaNotatka"))
    before = d.renderer.bitmap(0, 1)
    d.edit("r", lambda p: redact.redact(p, d.renderer, {0: [target, field]}))
    text = d.renderer.text(0)
    assert "12345678901" not in text and "PESEL" in text and "zażółć" in text
    out = everything(d.to_bytes())
    for secret in (b"UkrytePole", b"UkrytaNotatka"):
        assert secret not in out and secret.decode().encode("utf-16-be") not in out
    after = d.renderer.bitmap(0, 1)
    assert after.shape == before.shape
    cx, cy = int((target[0] + target[2]) / 2), int((target[1] + target[3]) / 2)
    assert after[cy, cx, :3].max() < 10
    # warstwa tekstu leży tam, gdzie obraz słowa
    r = find(d, 0, "poufne")
    crop_ = after[int(r[1]):int(r[3]) + 1, int(r[0]):int(r[2]) + 1, 0]
    assert crop_.min() < 140
    assert "12345678901" in d.renderer.text(1)  # druga strona nietknięta


def test_passwords(tmp_path):
    d = Document(make_pdf(1))
    d.set_password("tajne", "wlasciciel")
    p = d.save(tmp_path / "a.pdf")
    with pytest.raises(PasswordNeeded):
        Document.open(p)
    with pytest.raises(PasswordNeeded):
        Document.open(p, "zle")
    d2 = Document.open(p, "tajne")
    d2.edit("r", lambda pdf: pages.rotate(pdf, [0], 90))
    d2.save()
    with pytest.raises(PasswordNeeded):
        Document.open(p)  # zapis nie zdejmuje hasła
    d2.set_password("")
    d2.save()
    d3 = Document.open(p)
    assert d3.pdf.pages[0].rotation == 90


def test_restricted_file_is_not_modified(tmp_path):
    raw = pikepdf.open(io.BytesIO(make_pdf(1)))
    allow = pikepdf.Permissions(modify_other=False, extract=False)
    raw.save(tmp_path / "r.pdf", encryption=pikepdf.Encryption(user="", owner="szef", allow=allow))
    d = Document.open(tmp_path / "r.pdf")
    assert d.readonly and not d.can_copy
    with pytest.raises(Restricted):
        d.edit("r", lambda p: pages.rotate(p, [0], 90))
    assert not Document.open(tmp_path / "r.pdf", "szef").readonly


def test_compress(tmp_path):
    d = Document(make_pdf(2, image=True))
    before = len(d.to_bytes())
    assert d.edit("k", lambda p: compress.compress(p, "strong")) >= 1
    assert len(d.to_bytes()) < before * 0.6
    assert d.renderer.bitmap(0, 1)[400:500, 60:200, 0].std() > 3
