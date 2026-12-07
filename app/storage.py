"""SQLite: data/timework.db. Ish bloklari, dasturlar bo'yicha vaqt, dam olishlar, o'yinlar.

`synced` ustuni 5-bosqich uchun: planer botga yuborilganlar 1 bo'ladi.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "timework.db"
UNSURE = "Noaniq"

SCHEMA = """
CREATE TABLE IF NOT EXISTS blocks (
    id INTEGER PRIMARY KEY,
    start REAL NOT NULL,            -- unix vaqt
    end REAL NOT NULL,
    seconds REAL NOT NULL,          -- stulda o'tirilgan vaqt (blurga sanalgan)
    focus REAL NOT NULL DEFAULT 0,  -- shundan ekranga qaralgani (diqqat)
    status TEXT NOT NULL,           -- done | lost | forced | soft (kino/o'yin) | part (23:20 kesimi)
    synced INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY,
    block_id INTEGER NOT NULL REFERENCES blocks(id),
    app TEXT NOT NULL,
    category TEXT NOT NULL,
    seconds REAL NOT NULL,
    asked INTEGER NOT NULL DEFAULT 0 -- 1 = foydalanuvchidan so'raladigan (avtomatik emas)
);
CREATE TABLE IF NOT EXISTS breaks (
    id INTEGER PRIMARY KEY,
    block_id INTEGER REFERENCES blocks(id),
    start REAL NOT NULL,
    end REAL NOT NULL,
    planned REAL NOT NULL,
    rest REAL NOT NULL,             -- haqiqiy dam (oshib ketgani bilan)
    escaped INTEGER NOT NULL DEFAULT 0,
    synced INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    start REAL NOT NULL,
    end REAL NOT NULL,
    seconds REAL NOT NULL,
    name TEXT,
    synced INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS usage_block ON usage(block_id);
CREATE INDEX IF NOT EXISTS blocks_start ON blocks(start);
"""


class Storage:
    def __init__(self, path: Path = DB):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(blocks)")}
        if "focus" not in cols:  # eski baza: ustun qo'shamiz
            self.db.execute("ALTER TABLE blocks ADD COLUMN focus REAL NOT NULL DEFAULT 0")
            self.db.commit()

    def close(self) -> None:
        self.db.close()

    def add_block(self, start: float, end: float, seconds: float, status: str,
                  known: dict[str, tuple[str, float]], unknown: dict[str, float],
                  focus: float = 0.0) -> int:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO blocks(start, end, seconds, focus, status) VALUES (?,?,?,?,?)",
                (start, end, round(seconds, 1), round(focus, 1), status))
            bid = int(cur.lastrowid or 0)
            self.db.executemany(
                "INSERT INTO usage(block_id, app, category, seconds, asked) VALUES (?,?,?,?,0)",
                [(bid, app, cat, round(s, 1)) for app, (cat, s) in known.items()])
            self.db.executemany(
                "INSERT INTO usage(block_id, app, category, seconds, asked) VALUES (?,?,?,?,1)",
                [(bid, app, UNSURE, round(s, 1)) for app, s in unknown.items()])
        return bid

    def set_category(self, block_id: int, category: str) -> None:
        """Bo'lim tanlash oynasidagi javob: so'ralgan hamma vaqt shu bo'limga (qayta yuboriladi)."""
        with self.db:
            self.db.execute("UPDATE usage SET category=? WHERE block_id=? AND asked=1",
                            (category, block_id))
            self.db.execute("UPDATE blocks SET synced=0 WHERE id=?", (block_id,))

    # ---------- planer botga yuborish (app/sync.py) ----------
    def unsynced(self, limit: int = 200) -> tuple[list[dict], list[dict]]:
        blocks = []
        for bid, start, end, secs, focus, status in self.db.execute(
                "SELECT id, start, end, seconds, focus, status FROM blocks WHERE synced=0 ORDER BY id LIMIT ?",
                (limit,)).fetchall():
            usage = [{"app": a, "category": c, "seconds": s} for a, c, s in self.db.execute(
                "SELECT app, category, seconds FROM usage WHERE block_id=?", (bid,)).fetchall()]
            blocks.append({"id": bid, "start": start, "end": end, "seconds": secs, "focus": focus,
                           "status": status, "usage": usage})
        breaks = [{"id": i, "start": s, "planned": p, "rest": r, "escaped": bool(e)}
                  for i, s, p, r, e in self.db.execute(
                      "SELECT id, start, planned, rest, escaped FROM breaks WHERE synced=0 ORDER BY id LIMIT ?",
                      (limit,)).fetchall()]
        return blocks, breaks

    def mark_synced(self, block_ids, break_ids) -> None:
        with self.db:
            self.db.executemany("UPDATE blocks SET synced=1 WHERE id=?", [(int(i),) for i in block_ids])
            self.db.executemany("UPDATE breaks SET synced=1 WHERE id=?", [(int(i),) for i in break_ids])

    def add_break(self, block_id: int | None, start: float, end: float, planned: float,
                  rest: float, escaped: bool) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO breaks(block_id, start, end, planned, rest, escaped) VALUES (?,?,?,?,?,?)",
                (block_id, start, end, planned, round(rest, 1), int(escaped)))

    def add_game(self, start: float, end: float, seconds: float, name: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO games(start, end, seconds, name) VALUES (?,?,?,?)",
                            (start, end, round(seconds, 1), name))

    def day(self, when: float | None = None) -> dict:
        """Kun xulosasi: bo'limlar bo'yicha soniyalar, dam soni, Esc soni."""
        t = time.localtime(when or time.time())
        start = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
        end = start + 86400
        cats = dict(self.db.execute(
            "SELECT u.category, SUM(u.seconds) FROM usage u JOIN blocks b ON b.id=u.block_id "
            "WHERE b.start>=? AND b.start<? GROUP BY u.category", (start, end)).fetchall())
        game = self.db.execute("SELECT COALESCE(SUM(seconds),0) FROM games WHERE start>=? AND start<?",
                               (start, end)).fetchone()[0]
        if game:
            cats["O'yin"] = cats.get("O'yin", 0) + game
        sit, focus = self.db.execute(
            "SELECT COALESCE(SUM(seconds),0), COALESCE(SUM(focus),0) FROM blocks "
            "WHERE start>=? AND start<?", (start, end)).fetchone()
        rests, escs = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(escaped),0) FROM breaks WHERE start>=? AND start<?",
            (start, end)).fetchone()
        return {"categories": cats, "breaks": rests, "escapes": escs, "sit": sit, "focus": focus}
