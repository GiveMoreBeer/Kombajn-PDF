"""Obsługa programu z zewnątrz, prawdziwą myszą i klawiaturą Windows (UI Automation)."""
from __future__ import annotations

import ctypes
import subprocess
import time

import win32con
import win32gui
import win32process
from pywinauto import Desktop, mouse
from pywinauto.application import Application
from pywinauto.keyboard import send_keys

user32 = ctypes.windll.user32


class Hang(Exception):
    pass


def wait_for(fn, what, limit=12.0):
    end = time.time() + limit
    last = None
    while time.time() < end:
        try:
            got = fn()
            if got:
                return got
        except Hang:
            raise
        except Exception as e:
            last = e
        time.sleep(0.15)
    raise AssertionError(f"nie doczekano się: {what} ({type(last).__name__ if last else 'brak'}: {last})")


class Robot:
    def __init__(self, command: list[str]):
        self.command = command
        self.start()

    def start(self):
        self.proc = subprocess.Popen(self.command)
        self.hwnd = wait_for(lambda: next((h for h, t, c in self.windows() if t == "Kombajn PDF" and self.big(h)), None), "okno programu", 60)
        self.main = Desktop(backend="uia").window(handle=self.hwnd)
        win32gui.MoveWindow(self.hwnd, 0, 0, 1050, 725, True)
        self.front()
        time.sleep(0.5)

    @staticmethod
    def big(h):
        x0, y0, x1, y1 = win32gui.GetWindowRect(h)
        return x1 - x0 > 700

    def pids(self):
        import psutil
        try:
            p = psutil.Process(self.proc.pid)
            return {p.pid, *(c.pid for c in p.children(recursive=True))}
        except psutil.Error:
            return set()

    def windows(self):
        """Widoczne okna programu: (uchwyt, tytuł, klasa)."""
        out, pids = [], self.pids()

        def each(h, _):
            if win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] in pids:
                out.append((h, win32gui.GetWindowText(h), win32gui.GetClassName(h)))
        win32gui.EnumWindows(each, None)
        return out

    def alive(self, limit=8):
        if self.proc.poll() is not None:
            raise Hang(f"program zakończył działanie, kod {self.proc.returncode}")
        res = ctypes.c_ulong()
        t = time.time()
        if not user32.SendMessageTimeoutW(self.hwnd, 0, 0, 0, 0x0, int(limit * 1000), ctypes.byref(res)):
            raise Hang(f"program nie odpowiada od {limit} s")
        return time.time() - t

    def front(self):
        try:
            win32gui.SetForegroundWindow(self.hwnd)
        except Exception:
            send_keys("%")
            try:
                win32gui.SetForegroundWindow(self.hwnd)
            except Exception:
                pass

    # --- okna ------------------------------------------------------------
    def dialogs(self):
        return [(h, t, c) for h, t, c in self.windows() if h != self.hwnd and (t or c == "#32770") and "ToolTip" not in c
                and win32gui.GetWindowRect(h)[2] - win32gui.GetWindowRect(h)[0] > 60]

    def dialog(self, title=None, limit=12):
        h = wait_for(lambda: next((h for h, t, c in self.dialogs() if title is None or t == title), None), f"okno „{title}”", limit)
        return Desktop(backend="uia").window(handle=h)

    def no_dialog(self, limit=10):
        self.alive()
        wait_for(lambda: not self.dialogs(), f"zamknięcie okien {[d[1] for d in self.dialogs()]}", limit)

    def text_of(self, dlg):
        return " | ".join(x.window_text() for x in dlg.descendants(control_type="Text"))

    # --- elementy -----------------------------------------------------------
    def find(self, name, root=None, kinds=("Button", "CheckBox", "RadioButton", "TabItem", "ListItem", "MenuItem", "Edit", "List", "Custom", "Pane", "Group", "Spinner", "ComboBox", "Text", "Slider", "Document"), limit=8, nr=0):
        root = root or self.main

        def look():
            got = [x for n in (name, " " + name) for x in root.descendants(title=n) if x.element_info.control_type in kinds and x.is_visible() and x.rectangle().width() > 2]
            return got[nr] if len(got) > nr else None
        return wait_for(look, f"element „{name}”", limit)

    def click(self, name, root=None, **kw):
        x = self.find(name, root, **kw)
        wait_for(x.is_enabled, f"aktywny „{name}”", 5)
        r = x.rectangle()
        self.click_at(r.mid_point().x, r.mid_point().y)
        self.alive()
        return x

    def click_at(self, x, y, double=False, button="left"):
        mouse.move(coords=(x, y))
        time.sleep(0.06)
        (mouse.double_click if double else mouse.click)(button=button, coords=(x, y))
        time.sleep(0.25)

    def drag(self, a, b, key=None, steps=14, hold=0.15):
        if key:
            send_keys("{%s down}" % key)
        mouse.move(coords=a)
        time.sleep(0.1)
        mouse.press(coords=a)
        time.sleep(hold)
        for k in range(1, steps + 1):
            mouse.move(coords=(a[0] + (b[0] - a[0]) * k // steps, a[1] + (b[1] - a[1]) * k // steps))
            time.sleep(0.03)
        time.sleep(hold)
        mouse.release(coords=b)
        if key:
            send_keys("{%s up}" % key)
        time.sleep(0.35)

    def keys(self, k, pause=0.25):
        send_keys(k, pause=0.02, with_spaces=True)
        time.sleep(pause)
        self.alive()

    def write(self, text):
        """Pisze także polskie litery."""
        send_keys("".join("{%s}" % c if c in "{}()+^%~" else c for c in text), pause=0.02, with_spaces=True)
        time.sleep(0.2)

    def view(self):
        return self.find("Podgląd dokumentu").rectangle()

    def at(self, fx, fy):
        r = self.view()
        return r.left + int(r.width() * fx), r.top + int(r.height() * fy)

    # --- systemowe okna plików ---------------------------------------------------
    def file_dialog(self, path=None):
        """Wpisuje ścieżkę w systemowym oknie wyboru pliku lub folderu. None: Anuluj."""
        h = wait_for(lambda: next((h for h, t, c in self.dialogs() if c == "#32770"), None), "systemowe okno pliku", 15)
        time.sleep(0.6)
        d = Application(backend="win32").connect(handle=h).window(handle=h)
        if path is None:
            win32gui.PostMessage(h, win32con.WM_COMMAND, 2, 0)
        else:
            edits = [e for e in d.descendants(class_name="Edit") if e.is_visible()]
            edit = next((e for e in edits if e.control_id() in (1148, 1001, 1152)), None) or edits[-1]
            edit.set_edit_text(str(path))
            time.sleep(0.2)
            ok = win32gui.GetDlgItem(h, 1)
            win32gui.PostMessage(ok, win32con.BM_CLICK, 0, 0)
        wait_for(lambda: not win32gui.IsWindow(h) or not win32gui.IsWindowVisible(h), "zamknięcie okna pliku", 12)
        time.sleep(0.4)
        self.alive(20)

    def answer(self, button, title="Kombajn PDF", limit=15):
        def look():  # okno „Pracuję…” ma ten sam tytuł, więc szukamy tego z przyciskiem
            for h, t, _ in self.dialogs():
                if t == title:
                    d = Desktop(backend="uia").window(handle=h)
                    if d.descendants(title=button, control_type="Button"):
                        return d, self.text_of(d)
        d, text = wait_for(look, f"komunikat z przyciskiem „{button}”", limit)
        self.click(button, d)
        return text

    def dump(self):
        """Opis tego, co widać na ekranie, do dziennika."""
        lines = [f"okna: {[(t, c) for _, t, c in self.windows()]}"]
        for h, t, c in self.dialogs()[:3]:
            try:
                d = Desktop(backend="uia").window(handle=h)
                lines.append(f"  „{t}”: " + "; ".join(f"{x.element_info.control_type}:{x.window_text()[:60]}" for x in d.descendants()[:40]))
            except Exception as e:
                lines.append(f"  „{t}”: {e}")
        return "\n".join(lines)

    def recover(self):
        """Zamyka wszystko, co zostało po nieudanym scenariuszu."""
        try:
            self.alive(4)
            for _ in range(6):
                if not self.dialogs():
                    break
                h, t, c = self.dialogs()[-1]
                win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)
                time.sleep(0.5)
            if not self.dialogs():
                return
        except Hang:
            pass
        self.kill()
        self.start()

    def kill(self):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True)
        self.proc.wait(10)
