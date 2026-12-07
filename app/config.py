"""config.json: vaqtlar, bo'limlar, avtomatik ro'yxatlar. Yo'q bo'lsa standart yoziladi."""
from __future__ import annotations

import copy
import json
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "config.json"

DEFAULT = {
    "minutes": {"work": 30, "short_break": 5, "long_break": 15, "pause_max": 2},
    "categories": ["Ish", "Dars", "Hobbi", "Shaxsiy", "O'yin"],
    # Shu dasturlar/saytlarda o'tgan vaqt so'ralmaydi, o'zi shu bo'limga yoziladi.
    "auto": {
        "Ish": ["Claude", "ChatGPT", "Codex", "Premiere Pro", "After Effects",
                "Photoshop", "Media Encoder", "VS Code", "Remotion"],
    },
    # "Doim shunday yoz" bilan saqlanganlar: dastur/sayt -> bo'lim
    "always": {},
    # Steam'dan tashqari o'yinlar (exe nomi)
    "games": [],
    # Qo'ng'iroq: shu jarayon yoki oyna nomi bo'lsa taymer chetlanadi
    "calls": {
        "processes": ["CptHost.exe"],
        "titles": ["Zoom Meeting", "Zoom Workplace - Meeting", "Meet - ", "Meet – ",
                   "Google Meet", "| Microsoft Teams", "Teams Meeting"],
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path: Path = PATH) -> dict:
    if path.exists():
        try:
            return _merge(DEFAULT, json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    cfg = copy.deepcopy(DEFAULT)
    save(cfg, path)
    return cfg


def save(cfg: dict, path: Path = PATH) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
