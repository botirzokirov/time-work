"""Kamera sinovi: ekranda ko'rsatma chiqadi, siz bajarasiz, dastur burchaklarni yozib oladi.

Ishga tushirish:  .venv\\Scripts\\python tools\\kamera_sinov.py [natija.json]
Kadrlar saqlanmaydi: faqat raqamlar (yaw, pitch, yuz bor/yo'q) yoziladi.
Q yoki Esc: chiqish.
"""
import json
import statistics
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.presence import Presence  # noqa: E402

STEPS = [
    ("tayyor", "Tayyorlaning: kameraga qarab o'tiring"),
    ("mon1", "1-monitor (asosiy) markaziga qarang"),
    ("mon2", "2-monitor markaziga qarang"),
    ("mon1_corner", "1-monitorning chetki pastki burchagiga qarang"),
    ("mon2_corner", "2-monitorning chetki pastki burchagiga qarang"),
    ("keyboard", "Klaviaturaga qarang"),
    ("phone", "Telefoningizga qarang (qo'lda, tizzada)"),
    ("away_left", "Chapga, ekrandan butunlay tashqariga qarang"),
    ("away_right", "O'ngga, ekrandan butunlay tashqariga qarang"),
    ("eyes_closed", "Kreslaga suyanib, ko'zingizni yumib turing"),
    ("phone_long", "Yana telefonga qarang (yozib ko'ring)"),
    ("stand", "Turing va kameradan chiqib keting"),
    ("back", "Qaytib o'tiring"),
]
EYE_STEPS = [
    ("tayyor", "Tayyorlaning: ekranga qarab o'tiring"),
    ("open_screen", "Ekranga qarab turing (ko'z ochiq)"),
    ("closed_screen", "Ekranga yuzlanib, ko'zingizni YUMING"),
    ("closed_back", "Kreslaga suyanib, ko'zingizni YUMING"),
    ("phone", "Telefonda yozing / o'qing"),
    ("phone_low", "Telefonni tizzada tutib o'qing"),
    ("back", "Ekranga qayting"),
]
STEP_SEC = 8
SKIP_SEC = 2  # har bosqich boshida odam harakatlanyapti, hisobga olinmaydi


def main(out: Path):
    p = Presence()
    if not p.open():
        print("Kamera ochilmadi")
        return
    win = "Time work - kamera sinovi"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win, 960, 720)
    cv2.setWindowProperty(win, cv2.WND_PROP_TOPMOST, 1)

    data = {k: [] for k, _ in STEPS}
    t0 = time.monotonic()
    while True:
        el = time.monotonic() - t0
        i = int(el // STEP_SEC)
        if i >= len(STEPS):
            break
        key, text = STEPS[i]
        frame = p.grab()
        if frame is None:
            continue
        look = p.analyze(frame)
        if el - i * STEP_SEC >= SKIP_SEC:
            data[key].append({"face": look.face, "looking": look.looking,
                              "yaw": look.yaw, "pitch": look.pitch, "light": look.light,
                              "eyes": look.eyes, "ear": look.ear})

        view = cv2.flip(frame, 1)
        view = cv2.resize(view, (960, 720))
        color = (80, 200, 80) if look.looking else ((0, 170, 255) if look.present else (60, 60, 230))
        status = "QARAYAPTI" if look.looking else ("CHETGA" if look.present else "YO'Q")
        cv2.rectangle(view, (0, 0), (960, 120), (20, 20, 20), -1)
        cv2.putText(view, f"{i + 1}/{len(STEPS)}  {text}", (20, 45),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        left = STEP_SEC - (el - i * STEP_SEC)
        cv2.putText(view, f"{status}  yaw {look.yaw:+.0f} pitch {look.pitch:+.0f} EAR {look.ear:.2f}  {left:.0f} s",
                    (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
        cv2.imshow(win, view)
        if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
            break
    p.close()
    cv2.destroyAllWindows()

    summary = {}
    for key, rows in data.items():
        faces = [r for r in rows if r["face"]]
        summary[key] = {
            "n": len(rows),
            "face_pct": round(100 * len(faces) / len(rows)) if rows else 0,
            "yaw": [round(min(r["yaw"] for r in faces)), round(statistics.median(r["yaw"] for r in faces)),
                    round(max(r["yaw"] for r in faces))] if faces else None,
            "pitch": [round(min(r["pitch"] for r in faces)), round(statistics.median(r["pitch"] for r in faces)),
                      round(max(r["pitch"] for r in faces))] if faces else None,
            "light": round(statistics.median(r["light"] for r in rows)) if rows else None,
            "ear": [round(min(r["ear"] for r in faces), 3), round(statistics.median(r["ear"] for r in faces), 3),
                    round(max(r["ear"] for r in faces), 3)] if faces else None,
            "eyes": [round(min(r["eyes"] for r in faces), 2), round(statistics.median(r["eyes"] for r in faces), 2),
                     round(max(r["eyes"] for r in faces), 2)] if faces else None,
        }
    out.write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--koz"]
    if "--koz" in sys.argv:
        STEPS[:] = EYE_STEPS
    main(Path(args[0]) if args else Path("kamera_sinov.json"))
