"""Jonli holat fayli (Jarvis oynasi o'qiydi): yoziladi, tez-tez emas, ichida vaqt belgisi bor."""
import json

from app import live


def test_write_throttled(tmp_path):
    f = tmp_path / "live.json"
    live._last[0] = 0.0
    assert live.write({"state": "work", "clock": "26:18"}, now=1000.0, path=f)
    assert not live.write({"state": "pause"}, now=1001.0, path=f)          # 2 soniyadan tez emas
    assert json.loads(f.read_text(encoding="utf-8")) == {"state": "work", "clock": "26:18", "ts": 1000.0}
    assert live.write({"state": "break"}, now=1002.5, path=f)
    assert json.loads(f.read_text(encoding="utf-8"))["state"] == "break"
