"""Faol oyna -> dastur/sayt nomi -> bo'lim. Ish vaqtida har soniya yig'iladi."""
from __future__ import annotations

from collections import defaultdict

from .camguard import BROWSERS

PRETTY = {
    "claude.exe": "Claude", "chatgpt.exe": "ChatGPT", "codex.exe": "Codex",
    "adobe premiere pro.exe": "Premiere Pro", "afterfx.exe": "After Effects",
    "photoshop.exe": "Photoshop", "adobe media encoder.exe": "Media Encoder",
    "code.exe": "VS Code", "vlc.exe": "VLC", "telegram.exe": "Telegram",
    "explorer.exe": "Explorer", "windowsterminal.exe": "Terminal", "discord.exe": "Discord",
    "steam.exe": "Steam", "obs64.exe": "OBS", "capcut.exe": "CapCut",
}
BROWSER_NAMES = ("Brave", "Google Chrome", "Microsoft Edge", "Mozilla Firefox", "Opera", "Vivaldi")
SITES = {  # sarlavhada uchrasa, sayt nomi shu bo'ladi
    "youtube": "YouTube", "claude": "Claude", "chatgpt": "ChatGPT", "instagram": "Instagram",
    "telegram": "Telegram", "github": "GitHub", "netflix": "Netflix", "kinopoisk": "Kinopoisk",
    "google docs": "Google Docs", "gmail": "Gmail", "remotion": "Remotion",
    "google диск": "Google Drive", "google drive": "Google Drive",
}


def app_key(exe: str, title: str) -> str:
    """Brauzerda sayt nomi (YouTube, Claude...), boshqa dasturlarda dastur nomi."""
    low = exe.lower()
    if low in BROWSERS:
        # Har xil chiziqcha va bo'sh joylarni bittaga keltiramiz: "a\xa0– b" -> "a - b"
        t = " ".join(title.replace("\xa0", " ").split())
        for sep in (" — ", " – ", " | "):
            t = t.replace(sep, " - ")
        for b in BROWSER_NAMES:          # "... - YouTube - Brave" -> "... - YouTube"
            if t.endswith(" - " + b):
                t = t[: -len(" - " + b)]
        tl = t.lower()
        for needle, name in SITES.items():
            if needle in tl:
                return name
        part = t.split(" - ")[-1].strip()
        return part[:40] or "Brauzer"
    if not low:
        return "Noma'lum"
    return PRETTY.get(low, exe[:-4] if low.endswith(".exe") else exe)


def classify(key: str, cfg: dict) -> str | None:
    """Avtomatik bo'lim yoki None (so'rash kerak)."""
    k = key.lower()
    for name, cat in cfg.get("always", {}).items():
        if name.lower() == k:
            return cat
    for cat, names in cfg.get("auto", {}).items():
        if any(n.lower() == k for n in names):
            return cat
    return None


class Tracker:
    """Joriy blok davomida qaysi dasturda qancha vaqt o'tganini yig'adi."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tally: dict[str, float] = defaultdict(float)
        self.forced: dict[str, str] = {}   # masalan o'yin exe -> "O'yin"

    def add(self, dt: float, exe: str, title: str, category: str | None = None) -> str:
        key = app_key(exe, title)
        self.tally[key] += dt
        if category:
            self.forced[key] = category
        return key

    def take(self) -> dict[str, float]:
        out = {k: v for k, v in self.tally.items() if v >= 1}
        self.tally = defaultdict(float)
        return out

    def split(self, tally: dict[str, float]) -> tuple[dict[str, tuple[str, float]], dict[str, float]]:
        """(avtomatik: key -> (bo'lim, s), noma'lum: key -> s)."""
        known, unknown = {}, {}
        for k, s in tally.items():
            cat = self.forced.get(k) or classify(k, self.cfg)
            if cat:
                known[k] = (cat, s)
            else:
                unknown[k] = s
        return known, unknown
