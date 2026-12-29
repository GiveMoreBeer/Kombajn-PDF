"""Zamiana, wyciąganie i praca seryjna."""
from __future__ import annotations

import io
from pathlib import Path

import pikepdf
from PIL import Image
from pikepdf import Name, PdfImage

from . import pages as pg
from .document import Document, open_source, save_pdf
from .geometry import PageGeometry

IMAGES = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")


def unique(path: Path) -> Path:
    """Nie nadpisuje istniejących plików."""
    path, n = Path(path), 2
    base = path
    while path.exists():
        path, n = base.with_name(f"{base.stem} ({n}){base.suffix}"), n + 1
    return path


def page_images(renderer, pages, folder: Path, stem: str, fmt="png", dpi=150, progress=None) -> list[Path]:
    out = []
    for n, i in enumerate(pages):
        img = Image.fromarray(renderer.bitmap(i, dpi / 72)[:, :, 2::-1].copy())
        path = unique(folder / f"{stem} - strona {i+1:0{len(str(max(pages)+1))}d}.{fmt}")
        img.save(path, dpi=(dpi, dpi), **({"quality": 90} if fmt == "jpg" else {}))
        out.append(path)
        if progress:
            progress(n + 1, len(pages))
    return out


def text(renderer) -> str:
    return "\n\n".join(renderer.text(i).replace("\r\n", "\n").strip() for i in range(renderer.count)) + "\n"


def extract_images(pdf: pikepdf.Pdf, folder: Path, stem: str) -> list[Path]:
    masks = {o.get(k).objgen for o in pdf.objects if isinstance(o, pikepdf.Stream)
             for k in ("/SMask", "/Mask") if isinstance(o.get(k), pikepdf.Stream)}
    out = []
    for obj in pdf.objects:
        if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != Name.Image or obj.objgen in masks:
            continue
        try:
            buf = io.BytesIO()
            ext = PdfImage(obj).extract_to(stream=buf)
        except Exception:  # nieobsługiwany format
            continue
        path = unique(folder / f"{stem} - grafika {len(out)+1}{ext}")
        path.write_bytes(buf.getvalue())
        out.append(path)
    return out


def load_as_pdf(path, password="") -> pikepdf.Pdf:
    """PDF albo obraz (także wielostronicowy TIFF) jako PDF."""
    path = Path(path)
    if path.suffix.lower() not in IMAGES:
        return open_source(path, password)
    from .annots import load_image
    with Image.open(path) as img:
        frames = getattr(img, "n_frames", 1) if path.suffix.lower() in (".tif", ".tiff") else 1
        if frames == 1:
            return pg.image_page(load_image(path))
        out = pikepdf.new()
        for i in range(frames):
            img.seek(i)
            out.add_pages_from(pg.image_page(img.convert("RGB")))
        return out


def merge(sources: list[tuple[str, pikepdf.Pdf]], *, bookmarks=True, same_size=False) -> pikepdf.Pdf:
    out = pikepdf.new()
    starts = []
    for title, src in sources:
        starts.append((title, len(out.pages)))
        out.add_pages_from(src)
    if bookmarks:
        # zakładki każdego pliku trafiają pod zakładkę z jego nazwą
        from .content import _dest_page, _named_dests
        named = _named_dests(out)
        numbers = {p.obj.objgen: i for i, p in enumerate(out.pages)}
        with out.open_outline() as outline:
            old = list(outline.root)
            tops = [pikepdf.OutlineItem(t, s) for t, s in starts]
            for item in old:
                def page_of(it):
                    dest = it.destination if it.destination is not None else (it.action or {}).get("/D")
                    page = _dest_page(out, dest, named) if dest is not None else None
                    if page is not None:
                        return numbers.get(page.objgen, 0)
                    return next((page_of(ch) for ch in it.children), 0)
                n = page_of(item)
                tops[max(i for i, (_, s) in enumerate(starts) if s <= n)].children.append(item)
            outline.root[:] = tops
    if same_size and len(out.pages):
        fit_pages(out, PageGeometry.of(out.pages[0]).size)
    return out


def fit_pages(pdf, size) -> None:
    """Skaluje strony do jednego formatu, zachowując orientację każdej strony."""
    for page in pdf.pages:
        geo = PageGeometry.of(page)
        w, h = geo.box[2] - geo.box[0], geo.box[3] - geo.box[1]
        tw, th = sorted(size) if w <= h else sorted(size, reverse=True)
        if abs(w - tw) < 1 and abs(h - th) < 1:
            continue
        k = min(tw / w, th / h)
        dx, dy = (tw - w * k) / 2 - geo.box[0] * k, (th - h * k) / 2 - geo.box[1] * k
        page.contents_add(f"q {k:.6f} 0 0 {k:.6f} {dx:.4f} {dy:.4f} cm".encode(), prepend=True)
        page.contents_add(b"Q")
        for a in page.obj.get("/Annots", []):
            for key in ("/Rect", "/QuadPoints", "/L", "/Vertices"):
                if key in a:
                    a[key] = pikepdf.Array([float(v) * k + (dy if i % 2 else dx) for i, v in enumerate(a[key])])
            if "/InkList" in a:
                a.InkList = pikepdf.Array([pikepdf.Array(
                    [float(v) * k + (dy if i % 2 else dx) for i, v in enumerate(s)]) for s in a.InkList])
        page.obj.MediaBox = pikepdf.Array([0, 0, tw, th])
        for key in ("/CropBox", "/BleedBox", "/TrimBox", "/ArtBox"):
            if key in page.obj:
                del page.obj[key]


def split(pdf, parts: list[list[int]], folder: Path, stem: str, progress=None) -> list[Path]:
    out = []
    for n, part in enumerate(parts):
        path = unique(folder / f"{stem} - część {n+1:0{len(str(len(parts)))}d}.pdf")
        save_pdf(pg.extract(pdf, part), path)
        out.append(path)
        if progress:
            progress(n + 1, len(parts))
    return out


def batch(files, operation, folder: Path, progress=None) -> list[tuple[Path, str]]:
    """operation(Document, folder, stem) zapisuje wynik. Zwraca listę błędów."""
    errors = []
    for n, path in enumerate(map(Path, files)):
        try:
            doc = Document.open(path)
            try:
                operation(doc, folder, path.stem)
            finally:
                doc.close()
        except Exception as e:
            from .document import PasswordNeeded
            errors.append((path, "plik jest zabezpieczony hasłem" if isinstance(e, PasswordNeeded) else str(e)))
        if progress:
            progress(n + 1, len(files))
    return errors
