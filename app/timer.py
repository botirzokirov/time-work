"""Time work taymerining holatlar mashinasi ("miya").

Kamera, ekran va ovozdan butunlay ajratilgan: har soniyada `tick()` ga
hozirgi vaqt va kuzatuv natijasi (`Sense`) beriladi, u esa holatni yangilab,
UI va bazaga kerakli hodisalar ro'yxatini qaytaradi. Shuning uchun uni
kamerasiz, soxta soat bilan to'liq test qilish mumkin.

Holatlar (REJA.md, 2-bo'lim):
    WAITING   -> yuz ko'rindi              -> WORK
    WORK      -> 30:00 tugadi              -> BREAK
    WORK      -> stul bo'sh / uxlab qoldi  -> PAUSE
    PAUSE     -> 2 daq ichida qaytdi       -> WORK
    PAUSE     -> 2 daq oshdi               -> WAITING (30:00 qaytadan)
    BREAK     -> dam vaqti tugadi          -> BREAK_DONE
    BREAK_DONE-> sichqoncha bosildi        -> WAITING
    istalgan  -> kamera band / o'chirilgan -> EXCLUDED
    kino/o'yin: blur o'rniga bildirishnoma (soft), blok qaytadan
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class State(str, Enum):
    WAITING = "waiting"
    WORK = "work"
    PAUSE = "pause"
    BREAK = "break"
    BREAK_DONE = "break_done"
    EXCLUDED = "excluded"


@dataclass
class Settings:
    work: float = 30 * 60          # ish bloki
    short_break: float = 5 * 60    # qisqa dam
    long_break: float = 15 * 60    # uzun dam
    long_every: int = 4            # nechta blokdan keyin uzun dam
    pause_max: float = 2 * 60      # turib ketganda kutish
    absent_grace: float = 3        # kamera bir lahza yuzni yo'qotsa
    return_grace: float = 60       # dam tugagach qaytib o'tirish imkoni
    warn_before: float = 60        # tugashiga shuncha qolganda ovoz
    max_dt: float = 5              # uxlash/qotishdan keyingi katta sakrashni sanamaslik
    nag_on: float = 2              # damda yuz shuncha uzluksiz ko'rinsa: "o'tirib qoldi"
    nag_off: float = 1.5           # shuncha uzluksiz yo'q bo'lsa: "ketdi"

    @classmethod
    def from_minutes(cls, **kw) -> "Settings":
        """config.json dagi daqiqalarni soniyaga aylantirib beradi."""
        s = cls()
        for key in ("work", "short_break", "long_break", "pause_max"):
            if key in kw:
                setattr(s, key, float(kw.pop(key)) * 60)
        for key, val in kw.items():
            setattr(s, key, val)
        return s


@dataclass
class Sense:
    """Bir lahzadagi kuzatuv natijasi (presence/camguard modullaridan)."""
    present: bool = False      # stulda: yuz ko'rinyapti (yoki klaviatura zaxirasi)
    looking: bool = False      # ekranga qarayapti -> "diqqat"
    excluded: bool = False     # qo'ng'iroq yoki trayda o'chirilgan
    soft: bool = False         # kino/o'yin: blur emas, faqat bildirishnoma
    locked: bool = False       # Win+L
    asleep: bool = False       # ko'zlar uzoq yumuq: kreslada uxlab qoldi


@dataclass
class Event:
    kind: str
    data: dict = field(default_factory=dict)

    def __repr__(self) -> str:  # testlarda o'qish oson bo'lsin
        return f"Event({self.kind}, {self.data})"


class Timer:
    def __init__(self, settings: Settings | None = None, now: float = 0.0):
        self.s = settings or Settings()
        self.state = State.WAITING
        self.remaining = self.s.work      # ekrandagi soat
        self.streak = 0                   # ketma-ket tugagan bloklar
        self.sit_nag = False              # damda o'tirib qoldi: "O'rningizdan turing"
        self.break_len = self.s.short_break
        self.overtime = 0.0               # BREAK_DONE: dam necha soniya bo'ldi
        self.escapes = 0
        self.focus = 0.0                  # joriy blokda ekranga qaralgan soniyalar

        self._last = now
        self._since = now                 # joriy holat qachon boshlangan
        self._away = 0.0                  # chetga qarash / yo'qlik davomiyligi
        self._warned = False
        self._seg_start: float | None = None   # ish bo'lagi boshlanishi
        self._seg_counted = 0.0
        self._returned = False            # BREAK_DONE da qaytib o'tirdimi
        self._idle_from: float | None = None  # blok yo'qolgan payt (PAUSE boshi)
        self._seat_seen = False           # damda: oxirgi ko'rilgan holat (stulda/yo'q)
        self._seat_for = 0.0              # o'sha holat qancha davom etyapti
        self._seg_focus = 0.0
        self._prev: State = State.WAITING  # EXCLUDED dan keyin qaytish uchun

    # ------------------------------------------------------------------ yordamchi
    def _go(self, new: State, now: float, ev: list[Event]) -> None:
        if new is self.state:
            return
        old = self.state
        if old is State.WORK:
            self._close_segment(now, ev)
        self.state = new
        self._since = now
        self._away = 0.0
        if new is State.WORK:
            self._seg_start = now
            self._seg_counted = 0.0
            self._seg_focus = 0.0
        if new is State.BREAK:
            self._seat_seen, self._seat_for = False, 0.0
        ev.append(Event("state", {"old": old.value, "new": new.value}))

    def _close_segment(self, now: float, ev: list[Event]) -> None:
        if self._seg_start is not None and self._seg_counted > 0:
            ev.append(Event("work_segment", {
                "start": self._seg_start, "end": now,
                "seconds": round(self._seg_counted, 1),
                "focus": round(self._seg_focus, 1),
            }))
        self._seg_start = None
        self._seg_counted = 0.0
        self._seg_focus = 0.0

    def _reset_block(self) -> None:
        self.remaining = self.s.work
        self.focus = 0.0
        self._warned = False

    def _reset_streak(self, ev: list[Event]) -> None:
        if self.streak:
            self.streak = 0
            ev.append(Event("streak_reset"))

    # ------------------------------------------------------------------ asosiy
    def tick(self, now: float, sense: Sense) -> list[Event]:
        dt = max(0.0, min(now - self._last, self.s.max_dt))
        self._last = now
        ev: list[Event] = []

        # 1) Chetlangan (qo'ng'iroq): boshqa hammasidan ustun.
        if sense.excluded and not sense.locked:
            if self.state is not State.EXCLUDED:
                self._prev = self.state
                self._go(State.EXCLUDED, now, ev)
            return ev
        if self.state is State.EXCLUDED:
            gone = now - self._since
            if self._prev in (State.WORK, State.PAUSE) and gone <= self.s.pause_max:
                pass  # qisqa qo'ng'iroq: blok saqlanadi
            else:
                self._reset_block()
            self._go(State.WAITING, now, ev)

        # Stulda = yuz ko'rinadi, ko'zlar ochiq. Qayoqqa qarash muhim emas: o'tirish sanaladi.
        here = sense.present and not sense.locked and not sense.asleep
        focused = here and sense.looking

        # 2) Oddiy holatlar.
        if self.state is State.WAITING:
            if here:
                # Uzoq yo'q bo'lgan bo'lsa, bu ham dam: ketma-ketlik 0 dan.
                if (self._idle_from is not None and
                        now - self._idle_from > self.s.short_break + self.s.return_grace):
                    self._reset_streak(ev)
                self._idle_from = None
                self._go(State.WORK, now, ev)

        elif self.state is State.WORK:
            self._away = 0.0 if here else self._away + dt
            if sense.locked or self._away > self.s.absent_grace:
                self._go(State.PAUSE, now, ev)
            else:
                self._count_work(dt, now, ev, focused, sense.soft)

        elif self.state is State.PAUSE:
            gone = now - self._since
            if here:
                self._go(State.WORK, now, ev)
            elif gone > self.s.pause_max:
                self._idle_from = self._since  # qachondan beri yo'q
                self._reset_block()
                self._go(State.WAITING, now, ev)
                ev.append(Event("block_lost"))

        elif self.state is State.BREAK:
            if sense.locked:
                pass  # qulflanganda hech narsa sanalmaydi
            else:
                # Yurayotganda kamera yuzni goh ko'rib, goh yo'qotadi: miltillamasin.
                if here != self._seat_seen:
                    self._seat_seen, self._seat_for = here, 0.0
                self._seat_for += dt
                if not self.sit_nag and here and self._seat_for >= self.s.nag_on:
                    self.sit_nag = True
                    ev.append(Event("sit_nag", {"on": True}))
                elif self.sit_nag and not here and self._seat_for >= self.s.nag_off:
                    self.sit_nag = False
                    ev.append(Event("sit_nag", {"on": False}))
            if self.state is State.BREAK and not sense.locked and not self.sit_nag:
                self.remaining = max(0.0, self.remaining - dt)
                self._maybe_warn(ev)
                if self.remaining <= 0:
                    self.sit_nag = False
                    self.overtime = self.break_len
                    self._returned = False
                    self._go(State.BREAK_DONE, now, ev)
                    ev.append(Event("break_done"))

        elif self.state is State.BREAK_DONE:
            self.overtime += dt
            if here and not self._returned:
                self._returned = True
                late = now - self._since
                if late > self.s.return_grace:
                    self._reset_streak(ev)

        return ev

    def _count_work(self, dt: float, now: float, ev: list[Event], focused: bool = True,
                    soft: bool = False) -> None:
        self.remaining = max(0.0, self.remaining - dt)
        self._seg_counted += dt
        if focused:
            self._seg_focus += dt
            self.focus += dt
        self._maybe_warn(ev)
        if self.remaining <= 0 and soft:
            # Kino/o'yin: blur yo'q, faqat "turib keling" bildirishnomasi. Blok qaytadan.
            ev.append(Event("block_done", {"streak": self.streak, "long": False, "soft": True,
                                           "focus": round(self.focus, 1)}))
            self._close_segment(now, ev)
            self._seg_start = now
            self._reset_block()
            return
        if self.remaining <= 0:
            self.streak += 1
            long_ = self.streak % self.s.long_every == 0
            self.break_len = self.s.long_break if long_ else self.s.short_break
            self.remaining = self.break_len
            self._warned = False
            ev.append(Event("block_done", {"streak": self.streak, "long": long_,
                                           "focus": round(self.focus, 1)}))
            self.focus = 0.0
            self._go(State.BREAK, now, ev)

    def _maybe_warn(self, ev: list[Event]) -> None:
        if not self._warned and 0 < self.remaining <= self.s.warn_before:
            self._warned = True
            ev.append(Event("warn", {"state": self.state.value}))

    # ------------------------------------------------------------------ foydalanuvchi
    def dismiss(self, now: float) -> list[Event]:
        """Dam tugagach sichqoncha bosildi: blur yo'qoladi, KUTISH."""
        ev: list[Event] = []
        if self.state is not State.BREAK_DONE:
            return ev
        if not self._returned and now - self._since > self.s.return_grace:
            self._reset_streak(ev)
        if self.break_len == self.s.long_break:
            self.streak = 0  # uzun damdan keyin hisob 0 dan
        ev.append(Event("rest", {"seconds": round(self.overtime, 1)}))
        self._reset_block()
        self._go(State.WAITING, now, ev)
        return ev

    def cut(self, now: float) -> list[Event]:
        """Blokni to'xtatmasdan, shu paytgacha sanalganini alohida bo'lak qilib beradi (23:20 hisoboti)."""
        ev: list[Event] = []
        if self.state is State.WORK:
            self._close_segment(now, ev)
            self._seg_start = now
        return ev

    def refund(self, seconds: float) -> float:
        """Uyqu kech aniqlandi: ko'z yumuq o'tgan vaqtni o'tirish hisobidan qaytaradi."""
        if self.state is not State.WORK or seconds <= 0:
            return 0.0
        back = min(seconds, self._seg_counted, self.s.work - self.remaining)
        self.remaining += back
        self._seg_counted -= back
        cut = min(back, self._seg_focus)
        self._seg_focus -= cut
        self.focus = max(0.0, self.focus - cut)
        return back

    def force_break(self, now: float) -> list[Event]:
        """Trayda 'Hozir dam olish': blokni hozir tugatadi (streak oshmaydi)."""
        ev: list[Event] = []
        if self.state not in (State.WAITING, State.WORK, State.PAUSE):
            return ev
        long_ = (self.streak + 1) % self.s.long_every == 0
        self.break_len = self.s.long_break if long_ else self.s.short_break
        self.remaining = self.break_len
        self._warned = False
        ev.append(Event("block_done", {"streak": self.streak, "long": long_, "forced": True,
                                       "focus": round(self.focus, 1)}))
        self.focus = 0.0
        self._go(State.BREAK, now, ev)
        return ev

    def escape(self, now: float) -> list[Event]:
        """Esc 3 soniya bosib turildi: damni o'tkazib yuborish."""
        ev: list[Event] = []
        if self.state not in (State.BREAK, State.BREAK_DONE):
            return ev
        self.escapes += 1
        self.sit_nag = False
        ev.append(Event("escape", {"count": self.escapes}))
        self._reset_block()
        self._go(State.WAITING, now, ev)
        return ev

    # ------------------------------------------------------------------ ko'rinish
    def clock(self) -> str:
        """Trayda ko'rinadigan soat: 29:41 yoki dam tugagach 6:12."""
        secs = self.overtime if self.state is State.BREAK_DONE else self.remaining
        secs = int(secs + 0.999) if self.state is not State.BREAK_DONE else int(secs)
        return f"{secs // 60}:{secs % 60:02d}"
