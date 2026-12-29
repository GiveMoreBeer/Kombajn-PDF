"""Zmniejszanie plików."""
from __future__ import annotations

import io

import pikepdf
from PIL import Image
from pikepdf import Name, PdfImage

LEVELS = {  # nazwa: (najdłuższy bok obrazu w pikselach, jakość JPEG)
    "light": None,
    "medium": (1900, 75),
    "strong": (1200, 55),
}


def compress(pdf: pikepdf.Pdf, level: str) -> int:
    """Zmniejsza obrazy w miejscu. Zwraca liczbę zmienionych. Zapis wykonuje Document."""
    pdf.remove_unreferenced_resources()
    settings = LEVELS[level]
    if settings is None:
        return 0
    side, quality = settings
    changed = 0
    for obj in pdf.objects:
        if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != Name.Image:
            continue
        if obj.get("/ImageMask", False) or "/Decode" in obj or isinstance(obj.get("/Mask"), pikepdf.Array):
            continue
        smask = obj.get("/SMask")
        if smask is not None and "/Matte" in smask:
            continue
        if int(obj.get("/BitsPerComponent", 8)) != 8:
            continue
        try:
            raw_size = len(obj.read_raw_bytes())
            if raw_size < 20_000:
                continue
            img = PdfImage(obj).as_pil_image()
            if img.mode == "P":
                img = img.convert("RGB")
            if img.mode not in ("RGB", "L"):
                continue
            if max(img.size) > side:
                img.thumbnail((side, side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=quality, optimize=True)
        except Exception:  # nieobsługiwany format obrazu: zostawiamy oryginał
            continue
        data = buf.getvalue()
        if len(data) >= raw_size * 0.9:
            continue
        cs = obj.get("/ColorSpace")
        n = 3 if img.mode == "RGB" else 1
        icc = isinstance(cs, pikepdf.Array) and cs[0] == Name.ICCBased and int(cs[1].get("/N", 0)) == n
        obj.write(data, filter=Name.DCTDecode)
        obj.Width, obj.Height, obj.BitsPerComponent = img.width, img.height, 8
        if not icc:
            obj.ColorSpace = Name.DeviceRGB if n == 3 else Name.DeviceGray
        changed += 1
    return changed
