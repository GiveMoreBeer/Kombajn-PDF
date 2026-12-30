"""Pliki, jakie trafiają się w biurze: zwykłe, skany, formularze, z hasłem, uszkodzone."""
from __future__ import annotations

import io
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw

from conftest import make_pdf
from test_more import make_p12
from kombajn.core import annots
from kombajn.core.document import Document


def scan(pages=3, dpi=200) -> bytes:
    out = []
    for n in range(pages):
        img = Image.effect_noise((int(8.27 * dpi), int(11.7 * dpi)), 18).convert("L")
        d = ImageDraw.Draw(img)
        for y in range(200, img.height - 200, 60):
            d.line((150, y, img.width - 150, y), fill=40, width=5)
        out.append(img)
    buf = io.BytesIO()
    out[0].save(buf, "PDF", save_all=True, append_images=out[1:], resolution=dpi)
    return buf.getvalue()


def build(folder: Path) -> dict[str, Path]:
    folder = Path(folder) / "Moje dokumenty 12.2026" / "Umowy i faktury ąęść"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}

    def put(key, name, data):
        files[key] = folder / name
        files[key].write_bytes(data)
    put("zwykly", "Umowa najmu – Łódź nr 1.2.pdf", make_pdf(4))
    put("formularz", "Wniosek urlopowy (kopia).pdf", make_pdf(2, form=True))
    put("jedna", "Faktura & paragon #7.pdf", make_pdf(1, outline=False))
    put("obrocony", "Skan obrócony.pdf", make_pdf(3, rotate=90, crop=True))
    put("skan", "Skan z kserokopiarki.pdf", scan())
    put("duzy", "Regulamin 300 stron.pdf", make_pdf(300))
    enc = pikepdf.Encryption
    for key, name, kw in (("haslo", "Tajne hasło.pdf", dict(user="Zażółć1", owner="Zażółć1")),
                          ("tylko_odczyt", "Tylko do czytania.pdf", dict(user="", owner="szef", allow=pikepdf.Permissions(
                              modify_other=False, modify_annotation=False, modify_form=False, modify_assembly=False, extract=False)))):
        buf = io.BytesIO()
        with pikepdf.open(io.BytesIO(make_pdf(2))) as p:
            p.save(buf, encryption=enc(**kw))
        put(key, name, buf.getvalue())
    good = make_pdf(3)
    put("uciety", "Ucięty przy pobieraniu.pdf", good[:len(good) * 2 // 3])
    put("smieci", "To nie jest PDF.pdf", b"<html>404</html>")
    put("pusty", "Pusty plik.pdf", b"")
    d = Document(make_pdf(2))
    d.edit("", lambda p: annots.add_text(p, 0, 50, 50, "Dopisek ż", 14))
    d.edit("", lambda p: annots.add_note(p, 1, 80, 80, "Uwaga"))
    put("komentarze", "Z komentarzami.pdf", d.to_bytes())
    d.close()
    with pikepdf.open(io.BytesIO(make_pdf(3))) as p:  # różne formaty i dziedziczone rozmiary
        p.pages[1].obj.MediaBox = pikepdf.Array([0, 0, 2384, 3370])
        p.pages[2].obj.MediaBox = pikepdf.Array([-100, -50, 180, 90])
        p.pages[2].obj.UserUnit = 1
        box = p.pages[0].obj.MediaBox
        del p.pages[0].obj.MediaBox
        p.Root.Pages.MediaBox = box
        buf = io.BytesIO()
        p.save(buf)
    put("rozne", "Różne formaty.pdf", buf.getvalue())
    Image.new("RGB", (1200, 800), "steelblue").save(folder / "Zdjęcie z telefonu.jpg", exif=b"")
    files["zdjecie"] = folder / "Zdjęcie z telefonu.jpg"
    Image.new("RGBA", (300, 120), (0, 80, 160, 120)).save(folder / "logo.png")
    files["logo"] = folder / "logo.png"
    (folder / "zly.png").write_bytes(b"\x89PNG popsuty")
    files["zly_obraz"] = folder / "zly.png"
    (folder / "certyfikat.p12").write_bytes(make_p12())
    files["certyfikat"] = folder / "certyfikat.p12"
    return files
