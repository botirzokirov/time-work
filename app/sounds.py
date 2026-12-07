"""Ovoz: "C" varianti, ikki notali chime (E5 -> B5, sinus, yumshoq so'nish).

Dizayn namunasidagi Web Audio kodi bilan bir xil: har nota + bir oktava yuqori
yengil obertoni. WAV bir marta yasaladi va winsound bilan fonda chalinadi.
"""
from __future__ import annotations

import wave
import winsound
from pathlib import Path

import numpy as np

RATE = 44100
CHIME = Path(__file__).with_name("sounds") / "chime.wav"

# (chastota Hz, boshlanish s, davomiylik s, balandlik)
NOTES = [
    (659, 0.00, 0.6, 0.22), (1318, 0.00, 0.4, 0.05),   # E5 + oberton
    (988, 0.18, 0.9, 0.22), (1976, 0.18, 0.5, 0.05),   # B5 + oberton
]


def render(notes=NOTES, rate: int = RATE) -> np.ndarray:
    total = max(t0 + d for _, t0, d, _ in notes) + 0.08
    out = np.zeros(int(total * rate))
    for f, t0, d, v in notes:
        n = int(d * rate)
        t = np.arange(n) / rate
        attack = np.minimum(t / 0.01, 1.0)                     # 10 ms kirish
        decay = np.exp(np.log(0.0001 / v) * t / d)            # v -> 0.0001 eksponent
        env = np.where(t < 0.01, attack * v, v * decay)
        i = int(t0 * rate)
        out[i:i + n] += np.sin(2 * np.pi * f * t) * env
    return out


def ensure(path: Path = CHIME) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        pcm = (np.clip(render(), -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm.tobytes())
    return path


def chime() -> None:
    winsound.PlaySound(str(ensure()), winsound.SND_FILENAME | winsound.SND_ASYNC)


if __name__ == "__main__":
    import time
    chime()
    time.sleep(1.3)
