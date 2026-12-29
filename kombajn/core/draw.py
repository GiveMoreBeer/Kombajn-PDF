"""Tworzenie wyglądu (Form XObject) dla dodawanych elementów."""
from __future__ import annotations

import io
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT = "KombajnSans"
FONT_BOLD = "KombajnSans-Bold"
_fonts = Path(__file__).resolve().parent.parent / "fonts"
pdfmetrics.registerFont(TTFont(FONT, str(_fonts / "LiberationSans-Regular.ttf")))
pdfmetrics.registerFont(TTFont(FONT_BOLD, str(_fonts / "LiberationSans-Bold.ttf")))

LINE = 1.2
PAD = 2.0


def text_width(text: str, size: float, font: str = FONT) -> float:
    return pdfmetrics.stringWidth(text, font, size)


def text_size(text: str, size: float) -> tuple[float, float]:
    lines = text.split("\n")
    width = max(text_width(line, size) for line in lines)
    return max(width, size / 2) + 2 * PAD, len(lines) * size * LINE + 2 * PAD


def wrap(text: str, size: float, width: float) -> list[str]:
    out: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            candidate = f"{line} {word}" if line else word
            if line and text_width(candidate, size) > width:
                out.append(line)
                line = word
            else:
                line = candidate
        out.append(line)
    return out


def make_form(pdf: pikepdf.Pdf, width: float, height: float, draw, matrix=None):
    """Rysuje przez reportlab i zwraca Form XObject należący do `pdf`."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height), pageCompression=1)
    draw(c)
    c.showPage()
    c.save()
    buf.seek(0)
    with pikepdf.open(buf) as src:
        form = pdf.copy_foreign(src.pages[0].as_form_xobject())
    if matrix is not None:
        form.Matrix = Array(matrix)
    return form


def raw_form(pdf: pikepdf.Pdf, width: float, height: float, content: str, matrix,
             *, alpha: float = 1.0, blend: str = "/Normal"):
    form = pdf.make_stream(content.encode("ascii"))
    form.Type, form.Subtype = Name.XObject, Name.Form
    form.BBox = Array([0, 0, width, height])
    form.Matrix = Array(matrix)
    form.Resources = Dictionary(ExtGState=Dictionary(
        GS=Dictionary(Type=Name.ExtGState, ca=alpha, CA=alpha, BM=Name(blend))))
    if blend != "/Normal":
        form.Group = Dictionary(S=Name.Transparency, Type=Name.Group)
    return form


def draw_lines(c, lines, size, width, height, color=(0, 0, 0), align=0, top=None):
    c.setFillColorRGB(*color)
    c.setFont(FONT, size)
    y = (height - PAD if top is None else top) - size * 0.93
    for line in lines:
        if align == 1:
            c.drawCentredString(width / 2, y, line)
        elif align == 2:
            c.drawRightString(width - PAD, y, line)
        else:
            c.drawString(PAD, y, line)
        y -= size * LINE
