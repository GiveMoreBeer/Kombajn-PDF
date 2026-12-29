import io
from datetime import datetime, timedelta, timezone

import numpy as np
import pikepdf
import pytest
from PIL import Image

from conftest import make_pdf
from test_core import ROTATIONS, everything
from kombajn.core import annots, content, forms, pages, sign, tools
from kombajn.core.document import Document
from kombajn.core.geometry import PageGeometry


@pytest.mark.parametrize("rot", ROTATIONS)
def test_page_content(rot):
    d = Document(make_pdf(2, rotate=rot, crop=True))
    d.edit("w", lambda p: content.watermark(p, [0, 1], "KOPIA ŻÓŁTA", angle=0))
    d.edit("h", lambda p: content.header_footer(p, [0, 1], {"gl": "Góra", "dp": "Strona {strona} z {stron}"}))
    r = d.renderer.search(1, "Strona 2 z 2")[0][0]
    w, h = PageGeometry.of(d.pdf.pages[1]).size
    assert r[2] > w - 40 and r[3] > h - 40 and r[2] - r[0] > r[3] - r[1]
    assert d.renderer.search(0, "Góra")[0][0][1] < 40
    k = d.renderer.search(0, "KOPIA")[0][0]
    assert k[2] - k[0] > k[3] - k[1]
    assert d.renderer.search(0, "PESEL")


@pytest.mark.parametrize("rot", ROTATIONS)
def test_shapes_stamp_links(rot):
    d = Document(make_pdf(2, rotate=rot))
    for i, kind in enumerate(("rect", "oval", "line", "arrow")):
        before = d.renderer.bitmap(0, 2).astype(int)
        d.edit(kind, lambda p: content.add_shape(p, 0, kind, (20, 20 + 40 * i), (80, 45 + 40 * i)))
        ys, xs = np.where(np.abs(d.renderer.bitmap(0, 2) - before).max(axis=2) > 60)
        assert 36 <= xs.min() <= 44 and 156 <= xs.max() <= 172, kind
    d.edit("s", lambda p: content.add_stamp(p, 0, 200, 200, "OPŁACONO"))
    d.edit("l", lambda p: content.add_link(p, 0, (10, 10, 50, 50), "https://example.com"))
    d.edit("l", lambda p: content.add_link(p, 0, (10, 60, 50, 90), target=1))
    found = annots.list_annots(d.pdf, 0)
    assert [a.kind for a in found] == ["Square", "Circle", "Line", "Line", "Stamp", "Link", "Link"]
    assert content.link_target(d.pdf, 0, 5) == ("url", "https://example.com")
    assert content.link_target(d.pdf, 0, 6) == ("page", 1)


def test_crop(doc):
    doc.edit("c", lambda p: content.crop(p, [0], (10, 20, 210, 320)))
    assert PageGeometry.of(doc.pdf.pages[0]).size == pytest.approx((200, 300))
    assert doc.renderer.bitmap(0, 1).shape[:2] == (300, 200)
    doc.edit("u", lambda p: content.uncrop(p, [0]))
    assert PageGeometry.of(doc.pdf.pages[0]).size == (400, 600)


def test_bookmarks(doc):
    doc.edit("a", lambda p: content.add_bookmark(p, "Załącznik", 2))
    assert [(b.title, b.page) for b in content.bookmarks(doc.pdf)][-1] == ("Załącznik", 2)
    doc.edit("r", lambda p: content.rename_bookmark(p, (0,), "Nowa"))
    doc.edit("d", lambda p: content.delete_bookmark(p, (1,)))
    assert [b.title for b in content.bookmarks(doc.pdf)] == ["Nowa", "Strona 3", "Załącznik"]


