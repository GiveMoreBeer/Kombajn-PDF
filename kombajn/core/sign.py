"""Podpis certyfikatem z pliku .p12/.pfx. Działa offline, bez znacznika czasu."""
from __future__ import annotations

import io
import os
import tempfile
from datetime import datetime

from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.layout import AxisAlignment, InnerScaling, Margins, SimpleBoxLayoutRule
from pyhanko.sign import fields, signers
from pyhanko.stamp import StaticStampStyle

from . import draw
from .geometry import PageGeometry, Rect


class BadCertificate(Exception):
    pass


def load(data: bytes, password: str) -> signers.SimpleSigner:
    try:
        signer = signers.SimpleSigner.load_pkcs12_data(data, other_certs=[], passphrase=password.encode() or None)
    except ValueError:
        signer = None
    if signer is None or signer.signing_cert is None:
        raise BadCertificate("Nie udało się odczytać certyfikatu. Sprawdź plik i hasło.")
    return signer


def owner(signer) -> str:
    names = signer.signing_cert.subject.native
    return names.get("common_name") or signer.signing_cert.subject.human_friendly


def expired(signer) -> bool:
    v = signer.signing_cert["tbs_certificate"]["validity"]
    now = datetime.now().astimezone()
    return not v["not_before"].native <= now <= v["not_after"].native


def _appearance(geo: PageGeometry, w: float, h: float, name: str):
    from reportlab.pdfgen import canvas
    lines = ["Podpisano elektronicznie", name, datetime.now().strftime("%Y-%m-%d %H:%M")]
    size = min(12, h / 4.2, *((w - 8) / max(1, draw.text_width(t, 1)) for t in lines))
    rot = geo.rotation
    pw, ph = (h, w) if rot in (90, 270) else (w, h)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(pw, ph))
    a, b, c_, d, _, _ = geo.upright
    c.transform(a, b, c_, d, pw if min(a, c_) < 0 else 0, ph if min(b, d) < 0 else 0)
    c.setStrokeColorRGB(0.2, 0.3, 0.4)
    c.rect(0.5, 0.5, w - 1, h - 1)
    c.setFillColorRGB(0.1, 0.15, 0.2)
    y = h / 2 + size * 1.05
    for i, t in enumerate(lines):
        c.setFont(draw.FONT_BOLD if i == 1 else draw.FONT, size * (0.97 if i == 1 else 1))
        c.drawString(4, y, t)
        y -= size * 1.3
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


def sign(data: bytes, signer, *, page_no: int = 0, geo: PageGeometry | None = None, rect: Rect | None = None,
         reason: str = "") -> bytes:
    """Zwraca podpisany plik. Z `rect` podpis jest widoczny na stronie."""
    writer = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
    name = f"Podpis_{datetime.now():%Y%m%d%H%M%S%f}"
    spec, style, tmp = fields.SigFieldSpec(name), None, None
    meta = signers.PdfSignatureMetadata(field_name=name, reason=reason or None, md_algorithm="sha256")
    try:
        if rect is not None:
            box = geo.rect_to_pdf(rect)
            spec = fields.SigFieldSpec(name, on_page=page_no, box=tuple(round(v) for v in box))
            fd, tmp = tempfile.mkstemp(suffix=".pdf")
            with os.fdopen(fd, "wb") as fh:
                fh.write(_appearance(geo, rect[2] - rect[0], rect[3] - rect[1], owner(signer)).getvalue())
            style = StaticStampStyle.from_pdf_file(
                tmp, border_width=0, background_opacity=1.0,
                background_layout=SimpleBoxLayoutRule(AxisAlignment.ALIGN_MID, AxisAlignment.ALIGN_MID,
                                                      Margins(0, 0, 0, 0), InnerScaling.STRETCH_TO_FIT))
        # plik wyglądu jest czytany dopiero podczas podpisywania
        out = signers.PdfSigner(meta, signer, stamp_style=style, new_field_spec=spec).sign_pdf(writer)
        return out.getvalue()
    finally:
        if tmp:
            os.unlink(tmp)
