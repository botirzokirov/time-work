"""Planer botga yuborish: navbat bilan, internet bo'lmasa keyin qayta urinadi.

Manzil va kalit `.env` da (git'ga/chatga chiqmaydi):
    TIMEWORK_URL=https://.../hook/timework
    TIMEWORK_KEY=...
Bazadagi `synced=0` qatorlar yuboriladi; bot qabul qilgach 1 bo'ladi. Bo'lim keyin
tanlansa, blok yana 0 bo'ladi va qayta yuboriladi (bot uni yangilaydi, ikki marta yozmaydi).
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from .storage import DB, Storage

ENV = Path(__file__).resolve().parents[1] / ".env"


def load_env(path: Path = ENV) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def post(url: str, key: str, payload: dict, timeout: float = 15) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Key": key,
                                          "User-Agent": "TimeWork/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Syncer:
    """Fonda ishlaydi: har `every` soniyada (yoki `kick()` chaqirilganda) navbatni yuboradi."""

    def __init__(self, every: float = 60.0, db_path: Path = DB, log=print):
        env = load_env()
        self.url, self.key = env.get("TIMEWORK_URL", ""), env.get("TIMEWORK_KEY", "")
        self.every, self.db_path, self.log = every, db_path, log
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.last_error = ""
        self.thread = threading.Thread(target=self._run, daemon=True)

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.key)

    def start(self) -> None:
        if self.enabled:
            self.thread.start()
        else:
            self.log("planer botga yuborish o'chiq: .env da TIMEWORK_URL / TIMEWORK_KEY yo'q")

    def kick(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def once(self, store: Storage) -> int:
        """Bir marta yuborish. Nechta narsa yetib borganini qaytaradi."""
        blocks, breaks = store.unsynced()
        if not blocks and not breaks:
            return 0
        res = post(self.url, self.key, {"blocks": blocks, "breaks": breaks})
        store.mark_synced(res.get("blocks", []), res.get("breaks", []))
        return len(res.get("blocks", [])) + len(res.get("breaks", []))

    def _run(self) -> None:
        store = Storage(self.db_path)  # o'z ulanishi: SQLite ulanishi oqimlar orasida bo'linmaydi
        try:
            while not self._stop.is_set():
                try:
                    n = self.once(store)
                    if n:
                        self.log(f"planer botga yuborildi: {n} ta")
                    self.last_error = ""
                except (urllib.error.URLError, OSError, ValueError) as e:
                    msg = str(getattr(e, "reason", e))[:80]
                    if msg != self.last_error:
                        self.log("planer botga yuborilmadi (keyin qayta urinadi):", msg)
                    self.last_error = msg
                self._wake.wait(self.every)
                self._wake.clear()
        finally:
            store.close()
