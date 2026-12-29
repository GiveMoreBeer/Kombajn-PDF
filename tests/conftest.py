import io
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pikepdf
import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from kombajn.core import draw  # rejestruje czcionki
from kombajn.core.document import Document


def make_pdf(pages=3, prefix="Strona", rotate=0, form=False, crop=False, outline=True, image=False) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(400, 600))
    for i in range(1, pages + 1):
        c.setFont(draw.FONT, 14)
        c.drawString(50, 500, f"{prefix} {i} zażółć gęślą jaźń")
        c.drawString(50, 400, "Numer PESEL 12345678901 poufne")
        if outline:
            c.bookmarkPage(f"p{i}")
            c.addOutlineEntry(f"{prefix} {i}", f"p{i}", 0)
        if image:
            img = Image.effect_noise((1500, 1500), 60).convert("RGB")
            c.drawImage(ImageReader(img), 50, 50, 200, 200)
        if form and i == 1:
            f = c.acroForm
            f.textfield(name="imie", x=50, y=300, width=200, height=22)
            f.checkbox(name="zgoda", x=50, y=260, size=18)
            f.choice(name="miasto", x=50, y=220, width=120, height=20, options=["Łódź", "Kraków"], value="Kraków")
            f.radio(name="plec", value="a", x=50, y=190, size=16)
            f.radio(name="plec", value="b", x=90, y=190, size=16)
        c.showPage()
    c.save()
    pdf = pikepdf.open(io.BytesIO(buf.getvalue()))
    for p in pdf.pages:
        if rotate:
            p.rotate(rotate, relative=False)
        if crop:
            p.cropbox = [20, 30, 390, 580]
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


@pytest.fixture
def doc():
    d = Document(make_pdf())
    yield d
    d.close()
