"""Atrof-muhit: kompyuter qulflanganmi, qo'ng'iroq ketyaptimi, o'yin ochiqmi, faol oyna.

Eslatma (2026-11-14): Windows'ning "kamerani kim ishlatyapti" reyestri
(CapabilityAccessManager\\ConsentStore\\webcam) bu kompyuterda (build 26300)
hech narsa yozmayapti, hatto Windows Camera uchun ham. Shuning uchun
qo'ng'iroqlar jarayon va oyna nomlari bo'yicha aniqlanadi (config.json).
Reyestr tekshiruvi ham qoldirildi: Windows yangilansa o'zi ishlab ketadi.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
import winreg
from ctypes import wintypes
from dataclasses import dataclass, field

import psutil

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

BROWSERS = {"brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
PLAYERS = {"vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "mpv.exe",
           "kmplayer64x.exe", "video.ui.exe", "microsoft.media.player.exe", "netflix.exe"}


# ----------------------------------------------------------------- qulflash
def is_locked() -> bool:
    """Win+L yoki ekran qulfi: kirish stoli 'Default' emas bo'lsa qulflangan."""
    h = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    try:
        buf = ctypes.create_unicode_buffer(64)
        user32.GetUserObjectInformationW(h, 2, buf, ctypes.sizeof(buf), None)  # UOI_NAME
        return buf.value.lower() != "default"
    finally:
        user32.CloseDesktop(h)


# ----------------------------------------------------------------- oynalar
def _pid_of(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _exe(pid: int) -> str:
    try:
        return psutil.Process(pid).name()
    except (psutil.Error, ValueError):
        return ""


def foreground() -> tuple[str, str]:
    """(dastur.exe, oyna sarlavhasi) hozir oldinda turgan oyna uchun."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    return _exe(_pid_of(hwnd)), _title(hwnd)


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT),
                ("dwFlags", wintypes.DWORD)]


def fullscreen_video() -> str:
    """Oldindagi oyna brauzer yoki pleer va butun monitorni egallagan bo'lsa: kino."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    exe = _exe(_pid_of(hwnd))
    if exe.lower() not in BROWSERS | PLAYERS:
        return ""
    r = _RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    mon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    if not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return ""
    m = mi.rcMonitor
    full = r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    return exe if full else ""


def visible_windows() -> list[tuple[str, str]]:
    """Barcha ko'rinadigan oynalar: (dastur.exe, sarlavha)."""
    out: list[tuple[int, str]] = []
    cb_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            t = _title(hwnd)
            if t:
                out.append((_pid_of(hwnd), t))
        return True

    user32.EnumWindows(cb_t(cb), 0)
    names: dict[int, str] = {}
    return [(names.setdefault(pid, _exe(pid)), t) for pid, t in out]


# ----------------------------------------------------------------- qo'ng'iroqlar
WEBCAM_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"


def registry_camera_users() -> list[str]:
    """Reyestr bo'yicha hozir kamerani ishlatayotganlar (LastUsedTimeStop == 0)."""
    users = []
    me = os.path.dirname(os.path.abspath(sys.executable)).lower().replace("\\", "#")

    def scan(path: str):
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            return
        i = 0
        while True:
            try:
                name = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            if name == "NonPackaged":
                continue
            try:
                kk = winreg.OpenKey(k, name)
                start = winreg.QueryValueEx(kk, "LastUsedTimeStart")[0]
                stop = winreg.QueryValueEx(kk, "LastUsedTimeStop")[0]
            except OSError:
                continue
            if start and not stop and me not in name.lower():
                users.append(name)

    scan(WEBCAM_KEY)
    scan(WEBCAM_KEY + r"\NonPackaged")
    return users


@dataclass
class CallRules:
    processes: list[str] = field(default_factory=lambda: ["CptHost.exe"])  # Zoom uchrashuvi
    titles: list[str] = field(default_factory=lambda: [
        "Zoom Meeting", "Zoom Workplace - Meeting", "Meet - ", "Meet – ",
        "Google Meet", "| Microsoft Teams", "Teams Meeting",
    ])


def in_call(rules: CallRules, procs: set[str], windows: list[tuple[str, str]]) -> str:
    """Qo'ng'iroq ketyotgan bo'lsa, sababini qaytaradi, aks holda ''."""
    low = {p.lower() for p in procs}
    for p in rules.processes:
        if p.lower() in low:
            return p
    for exe, title in windows:
        for t in rules.titles:
            if t.lower() in title.lower():
                return f"{exe}: {title[:40]}"
    users = registry_camera_users()
    return users[0] if users else ""


# ----------------------------------------------------------------- o'yinlar
def running_game(extra: list[str] | None = None) -> str:
    """Steam o'yini (steamapps\\common ichidagi exe) yoki ro'yxatdagi o'yin ochiqmi."""
    extra_low = {e.lower() for e in (extra or [])}
    for p in psutil.process_iter(["name", "exe"]):
        exe = (p.info.get("exe") or "").lower()
        name = (p.info.get("name") or "")
        if "\\steamapps\\common\\" in exe or name.lower() in extra_low:
            return name
    return ""


# ----------------------------------------------------------------- birlashgan holat
@dataclass
class Env:
    locked: bool = False
    call: str = ""     # sabab yoki ''
    game: str = ""     # o'yin nomi yoki ''
    movie: str = ""    # to'liq ekrandagi brauzer/pleer yoki ''


class Guard:
    """Har chaqiruvda qulfni tekshiradi; qo'ng'iroq va o'yinni har 5 s da (og'irroq)."""

    def __init__(self, rules: CallRules, games: list[str] | None = None, every: float = 5.0):
        self.rules = rules
        self.games = games or []
        self.every = every
        self._next = 0.0
        self.env = Env()

    def check(self) -> Env:
        self.env.locked = is_locked()
        self.env.movie = "" if self.env.locked else fullscreen_video()
        now = time.monotonic()
        if now >= self._next and not self.env.locked:
            self._next = now + self.every
            procs = {p.info["name"] or "" for p in psutil.process_iter(["name"])}
            self.env.call = in_call(self.rules, procs, visible_windows())
            self.env.game = running_game(self.games)
        return self.env


if __name__ == "__main__":
    print("qulf:", is_locked())
    print("oldinda:", foreground())
    g = Guard(CallRules())
    print(g.check())
