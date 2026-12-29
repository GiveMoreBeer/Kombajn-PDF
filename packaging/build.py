"""Buduje program dla bieżącego systemu: python packaging/build.py [--onefile]"""
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
WORK, DIST = ROOT / "build", ROOT / "dist"


def make_icon() -> Path:
    from PySide6.QtGui import QGuiApplication
    from kombajn.ui import theme
    app = QGuiApplication.instance() or QGuiApplication([])
    WORK.mkdir(exist_ok=True)
    path = WORK / "kombajn.png"
    theme.app_icon().pixmap(256, 256).toImage().save(str(path))
    from PIL import Image
    ico = WORK / "kombajn.ico"
    Image.open(path).save(ico, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    del app
    return ico


def licences(target: Path) -> None:
    """Zbiera teksty licencji wszystkich zainstalowanych pakietów."""
    skip = {"pip", "pytest", "pytest-xdist", "execnet", "iniconfig", "pluggy", "setuptools"}
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name.lower() in skip:
            continue
        out = target / f"{name}-{dist.version}"
        out.mkdir(parents=True, exist_ok=True)
        meta = dist.metadata
        (out / "INFO.txt").write_text(
            f"{name} {dist.version}\n{meta.get('Home-page') or ''}\n" + "\n".join(meta.get_all("Project-URL") or []) +
            f"\nLicencja: {meta.get('License-Expression') or meta.get('License') or ''}\n", encoding="utf-8")
        for f in dist.files or []:
            if any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")) or "licenses" in f.parts:
                src = Path(dist.locate_file(f))
                if src.is_file() and src.suffix not in (".py", ".pyc"):
                    shutil.copy(src, out / "_".join(f.parts[-2:]))
    shutil.copy(ROOT / "kombajn/fonts/LICENSE-Liberation.txt", target)
    for extra in (ROOT / "packaging/licencje").glob("*"):
        shutil.copy(extra, target)


def main() -> None:
    ico = make_icon()
    single = "--onefile" in sys.argv
    sep = ";" if sys.platform == "win32" else ":"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--paths", str(ROOT), "--noconfirm", "--clean", "--windowed",
        "--onefile" if single else "--onedir", "--name", "KombajnPDF-jeden-plik" if single else "KombajnPDF",
        "--icon", str(ico), "--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK),
        "--add-data", f"{ROOT / 'kombajn/fonts'}{sep}kombajn/fonts",
        "--collect-all", "pypdfium2_raw", "--collect-data", "pypdfium2", "--collect-submodules", "pyhanko",
        "--collect-data", "pyhanko", "--copy-metadata", "pikepdf", "--collect-data", "tzdata",
        "--exclude-module", "tkinter", "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtQuick",
        "--exclude-module", "PySide6.QtNetwork",
        str(ROOT / "packaging/start.py")], check=True, cwd=ROOT)
    if not single:
        licences(DIST / "KombajnPDF" / "licencje")


if __name__ == "__main__":
    main()
