"""Kamera: yuz bormi va ekranga qarayaptimi.

Kadrlar faqat xotirada tahlil qilinadi, hech qayerga saqlanmaydi va yuborilmaydi.
Qorong'ida yuz topilmasa, klaviatura/sichqoncha faolligi zaxira belgi bo'ladi.
"""
from __future__ import annotations

import ctypes
import math
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import (FaceLandmarker, FaceLandmarkerOptions,
                                           RunningMode)

MODEL = Path(__file__).with_name("models") / "face_landmarker.task"


@dataclass
class Look:
    present: bool          # yuz ko'rindi (yoki qorong'ida klaviatura zaxirasi)
    looking: bool          # bosh ekranlar tomonga qaragan
    face: bool             # aynan kamera yuzni ko'rdi
    yaw: float = 0.0       # chap/o'ng burilish, gradus (+ o'ngga)
    pitch: float = 0.0     # yuqori/past, gradus (+ yuqoriga)
    light: float = 0.0     # kadr yorug'ligi 0..255
    by_input: bool = False  # zaxira belgi ishladi
    eyes: float = 0.0       # mediapipe blendshape: yumuqlik 0..1 (suyanganda ishonchsiz)
    ear: float = 0.0        # ko'z ochiqligi (Eye Aspect Ratio): kichik = yumuq
    closed: bool = False    # ko'z yumuq (EAR + bosh burchagi bo'yicha)


@dataclass
class LookLimits:
    # 2026-11-14 sinovi (Logi C270, 2 x 27"): monitorlar yaw -5..+18, pitch +2..+13;
    # chapga tashqari -54, o'ngga tashqari +32, klaviatura -9, telefon -17 (pitch).
    yaw_left: float = -16
    yaw_right: float = 26
    pitch_down: float = -8   # telefon/klaviatura chegaradan tashqarida
    pitch_up: float = 22
    typing_recent: float = 5  # yuz bor + shuncha soniyada yozgan = ekranda ishlayapti
    yaw_zero: float = 0      # kamera markazda bo'lmasa, sozlash uchun
    pitch_zero: float = 0
    dark: float = 40         # shundan qorong'i kadr = "qorong'i"
    input_recent: float = 15  # zaxira: shuncha soniya ichida klaviatura bosilgan
    # 2026-11-14 ko'z sinovi: ochiq 0.23, yumuq (ekranga) 0.10, yumuq (suyanib, pitch +37) 0.15,
    # telefon 0.17 (pitch -9). Suyanganda bosh orqaga ketadi: shu bilan telefondan ajraladi.
    ear_closed: float = 0.13
    ear_closed_back: float = 0.18
    pitch_back: float = 25


def idle_seconds() -> float:
    """Windows: oxirgi klaviatura/sichqoncha harakatidan beri o'tgan vaqt."""
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0


# Yuz to'ridagi ko'z nuqtalari: (yuqori, past) juftlari va (chet, chet)
_EYES = (
    ((160, 144), (159, 145), (158, 153), (33, 133)),     # chap ko'z
    ((385, 380), (386, 374), (387, 373), (362, 263)),    # o'ng ko'z
)


def eye_aspect_ratio(lm, w: int, h: int) -> float:
    """Ikkala ko'zning o'rtacha EAR: qovoqlar orasidagi masofa / ko'z kengligi."""
    def d(a, b):
        return math.hypot((lm[a].x - lm[b].x) * w, (lm[a].y - lm[b].y) * h)
    vals = []
    for v1, v2, v3, (c1, c2) in _EYES:
        width = d(c1, c2)
        if width > 1e-6:
            vals.append((d(*v1) + d(*v2) + d(*v3)) / (3 * width))
    return sum(vals) / len(vals) if vals else 0.0


def head_angles(matrix) -> tuple[float, float]:
    """Yuzning 4x4 o'zgartirish matritsasidan (yaw, pitch) gradusda."""
    r = matrix
    # Belgilar sinovda tekshirildi: yaw + = o'ngga, pitch + = yuqoriga.
    yaw = -math.degrees(math.atan2(r[0][2], r[2][2]))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, r[1][2]))))
    return yaw, pitch


