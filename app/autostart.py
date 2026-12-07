"""Windows bilan avtomatik yonish: "Ishga tushirish" (Startup) papkasidagi yorliq.

Reyestrga emas, oddiy yorliqqa yoziladi: Botir aka uni Explorer'da ko'ra oladi va
xohlasa o'zi o'chira oladi (Win+R -> shell:startup).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "Time work.lnk"
ICON = ROOT / "app" / "icon.ico"


def ensure_icon() -> Path:
    """Yorliq belgisi: trayadagi dumaloq belgining "TW" nusxasi (bir marta yasaladi)."""
    if not ICON.exists():
        from .tray import make_icon
        make_icon("TW", "#7ee8b5").pixmap(64, 64).save(str(ICON), "ICO")
    return ICON


def startup_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def link_path(folder: Path | None = None) -> Path:
    return (folder or startup_dir()) / NAME


def is_enabled(folder: Path | None = None) -> bool:
    return link_path(folder).exists()


def enable(folder: Path | None = None) -> Path:
    import win32com.client  # pywin32
    target = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    lnk = link_path(folder)
    lnk.parent.mkdir(parents=True, exist_ok=True)
    sh = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(lnk))
    sh.TargetPath = str(target)
    sh.Arguments = "-m app.main"
    sh.WorkingDirectory = str(ROOT)
    sh.Description = "Time work: o'tirish va diqqat taymeri"
    icon = ICON
    if icon.exists():
        sh.IconLocation = str(icon)
    sh.Save()
    return lnk


def disable(folder: Path | None = None) -> None:
    try:
        link_path(folder).unlink()
    except FileNotFoundError:
        pass