@pytest.mark.parametrize("rot", ROTATIONS)
def test_create_fields(rot):
    d = Document(make_pdf(1, rotate=rot))
    d.edit("t", lambda p: forms.create_field(p, 0, "text", (20, 20, 180, 44), "Imię"))
    d.edit("t", lambda p: forms.create_field(p, 0, "text", (20, 50, 180, 74), "Imię"))
    d.edit("c", lambda p: forms.create_field(p, 0, "check", (20, 80, 38, 98), "Zgoda"))
    d.edit("l", lambda p: forms.create_field(p, 0, "choice", (20, 110, 180, 134), "Miasto", options=["Łódź", "Gdańsk"]))
    fs = forms.list_fields(d.pdf, 0)
    assert [f.name for f in fs] == ["Imię", "Imię 2", "Zgoda", "Miasto"]
    d.edit("v", lambda p: (forms.set_field(p, 0, 0, "Święty"), forms.set_field(p, 0, 2, "1"), forms.set_field(p, 0, 3, "Łódź")))
    d.edit("f", annots.flatten)
    r = d.renderer.search(0, "Święty")[0][0]
    assert 20 <= r[0] and r[2] <= 180 and 18 <= r[1] and r[3] <= 47 and r[2] - r[0] > r[3] - r[1]


def test_metadata():
    raw = pikepdf.open(io.BytesIO(make_pdf(1)))
    raw.docinfo["/Author"] = "Tajny Autor"
    with raw.open_metadata() as m:
        m["dc:creator"] = ["Tajny Autor"]
    b = io.BytesIO(); raw.save(b)
    d = Document(b.getvalue())
    d.edit("m", content.strip_metadata)
    assert b"Tajny Autor" not in everything(d.to_bytes())


def test_tools(tmp_path, doc):
    assert len(tools.page_images(doc.renderer, [0, 2], tmp_path, "a", "jpg")) == 2
    assert "zażółć" in tools.text(doc.renderer)
    d = Document(make_pdf(1, image=True))
    assert len(tools.extract_images(d.pdf, tmp_path, "b")) == 1
    parts = tools.split(doc.pdf, [[0], [1, 2]], tmp_path, "c")
    assert [len(pikepdf.open(p).pages) for p in parts] == [1, 2]
    Image.new("RGB", (300, 200), "red").save(tmp_path / "i.png")
    m = tools.merge([("Pierwszy", pikepdf.open(io.BytesIO(make_pdf(2)))), ("Obraz", tools.load_as_pdf(tmp_path / "i.png")),
                     ("Drugi", pikepdf.open(io.BytesIO(make_pdf(2, "Inna"))))], same_size=True)
    tree = content.bookmarks(m)
    assert [(b.title, b.page, [c.title for c in b.children]) for b in tree] == [
        ("Pierwszy", 0, ["Strona 1", "Strona 2"]), ("Obraz", 2, []), ("Drugi", 3, ["Inna 1", "Inna 2"])]
    (tmp_path / "zly.pdf").write_bytes(b"to nie pdf")
    errs = tools.batch([parts[0], tmp_path / "zly.pdf"], lambda dd, f, s: dd.save(f / (s + "-x.pdf")), tmp_path)
    assert len(errs) == 1 and (tmp_path / (parts[0].stem + "-x.pdf")).exists()


def make_p12(password=b"haslo") -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Łucja Próbna")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(1)).not_valid_after(now + timedelta(30))
            .sign(key, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(b"x", key, cert, None, BestAvailableEncryption(password))


@pytest.mark.parametrize("rot", ROTATIONS)
def test_certificate_signature(rot):
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    p12 = make_p12()
    with pytest.raises(sign.BadCertificate):
        sign.load(p12, "zle")
    s = sign.load(p12, "haslo")
    d = Document(make_pdf(1, rotate=rot))
    out = sign.sign(d.to_bytes(), s, page_no=0, geo=PageGeometry.of(d.pdf.pages[0]), rect=(100, 200, 280, 250))
    emb = PdfFileReader(io.BytesIO(out)).embedded_signatures[0]
    status = validate_pdf_signature(emb)
    assert status.intact and status.valid
    signed = Document(out)
    assert signed.signed and sign.owner(s) == "Łucja Próbna"
    diff = np.abs(signed.renderer.bitmap(0, 2).astype(int) - d.renderer.bitmap(0, 2)).max(axis=2)
    ys, xs = np.where(diff > 60)
    assert 195 <= xs.min() <= 210 and 550 <= xs.max() <= 565 and 395 <= ys.min() and ys.max() <= 505
    Image.fromarray(signed.renderer.bitmap(0, 2)[:, :, 2::-1].copy()).save(f"/tmp/sig{rot}.png")