class Presence:
    def __init__(self, camera: int = 0, limits: LookLimits | None = None):
        self.limits = limits or LookLimits()
        self.camera = camera
        self.cap: cv2.VideoCapture | None = None
        self.marker: FaceLandmarker | None = None
        self._t0 = time.monotonic()

    # Kamera faqat kerak paytda ochiq turadi (qulflanganda bo'shatiladi).
    def open(self) -> bool:
        if self.cap is None:
            cap = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap.release()
                return False
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.cap = cap
        if self.marker is None:
            opts = FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(MODEL)),
                running_mode=RunningMode.VIDEO,
                num_faces=1,
                min_face_detection_confidence=0.5,
                min_tracking_confidence=0.5,
                output_facial_transformation_matrixes=True,
                output_face_blendshapes=True,
            )
            self.marker = FaceLandmarker.create_from_options(opts)
        return True

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        if self.marker is not None:
            self.marker.close()
            self.marker = None

    def grab(self):
        """Bitta kadr (BGR). Kamera bufferida eski kadr qolmasin deb 1 tasini tashlaymiz."""
        if not self.open():
            return None
        self.cap.grab()
        ok, frame = self.cap.read()
        return frame if ok else None

    def analyze(self, frame) -> Look:
        lim = self.limits
        light = float(frame.mean())
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts = int((time.monotonic() - self._t0) * 1000)
        res = self.marker.detect_for_video(image, ts)

        if res.face_landmarks and res.facial_transformation_matrixes:
            yaw, pitch = head_angles(res.facial_transformation_matrixes[0])
            yaw -= lim.yaw_zero
            pitch -= lim.pitch_zero
            looking = (lim.yaw_left <= yaw <= lim.yaw_right and
                       lim.pitch_down <= pitch <= lim.pitch_up)
            typing = False
            if not looking and idle_seconds() < lim.typing_recent:
                looking = typing = True  # klaviaturaga qarab yozyapti
            h_, w_ = frame.shape[:2]
            ear = eye_aspect_ratio(res.face_landmarks[0], w_, h_)
            eyes = 0.0
            if res.face_blendshapes:
                sc = {c.category_name: c.score for c in res.face_blendshapes[0]}
                eyes = min(sc.get("eyeBlinkLeft", 0.0), sc.get("eyeBlinkRight", 0.0))
            closed = ear < lim.ear_closed or (pitch > lim.pitch_back and ear < lim.ear_closed_back)
            return Look(True, looking, True, round(yaw, 1), round(pitch, 1), round(light),
                        by_input=typing, eyes=round(eyes, 2), ear=round(ear, 3), closed=closed)

        # Yuz yo'q. Qorong'i bo'lsa va klaviatura ishlatilayotgan bo'lsa: shu yerda.
        if light < lim.dark and idle_seconds() < lim.input_recent:
            return Look(True, True, False, light=round(light), by_input=True)
        return Look(False, False, False, light=round(light))

    def read(self) -> Look | None:
        frame = self.grab()
        return None if frame is None else self.analyze(frame)


class SleepWatch:
    """Kreslada uxlab qolishni aniqlaydi: oxirgi `window` soniyaning `share` qismida
    ko'z yumuq va klaviatura/sichqoncha `window` soniya tinch. Ko'z ochilsa yoki
    tugma bosilsa darhol uyg'ongan hisoblanadi."""

    def __init__(self, window: float = 60.0, share: float = 0.8):
        from collections import deque
        self.window, self.share = window, share
        self.log = deque()
        self.asleep = False
        self.closed_secs = 0.0

    def reset(self) -> None:
        self.log.clear()
        self.asleep = False

    def update(self, now: float, seen_at: float, face: bool, closed: bool, idle: float) -> bool:
        if not self.log or seen_at > self.log[-1][0]:
            self.log.append((seen_at, face and closed))
        while self.log and now - self.log[0][0] > self.window:
            self.log.popleft()
        if self.asleep:
            if (face and not closed) or idle < 2:
                self.reset()
            return self.asleep
        span = now - self.log[0][0] if self.log else 0
        part = sum(c for _, c in self.log) / len(self.log) if self.log else 0
        self.asleep = span >= self.window - 2 and part >= self.share and idle >= self.window
        if self.asleep:  # ko'z yumuq bo'lgan taxminiy soniyalar (taymerga qaytariladi)
            self.closed_secs = span * part
        return self.asleep
