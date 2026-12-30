"""Przechodzi wszystkie funkcje programu na Windows tak jak człowiek i sprawdza zapisane pliki.

python tests/robot/scenariusze.py ścieżka\\KombajnPDF.exe [nazwa scenariusza...]
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import winreg
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ["QT_QPA_PLATFORM"] = "offscreen"  # tylko dla pomocniczego importu, program dostaje czyste środowisko
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[1])]
import pikepdf  # noqa: E402
from pywinauto import Desktop  # noqa: E402

import corpus  # noqa: E402
from kombajn.core import annots, content, forms  # noqa: E402
from kombajn.core.document import Document, PasswordNeeded  # noqa: E402
from kombajn.ui.view import GAP  # noqa: E402
from okna import Hang, Robot, send_keys, wait_for  # noqa: E402

os.environ.pop("QT_QPA_PLATFORM")
try:
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\KombajnPDF\KombajnPDF")
except OSError:
    pass
ROOT = Path(tempfile.mkdtemp(prefix="robot-"))
files = corpus.build(ROOT)
OUT = ROOT / "Wyniki ćwiczeń"
OUT.mkdir()
r: Robot = None
SCENARIOS = []


def scenario(fn):
    SCENARIOS.append(fn)
    return fn


def copy(key, name=None) -> Path:
    """Świeża kopia pliku, żeby scenariusze sobie nie przeszkadzały."""
    d = ROOT / f"praca {len(list(ROOT.iterdir()))}"
    d.mkdir()
    return Path(shutil.copy(files[key], d / (name or files[key].name)))


def title(p):
    return p.name


def open_(p, ok=True):
    r.front()
    r.keys("^o")
    r.file_dialog(p)
    if ok:
        r.find(title(p), kinds=("TabItem",), limit=20)
        r.click("Podgląd stron")
        time.sleep(0.5)


def tab(name):
    r.click(name, kinds=("Button", "CheckBox", "RadioButton"))


def tool(name):
    """Ostatni z przycisków o tej nazwie: pierwszy bywa na pasku z boku."""
    found = wait_for(lambda: [x for n in (name, " " + name) for x in r.main.descendants(title=n)
                              if x.element_info.control_type in ("Button", "CheckBox") and x.is_visible()], f"narzędzie {name}")
    m = max(found, key=lambda x: x.rectangle().left).rectangle().mid_point()
    r.click_at(m.x, m.y)
    r.alive()


def save(p):
    before = p.stat().st_mtime_ns
    r.keys("^s", 0.6)
    wait_for(lambda: p.stat().st_mtime_ns != before, "zapis pliku", 10)
    time.sleep(0.3)
    r.no_dialog()
    return Document.open(p)


def close_button(p):
    """Krzyżyk na zakładce."""
    b = wait_for(lambda: [x for n in (title(p), "• " + title(p)) for x in r.main.descendants(title=n, control_type="TabItem")], f"zakładka {p.name}")[0].rectangle()
    r.click_at(b.right - 16, b.mid_point().y + 2)
    r.alive()


def close(p, answer="Nie zapisuj"):
    close_button(p)
    time.sleep(0.4)
    if r.dialogs():
        r.answer(answer)
    r.no_dialog()


def kinds(d, n=0):
    return [a.kind for a in annots.list_annots(d.pdf, n)]


def field(d, name):
    """Pole okna podpisane danym tekstem."""
    return r.find(name, d, kinds=("Edit", "Spinner", "ComboBox", "Document"))


def fill(x, text):
    m = x.rectangle().mid_point()
    r.click_at(m.x, m.y)
    send_keys("^a{DEL}")
    r.write(text)


def explorer(folder, names):
    subprocess.Popen(["explorer.exe", str(folder)])
    w = wait_for(lambda: next((x for x in Desktop(backend="uia").windows(class_name="CabinetWClass")), None), "okno Eksploratora", 30)
    time.sleep(2.5)
    w.move_window(0, 0, 640, 420) if hasattr(w, "move_window") else None
    import win32con
    import win32gui
    win32gui.SetWindowPos(w.handle, win32con.HWND_TOPMOST, 0, 0, 560, 420, 0)
    time.sleep(1)
    items = [wait_for(lambda n=n: next((i for i in w.descendants(control_type="ListItem") if i.window_text() in (n, Path(n).stem)), None), f"plik {n} w Eksploratorze", 15) for n in names]
    return w, items


# --- scenariusze -----------------------------------------------------------------------------------
@scenario
def otwieranie_przez_klikniecie_w_pole():
    p = copy("zwykly")
    m = r.find("Wrzuć tu pliki PDF albo kliknij, żeby je wybrać").rectangle().mid_point()
    r.click_at(m.x, m.y)
    r.file_dialog(None)
    r.no_dialog()
    r.click_at(m.x, m.y)
    r.file_dialog(p)
    r.find(title(p), kinds=("TabItem",), limit=20)
    close(p)


@scenario
def przeciaganie_z_eksploratora():
    a, b = copy("zwykly", "Pierwszy ą.pdf"), copy("formularz", "Drugi ę.pdf")
    shutil.copy(b, a.parent)
    c = a.parent / "Trzeci.pdf"
    shutil.copy(files["jedna"], c)
    w, items = explorer(a.parent, [a.name, b.name, c.name])
    try:
        for i, spot, state in ((items[0], (800, 560), a.name), (items[1], (720, 560), "2 pliki, 6 stron"), (items[2], (90, 560), "3 pliki, 7 stron")):
            m = i.rectangle()
            r.drag((m.left + 30, m.mid_point().y), spot, steps=25, hold=0.4)
            r.find(state, kinds=("TabItem", "Text"), limit=15)
            time.sleep(0.6)
        assert (a.parent / "Pierwszy ą.pdf").exists() and (a.parent / b.name).exists(), "Eksplorator przeniósł oryginał"
        # dwa zaznaczone naraz, przed stronę 3 (wcześniejsze zasłania Eksplorator)
        x = items[0].rectangle()
        r.click_at(x.left + 30, x.mid_point().y)
        send_keys("{VK_CONTROL down}")
        y = items[1].rectangle()
        r.click_at(y.left + 30, y.mid_point().y)
        send_keys("{VK_CONTROL up}")
        import pywinauto.mouse
        m = r.find("Siatka stron").rectangle()
        pywinauto.mouse.scroll(coords=(m.right - 60, m.bottom - 30), wheel_dist=20)
        time.sleep(0.5)
        page = r.find("3", r.find("Siatka stron"), kinds=("ListItem",)).rectangle()
        assert page.left + 40 > 565, page
        r.drag((y.left + 30, y.mid_point().y), (page.left + 40, page.mid_point().y), steps=25, hold=0.4)
        r.find("5 plików, 13 stron", limit=15)
    finally:
        w.close()
    r.front()
    r.keys("^s")
    out = OUT / "Z Eksploratora.pdf"
    r.file_dialog(out)
    r.find(out.name, kinds=("TabItem",), limit=20)
    d = Document.open(out)
    n, marks = d.page_count, [(x.title, x.page) for x in content.bookmarks(d.pdf) if x.title in (a.stem, b.stem, c.stem)]
    d.close()
    assert n == 13 and [t for t, _ in marks] == [a.stem, b.stem, a.stem, b.stem, c.stem] and [k for _, k in marks][1:3] == [2, 4], (n, marks)
    assert Document.open(a).page_count == 4, "zmieniony plik źródłowy"
    close(out)


@scenario
def strony():
    p = copy("zwykly")
    open_(p)
    tab("Studnia")
    r.click("1", r.find("Siatka stron"), kinds=("ListItem",))
    tool("Obróć w prawo")
    r.keys("^z")
    r.keys("^y")
    tool("Wstaw")
    time.sleep(0.4)
    r.keys("{DOWN}{ENTER}", 0.8)
    tool("Wstaw")
    time.sleep(0.4)
    r.keys("{DOWN}{DOWN}{ENTER}", 0.3)
    r.file_dialog(files["zdjecie"])
    r.click("4", r.find("Siatka stron"), kinds=("ListItem",))
    tool("Usuń")
    r.keys("^s")  # doszły strony z innego pliku, więc całość dostaje nową nazwę
    out = OUT / "Po wstawieniu.pdf"
    r.file_dialog(out)
    r.find(out.name, kinds=("TabItem",), limit=20)
    d = Document.open(p)
    assert d.page_count == 4, "zmieniony plik źródłowy"
    d.close()
    d = Document.open(out)
    assert d.page_count == 5 and d.pdf.pages[0].rotation == 90, (d.page_count, d.pdf.pages[0].rotation)
    d.close()
    close(out)


@scenario
def zmiana_kolejnosci_mysza():
    p = copy("zwykly")
    open_(p)
    lst = r.find("Miniatury")
    one, two = (r.find(k, lst, kinds=("ListItem",)).rectangle() for k in "12")
    r.drag((one.mid_point().x, one.mid_point().y), (two.mid_point().x, two.bottom - 12), steps=25, hold=0.3)
    time.sleep(0.5)
    d = save(p)
    got = [d.renderer.text(i)[:8] for i in range(4)]
    d.close()
    assert got == ["Strona 2", "Strona 1", "Strona 3", "Strona 4"], got
    close(p)


@scenario
def kadrowanie():
    p = copy("zwykly")
    open_(p)
    tab("Studnia")
    tool("Kadruj")
    r.drag(r.at(.3, .3), r.at(.6, .6))
    d = r.dialog("Kadrowanie")
    r.click("Anuluj", d)
    r.no_dialog()
    r.drag(r.at(.3, .3), r.at(.6, .6))
    r.click("Przytnij", r.dialog("Kadrowanie"))
    r.no_dialog()
    d = save(p)
    assert "/CropBox" in d.pdf.pages[0].obj, "brak kadru"
    d.close()
    tool("Cofnij kadr")
    save(p).close()
    close(p)


@scenario
def wyodrebnianie_z_ctrl():
    p = copy("zwykly")
    open_(p)
    lst = r.find("Miniatury")
    r.click("3", lst, kinds=("ListItem",))
    time.sleep(0.5)
    one = r.find("1", lst, kinds=("ListItem",), limit=3).rectangle() if any(
        x.window_text() == "1" and x.is_visible() for x in lst.descendants(control_type="ListItem")) else None
    if one is None:
        r.keys("{HOME}")
        one = r.find("1", lst, kinds=("ListItem",)).rectangle()
    send_keys("{VK_CONTROL down}")
    r.click_at(one.mid_point().x, max(one.top + 20, one.mid_point().y))
    send_keys("{VK_CONTROL up}")
    tool_ = r.find("Wydziel", kinds=("Button",))
    m = tool_.rectangle().mid_point()
    r.click_at(m.x, m.y)
    out = OUT / "Strony 1 i 3.pdf"
    r.file_dialog(out)
    r.answer("OK")
    d = Document.open(out)
    got = [d.renderer.text(i)[:8] for i in range(d.page_count)]
    d.close()
    assert got == ["Strona 1", "Strona 3"], got
    close(p)


@scenario
def tekst_obraz_link_zakladka():
    p = copy("zwykly")
    open_(p)
    tab("Edycja")
    tool("Tekst")
    r.click_at(*r.at(.3, .5))
    r.write("Zażółć gęślą jaźń (100%)")
    r.click_at(*r.at(.3, .75))
    r.write("Porzucone")
    r.keys("{ESC}")
    tool("Obraz")
    r.file_dialog(files["logo"])
    a = r.at(.5, .5)
    r.drag(a, (a[0] + 40, a[1] - 60))
    tool("Link")
    r.drag(r.at(.3, .8), r.at(.5, .85))
    d = r.dialog("Link")
    r.click("Dodaj", d)
    r.answer("OK")
    fill(field(d, "Adres"), "example.com")
    r.click("Dodaj", d)
    r.no_dialog()
    tool("Zakładka")
    d = r.dialog("Zakładka")
    r.keys("^a")
    r.write("Ważne miejsce")
    r.keys("{ENTER}")
    r.no_dialog()
    d = save(p)
    got, marks = kinds(d), [b.title for b in content.bookmarks(d.pdf)]
    texts = [a.text for a in annots.list_annots(d.pdf, 0) if a.kind == "FreeText"]
    d.close()
    assert sorted(got) == ["FreeText", "Link", "Stamp"] and texts == ["Zażółć gęślą jaźń (100%)"] and "Ważne miejsce" in marks, (got, texts, marks)
    close(p)


@scenario
def znak_wodny_naglowek_numeracja():
    p = copy("zwykly")
    open_(p)
    tab("Edycja")
    tool("Znak wodny")
    d = r.dialog("Znak wodny")
    fill(field(d, "Tekst"), "WZÓR")
    r.click("Zastosuj", d)
    r.no_dialog()
    tool("Nagłówek i stopka")
    d = r.dialog("Nagłówek i stopka")
    r.click("Zastosuj", d)
    r.answer("OK")
    fill(field(d, "Dół, prawa"), "Łódź, {data}")
    r.click("Zastosuj", d)
    r.no_dialog()
    tool("Numeracja")
    r.click("Zastosuj", r.dialog("Numeracja stron"))
    r.no_dialog()
    d = save(p)
    t = d.renderer.text(1)
    d.close()
    assert "WZÓR" in t and "Łódź, " in t and "\n2" in t.replace("\r", ""), t
    close(p)


@scenario
def komentarze():
    p = copy("zwykly")
    open_(p)
    tab("Komentarze")
    tool("Zakreśl")
    v = r.view()
    r.drag(r.at(.18, .16), r.at(.6, .17))
    y = 0.16
    while not wait_undo() and y < .4:  # tekst bywa trochę niżej
        y += .03
        r.drag(r.at(.18, y), r.at(.6, y + .005))
    tool("Notatka")
    r.click_at(*r.at(.7, .5))
    d = r.dialog("Notatka")
    r.write("Do wyjaśnienia")
    r.click("Zapisz", d)
    r.no_dialog()
    tool("Kształty")
    r.drag(r.at(.3, .5), r.at(.4, .6))
    tool("Rysuj")
    r.drag(r.at(.5, .5), r.at(.6, .7))
    tool("Pieczątka")
    r.click_at(*r.at(.5, .85))
    d = save(p)
    got = kinds(d)
    d.close()
    assert set(got) == {"Highlight", "Text", "Square", "Ink", "Stamp"}, (got, v)
    r.keys("{ESC}")
    r.click_at(*r.at(.5, .85))
    r.keys("{DEL}")
    d = save(p)
    left = kinds(d)
    d.close()
    assert "Stamp" not in left, left
    close(p)


def wait_undo():
    time.sleep(0.3)
    return any(x.is_enabled() for x in r.main.descendants(control_type="Button") if (x.window_text() or "").startswith("Cofnij: "))


@scenario
def formularz():
    p = copy("formularz")
    open_(p)
    tab("Formularz")
    tool("Wypełnij")
    d = Document.open(p)
    size, fs = (400, 600), forms.list_fields(d.pdf, 0)
    d.close()
    v = r.view()
    room = v.width() - 18  # suwak i margines
    k = room / (size[0] + 2 * GAP)
    left = v.left + 3 + GAP * k

    def spot(f):
        return int(left + (f.rect[0] + f.rect[2]) / 2 * k), int(v.top + (GAP + (f.rect[1] + f.rect[3]) / 2) * k)
    r.click_at(*spot(fs[0]))
    r.write("Święta Łucja")
    r.keys("{ENTER}")
    r.click_at(*spot(fs[1]))
    d = save(p)
    got = [f.value for f in forms.list_fields(d.pdf, 0)][:2]
    d.close()
    assert got == ["Święta Łucja", "1"], (got, spot(fs[0]), v)
    tool("Pole tekstowe")
    r.drag(r.at(.2, .05), r.at(.5, .1))
    d = r.dialog("Pole tekstowe")
    r.click("Dodaj", d)
    r.no_dialog()
    tool("Spłaszcz")
    r.answer("Spłaszcz")
    r.no_dialog()
    d = save(p)
    assert not forms.list_fields(d.pdf, 0) and "Łucja" in d.renderer.text(0)
    d.close()
    close(p)


@scenario
def podpis_odreczny():
    p = copy("zwykly")
    open_(p)
    r.click("Podpisz")
    d = r.dialog("Podpis odręczny")
    r.click("Użyj podpisu", d)
    r.answer("OK")
    b = d.rectangle()
    r.drag((b.left + 120, b.top + 150), (b.left + 380, b.top + 190))
    r.click("Użyj podpisu", d)
    r.no_dialog()
    d = save(p)
    got = kinds(d)
    d.close()
    assert got == ["Stamp"], got
    close(p)


@scenario
def podpis_certyfikatem():
    p = copy("jedna")
    open_(p)
    tab("Podpis i ochrona")
    tool("Podpis certyfikatem")
    r.drag(r.at(.3, .5), r.at(.6, .6))
    d = r.dialog("Podpis certyfikatem")
    r.click("Wybierz plik .p12 lub .pfx…", d)
    r.file_dialog(files["certyfikat"])
    fill(field(d, "Hasło certyfikatu"), "zle")
    r.click("Podpisz i zapisz…", d)
    r.answer("OK")
    fill(field(d, "Hasło certyfikatu"), "haslo")
    r.click("Podpisz i zapisz…", d)
    out = OUT / "Podpisany.pdf"
    r.file_dialog(out)
    r.find("Podpisany.pdf", kinds=("TabItem",), limit=20)
    d = Document.open(out)
    ok = d.signed
    d.close()
    assert ok
    close(out)
    close(p)


@scenario
def haslo():
    p = copy("zwykly")
    open_(p)
    tab("Podpis i ochrona")
    tool("Hasło")
    d = r.dialog("Hasło do pliku")
    fill(field(d, "Nowe hasło"), "Tajne1ż")
    fill(field(d, "Powtórz hasło"), "inne")
    r.click("Ustaw", d)
    r.answer("OK")
    fill(field(d, "Powtórz hasło"), "Tajne1ż")
    r.click("Ustaw", d)
    r.no_dialog()
    before = p.stat().st_mtime_ns
    r.keys("^s", 0.8)
    wait_for(lambda: p.stat().st_mtime_ns != before, "zapis", 10)
    try:
        Document.open(p)
        raise AssertionError("plik otwiera się bez hasła")
    except PasswordNeeded:
        pass
    close(p)
    open_(p, ok=False)
    d = r.dialog("Hasło", 15)
    r.write("zle")
    r.keys("{ENTER}", 0.8)
    d = r.dialog("Hasło", 15)
    assert "nieprawidłowe" in r.text_of(d), r.text_of(d)
    r.write("Tajne1ż")
    r.keys("{ENTER}", 0.8)
    r.find(title(p), kinds=("TabItem",), limit=15)
    close(p)
    open_(p, ok=False)
    r.click("Anuluj", r.dialog("Hasło", 15))
    r.no_dialog()


@scenario
def zaczernianie_i_metadane():
    p = copy("zwykly")
    open_(p)
    r.keys("^f")
    r.write("12345678901")
    r.find("1 z 4", limit=10)
    r.click("Zaznacz wszystkie do zaczernienia")
    r.click("Zaczernij na stałe")
    r.answer("Zaczernij")
    r.no_dialog(30)
    tool("Usuń metadane")
    r.answer("OK")
    d = save(p)
    text = "".join(d.renderer.text(i) for i in range(4))
    d.close()
    assert "12345678901" not in text and "PESEL" in text and b"12345678901" not in p.read_bytes(), text
    close(p)


@scenario
def narzedzia():
    p = copy("skan")
    before = p.stat().st_size
    open_(p)
    tab("Narzędzia")
    tool("Kompresuj")
    d = r.dialog("Kompresja")
    r.click("Zmniejsz", d)
    text = r.answer("OK", limit=60)
    assert "Rozmiar" in text, text
    save(p).close()
    assert p.stat().st_size < before, "plik nie jest mniejszy"
    tool("Strony na obrazy")
    r.click("Zapisz…", r.dialog("Strony na obrazy"))
    r.file_dialog(OUT)
    r.answer("Zamknij", limit=60)
    tool("Wyciągnij tekst")
    assert "nie ma tekstu" in r.answer("OK", limit=30)
    tool("Wyciągnij grafiki")
    r.file_dialog(OUT)
    r.answer("Zamknij", limit=30)
    r.no_dialog()
    assert len(list(OUT.glob("Skan z kserokopiarki - strona *.png"))) == 3 and len(list(OUT.glob("*grafika*"))) == 3, list(OUT.iterdir())
    close(p)


@scenario
def wiele_plikow():
    a, b = copy("zwykly", "Seria 1.pdf"), copy("formularz", "Seria 2.pdf")
    r.click("Wiele plików")
    d = r.dialog("Praca na wielu plikach")
    r.click("Wykonaj", d)
    r.answer("OK")
    for f in (a, b):
        r.click("Dodaj pliki", d)
        r.file_dialog(f)
    r.click("Wybierz folder…", d)
    r.file_dialog(OUT)
    r.click("Wykonaj", d)
    r.click("Zmniejsz", r.dialog("Kompresja"))
    assert "Gotowe: 2" in r.answer("OK", limit=60)
    r.no_dialog()
    for n in ("Seria 1", "Seria 2"):
        Document.open(OUT / f"{n} - mniejszy.pdf").close()


@scenario
def laczenie():
    open_(files["zwykly"])
    r.click("Studnia")
    for k, state in (("zdjecie", "2 pliki, 5 stron"), ("obrocony", "3 pliki, 8 stron")):
        r.click("Dodaj pliki")
        r.file_dialog(files[k])
        r.find(state, kinds=("Text",), limit=15)
    r.click("Przesuń plik wyżej", nr=2)
    r.click("Zapisz jako jeden PDF")
    out = OUT / "Połączone ąę.pdf"
    r.file_dialog(out)
    r.find(out.name, kinds=("TabItem",), limit=20)
    d = Document.open(out)
    n, marks = d.page_count, [b.title for b in content.bookmarks(d.pdf)]
    d.close()
    assert n == 8 and marks == [files[k].stem for k in ("zwykly", "obrocony", "zdjecie")], (n, marks)
    close(out)


@scenario
def dzielenie():
    p = copy("zwykly", "Do podziału.pdf")
    open_(p)
    r.click("Podziel plik")
    r.click("Każda strona osobno", kinds=("Button", "CheckBox", "RadioButton"))
    r.click("Zapisz 4 pliki")
    r.file_dialog(OUT)
    r.answer("Zamknij")
    r.click("Wybrane zakresy", kinds=("Button", "CheckBox", "RadioButton"))
    fill(r.find("Zakresy stron", kinds=("Edit",)), "1, 3-4")
    r.click("Zapisz 2 pliki")
    r.file_dialog(OUT)
    r.answer("Zamknij")
    r.no_dialog()
    assert len(list(OUT.glob("Do podziału - część *.pdf"))) == 6, list(OUT.glob("Do*"))
    r.click("Podgląd stron")
    close(p)


@scenario
def trudne_pliki():
    for k in ("smieci", "pusty"):
        open_(files[k], ok=False)
        assert "Nie udało się otworzyć" in r.answer("OK", limit=20)
        r.no_dialog()
    p = copy("uciety")
    open_(p)
    r.keys("^+s")
    out = OUT / "Odzyskany.pdf"
    r.file_dialog(out)
    wait_for(out.exists, "zapis", 10)
    Document.open(out).close()
    close(out)
    p = copy("tylko_odczyt")
    open_(p)
    tab("Komentarze")
    tool("Rysuj")
    assert "zablokował zmiany" in r.answer("OK")
    close(p)
    p = copy("duzy")
    open_(p)
    for _ in range(12):
        r.keys("{PGDN}", 0.05)
    r.keys("{END}")
    r.keys("^f")
    r.write("Strona 250")
    r.find("1 z 1", limit=20)
    r.keys("{ESC}")
    close(p)


@scenario
def drukowanie():
    p = copy("zwykly")
    open_(p)
    r.keys("^p", 1.5)
    d = wait_for(lambda: r.dialogs()[0], "okno drukowania", 20)
    print("   okno drukowania:", d[1:], flush=True)
    import win32con
    import win32gui
    win32gui.PostMessage(d[0], win32con.WM_CLOSE, 0, 0)
    r.no_dialog()
    close(p)


@scenario
def niecierpliwe_klikanie():
    p = copy("zwykly")
    open_(p)
    for name in ("Studnia", "Edycja", "Komentarze", "Formularz", "Podpis i ochrona", "Narzędzia") * 2:
        m = r.find(name, kinds=("Button", "CheckBox", "RadioButton")).rectangle().mid_point()
        r.click_at(m.x, m.y, double=True)
    tab("Komentarze")
    tool("Rysuj")
    for k in range(6):
        r.drag(r.at(.3 + .05 * k, .4), r.at(.4 + .05 * k, .6), steps=4, hold=0.02)
    r.keys("^z^z^z^z^y^z", 0.8)
    d = save(p)
    got = kinds(d)
    d.close()
    assert got == ["Ink", "Ink"], got
    for _ in range(3):
        r.click_at(*r.at(.5, .5), double=True)
    r.keys("^w", 0.6)
    if r.dialogs():
        r.answer("Nie zapisuj")
    r.no_dialog()


@scenario
def zamykanie_bez_zapisu():
    p, q = copy("zwykly", "Zmieniony.pdf"), copy("jedna", "Bez zmian.pdf")
    open_(q)
    open_(p)
    tab("Studnia")
    tool("Obróć w prawo")
    close_button(p)
    r.answer("Anuluj")
    r.no_dialog()
    close_button(p)
    r.answer("Zapisz")
    r.no_dialog()
    d = Document.open(p)
    assert d.pdf.pages[0].rotation == 90
    d.close()
    r.find("Bez zmian.pdf", kinds=("TabItem",))
    tab("Studnia")
    tool("Obróć w prawo")
    import win32con
    import win32gui
    win32gui.PostMessage(r.hwnd, win32con.WM_CLOSE, 0, 0)
    r.answer("Anuluj")
    r.no_dialog()
    win32gui.PostMessage(r.hwnd, win32con.WM_CLOSE, 0, 0)
    try:
        r.answer("Nie zapisuj")
    except Hang:  # program właśnie się zamknął, o to chodziło
        pass
    code = r.proc.wait(15)
    assert code == 0, f"kod wyjścia {code}"
    r.start()
    r.find("Bez zmian.pdf", kinds=("Button",))  # ostatnie pliki


@scenario
def kolejnosc_w_siatce_i_na_liscie():
    p = copy("zwykly")
    open_(p)
    tab("Studnia")
    grid = r.find("Siatka stron")
    one, two = (r.find(k, grid, kinds=("ListItem",)).rectangle() for k in "12")
    r.drag((one.mid_point().x, one.mid_point().y), (two.right - 25, two.mid_point().y), steps=25, hold=0.3)
    d = save(p)
    got = [d.renderer.text(i)[:8] for i in range(4)]
    d.close()
    assert got == ["Strona 2", "Strona 1", "Strona 3", "Strona 4"], got
    r.click("Dodaj pliki")
    r.file_dialog(files["jedna"])
    r.find("2 pliki, 5 stron", kinds=("Text",), limit=15)
    r.click("Przesuń plik niżej", nr=0)
    r.keys("^s")
    out = OUT / "Odwrotnie.pdf"
    r.file_dialog(out)
    r.find(out.name, kinds=("TabItem",), limit=20)
    d = Document.open(out)
    marks = [b.title for b in content.bookmarks(d.pdf)]
    d.close()
    assert marks == [files["jedna"].stem, p.stem], marks
    close(out)


@scenario
def studnia_od_poczatku_do_konca():
    """Kolejne pliki, wycięcie, tekst na stronie, wydzielenie zaznaczonych, zapis całości, praca dalej."""
    a, b, c = copy("zwykly", "Umowa.pdf"), copy("jedna", "Aneks.pdf"), copy("formularz", "Wniosek.pdf")
    before = [p.read_bytes() for p in (a, b, c)]
    open_(a)
    r.click("Studnia")
    for p, state in ((b, "2 pliki, 5 stron"), (c, "3 pliki, 7 stron")):
        r.click("Dodaj pliki")
        r.file_dialog(p)
        r.find(state, kinds=("Text",), limit=15)
    grid = lambda: r.find("Siatka stron")
    r.click("Zaznacz strony: Umowa")
    r.keys("^{HOME}", 0.4)
    r.click("2", grid(), kinds=("ListItem",))
    r.keys("{DEL}", 0.6)
    r.find("3 pliki, 6 stron", kinds=("Text",))
    r.click("Zaznacz strony: Aneks")
    r.click("Wydziel zaznaczone (1)")
    part = OUT / "Sam aneks.pdf"
    r.file_dialog(part)
    r.answer("OK")
    r.click("Zaznacz strony: Umowa")
    r.click("Podgląd stron")
    tab("Edycja")
    tool("Tekst")
    r.click_at(*r.at(.4, .5))
    r.write("Dopisane w studni")
    r.click("Studnia")
    r.click("Zapisz jako jeden PDF")
    out = OUT / "Całość.pdf"
    r.file_dialog(out)
    r.find(out.name, kinds=("TabItem",), limit=20)
    r.keys("^z", 0.6)  # po zapisie można pracować dalej
    r.keys("^y", 0.6)
    save_again = r.find("Zapisz jako jeden PDF")
    if save_again.is_enabled():
        r.click("Zapisz jako jeden PDF")
    r.no_dialog()
    d = Document.open(out)
    marks = [x.title for x in content.bookmarks(d.pdf) if x.title in ("Umowa", "Aneks", "Wniosek")]
    texts = [x.text for n in range(d.page_count) for x in annots.list_annots(d.pdf, n) if x.kind == "FreeText"]
    fields = [f.name for n in range(d.page_count) for f in forms.list_fields(d.pdf, n)]
    left = [k for p in d.pdf.pages for k in p.obj.keys() if "Kombajn" in k]
    n = d.page_count
    d.close()
    assert n == 6 and marks == ["Umowa", "Aneks", "Wniosek"] and texts == ["Dopisane w studni"] and fields and not left, (n, marks, texts, fields, left)
    d = Document.open(part)
    assert d.page_count == 1
    d.close()
    assert before == [p.read_bytes() for p in (a, b, c)], "zmieniony plik źródłowy"
    close(out)


@scenario
def nozyczki():
    p = copy("zwykly", "Nożyczki.pdf")
    open_(p)
    r.click("Podziel plik")
    b = r.find("Strony dokumentu. Strzałki wybierają miejsce, spacja dodaje lub usuwa cięcie.").rectangle()
    r.click_at(b.left + 18 + 124 + 5 + 16, b.top + 18 + 97)  # między stroną 1 i 2
    r.click("Zapisz 2 pliki")
    r.file_dialog(OUT)
    r.answer("Zamknij")
    n = [len(pikepdf.open(f).pages) for f in sorted(OUT.glob("Nożyczki - część *.pdf"))]
    assert n == [1, 3], n
    r.click("Podgląd stron")
    close(p)


@scenario
def pola_formularza_i_tekst():
    p = copy("zwykly")
    open_(p)
    tab("Formularz")
    tool("Pole wyboru")
    r.click_at(*r.at(.3, .5))
    r.click("Dodaj", r.dialog("Pole wyboru"))
    r.no_dialog()
    tool("Lista")
    r.drag(r.at(.3, .6), r.at(.6, .65))
    d = r.dialog("Lista")
    r.click("Dodaj", d)
    r.answer("OK")
    m = field(d, "Odpowiedzi").rectangle().mid_point()
    r.click_at(m.x, m.y)
    r.write("Łódź")
    send_keys("{ENTER}")
    r.write("Kraków")
    r.click("Dodaj", d)
    r.no_dialog()
    d = save(p)
    got = [f.kind for f in forms.list_fields(d.pdf, 0)]
    d.close()
    assert got == ["check", "choice"], got
    tab("Narzędzia")
    tool("Wyciągnij tekst")
    out = OUT / "Tekst.txt"
    r.file_dialog(out)
    wait_for(out.exists, "plik tekstowy")
    assert "zażółć gęślą jaźń" in out.read_text(encoding="utf-8-sig")
    close(p)


@scenario
def plik_zajety_przez_inny_program():
    p = copy("zwykly")
    open_(p)
    tab("Studnia")
    tool("Obróć w prawo")
    with open(p, "rb"):  # tak trzyma plik np. Acrobat
        r.keys("^s", 0.6)
        assert "Nie można zapisać" in r.answer("OK")
        out = OUT / "Zapisany obok.pdf"
        r.keys("^+s")
        r.file_dialog(out)
        wait_for(out.exists, "zapis obok")
    r.no_dialog()
    d = Document.open(out)
    assert d.pdf.pages[0].rotation == 90
    d.close()
    d = Document.open(p)
    assert d.pdf.pages[0].rotation == 0
    d.close()
    assert not list(p.parent.glob(".kombajn-*"))
    close(out)


@scenario
def wyszukiwarka_ostatnie_i_przewijanie():
    import pywinauto.mouse as m
    p = copy("zwykly", "Ostatnio otwarty.pdf")
    open_(p)
    x, y = r.at(.5, .5)
    m.scroll(coords=(x, y), wheel_dist=-20)
    time.sleep(0.5)
    r.alive()
    send_keys("{VK_CONTROL down}")
    m.scroll(coords=(x, y), wheel_dist=3)
    send_keys("{VK_CONTROL up}")
    time.sleep(0.5)
    r.keys("^k")
    r.write("wodny")
    time.sleep(0.6)
    r.keys("{DOWN}{ENTER}", 0.6)
    r.click("Anuluj", r.dialog("Znak wodny"))
    r.no_dialog()
    close(p)
    r.click(p.name, kinds=("Button",))
    r.find(p.name, kinds=("TabItem",), limit=15)
    close(p)


@scenario
def wydruk_do_pdf():
    import win32con
    import win32gui
    import win32print
    try:
        print("   drukarka:", win32print.GetDefaultPrinter(), flush=True)
    except Exception:
        print("   POMINIĘTO: na tym komputerze nie ma drukarki", flush=True)
        return
    p = copy("zwykly")
    open_(p)
    r.keys("^p", 1.5)
    h = wait_for(lambda: r.dialogs()[0], "okno drukowania", 20)[0]
    win32gui.PostMessage(win32gui.GetDlgItem(h, 1), win32con.BM_CLICK, 0, 0)
    out = Path(r"C:\wydruk.pdf")  # port wirtualnej drukarki
    wait_for(lambda: out.exists() and out.stat().st_size > 5000, "wydruk", 40)
    r.no_dialog(30)
    d = Document.open(out)
    n, dark = d.page_count, d.renderer.bitmap(0, 1)[:, :, 0].min()
    d.close()
    assert n == 4 and dark < 120, (n, dark)
    close(p)


@scenario
def otwieranie_z_systemu():
    """Dwuklik w plik PDF uruchamia program z jego ścieżką."""
    global r
    p = copy("zwykly", "Z pulpitu – ŁÓDŹ.pdf")
    first, r = r, Robot([*r.command, str(p)])
    try:
        r.find(p.name, kinds=("TabItem",), limit=20)
    finally:
        r.kill()
        r = first


def main():
    global r
    exe = Path(sys.argv[1])
    command = [str(exe)] if exe.suffix == ".exe" else [sys.executable, str(exe)]
    only = sys.argv[2:] or os.environ.get("TYLKO", "").split()
    r = Robot(command)
    results = []
    for fn in SCENARIOS:
        if only and fn.__name__ not in only:
            continue
        t = time.time()
        try:
            fn()
            left = [d[1] for d in r.dialogs()]
            assert not left, f"zostały otwarte okna: {left}"
            results.append((fn.__name__, "OK", ""))
        except BaseException as e:
            kind = "ZAWIESZENIE" if isinstance(e, Hang) else "BŁĄD"
            print("".join(traceback.format_exc().splitlines(True)[-9:]), flush=True)
            try:
                print(r.dump(), flush=True)
            except Exception as x:
                print("brak opisu ekranu:", x)
            results.append((fn.__name__, kind, str(e)[:200]))
            r.kill()  # następny scenariusz zaczyna od czystego programu
            r.start()
        print(f"{results[-1][1]:12} {fn.__name__} ({time.time() - t:.0f} s)", flush=True)
    r.kill()
    print("\n== WYNIKI ROBOTA")
    for name, state, why in results:
        print(f"{state:12} {name} {why}")
    bad = [x for x in results if x[1] != "OK"]
    print(f"Udane: {len(results) - len(bad)} z {len(results)}")
    sys.exit(bool(bad))


main()
