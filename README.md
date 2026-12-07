# Time work

**A Windows app that uses your webcam to stop you from sitting at the computer for too long.**

After 30 minutes of sitting, Time work covers all your monitors with a soft "liquid glass" blur and
asks you to stand up and walk for 5 minutes. The break only counts while your chair is actually empty.
Your work time is split into categories (Work, Study, Hobby...) so you can see where your day went.

I built it for myself. I'm a content creator who spends long hours editing video and learning to code,
and I kept forgetting to move. It's my first published project, written with the help of Claude.

> 🇺🇿 O'zbekcha: [README.uz.md](README.uz.md)

## Privacy first

Camera frames are **never saved and never sent anywhere**. They are analysed in memory only
(MediaPipe face landmarks) and immediately discarded. Statistics stay in a local SQLite file.

## How it works

| Situation | What Time work does |
|---|---|
| **Sitting** | Your face is visible and your eyes are open: the 30-minute block counts down. |
| **Focus** | Only the time you actually look at the screen. Shown in the report ("24 of 30 minutes focused"). |
| **Stepped away** | The block is kept for up to 2 minutes, then it starts again from 30:00. |
| **Dozing off** | Eyes closed and keyboard idle for most of the last minute: nothing is counted. |
| **Break** | Counts only while the chair is empty. Sit back down early and the break clock stops. |
| **Long break** | 15 minutes after 4 blocks in a row. |
| **Emergency exit** | Hold `Esc` for 3 seconds during a break to skip it. |
| **Movies / games** | Full-screen player or a Steam game: no blur, just a small reminder every 30 minutes. |
| **Video calls** | Zoom, Meet or Teams open: the timer pauses and the camera is released. |
| **Locked PC** | `Win+L`: nothing is counted and the camera is released. |

## Tray icon

The number shows the minutes left until the blur. Colour: 🟢 working on screen · 🟡 seated but looking
away · ⚪ away or asleep · 🟣 movie/game · 🔵 break · 🔴 call or camera off.

Right-click menu: turn the camera off, take a break now, **Settings…**, **Start with Windows**, quit.

## Install

Requires Windows 10/11, Python 3.12 and any webcam.

```powershell
git clone https://github.com/botirzokirov/time-work.git
cd time-work
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw -m app.main
```

To start it automatically, choose **Start with Windows** in the tray menu.

All settings (block lengths, categories, which apps count as "Work", extra games) are in the
**Settings…** window and saved in `config.json`.

### Optional: send reports to your own server

Copy `.env.example` to `.env` and fill in `TIMEWORK_URL` and `TIMEWORK_KEY`. Each finished block is
then POSTed as JSON (queued while offline). I use it to feed my personal Telegram planner bot.
Without `.env`, everything stays on your computer.

## For developers

- `app/timer.py` state machine · `presence.py` camera and face analysis · `camguard.py` lock / calls /
  games / movies · `activity.py` app → category · `overlay.py` blur · `tray.py` · `storage.py` (SQLite) ·
  `sync.py` optional server sync · `settings.py` · `autostart.py`
- Tests: `.venv\Scripts\python -m pytest -q`
- Camera calibration helper: `python tools\kamera_sinov.py` (`--koz` for the eye test)
- Quick test mode: `python -m app.main --tez` (90 s work, 20 s break)

The UI text is in Uzbek for now. Translations are welcome!

## Credits

- Face model: [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker)
  (Google, Apache 2.0), bundled in `app/models/`.
- Built with [Claude](https://claude.ai) as my coding partner.

## License

MIT, see [LICENSE](LICENSE).
