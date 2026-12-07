"""Dastur/sayt aniqlash, bo'limlar, baza va config testlari."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402
from app.activity import Tracker, app_key, classify  # noqa: E402
from app.camguard import CallRules, in_call  # noqa: E402
from app.presence import SleepWatch  # noqa: E402
from app.storage import Storage  # noqa: E402


def test_app_key_browser_sites():
    assert app_key("brave.exe", "(3) Kuzgi montaj darsi - YouTube - Brave") == "YouTube"
    assert app_key("brave.exe", "Claude - Brave") == "Claude"
    assert app_key("chrome.exe", "Yangi maqola - Google Chrome") == "Yangi maqola"
    assert app_key("brave.exe", "") == "Brauzer"
    assert app_key("brave.exe", "Fayl.mp4 - PREMIUM\xa0– Google Диск - Brave") == "Google Drive"
    assert app_key("brave.exe", "Maqola – Sayt nomi — Brave") == "Sayt nomi"


def test_app_key_programs():
    assert app_key("Adobe Premiere Pro.exe", "reels.prproj") == "Premiere Pro"
    assert app_key("vlc.exe", "kino.mkv") == "VLC"
    assert app_key("SomeTool.exe", "x") == "SomeTool"
    assert app_key("", "") == "Noma'lum"


def test_classify_auto_and_always():
    cfg = dict(config.DEFAULT, always={"YouTube": "Dars"})
    assert classify("Claude", cfg) == "Ish"
    assert classify("premiere pro", cfg) == "Ish"
    assert classify("YouTube", cfg) == "Dars"
    assert classify("VLC", cfg) is None


def test_tracker_split():
    tr = Tracker(dict(config.DEFAULT, always={}))
    for _ in range(100):
        tr.add(1, "claude.exe", "Claude")
    for _ in range(40):
        tr.add(1, "brave.exe", "Video - YouTube - Brave")
    known, unknown = tr.split(tr.take())
    assert known == {"Claude": ("Ish", 100)}
    assert unknown == {"YouTube": 40}
    assert tr.take() == {}


def test_call_detection():
    rules = CallRules()
    assert in_call(rules, {"CptHost.exe"}, []) == "CptHost.exe"
    assert "Meet" in in_call(rules, set(), [("brave.exe", "Meet - abc-defg-hij - Brave")])
    assert in_call(rules, {"explorer.exe"}, [("brave.exe", "YouTube - Brave")]) == ""


def test_storage_roundtrip(tmp_path):
    db = Storage(tmp_path / "t.db")
    now = time.time()
    bid = db.add_block(now - 1800, now, 1800, "done",
                       {"Claude": ("Ish", 1200)}, {"YouTube": 600}, focus=1400)
    d = db.day(now)
    assert d["categories"] == {"Ish": 1200, "Noaniq": 600}
    assert d["sit"] == 1800 and d["focus"] == 1400
    db.set_category(bid, "Dars")
    db.add_break(bid, now, now + 330, 300, 330, False)
    db.add_break(bid, now, now + 10, 300, 10, True)
    db.add_game(now, now + 600, 600, "game.exe")
    d = db.day(now)
    assert d["categories"] == {"Ish": 1200, "Dars": 600, "O'yin": 600}
    assert d["breaks"] == 2 and d["escapes"] == 1
    db.close()


def test_config_load_merges_defaults(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"minutes": {"work": 25}, "always": {"VLC": "Hobbi"}}', encoding="utf-8")
    cfg = config.load(p)
    assert cfg["minutes"]["work"] == 25 and cfg["minutes"]["short_break"] == 5
    assert cfg["always"] == {"VLC": "Hobbi"} and "Ish" in cfg["auto"]
    fresh = config.load(tmp_path / "yangi.json")
    assert (tmp_path / "yangi.json").exists() and fresh["categories"][0] == "Ish"


def _feed(w, start, secs, closed, idle_from=0.0, step=0.4, face=True):
    t = start
    res = False
    while t < start + secs:
        t += step
        res = w.update(t, t, face, closed, t - idle_from)
    return t, res


def test_sleep_after_a_minute_of_closed_eyes():
    w = SleepWatch()
    t, asleep = _feed(w, 0, 50, closed=True)
    assert not asleep                      # hali 1 daqiqa emas
    t, asleep = _feed(w, t, 15, closed=True)
    assert asleep


def test_blinks_and_phone_do_not_count_as_sleep():
    w = SleepWatch()
    t = 0.0
    for _ in range(40):                    # 3 s yumuq, 2 s ochiq: pirpiratish/telefon
        t, a = _feed(w, t, 3, closed=True)
        t, a = _feed(w, t, 2, closed=False)
        assert not a


def test_typing_prevents_sleep_and_wakes():
    w = SleepWatch()
    t, a = _feed(w, 0, 80, closed=True, idle_from=30)   # 30-soniyada klaviatura bosilgan
    assert not a                                        # klaviatura tinchligi hali 50 s
    t, a = _feed(w, t, 15, closed=True, idle_from=30)
    assert a
    t, a = _feed(w, t, 1, closed=True, idle_from=t)     # tugma bosildi: uyg'ondi
    assert not a


def test_sync_payload_and_resend_after_category(tmp_path, monkeypatch):
    from app import sync
    db = Storage(tmp_path / "s.db")
    now = time.time()
    bid = db.add_block(now - 1800, now, 1800, "done", {"Claude": ("Ish", 1200)}, {"YouTube": 600}, focus=1500)
    db.add_break(bid, now, now + 300, 300, 310, False)
    sent = []

    def fake_post(url, key, payload, timeout=15):
        sent.append(payload)
        return {"ok": True, "blocks": [b["id"] for b in payload["blocks"]],
                "breaks": [r["id"] for r in payload["breaks"]]}
    monkeypatch.setattr(sync, "post", fake_post)
    s = sync.Syncer(db_path=tmp_path / "s.db", log=lambda *a: None)
    s.url, s.key = "http://x/hook/timework", "k"
    assert s.once(db) == 2
    b = sent[0]["blocks"][0]
    assert b["focus"] == 1500 and {u["app"]: u["category"] for u in b["usage"]} == {"Claude": "Ish", "YouTube": "Noaniq"}
    assert s.once(db) == 0                      # hammasi yuborilgan
    db.set_category(bid, "Dars")                 # bo'lim keyin tanlandi -> qayta yuboriladi
    assert s.once(db) == 1
    assert {u["app"]: u["category"] for u in sent[-1]["blocks"][0]["usage"]}["YouTube"] == "Dars"
    db.close()


def test_load_env(tmp_path):
    from app.sync import load_env
    p = tmp_path / ".env"
    p.write_text("# izoh\nTIMEWORK_URL=https://x/hook/timework\nTIMEWORK_KEY='abc'\n", encoding="utf-8")
    assert load_env(p) == {"TIMEWORK_URL": "https://x/hook/timework", "TIMEWORK_KEY": "abc"}


def test_autostart_shortcut(tmp_path):
    from app import autostart
    assert not autostart.is_enabled(tmp_path)
    lnk = autostart.enable(tmp_path)
    assert lnk.exists() and autostart.is_enabled(tmp_path)
    import win32com.client
    sh = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(lnk))
    assert sh.TargetPath.lower().endswith("pythonw.exe") and sh.Arguments == "-m app.main"
    autostart.disable(tmp_path)
    assert not autostart.is_enabled(tmp_path)
    autostart.disable(tmp_path)          # ikkinchi marta ham xato bermaydi


def test_settings_dialog_result(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from app.settings import SettingsDialog
    app = QApplication.instance() or QApplication([])
    cfg = dict(config.DEFAULT, always={"YouTube": "Dars", "VLC": "Hobbi"})
    d = SettingsDialog(cfg)
    d.work.setValue(25)
    d.every.setValue(3)
    d.cats._add_item("Kitob")
    d.cats.list.setCurrentRow(0)          # "Ish" — o'chirilmaydi
    d.cats._remove()
    d.always.list.setCurrentRow(1)        # "VLC → Hobbi" o'chiriladi
    d.always._remove()
    out = d.result_cfg()
    assert out["minutes"]["work"] == 25 and out["minutes"]["long_every"] == 3
    assert "Ish" in out["categories"] and "O'yin" in out["categories"] and "Kitob" in out["categories"]
    assert out["always"] == {"YouTube": "Dars"}
    assert cfg["always"] == {"YouTube": "Dars", "VLC": "Hobbi"}   # asl config o'zgarmadi
    from app.timer import Settings
    s = Settings.from_minutes(**out["minutes"])
    assert s.work == 1500 and s.long_every == 3
