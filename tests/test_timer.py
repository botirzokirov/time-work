"""Taymer testlari: kamerasiz, soxta soat bilan."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.timer import Sense, Settings, State, Timer  # noqa: E402

HERE = Sense(present=True, looking=True)
AWAY_LOOK = Sense(present=True, looking=False)
GONE = Sense()


class Clock:
    """Taymerni soniyama-soniya yurgizadi va hodisalarni yig'adi."""

    def __init__(self, timer: Timer | None = None):
        self.t = timer or Timer()
        self.now = 0.0
        self.events = []

    def run(self, seconds: float, sense: Sense, step: float = 1.0):
        end = self.now + seconds
        while self.now < end - 1e-9:
            self.now += step
            self.events += self.t.tick(self.now, sense)
        return self

    def kinds(self):
        return [e.kind for e in self.events]


def work_block(c: Clock):
    c.run(30 * 60 + 1, HERE)  # 1-soniya: KUTISH -> ISH
    assert c.t.state is State.BREAK


def test_waits_until_face_seen():
    c = Clock().run(600, GONE)
    assert c.t.state is State.WAITING
    assert c.t.clock() == "30:00"
    c.run(1, HERE)
    assert c.t.state is State.WORK


def test_full_block_goes_to_break_with_warning():
    c = Clock()
    c.run(29 * 60, HERE)
    assert "warn" not in c.kinds()
    c.run(1, HERE)
    assert "warn" in c.kinds()
    c.run(60, HERE)
    assert c.t.state is State.BREAK
    assert c.t.clock() == "5:00"
    assert c.t.streak == 1


def test_looking_away_counts_sitting_not_focus():
    c = Clock().run(10 * 60 + 1, HERE)        # 10 daq ekranga qarab
    c.run(10 * 60, AWAY_LOOK)                 # 10 daq stulda telefon
    assert c.t.state is State.WORK           # pauza yo'q: o'tirish sanalyapti
    assert c.t.clock() == "10:00"
    assert abs(c.t.focus - 600) <= 1          # diqqat faqat ekranga qaragan vaqt
    c.run(10 * 60, AWAY_LOOK)
    done = [e for e in c.events if e.kind == "block_done"][0]
    assert c.t.state is State.BREAK and abs(done.data["focus"] - 600) <= 1


def test_asleep_in_chair_is_not_sitting_work():
    c = Clock().run(5 * 60, HERE)
    c.run(10 * 60, Sense(present=True, looking=False, asleep=True))
    assert c.t.state is State.WAITING         # 2 daqiqadan ko'p uxladi: blok qaytadan
    assert c.t.clock() == "30:00"
    assert "block_done" not in c.kinds()


def test_short_nap_keeps_block():
    c = Clock().run(5 * 60 + 1, HERE)
    c.run(60, Sense(present=True, asleep=True))
    assert c.t.state is State.PAUSE
    c.run(1, HERE)
    assert c.t.state is State.WORK and c.t.clock() == "24:57"  # 3 s imkon ham sanaldi


def test_short_absence_resumes_block():
    c = Clock().run(10 * 60, HERE)
    c.run(100, GONE)
    assert c.t.state is State.PAUSE
    left = c.t.remaining
    c.run(1, HERE)
    assert c.t.state is State.WORK
    assert abs(c.t.remaining - left) <= 1


def test_absence_over_2min_restarts_block():
    c = Clock().run(20 * 60, HERE)
    c.run(4 + 121, GONE)
    assert c.t.state is State.WAITING
    assert c.t.clock() == "30:00"
    assert "block_lost" in c.kinds()


def test_face_flicker_is_ignored():
    c = Clock().run(60, HERE)
    c.run(2, GONE)
    assert c.t.state is State.WORK


def test_break_only_counts_when_chair_empty():
    c = Clock()
    work_block(c)
    c.run(60, HERE)                       # o'tirib qoldi (2 s dan keyin to'xtaydi)
    assert c.t.sit_nag and c.t.clock() == "4:59"
    c.run(4 * 60, GONE)
    assert not c.t.sit_nag and c.t.clock() == "1:00"
    c.run(60, GONE)
    assert c.t.state is State.BREAK_DONE


def test_break_done_overtime_and_dismiss():
    c = Clock()
    work_block(c)
    c.run(5 * 60, GONE)
    c.run(90, GONE)
    assert c.t.clock() == "6:30"          # 5:00 dan oshib sanaydi
    c.run(1, HERE)
    ev = c.t.dismiss(c.now)
    assert c.t.state is State.WAITING
    assert ev[0].kind == "rest" and ev[0].data["seconds"] >= 390


def test_fourth_block_gives_long_break_then_streak_resets():
    c = Clock()
    for i in range(4):
        work_block(c)
        c.run(c.t.break_len, GONE)
        c.run(1, HERE)
        if i < 3:
            assert c.t.break_len == 5 * 60
        c.events += c.t.dismiss(c.now)
    assert c.t.break_len == 15 * 60
    assert c.t.streak == 0


def test_late_return_breaks_streak():
    c = Clock()
    work_block(c)
    c.run(5 * 60, GONE)
    c.run(61, GONE)                       # 1 daqiqalik imkondan o'tdi
    c.run(1, HERE)
    assert "streak_reset" in c.kinds()
    assert c.t.streak == 0


