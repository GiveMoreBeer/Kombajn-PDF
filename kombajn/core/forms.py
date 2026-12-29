"""Wypełnianie formularzy AcroForm."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pikepdf import Array, Dictionary, Name, Stream, String

from . import draw
from .geometry import PageGeometry, Rect


@dataclass
class FieldInfo:
    index: int
    kind: str  # text, check, radio, choice, signature, button
    name: str
    rect: Rect
    value: str
    multiline: bool = False
    readonly: bool = False
    editable_choice: bool = False
    password: bool = False
    max_len: int = 0
    options: list[tuple[str, str]] = field(default_factory=list)


def _inherited(obj, key, default=None):
    for _ in range(50):
        if key in obj:
            return obj[key]
        if "/Parent" not in obj:
            break
        obj = obj.Parent
    return default


def _field_of(widget):
    """Słownik pola (ten z /T), do którego należy widżet."""
    return widget.Parent if "/T" not in widget and "/Parent" in widget else widget


def _full_name(obj) -> str:
    parts = []
    for _ in range(50):
        if "/T" in obj:
            parts.append(str(obj.T))
        if "/Parent" not in obj:
            break
        obj = obj.Parent
    return ".".join(reversed(parts))


def _on_state(widget) -> str:
    normal = widget.get("/AP", Dictionary()).get("/N")
    if isinstance(normal, Dictionary) and not isinstance(normal, Stream):
        for key in normal.keys():
            if key != "/Off":
                return key
    return "/Yes"


def _describe(widget, index, geo) -> FieldInfo | None:
    ft = str(_inherited(widget, "/FT", ""))
    ff = int(_inherited(widget, "/Ff", 0))
    value = _inherited(widget, "/V")
    if ft == "/Btn":
        kind = "button" if ff & (1 << 16) else "radio" if ff & (1 << 15) else "check"
        value = "1" if str(widget.get("/AS", "/Off")) == _on_state(widget) else ""
    else:
        kind = {"/Tx": "text", "/Ch": "choice", "/Sig": "signature"}.get(ft)
        if kind is None:
            return None
        if isinstance(value, Stream):
            value = value.read_bytes().decode("latin-1")
        elif isinstance(value, Array):
            value = str(value[0]) if len(value) else ""
        elif value is None or isinstance(value, Dictionary):
            value = ""
    info = FieldInfo(index, kind, _full_name(widget), geo.rect_to_view(widget.Rect), str(value),
                     readonly=bool(ff & 1))
    if kind == "text":
        info.multiline, info.password = bool(ff & (1 << 12)), bool(ff & (1 << 13))
        info.max_len = int(_inherited(widget, "/MaxLen", 0))
    if kind == "choice":
        info.editable_choice = bool(ff & (1 << 18))
        for opt in _inherited(widget, "/Opt", Array()):
            pair = (str(opt[0]), str(opt[1])) if isinstance(opt, Array) else (str(opt), str(opt))
            info.options.append(pair)
    return info


def list_fields(pdf, page_no: int) -> list[FieldInfo]:
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    out = []
    annots = page.obj.get("/Annots")
    for i, a in enumerate(annots if isinstance(annots, Array) else []):
        try:
            if a.Subtype == Name.Widget and not int(a.get("/F", 0)) & 2:
                info = _describe(a, i, geo)
                if info:
                    out.append(info)
        except (AttributeError, TypeError, ValueError, KeyError):
            continue
    return out


def _widgets_of(fld) -> list:
    kids = fld.get("/Kids")
    if kids is None:
        return [fld]
    return [w for k in kids for w in ([k] if "/T" not in k else [])]


def _appearance(pdf, widget, text: str) -> None:
    rect = [float(v) for v in widget.Rect]
    w, h = abs(rect[2] - rect[0]), abs(rect[3] - rect[1])
    if w < 1 or h < 1:
        return
    # /MK /R mówi, o ile obrócić zawartość względem strony
    mk = widget.get("/MK", Dictionary())
    rot = int(mk.get("/R", 0)) % 360
    if rot in (90, 270):
        w, h = h, w
    ff = int(_inherited(widget, "/Ff", 0))
    ft = str(_inherited(widget, "/FT", ""))
    acro = pdf.Root.get("/AcroForm", Dictionary())
    da = str(_inherited(widget, "/DA", acro.get("/DA", "")))
    align = int(_inherited(widget, "/Q", acro.get("/Q", 0)))
    m = re.search(r"(-?[\d.]+)\s+Tf", da)
    size = abs(float(m.group(1))) if m else 0
    color = (0.0, 0.0, 0.0)
    m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da)
    if m:
        color = tuple(float(v) for v in m.groups())
    else:
        m = re.search(r"([\d.]+)\s+g\b", da)
        if m:
            color = (float(m.group(1)),) * 3
    multiline = ft == "/Tx" and ff & (1 << 12)
    comb = int(_inherited(widget, "/MaxLen", 0)) if ft == "/Tx" and ff & (1 << 24) else 0
    if ft == "/Tx" and ff & (1 << 13):
        text = "*" * len(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if multiline:
        auto = not size
        size = size or 12
        lines = draw.wrap(text, size, w - 2 * draw.PAD)
        while auto and size > 4 and len(lines) * size * draw.LINE > h - 2 * draw.PAD:
            size -= 0.5
            lines = draw.wrap(text, size, w - 2 * draw.PAD)
    else:
        text = text.replace("\n", " ")
        if not size:
            size = max(4.0, min(12.0, (h - 2) / 1.15))
            while size > 4 and draw.text_width(text, size) > w - 2 * draw.PAD:
                size -= 0.5
        lines = [text]

    def paint(c):
        def rgb(key):
            v = mk.get(key)
            if not isinstance(v, Array) or len(v) not in (1, 3):
                return None
            v = [float(x) for x in v]
            return v * 3 if len(v) == 1 else v
        bg, border = rgb("/BG"), rgb("/BC")
        width = float(widget.get("/BS", Dictionary()).get("/W", 1))
        if bg:
            c.setFillColorRGB(*bg)
            c.rect(0, 0, w, h, stroke=0, fill=1)
        if border and width:
            c.setStrokeColorRGB(*border)
            c.setLineWidth(width)
            c.rect(width / 2, width / 2, w - width, h - width, stroke=1, fill=0)
        clip = c.beginPath()
        clip.rect(0, 0, w, h)
        c.clipPath(clip, stroke=0, fill=0)
        if comb:
            c.setFillColorRGB(*color)
            c.setFont(draw.FONT, size)
            for i, ch in enumerate(text[:comb]):
                c.drawCentredString((i + 0.5) * w / comb, (h - size * 0.72) / 2, ch)
        else:
            top = None if multiline else (h + size * 0.72) / 2 + size * 0.21
            draw.draw_lines(c, lines, size, w, h, color, align, top)

    matrix = {0: [1, 0, 0, 1, 0, 0], 90: [0, 1, -1, 0, 0, 0],
              180: [-1, 0, 0, -1, 0, 0], 270: [0, -1, 1, 0, 0, 0]}[rot]
    widget.AP = Dictionary(N=draw.make_form(pdf, w, h, paint, matrix))


def _check_form(pdf, w, h, radio: bool):
    if radio:
        r = min(w, h) * 0.25
        return draw.make_form(pdf, w, h, lambda c: c.circle(w / 2, h / 2, r, stroke=0, fill=1))
    ops = (f"/GS gs {min(w, h)*0.12:.2f} w 1 J 1 j {w*0.22:.2f} {h*0.5:.2f} m "
           f"{w*0.42:.2f} {h*0.25:.2f} l {w*0.8:.2f} {h*0.78:.2f} l S")
    return draw.raw_form(pdf, w, h, ops, [1, 0, 0, 1, 0, 0])


def _drop_xfa(pdf) -> None:
    acro = pdf.Root.get("/AcroForm")
    if acro is not None:
        if "/XFA" in acro:
            del acro.XFA
        if "/NeedAppearances" in acro:
            del acro.NeedAppearances


def set_field(pdf, page_no: int, index: int, value: str) -> None:
    """Ustawia wartość pola. Dla pól wyboru `value` to '1' albo ''."""
    widget = pdf.pages[page_no].obj.Annots[index]
    ft, ff = str(_inherited(widget, "/FT", "")), int(_inherited(widget, "/Ff", 0))
    if ff & 1:
        raise ValueError("To pole jest tylko do odczytu.")
    fld = _field_of(widget)
    _drop_xfa(pdf)
    if ft == "/Btn":
        state = _on_state(widget) if value else "/Off"
        for w in _widgets_of(fld):
            same = w.objgen == widget.objgen if w.is_indirect else w == widget
            on = _on_state(w)
            # pola o tej samej nazwie i stanie przełączają się razem (nie dotyczy zwykłych radio)
            linked = on == state and (not ff & (1 << 15) or ff & (1 << 25))
            new = on if value and (same or linked) else "/Off"
            if "/AP" not in w:
                r = [float(v) for v in w.Rect]
                size = abs(r[2] - r[0]), abs(r[3] - r[1])
                w.AP = Dictionary(N=Dictionary({
                    on: _check_form(pdf, *size, bool(ff & (1 << 15))),
                    "/Off": draw.raw_form(pdf, *size, "", [1, 0, 0, 1, 0, 0])}))
            w.AS = Name(new)
        fld.V = Name(state)
        return
    if ft not in ("/Tx", "/Ch"):
        raise ValueError("Tego pola nie można wypełnić.")
    limit = int(_inherited(widget, "/MaxLen", 0)) if ft == "/Tx" else 0
    if limit:
        value = value[:limit]
    fld.V = String(value)
    if "/RV" in fld:
        del fld.RV
    shown = value
    if ft == "/Ch":
        if "/I" in fld:
            del fld.I
        for opt in _inherited(widget, "/Opt", Array()):
            if isinstance(opt, Array) and str(opt[0]) == value:
                shown = str(opt[1])
    for w in _widgets_of(fld):
        _appearance(pdf, w, shown)


def fill_missing_appearances(pdf) -> None:
    """Pola z wartością, ale bez wyglądu, zniknęłyby przy spłaszczaniu."""
    for page_no, page in enumerate(pdf.pages):
        for info in list_fields(pdf, page_no):
            w = page.obj.Annots[info.index]
            if info.kind in ("text", "choice") and info.value and "/AP" not in w:
                _appearance(pdf, w, dict(info.options).get(info.value, info.value))


def detach_widget(pdf, widget) -> None:
    """Odłącza widżet od drzewa formularza, żeby jego wartość nie została w pliku."""
    acro = pdf.Root.get("/AcroForm")
    if acro is None or not widget.is_indirect:
        return
    if "/XFA" in acro:
        del acro.XFA
    child = widget
    for _ in range(50):
        parent = child.get("/Parent")
        holder, key = (acro, "/Fields") if parent is None else (parent, "/Kids")
        rest = [k for k in holder.get(key, Array()) if not (k.is_indirect and k.objgen == child.objgen)]
        holder[key] = Array(rest)
        if parent is None or rest:
            break
        child = parent
    if "/CO" in acro:
        acro.CO = Array([k for k in acro.CO if k.objgen != widget.objgen])


def has_signature(pdf) -> bool:
    acro = pdf.Root.get("/AcroForm")

    def signed(fields, depth=0):
        for f in fields:
            if not isinstance(f, Dictionary) or depth > 20:
                continue
            if str(_inherited(f, "/FT", "")) == "/Sig" and "/V" in f:
                return True
            if "/Kids" in f and signed(f.Kids, depth + 1):
                return True
        return False
    return acro is not None and signed(acro.get("/Fields", Array()))


def create_field(pdf, page_no: int, kind: str, rect: Rect, name: str, *, options=(), multiline=False) -> int:
    """kind: text, check, choice"""
    page = pdf.pages[page_no]
    geo = PageGeometry.of(page)
    name = name.replace(".", "_").strip() or "pole"
    if "/AcroForm" not in pdf.Root:
        pdf.Root.AcroForm = pdf.make_indirect(Dictionary(Fields=Array()))
    acro = pdf.Root.AcroForm
    if "/Fields" not in acro:
        acro.Fields = Array()
    used = {str(f.get("/T", "")) for f in acro.Fields}
    base, n = name, 2
    while name in used:
        name, n = f"{base} {n}", n + 1
    if "/DR" not in acro:
        acro.DR = Dictionary()
    if "/Font" not in acro.DR:
        acro.DR.Font = Dictionary()
    if "/Helv" not in acro.DR.Font:
        acro.DR.Font.Helv = pdf.make_indirect(Dictionary(
            Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding))
    if "/DA" not in acro:
        acro.DA = String("/Helv 0 Tf 0 g")
    w = Dictionary(Type=Name.Annot, Subtype=Name.Widget, F=4, T=String(name), P=page.obj,
                   Rect=Array(geo.rect_to_pdf(rect)), DA=String("/Helv 0 Tf 0 g"),
                   MK=Dictionary(BC=Array([0.4, 0.4, 0.4]), R=geo.rotation), BS=Dictionary(W=1))
    if kind == "check":
        w.FT, w.V, w.AS = Name.Btn, Name.Off, Name.Off
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        frame = f"/GS gs 0.4 G 1 w 0.5 0.5 {width-1:.2f} {height-1:.2f} re S\n"
        tick = (f"0 G {min(width, height)*0.12:.2f} w 1 J 1 j {width*.22:.2f} {height*.5:.2f} m "
                f"{width*.42:.2f} {height*.25:.2f} l {width*.8:.2f} {height*.78:.2f} l S")
        w.AP = Dictionary(N=Dictionary(
            Yes=draw.raw_form(pdf, width, height, frame + tick, geo.upright),
            Off=draw.raw_form(pdf, width, height, frame, geo.upright)))
    elif kind == "choice":
        w.FT, w.Ff, w.Opt = Name.Ch, 1 << 17, Array([String(o) for o in options])
        w.V = String("")
    else:
        w.FT, w.Ff, w.V = Name.Tx, (1 << 12) if multiline else 0, String("")
    w = pdf.make_indirect(w)
    if not isinstance(page.obj.get("/Annots"), Array):
        page.obj.Annots = Array()
    page.obj.Annots.append(w)
    acro.Fields.append(w)
    if kind != "check":
        _appearance(pdf, w, "")
    return len(page.obj.Annots) - 1
