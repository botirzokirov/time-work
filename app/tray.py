"""Tray belgisi: qolgan daqiqalar, holat rangi va menyu."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal, QObject
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap,
                           QTransform)
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .timer import State

# Rang = hozir nima sanalyapti (taymer holati + diqqat)
MOODS = {
    "focus": "#7ee8b5",    # yashil: stulda va ekranga qarayapti (o'tirish + diqqat)
    "away": "#ffd27a",     # sariq: stulda, lekin chetga qarayapti (faqat o'tirish)
    "idle": "#9aa3b5",     # kulrang: stul bo'sh / uxlayapti / kutyapti
    "soft": "#c59bff",     # binafsha: kino yoki o'yin (faqat bildirishnoma)
    "rest": "#8fb8ff",     # ko'k: dam
    "off": "#ff8a8a",      # qizil: qo'ng'iroq / kamera o'chirilgan
}

LABELS = {
    State.WORK: "Ish",
    State.PAUSE: "Pauza",
    State.WAITING: "Kutyapti",
    State.BREAK: "Dam",
    State.BREAK_DONE: "Dam tugadi",
    State.EXCLUDED: "Chetlangan",
}


def _digits(size: int, text: str) -> QPainterPath:
    """Raqamni belgining o'rtasiga, iloji boricha katta qilib joylaydi (2-namuna)."""
    f = QFont("Bahnschrift")
    f.setPixelSize(round(size * .92))
    f.setWeight(QFont.Weight.Bold)
    f.setStretch(QFont.Stretch.SemiCondensed)
    path = QPainterPath()
    path.addText(0, 0, f, text)
    b = path.boundingRect()
    room = size * .86                       # chetidan ozgina joy qolsin
    k = min(1.0, room / max(b.width(), 1), room / max(b.height(), 1))
    if k < 1.0:                             # 3 xonali son yoki keng belgi: kichraytiramiz
        path = QTransform().scale(k, k).map(path)
        b = path.boundingRect()
    path.translate((size - b.width()) / 2 - b.x(), (size - b.height()) / 2 - b.y())
    return path


def make_icon(text: str, color: str) -> QIcon:
    """Rejim rangidagi kvadrat, ichida to'q, katta raqam: 16 pikselda ham o'qiladi."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * .22, size * .22)
        p.setBrush(QColor("#10141f"))
        p.drawPath(_digits(size, text))
        p.end()
        icon.addPixmap(pm)
    return icon


class Tray(QObject):
    toggle_camera = Signal(bool)   # True = kamera o'chirildi (chetlash)
    break_now = Signal()
    quit = Signal()
    open_settings = Signal()
    toggle_autostart = Signal(bool)

    def __init__(self):
        super().__init__()
        self.icon = QSystemTrayIcon()
        self.menu = QMenu()
        self.status = QAction("…")
        self.status.setEnabled(False)
        self.extra = QAction("")
        self.extra.setEnabled(False)
        self.off = QAction("Kamerani o'chirish (taymer to'xtaydi)", checkable=True)
        self.off.toggled.connect(self.toggle_camera.emit)
        self.brk = QAction("Hozir dam olish")
        self.brk.triggered.connect(self.break_now.emit)
        self.cfg = QAction("Sozlamalar…")
        self.cfg.triggered.connect(self.open_settings.emit)
        self.auto = QAction("Windows bilan yonsin", checkable=True)
        self.auto.toggled.connect(self.toggle_autostart.emit)
        bye = QAction("Chiqish")
        bye.triggered.connect(self.quit.emit)
        for a in (self.status, self.extra):
            self.menu.addAction(a)
        self.menu.addSeparator()
        for a in (self.off, self.brk):
            self.menu.addAction(a)
        self.menu.addSeparator()
        for a in (self.cfg, self.auto):
            self.menu.addAction(a)
        self.menu.addSeparator()
        self.menu.addAction(bye)
        self._actions = [self.status, self.extra, self.off, self.brk, self.cfg, self.auto, bye]
        self.icon.setContextMenu(self.menu)
        self._last = None
        self.icon.show()

    def update(self, state: State, clock: str, extra: str = "", mood: str = "idle",
               label: str | None = None) -> None:
        minutes = clock.split(":")[0]
        short = "–" if state is State.EXCLUDED else (minutes if minutes != "0" else clock.split(":")[1])
        key = (mood, short)
        if key != self._last:
            self._last = key
            self.icon.setIcon(make_icon(short, MOODS[mood]))
        label = label or f"{LABELS[state]}: {clock}"
        self.icon.setToolTip(f"Time work\n{label}" + (f"\n{extra}" if extra else ""))
        self.status.setText(label)
        self.extra.setText(extra)
        self.extra.setVisible(bool(extra))