def test_on_time_return_keeps_streak():
    c = Clock()
    work_block(c)
    c.run(5 * 60 + 30, GONE)
    c.run(1, HERE)
    c.events += c.t.dismiss(c.now)
    assert c.t.streak == 1


def test_long_absence_from_work_resets_streak():
    c = Clock()
    work_block(c)
    c.run(5 * 60, GONE)
    c.run(1, HERE)
    c.t.dismiss(c.now)
    c.run(60, HERE)
    c.run(20 * 60, GONE)
    c.run(1, HERE)
    assert c.t.streak == 0


def test_escape_skips_break():
    c = Clock()
    work_block(c)
    ev = c.t.escape(c.now)
    assert ev[0].kind == "escape" and c.t.escapes == 1
    assert c.t.state is State.WAITING
    assert c.t.escape(c.now) == []        # ishda Esc hech narsa qilmaydi


def test_excluded_freezes_everything():
    c = Clock().run(10 * 60, HERE)
    left = c.t.remaining
    c.run(40 * 60, Sense(present=True, looking=True, excluded=True))
    assert c.t.state is State.EXCLUDED
    c.run(1, HERE)
    assert c.t.clock() == "30:00"         # uzoq qo'ng'iroq: blok qaytadan
    c2 = Clock().run(10 * 60, HERE)
    c2.run(60, Sense(excluded=True))
    c2.run(1, HERE)
    assert c2.t.remaining <= left         # qisqa: blok saqlandi


def test_movie_or_game_only_nudges():
    c = Clock().run(1, HERE)
    c.run(65 * 60, Sense(present=True, looking=True, soft=True))
    soft = [e for e in c.events if e.kind == "block_done"]
    assert len(soft) == 2 and all(e.data["soft"] for e in soft)   # har 30 daqiqada
    assert c.t.state is State.WORK and c.t.streak == 0
    assert "break" not in [e.data.get("new") for e in c.events if e.kind == "state"]
    segs = [e for e in c.events if e.kind == "work_segment"]
    assert len(segs) == 2 and abs(segs[0].data["seconds"] - 1800) <= 1


def test_lock_pauses_and_does_not_count():
    c = Clock().run(5 * 60, HERE)
    c.run(10 * 60, Sense(present=True, looking=True, locked=True))
    assert c.t.state is State.WAITING
    assert c.t.clock() == "30:00"


def test_sleep_jump_is_not_counted():
    c = Clock().run(60, HERE)
    c.now += 3600                         # kompyuter uxlab qoldi
    c.events += c.t.tick(c.now, HERE)
    assert c.t.state is State.WORK
    assert c.t.remaining > 25 * 60


def test_work_segments_are_reported():
    c = Clock().run(5 * 60, HERE)
    c.run(10, GONE)
    seg = [e for e in c.events if e.kind == "work_segment"]
    assert seg and 300 <= seg[0].data["seconds"] <= 303


def test_settings_from_minutes():
    s = Settings.from_minutes(work=25, short_break=3)
    assert s.work == 1500 and s.short_break == 180


def test_force_break_from_tray():
    c = Clock().run(10 * 60, HERE)
    ev = c.t.force_break(c.now)
    assert c.t.state is State.BREAK and c.t.clock() == "5:00"
    assert ev[0].data["forced"] and c.t.streak == 0
    assert c.t.force_break(c.now) == []


def test_walking_away_flicker_does_not_blink():
    c = Clock()
    work_block(c)
    c.run(10, GONE)
    for _ in range(10):                   # yuz goh ko'rinib, goh yo'qoladi
        c.run(1, HERE)
        c.run(1, GONE)
    assert "sit_nag" not in c.kinds()
    assert c.t.clock() == "4:30"          # hammasi dam sifatida sanaldi


def test_refund_sleep_time():
    c = Clock().run(10 * 60 + 1, HERE)
    c.run(60, Sense(present=True, looking=False))   # ko'z yumuq, hali aniqlanmagan
    assert c.t.clock() == "19:00"
    back = c.t.refund(50)
    assert back == 50 and c.t.clock() == "19:50"
    assert c.t.refund(10_000) <= 10 * 60 + 10          # blokdan ortiq qaytarmaydi


def test_cut_reports_progress_without_breaking_block():
    c = Clock().run(10 * 60 + 1, HERE)
    ev = c.t.cut(c.now)
    assert ev[0].kind == "work_segment" and abs(ev[0].data["seconds"] - 600) <= 1
    assert c.t.state is State.WORK and c.t.clock() == "20:00"
    c.run(20 * 60, HERE)
    segs = [e for e in c.events if e.kind == "work_segment"]
    assert abs(segs[-1].data["seconds"] - 1200) <= 1      # qolgani alohida
    assert c.t.state is State.BREAK


if __name__ == "__main__":  # pytest bo'lmasa ham ishga tushadi
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("OK  ", name)
            except AssertionError as e:
                fails += 1
                print("FAIL", name, e)
    print("xato:", fails)
    sys.exit(1 if fails else 0)
