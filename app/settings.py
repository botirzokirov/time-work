"""Sozlamalar oynasi: vaqtlar, bo'limlar, "Ish" dasturlari, "doim shunday" xotirasi, o'yinlar.

Hammasi config.json ga yoziladi. Vaqtlar keyingi blokdan kuchga kiradi.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

PROTECTED = {"Ish", "O'yin"}   # bular o'chirilmaydi: avtomatik bo'limlar

STYLE = """
QDialog, QWidget { background: #171a22; color: #f5f7fb; font-family: Inter; font-size: 14px; }
QTabWidget::pane { border: 1px solid rgba(255,255,255,.08); border-radius: 10px; top: -1px; }
QTabBar::tab { background: transparent; color: rgba(245,247,251,.6); padding: 8px 14px; border: none; }
QTabBar::tab:selected { color: #f5f7fb; border-bottom: 2px solid #9ff0d0; }
QSpinBox, QListWidget { background: #20242f; border: 1px solid rgba(255,255,255,.1);
    border-radius: 8px; padding: 6px; selection-background-color: #2f4d45; }
QListWidget::item { padding: 6px; border-radius: 6px; }
QPushButton { background: #262b38; border: 1px solid rgba(255,255,255,.12); border-radius: 16px;
    padding: 7px 16px; }
QPushButton:hover { background: #2f3545; }
QPushButton#save { background: #f5f7fb; color: #1d2540; font-weight: 600; border: none; }
QLabel#hint { color: rgba(245,247,251,.55); font-size: 12px; }
"""


def _spin(lo: int, hi: int, val: int, suffix: str) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(val))
    s.setSuffix(suffix)
    return s


class ListEditor(QWidget):
    """Ro'yxat + "Qo'shish" / "O'chirish" tugmalari."""

    def __init__(self, items: list[str], hint: str, ask: str, protected: set[str] = frozenset(),
                 can_add: bool = True):
        super().__init__()
        self.ask, self.protected = ask, protected
        lay = QVBoxLayout(self)
        tip = QLabel(hint)
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.list = QListWidget()
        for it in items:
            self._add_item(it)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        add, rm = QPushButton("+ Qo'shish"), QPushButton("O'chirish")
        add.clicked.connect(self._add)
        rm.clicked.connect(self._remove)
        add.setVisible(can_add)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        lay.addLayout(row)

    def _add_item(self, text: str) -> None:
        it = QListWidgetItem(text)
        if text in self.protected:
            it.setToolTip("Avtomatik bo'lim, o'chirilmaydi")
        self.list.addItem(it)

    def _add(self) -> None:
        text, ok = QInputDialog.getText(self, "Qo'shish", self.ask)
        text = " ".join(text.split())[:40]
        if ok and text and text not in self.values():
            self._add_item(text)

    def _remove(self) -> None:
        for it in self.list.selectedItems():
            if it.text() not in self.protected:
                self.list.takeItem(self.list.row(it))

    def values(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]


class SettingsDialog(QDialog):
    saved = Signal(dict)

    def __init__(self, cfg: dict):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self.cfg = copy.deepcopy(cfg)
        self.setWindowTitle("Time work: sozlamalar")
        self.setStyleSheet(STYLE)
        self.resize(720, 560)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # --- Vaqtlar
        m = self.cfg.get("minutes", {})
        w = QWidget()
        form = QFormLayout(w)
        form.setVerticalSpacing(14)
        self.work = _spin(10, 120, m.get("work", 30), " daqiqa")
        self.short = _spin(1, 30, m.get("short_break", 5), " daqiqa")
        self.long = _spin(5, 60, m.get("long_break", 15), " daqiqa")
        self.every = _spin(2, 10, m.get("long_every", 4), " blokdan keyin")
        form.addRow("O'tirish bloki", self.work)
        form.addRow("Qisqa dam", self.short)
        form.addRow("Uzun dam", self.long)
        form.addRow("Uzun dam", self.every)
        note = QLabel("Yangi vaqtlar keyingi blokdan boshlab ishlaydi.")
        note.setObjectName("hint")
        form.addRow(note)
        tabs.addTab(w, "Vaqtlar")

        # --- Bo'limlar
        self.cats = ListEditor(self.cfg.get("categories", []),
                               "Dam paytida 2-monitorda chiqadigan bo'limlar. \"Ish\" va \"O'yin\" "
                               "avtomatik, ular o'chirilmaydi.", "Yangi bo'lim nomi:", PROTECTED)
        tabs.addTab(self.cats, "Bo'limlar")

        # --- Ish dasturlari
        self.work_apps = ListEditor(self.cfg.get("auto", {}).get("Ish", []),
                                    "Shu dastur yoki saytlarda o'tgan vaqt so'ralmaydi, o'zi \"Ish\" "
                                    "bo'lib yoziladi. Nomi hisobotdagidek bo'lsin "
                                    "(masalan: Claude, Premiere Pro, YouTube).", "Dastur yoki sayt nomi:")
        tabs.addTab(self.work_apps, "Ish dasturlari")

        # --- "Doim shunday"
        self.always = ListEditor([f"{k} → {v}" for k, v in self.cfg.get("always", {}).items()],
                                 "Dam paytida \"doim shunday yoz\" bilan saqlanganlar. O'chirsangiz, "
                                 "keyingi safar yana so'raladi.", "", can_add=False)
        tabs.addTab(self.always, "Eslab qolinganlar")

        # --- O'yinlar
        self.games = ListEditor(self.cfg.get("games", []),
                                "Steam o'yinlari o'zi taniladi. Boshqa o'yinlarning exe nomini yozing "
                                "(masalan: FortniteClient-Win64-Shipping.exe).", "O'yin exe nomi:")
        tabs.addTab(self.games, "O'yinlar")

        row = QHBoxLayout()
        row.addStretch(1)
        cancel, save = QPushButton("Bekor qilish"), QPushButton("Saqlash")
        save.setObjectName("save")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        row.addWidget(cancel)
        row.addWidget(save)
        root.addLayout(row)

    def result_cfg(self) -> dict:
        c = copy.deepcopy(self.cfg)
        c["minutes"] = {**c.get("minutes", {}), "work": self.work.value(),
                        "short_break": self.short.value(), "long_break": self.long.value(),
                        "long_every": self.every.value()}
        cats = self.cats.values()
        for p in ("Ish", "O'yin"):
            if p not in cats:
                cats.insert(0 if p == "Ish" else len(cats), p)
        c["categories"] = cats
        c.setdefault("auto", {})["Ish"] = self.work_apps.values()
        keep = set(self.always.values())
        c["always"] = {k: v for k, v in c.get("always", {}).items() if f"{k} → {v}" in keep}
        c["games"] = self.games.values()
        return c

    def _save(self) -> None:
        self.saved.emit(self.result_cfg())
        self.accept()
