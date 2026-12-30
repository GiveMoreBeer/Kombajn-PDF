"""Otwarty dokument: stan, cofanie, zapis."""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

import pikepdf

from . import forms, well
from .render import Renderer

UNDO_STEPS = 30
UNDO_BYTES = 600 * 1024 * 1024


class PasswordNeeded(Exception):
    pass


class Restricted(Exception):
    pass


def open_source(path, password: str = "") -> pikepdf.Pdf:
    """Otwiera cudzy plik do odczytu (np. do łączenia)."""
    try:
        pdf = pikepdf.open(path, password=password)
    except pikepdf.PasswordError:
        raise PasswordNeeded from None
    if pdf.is_encrypted and not pdf.owner_password_matched and not (
            pdf.allow.modify_other and pdf.allow.extract):
        pdf.close()
        raise Restricted("Autor pliku zablokował kopiowanie stron. Potrzebne jest hasło właściciela.")
    return pdf


class Document:
    def __init__(self, data: bytes, path: Path | None = None, password: str = ""):
        self.path = Path(path) if path else None
        self.password_user = self.password_owner = ""
        self.encrypted = False
        self.permissions = pikepdf.Permissions()
        self.readonly = False
        self.busy = False  # trwa zmiana, być może w innym wątku
        self.can_print = self.can_copy = True
        try:
            pdf = pikepdf.open(io.BytesIO(data), password=password)
        except pikepdf.PasswordError:
            raise PasswordNeeded from None
        if not len(pdf.pages):
            raise ValueError("Plik nie zawiera żadnych stron.")
        self.source = data
        self.signed = forms.has_signature(pdf)
        if pdf.is_encrypted:
            self._read_security(pdf, data, password)
        # plik ucięty, np. przy pobieraniu: bez /Size zapisany wynik nie dałby się otworzyć
        self.repaired = "/Size" not in pdf.trailer
        if self.repaired:
            pdf.trailer.Size = len(pdf.objects) + 1
        self.data = self._snapshot(pdf)
        self._pdf = pdf
        self._owners: tuple = (None, [])
        self._undo: list[tuple[str, bytes]] = []
        self._redo: list[tuple[str, bytes]] = []
        self._saved: bytes | None = self.data
        self.renderer = Renderer(self.data)
        # studnia: nazwy dołożonych plików i ich ścieżki, których zapis całości nie może nadpisać
        self.names: dict[int, str] = {}
        self.inputs: set[str] = set()
        self.file_bookmarks = True

    @classmethod
    def open(cls, path, password: str = "") -> "Document":
        return cls(Path(path).read_bytes(), path, password)

    def _read_security(self, pdf, data, password) -> None:
        self.encrypted = True
        self.permissions = pdf.allow
        owner = pdf.owner_password_matched
        opens_freely = not password
        if password:
            try:
                pikepdf.open(io.BytesIO(data)).close()
                opens_freely = True
            except pikepdf.PasswordError:
                pass
        self.password_user = "" if opens_freely else password
        self.password_owner = password
        if not owner:
            allow = pdf.allow
            self.readonly = not (allow.modify_other and allow.modify_annotation and allow.modify_form)
            self.can_print = allow.print_lowres or allow.print_highres
            self.can_copy = allow.extract

    @staticmethod
    def _snapshot(pdf) -> bytes:
        buf = io.BytesIO()
        pdf.save(buf, compress_streams=False, stream_decode_level=pikepdf.StreamDecodeLevel.none,
                 object_stream_mode=pikepdf.ObjectStreamMode.preserve, encryption=False)
        return buf.getvalue()

    # --- edycja ---------------------------------------------------------
    @property
    def pdf(self) -> pikepdf.Pdf:
        return self._pdf

    @property
    def page_count(self) -> int:
        return len(self._pdf.pages)

    @property
    def modified(self) -> bool:
        return self.data is not self._saved

    def edit(self, label: str, fn):
        """Wykonuje fn(pdf). Przy błędzie dokument wraca do poprzedniego stanu."""
        if self.readonly:
            raise Restricted("Autor pliku zablokował zmiany. Otwórz go ponownie z hasłem właściciela.")
        self.busy = True
        try:
            return self._edit(label, fn)
        finally:
            self.busy = False

    def _edit(self, label: str, fn):
        try:
            result = fn(self._pdf)
            data = self._snapshot(self._pdf)
            renderer = Renderer(data)
        except BaseException:
            self._pdf = pikepdf.open(io.BytesIO(self.data))
            raise
        self._undo.append((label, self.data))
        self._redo.clear()
        while len(self._undo) > UNDO_STEPS or (
                len(self._undo) > 1 and sum(len(d) for _, d in self._undo) > UNDO_BYTES):
            self._undo.pop(0)
        self._swap(data, renderer)
        return result

    # --- studnia --------------------------------------------------------
    def add_files(self, sources: list[tuple[Path, pikepdf.Pdf]], at: int, base_name: str) -> int:
        """Dokłada strony plików przed stroną `at`, jako jedną operację do cofnięcia."""
        first = max(self.names, default=well.BASE) + 1
        new = {first + i: path for i, (path, _) in enumerate(sources)}
        count = self.edit("Dodanie plików", lambda p: well.add(p, list(zip(new, (s for _, s in sources))), at))
        self.names.setdefault(well.BASE, Path(base_name).stem)
        self.names.update({n: Path(p).stem for n, p in new.items()})
        self.inputs |= {_key(p) for p in new.values()} | ({_key(self.path)} if self.path else set())
        return count

    @property
    def owners(self) -> list[int | None]:
        if self._owners[0] is not self.data:
            self._owners = (self.data, well.owners(self._pdf))
        return self._owners[1]

    @property
    def foreign(self) -> bool:
        """Czy są tu strony z innego pliku niż ten, od którego zaczęto."""
        return any(o not in (None, well.BASE) for o in self.owners)

    @property
    def needs_name(self) -> bool:
        """Pliki źródłowe mają pozostać bez zmian, więc całość dostaje nową nazwę."""
        return self.path is None or self.foreign and _key(self.path) in self.inputs

    def _swap(self, data: bytes, renderer: Renderer | None = None) -> None:
        old = self.renderer
        self.data = data
        # świeże otwarcie: numery obiektów zgadzają się z zapisaną migawką
        self._pdf = pikepdf.open(io.BytesIO(data))
        self.renderer = renderer or Renderer(data)
        old.close()

    @property
    def undo_label(self) -> str | None:
        return self._undo[-1][0] if self._undo else None

    @property
    def redo_label(self) -> str | None:
        return self._redo[-1][0] if self._redo else None

    def undo(self) -> None:
        if self._undo:
            label, data = self._undo.pop()
            self._redo.append((label, self.data))
            self._swap(data)

    def redo(self) -> None:
        if self._redo:
            label, data = self._redo.pop()
            self._undo.append((label, self.data))
            self._swap(data)

    # --- zapis ----------------------------------------------------------
    def set_password(self, user: str, owner: str = "") -> None:
        """Puste `user` i `owner` zdejmują zabezpieczenie."""
        if self.readonly:
            raise Restricted("Zmiana zabezpieczeń wymaga hasła właściciela.")
        self.encrypted = bool(user or owner)
        self.password_user, self.password_owner = user, owner or user
        self.permissions = pikepdf.Permissions(
            accessibility=True, extract=True, modify_annotation=True, modify_assembly=True, modify_form=True,
            modify_other=True, print_lowres=True, print_highres=True)
        self._saved = None

    def to_bytes(self) -> bytes:
        if self.readonly:
            return self.source
        enc = False
        if self.encrypted and (self.password_user or self.password_owner):
            enc = pikepdf.Encryption(user=self.password_user, owner=self.password_owner,
                                     R=6, allow=self.permissions)
        buf = io.BytesIO()
        with pikepdf.open(io.BytesIO(self.data)) as pdf:
            if self.foreign and self.file_bookmarks:
                well.file_bookmarks(pdf, self.names)
            well.clean(pdf)
            pdf.save(buf, compress_streams=True, encryption=enc,
                     object_stream_mode=pikepdf.ObjectStreamMode.generate)
        return buf.getvalue()

    def save(self, path=None) -> Path:
        target = Path(path or self.path)
        data = self.to_bytes()
        with pikepdf.open(io.BytesIO(data), password=self.password_owner if self.encrypted else "") as check:
            if len(check.pages) != self.page_count:  # nigdy nie zastępujemy dobrego pliku zepsutym
                raise ValueError("Wynik zapisu jest niepełny.")
        write_atomic(target, data)
        self.path, self._saved = target, self.data
        self.inputs.discard(_key(target))
        return target

    def close(self) -> None:
        self.renderer.close()
        self._pdf.close()


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(path))


def write_atomic(target: Path, data: bytes) -> None:
    """Zapis przez plik tymczasowy: przerwany zapis nie niszczy oryginału."""
    target = Path(target)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".kombajn-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if os.name == "posix" and target.exists():
            os.chmod(tmp, target.stat().st_mode & 0o777)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_pdf(pdf: pikepdf.Pdf, path) -> None:
    buf = io.BytesIO()
    well.clean(pdf)
    pdf.save(buf, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    write_atomic(Path(path), buf.getvalue())
