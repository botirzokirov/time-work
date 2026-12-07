"""Time work: ishga tushirish.

    .venv\\Scripts\\pythonw -m app.main          # oddiy
    .venv\\Scripts\\python  -m app.main --tez    # sinov: 90 s ish, 20 s dam
    .venv\\Scripts\\python  -m app.main --dam    # sinov: darhol dam ko'rinishi
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import autostart
from . import config as cfgmod
from . import live
from . import sounds
from .activity import Tracker
from .camguard import CallRules, Guard, foreground
from .overlay import INK2, Overlays
from .presence import Presence, SleepWatch, idle_seconds
from .storage import Storage
from .sync import Syncer
from .timer import Sense, Settings, State, Timer
from .tray import Tray

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ESC_HOLD = 3.0
LOOK_STALE = 3.0      # kameradan shuncha soniya javob bo'lmasa, klaviaturaga suyanamiz


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def human(sec: float) -> str:
    sec = round(sec)
    return f"{sec // 60} daqiqa" if sec >= 60 else f"{sec} soniya"


class CameraThread(QThread):
    look = Signal(object)

    def __init__(self):
        super().__init__()
        self.paused = False
        self.alive = True

    def run(self) -> None:
        cam = Presence()
        try:
            while self.alive:
                if self.paused:
                    cam.close()       # kamerani boshqa dasturlarga bo'shatamiz
                    self.msleep(500)
                    continue
                try:
                    self.look.emit(cam.read())
                except Exception as e:  # kamera uzilsa ham dastur yiqilmasin
                    log("kamera xatosi:", e)
                    cam.close()
                    self.look.emit(None)
                    self.msleep(2000)
                self.msleep(350)
        finally:
            cam.close()


class App:
    def __init__(self, settings: Settings, demo_break: bool, cfg: dict, fast: bool = False):
        self.t = Timer(settings, now=time.monotonic())
        self.s = settings
        self.cfg = cfg
        self.fast = fast                    # sinov rejimi: vaqtlar config'dan olinmaydi
        self.look = None
        self.look_at = 0.0
        self.cam_off = False
        self.esc_from: float | None = None
        self.last_step = time.monotonic()

        calls = cfg.get("calls", {})
        self.guard = Guard(CallRules(calls.get("processes", []), calls.get("titles", [])),
                           cfg.get("games", []))
        self.env = self.guard.check()
        self.tracker = Tracker(cfg)
        self.db = Storage()
        self.syncer = Syncer(log=log)       # planer botga navbat bilan yuborish
        self.syncer.start()
        self.cut_day = ""                   # 23:20 kesimi bugun qilinganmi
        self.block_start: float | None = None   # joriy blok qachon boshlangan (unix)
        self.block_secs = 0.0                   # sanalgan ish soniyalari
        self.block_id: int | None = None
        self.break_start = 0.0
        self.block_focus = 0.0
        self.last_block = (0.0, 0.0)            # (o'tirish, diqqat) oxirgi blok, dam ekrani uchun
        self.sleep = SleepWatch()              # 60 s ning 80% ida ko'z yumuq + klaviatura tinch
        self.asleep = False
        self.today = ""
        self.today_day: dict = {}               # bugungi xulosa (live.json uchun)
        try:
            self._refresh_today()                 # oyna ochilgan zahoti bugungi raqamlar bo'lsin
        except Exception:
            pass

        self.ov = Overlays()
        self.ov.connect_click(self.on_click)
        for o in self.ov.all:          # yon monitor uzilsa, savol asosiy ekranda chiqadi
            o.picked.connect(self.on_picked)
            o.new_category.connect(self.on_new_category)
        self.tray = Tray()
        self.tray.toggle_camera.connect(self.on_cam_toggle)
        self.tray.break_now.connect(lambda: self.handle(self.t.force_break(time.monotonic())))
        self.tray.quit.connect(self.quit)
        self.tray.open_settings.connect(self.open_settings)
        self.tray.auto.blockSignals(True)
        self.tray.auto.setChecked(autostart.is_enabled())
        self.tray.auto.blockSignals(False)
        self.tray.toggle_autostart.connect(self.on_autostart)
        self.settings_win = None

        self.cam = CameraThread()
        self.cam.look.connect(self.on_look)
        self.cam.start()

        self.ticker = QTimer(interval=250, timeout=self.step)
        self.ticker.start()
        self.esc_timer = QTimer(interval=30, timeout=self.esc_step)
        self.esc_timer.start()
        self._start_keys()
        sounds.ensure()
        if demo_break:
            QTimer.singleShot(1500, lambda: self.handle(self.t.force_break(time.monotonic())))
        log("ishga tushdi:", f"ish {human(settings.work)}, dam {human(settings.short_break)}")

    # ---------------------------------------------------------------- kirishlar
    def on_look(self, look) -> None:
        self.look = look
        self.look_at = time.monotonic()

    def on_cam_toggle(self, off: bool) -> None:
        self.cam_off = off
        log("kamera", "o'chirildi" if off else "yoqildi")

    def on_click(self) -> None:
        if self.t.state is State.BREAK_DONE:
            self.handle(self.t.dismiss(time.monotonic()))

    def _start_keys(self) -> None:
        from pynput import keyboard

        def press(k):
            if k == keyboard.Key.esc and self.esc_from is None:
                self.esc_from = time.monotonic()

        def release(k):
            if k == keyboard.Key.esc:
                self.esc_from = None

        self.keys = keyboard.Listener(on_press=press, on_release=release)
        self.keys.daemon = True
        self.keys.start()

    # ---------------------------------------------------------------- asosiy sikl
    def sense(self, now: float) -> Sense:
        look = self.look
        if look is None or now - self.look_at > LOOK_STALE:
            self.sleep.reset()
            self.asleep = False
            here = idle_seconds() < 15   # kamera yo'q: klaviatura zaxirasi
            return self._with_env(Sense(present=here, looking=here))
        # Uyqu: oxirgi 60 s da ko'z asosan yumuq va klaviatura/sichqoncha tinch.
        was = self.asleep
        self.asleep = self.sleep.update(now, self.look_at, look.face, look.closed, idle_seconds())
        if self.asleep != was:
            log("uxlab qoldi (ko'zlar yumuq)" if self.asleep else "uyg'ondi")
            if self.asleep:
                back = self.t.refund(self.sleep.closed_secs)
                log(f"uyquga ketgan {round(back)} s o'tirish hisobidan qaytarildi")
        return self._with_env(Sense(present=look.present, looking=look.looking,
                                    asleep=self.asleep))

    def _with_env(self, s: Sense) -> Sense:
        env = self.env
        s.excluded = self.cam_off or bool(env.call)
        s.soft = bool(env.game or env.movie)
        s.locked = env.locked
        return s

    def step(self) -> None:
        now = time.monotonic()
        dt = min(now - self.last_step, 2.0)
        self.last_step = now
        old_soft = (self.env.game, self.env.movie)
        self.env = self.guard.check()
        if (self.env.game, self.env.movie) != old_soft:
            log("kino/o'yin:", self.env.movie or self.env.game or "yo'q")
        # Kamera faqat kerak bo'lganda ochiq: qo'ng'iroq, qulf, o'chirilganda bo'shatiladi.
        self.cam.paused = self.cam_off or bool(self.env.call) or self.env.locked
        if self.cam.paused:
            self.look = None
        self.handle(self.t.tick(now, self.sense(now)))
        self._evening_cut(now)
        if self.t.state is State.WORK:
            if self.env.game:
                self.tracker.add(dt, self.env.game, "", category="O'yin")
            else:
                exe, title = foreground()
                self.tracker.add(dt, exe, title)
        self.render()

    def _evening_cut(self, now: float) -> None:
        """23:20: kun yakuni (23:25) to'liq bo'lsin deb, tugamagan blokning shu paytgacha qismini yuboramiz."""
        lt = time.localtime()
        day = time.strftime("%Y-%m-%d", lt)
        if (lt.tm_hour, lt.tm_min) < (23, 20) or self.cut_day == day:
            return
        self.cut_day = day
        if self.t.state is not State.WORK:
            return
        for e in self.t.cut(now):
            self.block_secs += e.data["seconds"]
            self.block_focus += e.data.get("focus", 0)
        if self.block_secs >= 1:
            self._record_block("part")
            self.block_start = time.time()

    # ---------------------------------------------------------------- baza
    def _record_block(self, status: str) -> tuple[int, dict]:
        tally = self.tracker.take()
        known, unknown = self.tracker.split(tally)
        end = time.time()
        start = self.block_start or end - self.block_secs
        bid = self.db.add_block(start, end, self.block_secs, status, known, unknown,
                                focus=self.block_focus)
        log("baza: blok", bid, status, f"diqqat {round(self.block_focus)}/{round(self.block_secs)} s",
            {k: round(v) for k, v in tally.items()})
        self.last_block = (self.block_secs, self.block_focus)
        self.block_start, self.block_secs, self.block_focus = None, 0.0, 0.0
        self.syncer.kick()
        self._refresh_today()
        return bid, unknown

    def _ask_category(self, unknown: dict, block_secs: float) -> None:
        total = sum(unknown.values())
        if total < min(60.0, self.s.work / 12):  # haqiqiyda 1 daqiqa, tez rejimda 7,5 s
            return  # deyarli hammasi ish dasturlarida: so'ramaymiz
        top = sorted(unknown.items(), key=lambda kv: -kv[1])[:3]
        lines = [f"{k}, {human(v)}" for k, v in top]
        what = f"{top[0][0]} ni" if len(unknown) == 1 else "Bu dasturlarni"
        cats = [c for c in self.cfg["categories"] if c != "O'yin"]
        self.ov.side.show_picker(f"Bu {human(block_secs)} nima edi?", lines, cats,
                                 f"{what} doim shunday yoz")
        self._pending_unknown = list(unknown)

    def on_picked(self, cat, always: bool) -> None:
        if self.block_id is None or not cat:
            return
        self.db.set_category(self.block_id, cat)
        self.syncer.kick()
        if always:
            for app in getattr(self, "_pending_unknown", []):
                self.cfg["always"][app] = cat
            cfgmod.save(self.cfg)
        log("bo'lim tanlandi:", cat, "(doim)" if always else "")
        self._refresh_today()

    def on_new_category(self, name: str) -> None:
        if name not in self.cfg["categories"]:
            self.cfg["categories"].append(name)
            cfgmod.save(self.cfg)

    def _refresh_today(self) -> None:
        d = self.db.day()
        self.today_day = d
        parts = [f"{k} {int(v // 3600)}:{int(v % 3600 // 60):02d}"
                 for k, v in sorted(d["categories"].items(), key=lambda kv: -kv[1]) if v >= 60]
        self.today = ("Bugun: " + ", ".join(parts)) if parts else ""

    def handle(self, events) -> None:
        for e in events:
            log(e.kind, e.data or "")
            if e.kind == "state" and e.data["new"] == "work" and self.block_start is None:
                self.block_start = time.time()
            elif e.kind == "work_segment":
                self.block_secs += e.data["seconds"]
                self.block_focus += e.data.get("focus", 0)
            elif (e.kind == "state" and e.data["new"] == "waiting"
                  and e.data["old"] in ("pause", "excluded")
                  and self.t.remaining >= self.s.work):
                # blok qaytadan boshlandi (uzoq yo'qlik / qo'ng'iroq): borini saqlaymiz
                if self.block_secs >= 1:
                    self._record_block("lost")
                else:
                    self.tracker.take()
                    self.block_start = None
            soft = bool(self.env.game or self.env.movie)
            if e.kind == "warn" and self.t.state is State.WORK and not soft:
                sounds.chime()
                nxt = self.s.long_break if (self.t.streak + 1) % self.s.long_every == 0 \
                    else self.s.short_break
                self.ov.banner.popup("1 daqiqa qoldi" if self.s.warn_before == 60
                                     else f"{human(self.s.warn_before)} qoldi",
                                     f"Keyin {human(nxt)} dam olasiz")
            elif e.kind == "block_done":
                sounds.chime()
                # work_segment shu hodisadan keyin keladi: soniyalarni hozir qo'shamiz
                seg = next((x for x in events if x.kind == "work_segment"), None)
                if seg is not None:
                    self.block_secs += seg.data["seconds"]
                    self.block_focus += seg.data.get("focus", 0)
                    seg.kind = "work_segment_done"
                secs = self.block_secs
                if e.data.get("soft"):
                    # Kino/o'yin: blur yo'q, faqat kichik bildirishnoma
                    self._record_block("soft")
                    what = "O'yin" if self.env.game else "Kino"
                    self.ov.banner.popup(f"{human(secs)} o'tirdingiz",
                                         f"{what}ni pauza qilib, biroz yurib keling", icon="↑")
                    continue
                self.block_id, unknown = self._record_block(
                    "forced" if e.data.get("forced") else "done")
                self.break_start = time.time()
                self.ov.begin()
                self._ask_category(unknown, secs)
            elif e.kind == "break_done":
                sounds.chime()
            elif e.kind in ("escape", "rest"):
                rest = e.data.get("seconds", time.time() - self.break_start)
                self.db.add_break(self.block_id, self.break_start, time.time(), self.t.break_len,
                                  rest if e.kind == "rest" else time.time() - self.break_start,
                                  e.kind == "escape")
                self.syncer.kick()
                self.ov.end()
        self.render()

    def render(self) -> None:
        t = self.t
        focus_now = self.block_focus + t._seg_focus
        bits = []
        if t.state in (State.WORK, State.PAUSE):
            bits.append(f"Diqqat: shu blokda {human(focus_now)}")
        if t.streak:
            bits.append(f"Ketma-ket: {t.streak} blok")
        if self.cam_off:
            bits = ["Kamera o'chirilgan"]
        elif self.env.call:
            bits = [f"Qo'ng'iroq: {self.env.call}"]
        elif self.env.game or self.env.movie:
            what = "O'yin" if self.env.game else "Kino"
            bits.insert(0, f"{what}: faqat bildirishnoma")
        if self.asleep:
            bits.insert(0, "Uxlayapsiz: vaqt sanalmayapti")
        if self.today:
            bits.append(self.today)
        extra = "\n".join(bits)
        label = None
        if self.cam_off or self.env.call:
            mood = "off"
        elif t.state in (State.BREAK, State.BREAK_DONE):
            mood = "rest"
        elif t.state is State.WORK:
            label = f"O'tirish: {t.clock()} qoldi"
            if self.env.game or self.env.movie:
                mood = "soft"
            else:
                look = self.look
                mood = "focus" if (look is None or look.looking) else "away"
        else:
            mood = "idle"
        self.tray.update(t.state, t.clock(), extra, mood, label)
        self._write_live(mood, focus_now)
        if not self.ov.active:
            return
        if t.state is State.BREAK:
            long_ = t.break_len == self.s.long_break
            top = "Soat to'xtab turibdi" if t.sit_nag else (
                f"{self.s.long_every} blok ketma-ket ishladingiz" if long_ else "Ko'p o'tirdingiz")
            sub = "O'rningizdan turing" if t.sit_nag else "Turib, biroz yurib keling"
            secs, focus = self.last_block
            foot = (f"{int(secs // 60)} daqiqadan {int(focus // 60)} daqiqasi diqqat bilan"
                    if secs >= 60 else "")
            self.ov.main.set_timer(top, t.clock(), sub, t.remaining / t.break_len, sit=t.sit_nag,
                                   foot=foot)
        elif t.state is State.BREAK_DONE:
            self.ov.main.set_timer("Dam tugadi", "0:00", "Ishga qaytishingiz mumkin", 0,
                                   sub_color=INK2)
            self.ov.over(t.clock(), (t.overtime % 60) / 60)

    def _write_live(self, mood: str, focus_now: float) -> None:
        """Trayda ko'rinib turgan raqamlar data/live.json ga (Jarvis oynasi o'qiydi)."""
        t, d = self.t, self.today_day or {}
        cur = None
        try:
            if self.tracker.tally:
                from .activity import classify
                key = max(self.tracker.tally.items(), key=lambda kv: kv[1])[0]
                cur = classify(key, self.cfg)
        except Exception:
            cur = None
        in_block = self.block_secs + getattr(t, "_seg_counted", 0.0)
        live.write({
            "state": t.state.value, "clock": t.clock(), "remaining": t.remaining, "mood": mood,
            "total": t.break_len if t.state in (State.BREAK, State.BREAK_DONE) else self.s.work,
            "category": cur, "cam_off": self.cam_off, "streak": t.streak,
            "sit": d.get("sit", 0) + in_block, "focus": d.get("focus", 0) + focus_now,
            "breaks": d.get("breaks", 0), "escapes": d.get("escapes", 0),
            "categories": d.get("categories", {}),
        })

    def esc_step(self) -> None:
        if not self.ov.active or self.esc_from is None:
            if self.ov.main.esc:
                self.ov.main.set_esc(0)
            return
        p = (time.monotonic() - self.esc_from) / ESC_HOLD
        self.ov.main.set_esc(min(1.0, p))
        if p >= 1:
            self.esc_from = None
            self.ov.main.set_esc(0)
            self.handle(self.t.escape(time.monotonic()))

    # ---------------------------------------------------------------- sozlamalar
    def on_autostart(self, on: bool) -> None:
        try:
            if on:
                autostart.ensure_icon()
                autostart.enable()
            else:
                autostart.disable()
            log("Windows bilan yonish:", "yoqildi" if on else "o'chirildi")
        except Exception as e:
            log("avtomatik yonish xatosi:", e)

    def open_settings(self) -> None:
        from .settings import SettingsDialog
        if self.settings_win is not None and self.settings_win.isVisible():
            self.settings_win.raise_()
            self.settings_win.activateWindow()
            return
        self.settings_win = SettingsDialog(self.cfg)
        self.settings_win.saved.connect(self.apply_settings)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def apply_settings(self, new: dict) -> None:
        """Sozlamalar saqlandi: config.json ga yoziladi, ro'yxatlar darhol, vaqtlar keyingi blokdan."""
        self.cfg.clear()
        self.cfg.update(new)          # Tracker shu lug'atni ishlatadi: darhol kuchga kiradi
        cfgmod.save(self.cfg)
        self.guard.games = list(new.get("games", []))
        if not self.fast:
            fresh = Settings.from_minutes(**new.get("minutes", {}))
            idle = self.t.state is State.WAITING and self.t.remaining >= self.s.work
            for k in ("work", "short_break", "long_break", "long_every"):
                setattr(self.s, k, getattr(fresh, k))
            if idle:
                self.t.remaining = self.s.work
        log("sozlamalar saqlandi:", new.get("minutes"))

    def quit(self) -> None:
        log("chiqish")
        self.cam.alive = False
        self.cam.wait(3000)
        self.syncer.stop()
        self.db.close()
        QApplication.quit()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tez", action="store_true", help="sinov: 90 s ish, 20 s dam")
    ap.add_argument("--dam", action="store_true", help="sinov: darhol dam ko'rinishi")
    ap.add_argument("--ish", type=float, help="sinov: ish bloki, soniya")
    ap.add_argument("--dam-s", type=float, help="sinov: qisqa dam, soniya")
    ap.add_argument("--pauza", type=float, help="sinov: stul bo'sh bo'lsa kutish, soniya")
    args = ap.parse_args()
    if sys.stdout is None:  # pythonw (fonda): loglar faylga, to'xtab qolsa sababini ko'rish uchun
        DATA.mkdir(exist_ok=True)
        lp = DATA / "timework.log"
        if lp.exists() and lp.stat().st_size > 2_000_000:
            lp.replace(lp.with_suffix(".log.1"))
        sys.stdout = sys.stderr = open(lp, "a", encoding="utf-8", errors="replace", buffering=1)
    try:  # loglarda kirill/o'zbek harflari buzilmasin
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Time work")

    DATA.mkdir(exist_ok=True)
    lock = QLockFile(str(DATA / "timework.lock"))
    if not lock.tryLock(100):
        log("Time work allaqachon ishlab turibdi")
        return 1

    cfg = cfgmod.load()
    s = Settings.from_minutes(**cfg.get("minutes", {}))
    if args.tez:
        s = Settings(work=90, short_break=20, long_break=45, pause_max=20,
                     warn_before=20, return_grace=15)
    if args.ish:
        s.work = args.ish
    if args.dam_s:
        s.short_break = args.dam_s
    if args.pauza:
        s.pause_max = args.pauza
    _ = App(s, demo_break=args.dam, cfg=cfg, fast=bool(args.tez or args.ish))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
