"""Jonli holat fayli: data/live.json. Time work hozir nima ko'rsatayotganini boshqa dasturlar (Jarvis oynasi)
o'qishi uchun har 2 soniyada yoziladi. Hech qanday yangi hisob yo'q: faqat trayda ko'rinib turgan raqamlar.
Time work o'chsa fayl yangilanmay qoladi: o'quvchi "ts" eski bo'lsa, dastur o'chiq deb biladi.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data" / "live.json"
EVERY = 2.0
_last = [0.0]


def write(data: dict, now: float | None = None, path: Path = FILE) -> bool:
    now = time.time() if now is None else now
    if now - _last[0] < EVERY:
        return False
    _last[0] = now
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(data, ts=now), ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False
