"""Ikkala monitorda liquid glass blur + soat (namuna/dizayn.html ning Qt nusxasi).

Blur qanday ishlaydi: dam boshlanganda har bir monitorning rasmi olinadi,
xotirada blurlanadi (diskka yozilmaydi) va sekin-asta ustiga chiqariladi.
Avval aniq rasm chiziladi (u ekranning o'zi bilan bir xil), keyin blur
nusxasi 0 dan 1 gacha shaffoflikda ustiga tushadi: ko'zga ekran "erib"
borayotgandek ko'rinadi. Chiqishda faqat blur nusxa so'nadi va ostidan
jonli ekran ochiladi.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QTransform)
from PySide6.QtWidgets import QLineEdit, QWidget

INK = QColor(245, 247, 251)
INK2 = QColor(245, 247, 251, int(.72 * 255))
MINT = QColor("#9ff0d0")
AMBER = QColor("#ffd27a")

T_IN, T_OUT = 2.8, 3.6          # blur kirishi va chiqishi (dizayndagi --in/--out)
CARD_DELAY, CARD_IN, CARD_OUT = 1.1, 1.6, 1.1
FPS_MS = 16
BANNER_SCALE = .75      # bildirishnomalar dizayndagidan 25% kichik (Botir aka iltimosi)
INK3 = QColor(245, 247, 251, int(.5 * 255))


# --------------------------------------------------------------------------- yordamchilar
def cubic_bezier(x1, y1, x2, y2):
    """CSS cubic-bezier() egri chizig'i: t (vaqt 0..1) -> qiymat."""
    def bx(s): return 3 * x1 * s * (1 - s) ** 2 + 3 * x2 * s * s * (1 - s) + s ** 3
    def by(s): return 3 * y1 * s * (1 - s) ** 2 + 3 * y2 * s * s * (1 - s) + s ** 3

    def f(t: float) -> float:
        if t <= 0: return 0.0
        if t >= 1: return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(30):
            mid = (lo + hi) / 2
            if bx(mid) < t: lo = mid
            else: hi = mid
        return by((lo + hi) / 2)
    return f


VEIL_EASE = cubic_bezier(.45, 0, .2, 1)
CARD_EASE = cubic_bezier(.2, .8, .2, 1)
BANNER_EASE = cubic_bezier(.2, 1.2, .3, 1)


def ease_out(t): return 1 - (1 - max(0, min(1, t))) ** 2


class Anim:
    """Oddiy vaqtga bog'langan animatsiya: a -> b, kechikish va egri bilan."""

    def __init__(self, a=0.0, b=0.0, dur=0.0, delay=0.0, curve=VEIL_EASE):
        self.a, self.b, self.dur, self.curve = a, b, dur, curve
        self.t0 = time.monotonic() + delay

    def value(self) -> float:
        if self.dur <= 0:
            return self.b
        t = (time.monotonic() - self.t0) / self.dur
        return self.a + (self.b - self.a) * self.curve(max(0.0, min(1.0, t)))

    def done(self) -> bool:
        return time.monotonic() >= self.t0 + self.dur


def to_np(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    arr = np.frombuffer(img.constBits(), np.uint8, bpl * h).reshape(h, bpl // 4, 4)
    return arr[:, :w, :3].copy()


def to_pixmap(rgb: np.ndarray) -> QPixmap:
    h, w, _ = rgb.shape
    rgb = np.ascontiguousarray(rgb)
    img = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img)


def soften(rgb: np.ndarray, sigma: float, sat: float = 1.0, bright: float = 1.0,
           down: int = 4) -> np.ndarray:
    """CSS blur()+saturate()+brightness() ga yaqin. Kichraytirib blurlash: tez va silliq."""
    h, w, _ = rgb.shape
    small = cv2.resize(rgb, (max(1, w // down), max(1, h // down)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / down).astype(np.float32)
    gray = small @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    small = gray[..., None] + (small - gray[..., None]) * sat
    small = np.clip(small * bright, 0, 255).astype(np.uint8)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def font(px: float, weight: int, family: str = "Inter") -> QFont:
    f = QFont(family)
    f.setPixelSize(max(1, round(px)))
    f.setWeight(QFont.Weight(weight))
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    try:  # bir xil kenglikdagi raqamlar: soat sakramasin
        f.setFeature(QFont.Tag("tnum"), 1)
    except Exception:
        pass
    return f


_shadow_cache: dict = {}


def shadow_pixmap(path: QPainterPath, blur: float, alpha: float) -> tuple[QPixmap, QPointF]:
    """box-shadow: shaklning yumshoq soyasi (o'lcham bo'yicha keshlanadi)."""
    r = path.boundingRect()
    key = (round(r.width()), round(r.height()), round(blur), round(alpha * 100))
    if key not in _shadow_cache:
        m = int(blur * 1.5)
        w, h = int(r.width()) + 2 * m, int(r.height()) + 2 * m
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(m - r.x(), m - r.y())
        p.fillPath(path, QColor(0, 0, 0, 255))
        p.end()
        a = np.frombuffer(img.constBits(), np.uint8, img.bytesPerLine() * h).reshape(h, -1, 4)[:, :w, 3]
        a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), blur / 2) * alpha
        out = np.zeros((h, w, 4), np.uint8)
        out[..., 3] = np.clip(a, 0, 255).astype(np.uint8)  # premultiplied qora
        q = QImage(out.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
        _shadow_cache[key] = (QPixmap.fromImage(q), QPointF(r.x() - m, r.y() - m))
    pm, off = _shadow_cache[key]
    return pm, off


def paint_glass(p: QPainter, path: QPainterPath, backdrop: QPixmap | None, dim: tuple,
                shadow=(24, 70, .42), opacity: float = 1.0) -> None:
    """Liquid glass: soya, blurlangan orqa fon, qoramtir bo'yoq, yaltiroq va qirra."""
    r = path.boundingRect()
    p.save()
    p.setOpacity(opacity)
    # soya
    if shadow:
        dy, blur, alpha = shadow
        pm, off = shadow_pixmap(path, blur, alpha)
        p.drawPixmap(off + QPointF(0, dy), pm)
    # orqa fon (qurilma koordinatasida, kartochka o'zgarishiga bog'lanmagan)
    p.setClipPath(path)
    if backdrop is not None:
        tr = p.transform()
        p.resetTransform()
        p.drawPixmap(0, 0, backdrop)
        p.setTransform(tr)
    # .dim gradiyenti (150deg)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    a0, a1, a2 = dim
    g.setColorAt(0, QColor(12, 16, 32, int(a0 * 255)))
    g.setColorAt(.5, QColor(12, 16, 32, int(a1 * 255)))
    g.setColorAt(1, QColor(12, 16, 32, int(a2 * 255)))
    p.fillPath(path, g)
    # ::before yuqoridagi yaltiroq
    s = QLinearGradient(r.topLeft(), r.bottomLeft())
    s.setColorAt(0, QColor(255, 255, 255, 41))
    s.setColorAt(.22, QColor(255, 255, 255, 13))
    s.setColorAt(.45, QColor(255, 255, 255, 0))
    p.fillPath(path, s)
    p.setClipping(False)
    # ::after qirra (135deg)
    e = QLinearGradient(r.topLeft(), r.bottomRight())
    e.setColorAt(0, QColor(255, 255, 255, 242))
    e.setColorAt(.35, QColor(255, 255, 255, 20))
    e.setColorAt(.55, QColor(255, 255, 255, 0))
    e.setColorAt(1, QColor(255, 255, 255, 140))
    p.setPen(QPen(e, 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.restore()


def draw_center(p: QPainter, text: str, f: QFont, color: QColor, cx: float, top: float,
                spacing_em: float = 0.0, shadow: bool = True) -> float:
    """Matnni markazga chizadi, keyingi qator uchun pastki chegarani qaytaradi."""
    if spacing_em:
        f = QFont(f)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing_em * f.pixelSize())
    fm = QFontMetricsF(f)
    w = fm.horizontalAdvance(text)
    p.setFont(f)
    base = top + fm.ascent()
    if shadow:  # ikki qavat yumshoq soya: oq fon ustida ham o'qiladi
        p.setPen(QColor(0, 0, 0, 60))
        p.drawText(QPointF(cx - w / 2, base + 2), text)
        p.setPen(QColor(0, 0, 0, 90))
        p.drawText(QPointF(cx - w / 2, base + 1), text)
    p.setPen(color)
    p.drawText(QPointF(cx - w / 2, base), text)
    return top + fm.height()


# --------------------------------------------------------------------------- bitta monitor
class ScreenOverlay(QWidget):
    clicked = Signal()
    picked = Signal(object, bool)   # (bo'lim yoki None, "doim shunday")
    new_category = Signal(str)

    def __init__(self, screen, main: bool):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.scr = screen
        self.scr_name = screen.name()
        self.main = main
        self.absent = False          # yon monitor uzilgan bo'lsa: bu oyna ko'rsatilmaydi
        self.setGeometry(screen.geometry())
        self.cq = screen.geometry().width() / 100  # 1cqw

        self.sharp = self.veil_pm = self.glass_pm = None
        self.veil = Anim()
        self.card = Anim()
        self.leaving = False
        self.sit = False
        self.clickable = False
        # kartochka matni
        self.show_card = main
        self.top, self.num, self.sub = "", "", ""
        self.foot = ""
        self.sub_color = MINT
        self.progress = 1.0
        self.prog_anim = Anim(1.0, 1.0)
        self._prog_t = time.monotonic()
        self.esc = 0.0
        self.esc_vis = Anim()
        # bo'lim tanlash oynasi
        self.pick: dict | None = None
        self.pick_anim = Anim()
        self._hits: list[tuple[QRectF, tuple]] = []
        self._pick_rect = QRectF()
        self.edit: QLineEdit | None = None
        self.setMouseTracking(True)

        self.tick = QTimer(self, interval=FPS_MS, timeout=self._frame)

    # --- boshqaruv
    def rescreen(self) -> bool:
        """Monitorni har gal yangidan topadi: Windows mavzusi, o'lcham o'zgarishi yoki monitor
        o'chib-yonishi eski QScreen ni o'chirib yuboradi (xato: 'QScreen already deleted')."""
        app = QGuiApplication.instance()
        prim = app.primaryScreen()
        if self.main:
            s = prim
        else:
            others = [x for x in app.screens() if x.name() != prim.name()]
            s = next((x for x in others if x.name() == self.scr_name), others[0] if others else None)
        self.absent = s is None
        if s is None:
            return False
        self.scr, self.scr_name = s, s.name()
        self.setScreen(s)
        self.setGeometry(s.geometry())
        self.cq = s.geometry().width() / 100
        return True

    def begin(self) -> None:
        if not self.rescreen():
            return
        dpr = self.scr.devicePixelRatio()
        shot = self.scr.grabWindow(0)
        rgb = to_np(shot.toImage())
        s = 22 * dpr
        veil = soften(rgb, s, 1.7)
        glass = soften(veil, 8 * dpr, 1.3, 1.05)  # oyna orqasi: yana 8px blur
        self.sharp = shot
        self.veil_pm = to_pixmap(veil)
        self.glass_pm = to_pixmap(glass)
        for pm in (self.veil_pm, self.glass_pm):
            pm.setDevicePixelRatio(dpr)
        self.leaving = False
        self.veil = Anim(0, 1, T_IN)
        self.card = Anim(0, 1, CARD_IN, CARD_DELAY, CARD_EASE) if self.show_card else Anim(0, 0)
        self.pick = None
        self.pick_anim = Anim()
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.show()
        self.raise_()
        self.tick.start()

    def end(self) -> None:
        if not self.isVisible() or self.leaving:
            return
        self.leaving = True
        self.clickable = False
        self.veil = Anim(self.veil.value(), 0, T_OUT)
        self.card = Anim(self.card.value(), 0, CARD_OUT, 0, ease_out)
        self.esc_vis = Anim(self.esc_vis.value(), 0, .3, 0, ease_out)
        self.hide_picker()
        self.tick.start()

    def set_card_visible(self, on: bool) -> None:
        if on == self.show_card:
            return
        self.show_card = on
        v = self.card.value()
        self.card = Anim(v, 1, CARD_IN, .2, CARD_EASE) if on else Anim(v, 0, CARD_OUT, 0, ease_out)
        self.tick.start()

    def set_timer(self, top: str, num: str, sub: str, progress: float, sub_color=MINT,
                  sit: bool = False, foot: str = "") -> None:
        self.top, self.num, self.sub, self.foot = top, num, sub, foot
        new = max(0.0, min(1.0, progress))
        if new != self.progress:
            # soat ~4 marta/sek yangilanadi: aylana keyingi qiymatga shu oraliqda silliq oqadi
            now = time.monotonic()
            shown = self.prog_anim.value()
            gap = max(0.1, min(1.0, now - self._prog_t))
            self._prog_t = now
            if abs(new - shown) < 0.15:
                self.prog_anim = Anim(shown, new, gap, 0, lambda t: t)
            else:  # yangi davr yoki 59->0 aylanishi: sakraydi
                self.prog_anim = Anim(new, new)
            self.progress = new
            self.tick.start()
        self.sub_color = AMBER if sit else sub_color
        self.sit = sit
        self.update()

    def set_esc(self, value: float) -> None:
        if (value > 0) != (self.esc > 0):
            v = self.esc_vis.value()
            self.esc_vis = Anim(v, 1 if value > 0 else 0, .3, 0, ease_out)
        self.esc = value
        self.tick.start()

    def _frame(self) -> None:
        self.update()
        if (self.veil.done() and self.card.done() and self.esc_vis.done() and self.pick_anim.done()
                and (self.prog_anim.done() or self.leaving)):
            self.tick.stop()
            if self.leaving:
                self.hide()
                self.sharp = self.veil_pm = self.glass_pm = None
                self.pick = None

    def mousePressEvent(self, e) -> None:
        pos = e.position()
        if self.pick is not None and self.pick_anim.value() > .5 and not self.pick.get("saved"):
            for rect, act in self._hits:
                if rect.contains(pos):
                    self._pick_action(act)
                    return
            if self._pick_rect.contains(pos):
                return  # oyna ichiga bosildi: dam tugamasin
        self.clicked.emit()

    def mouseMoveEvent(self, e) -> None:
        if self.pick is None:
            return
        pos = e.position()
        over = any(r.contains(pos) for r, _ in self._hits)
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)

    # --- bo'lim tanlash
    def show_picker(self, title: str, lines: list[str], cats: list[str], always_label: str) -> None:
        self.pick = {"title": title, "lines": lines, "cats": list(cats), "sel": None,
                     "always": False, "always_label": always_label, "saved": False}
        self.pick_anim = Anim(0, 1, CARD_IN, CARD_DELAY, CARD_EASE)
        self.tick.start()

    def hide_picker(self) -> None:
        self._close_edit(commit=False)
        if self.pick is not None:
            self.pick_anim = Anim(self.pick_anim.value(), 0, CARD_OUT, 0, ease_out)
            self.tick.start()

    def _pick_action(self, act: tuple) -> None:
        pk = self.pick
        if act[0] == "chip":
            pk["sel"] = None if pk["sel"] == act[1] else act[1]
        elif act[0] == "always":
            pk["always"] = not pk["always"]
        elif act[0] == "add":
            self._open_edit(act[1])
        elif act[0] == "save":
            self._close_edit(commit=True)
            pk["saved"] = True
            self.picked.emit(pk["sel"], pk["always"] and pk["sel"] is not None)
            QTimer.singleShot(700, self.hide_picker)
        self.update()

    def _open_edit(self, rect: QRectF) -> None:
        if self.edit is not None:
            return
        cq = self.cq
        e = QLineEdit(self)
        e.setPlaceholderText("Bo'lim nomi")
        e.setFont(font(1.4 * cq, 400))
        r = int(rect.height() / 2)
        e.setStyleSheet(
            f"QLineEdit{{background:rgba(255,255,255,.2);color:white;border:none;"
            f"border-radius:{r}px;padding:0 {int(1.7 * cq)}px;}}")
        e.setGeometry(rect.toRect())
        e.returnPressed.connect(lambda: self._close_edit(commit=True))
        self.edit = e
        e.show()
        self.activateWindow()
        e.setFocus()
        self.update()

    def _close_edit(self, commit: bool) -> None:
        e, self.edit = self.edit, None
        if e is None:
            return
        name = e.text().strip()[:24]
        e.hide()
        e.deleteLater()
        if commit and name and self.pick is not None:
            if name not in self.pick["cats"]:
                self.pick["cats"].append(name)
                self.new_category.emit(name)
            self.pick["sel"] = name
        self.update()

    # --- chizish
    def paintEvent(self, _e) -> None:
        if self.veil_pm is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        v = self.veil.value()
        if not self.leaving:
            p.drawPixmap(0, 0, self.sharp)
            p.setOpacity(v)
        else:
            p.setOpacity(v)
        p.drawPixmap(0, 0, self.veil_pm)
        tint = QColor(40, 26, 0, 41) if self.sit else QColor(12, 16, 30, 26)
        p.fillRect(self.rect(), tint)
        p.setOpacity(1)

        c = self.card.value()
        if c > 0.001 and self.veil_pm is not None:
            self._paint_timer(p, c)
        k = self.pick_anim.value()
        if self.pick is not None and k > 0.001:
            self._paint_picker(p, k)
        else:
            self._hits = []
        e = self.esc_vis.value()
        if self.main and e > 0.001:
            self._paint_esc(p, e)
        p.end()

    def _paint_timer(self, p: QPainter, c: float) -> None:
        cq = self.cq
        d = 30 * cq
        cx, cy = self.width() / 2, self.height() / 2
        p.save()
        sc = .94 + .06 * c
        t = QTransform().translate(cx, cy + (1 - c) * 1.2 * cq).scale(sc, sc).translate(-cx, -cy)
        p.setTransform(t)
        circle = QPainterPath()
        circle.addEllipse(QPointF(cx, cy), d / 2, d / 2)
        # Dizayndagidan biroz qoramtir: orqada oq oyna bo'lsa ham yozuv o'qilsin.
        paint_glass(p, circle, self.glass_pm, (.40, .26, .34), opacity=c)
        p.setOpacity(c)

        # halqa
        s = .92 * d / 100
        r = 48 * s
        ring = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        pen = QPen(QColor(255, 255, 255, 36), 1.6 * s)
        p.setPen(pen)
        p.drawEllipse(ring)
        prog = self.prog_anim.value()
        if prog > 0.001:
            if self.sit:
                brush = AMBER
            else:
                brush = QLinearGradient(ring.topLeft(), ring.bottomRight())
                brush.setColorAt(0, QColor("#ffffff"))
                brush.setColorAt(1, MINT)
            pen = QPen(brush, 1.6 * s)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(ring, 90 * 16, -round(prog * 360 * 16))

        # matn: .t-top / .t-num / .t-sub, orasi .6cqw
        f_top, f_num, f_sub = font(1.25 * cq, 400), font(9.5 * cq, 200), font(1.35 * cq, 500)
        h_top = QFontMetricsF(f_top).height()
        fm_num = QFontMetricsF(f_num)
        h_num = fm_num.capHeight() * 1.08  # line-height .9: faqat raqam bo'yi
        h_sub = QFontMetricsF(f_sub).height()
        gap = .6 * cq
        y = cy - (h_top + h_num + h_sub + 2 * gap) / 2
        draw_center(p, self.top, f_top, INK2, cx, y, .02)
        y += h_top + gap
        # raqamni bosh harf balandligi bo'yicha joylash
        p.setFont(f_num)
        nf = QFont(f_num)
        nf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -.04 * f_num.pixelSize())
        fmn = QFontMetricsF(nf)
        w = fmn.horizontalAdvance(self.num)
        base = y + fm_num.capHeight() + (h_num - fm_num.capHeight()) / 2
        p.setFont(nf)
        p.setPen(QColor(0, 0, 0, 46))
        p.drawText(QPointF(cx - w / 2, base + .2 * cq), self.num)
        p.setPen(INK)
        p.drawText(QPointF(cx - w / 2, base), self.num)
        y += h_num + gap
        y = draw_center(p, self.sub, f_sub, self.sub_color, cx, y)
        if self.foot:  # "30 daqiqadan 24 tasi diqqat bilan"
            draw_center(p, self.foot, font(1.05 * cq, 400), INK3, cx, y + 1.4 * cq)
        p.restore()

    def _paint_picker(self, p: QPainter, c: float) -> None:
        """Bo'lim tanlash oynasi (dizayndagi .pick): sarlavha, dasturlar, chiplar, tugmalar."""
        cq, pk = self.cq, self.pick
        W, px, pt, pb, gap = 40 * cq, 2.8 * cq, 2.6 * cq, 2.4 * cq, 1.6 * cq
        f_h, f_src, f_chip = font(2 * cq, 500), font(1.25 * cq, 400), font(1.4 * cq, 400)
        f_lab, f_save = font(1.3 * cq, 400), font(1.45 * cq, 500)
        fm_chip = QFontMetricsF(f_chip)
        inner = W - 2 * px
        # chiplarni qatorlarga joylash
        chip_h = fm_chip.height() + 1.8 * cq
        items = [("chip", n) for n in pk["cats"]] + [("add", None)]
        rows, x, y = [], 0.0, 0.0
        for kind, name in items:
            if kind == "add":
                w = 14 * cq if self.edit is not None else 3.4 * cq + fm_chip.horizontalAdvance("+ Yangi")
            else:
                w = 1.7 * cq + 1.3 * cq + .7 * cq + fm_chip.horizontalAdvance(name) + 1.7 * cq
            if x > 0 and x + w > inner:
                x, y = 0.0, y + chip_h + .9 * cq
            rows.append((kind, name, QRectF(x, y, w, chip_h)))
            x += w + .9 * cq
        chips_h = y + chip_h
        h_h = QFontMetricsF(f_h).height()
        line_h = 1.25 * cq * 1.5
        src_h = line_h * len(pk["lines"])
        row_h = 2.6 * cq
        save_h = QFontMetricsF(f_save).height() + 2.2 * cq
        H = pt + h_h + gap + src_h + gap + chips_h + gap + row_h + gap + save_h + pb
        cx, cy = self.width() / 2, self.height() / 2
        card = QRectF(cx - W / 2, cy - H / 2, W, H)

        p.save()
        sc = .94 + .06 * c
        t = QTransform().translate(cx, cy + (1 - c) * 1.2 * cq).scale(sc, sc).translate(-cx, -cy)
        p.setTransform(t)
        path = QPainterPath()
        path.addRoundedRect(card, 3 * cq, 3 * cq)
        paint_glass(p, path, self.glass_pm, (.46, .30, .40), opacity=c)
        p.setOpacity(c)
        self._pick_rect = t.mapRect(card)
        hits = []
        X, Y = card.x() + px, card.y() + pt

        def text(s, f, col, x, y):
            fm = QFontMetricsF(f)
            p.setFont(f)
            p.setPen(QColor(0, 0, 0, 70))
            p.drawText(QPointF(x, y + fm.ascent() + 1), s)
            p.setPen(col)
            p.drawText(QPointF(x, y + fm.ascent()), s)

        text(pk["title"], f_h, INK, X, Y)
        Y += h_h + gap
        for i, ln in enumerate(pk["lines"]):
            text(ln, f_src, INK2, X, Y + i * line_h + (line_h - QFontMetricsF(f_src).height()) / 2)
        Y += src_h + gap
        for kind, name, r in rows:
            r = r.translated(X, Y)
            pill = QPainterPath()
            pill.addRoundedRect(r, r.height() / 2, r.height() / 2)
            if kind == "add":
                if self.edit is not None:
                    self.edit.setGeometry(t.mapRect(r).toRect())
                    continue
                p.setPen(QPen(QColor(255, 255, 255, 128), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(pill)
                text("+ Yangi", f_chip, INK, r.x() + 1.7 * cq, r.y() + .9 * cq)
                hits.append((t.mapRect(r), ("add", t.mapRect(r))))
                continue
            on = pk["sel"] == name
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            if on:
                g.setColorAt(0, QColor(255, 255, 255, 90))
                g.setColorAt(1, QColor(255, 255, 255, 70))
            else:
                g.setColorAt(0, QColor(255, 255, 255, 41))
                g.setColorAt(.45, QColor(255, 255, 255, 8))
                g.setColorAt(1, QColor(255, 255, 255, 18))
            p.fillPath(pill, g)
            e = QLinearGradient(r.topLeft(), r.bottomRight())
            e.setColorAt(0, QColor(255, 255, 255, 230))
            e.setColorAt(.4, QColor(255, 255, 255, 25))
            e.setColorAt(1, QColor(255, 255, 255, 120))
            p.setPen(QPen(e, 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(pill)
            d = 1.3 * cq
            dot = QRectF(r.x() + 1.7 * cq, r.center().y() - d / 2, d, d)
            if on:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(dot)
                ck = QPen(QColor("#2b3550"), max(2.0, .14 * cq))
                ck.setCapStyle(Qt.PenCapStyle.RoundCap)
                ck.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(ck)
                ccx, ccy = dot.center().x(), dot.center().y()
                p.drawPolyline([QPointF(ccx - .26 * d, ccy), QPointF(ccx - .06 * d, ccy + .2 * d),
                                QPointF(ccx + .28 * d, ccy - .18 * d)])
            else:
                p.setPen(QPen(QColor(255, 255, 255, 178), 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(dot)
            text(name, f_chip, INK, dot.right() + .7 * cq, r.y() + .9 * cq)
            hits.append((t.mapRect(r), ("chip", name)))
        Y += chips_h + gap
        # "doim shunday yoz" + iOS tugmachasi
        text(pk["always_label"], f_lab, INK2, X, Y + (row_h - QFontMetricsF(f_lab).height()) / 2)
        sw = QRectF(card.right() - px - 4.4 * cq, Y, 4.4 * cq, 2.6 * cq)
        swp = QPainterPath()
        swp.addRoundedRect(sw, sw.height() / 2, sw.height() / 2)
        p.fillPath(swp, QColor("#34c759") if pk["always"] else QColor(255, 255, 255, 56))
        kn = QRectF(sw.x() + .25 * cq + (1.8 * cq if pk["always"] else 0), sw.y() + .25 * cq,
                    2.1 * cq, 2.1 * cq)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawEllipse(kn.translated(0, .1 * cq))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(kn)
        hits.append((t.mapRect(QRectF(X, Y, inner, row_h)), ("always",)))
        Y += row_h + gap
        # Saqlash
        btn = QRectF(X, Y, inner, save_h)
        if pk["saved"]:
            p.setFont(font(1.4 * cq, 500))
            p.setPen(MINT)
            p.drawText(btn, Qt.AlignmentFlag.AlignCenter, "Saqlandi")
        else:
            bp = QPainterPath()
            bp.addRoundedRect(btn, save_h / 2, save_h / 2)
            p.fillPath(bp, QColor(255, 255, 255, 224))
            p.setFont(f_save)
            p.setPen(QColor("#1d2540"))
            p.drawText(btn, Qt.AlignmentFlag.AlignCenter, "Saqlash")
            hits.append((t.mapRect(btn), ("save",)))
        p.restore()
        self._hits = hits

    def _paint_esc(self, p: QPainter, e: float) -> None:
        cq = self.cq
        f = font(1.3 * cq, 400)
        fm = QFontMetricsF(f)
        text = "Esc ni bosib turing"
        bar_w = 10 * cq
        w = 2 * cq + fm.horizontalAdvance(text) + 1.2 * cq + bar_w + 2 * cq
        h = fm.height() + 2 * cq
        x = self.width() / 2 - w / 2
        y = self.height() - 4 * cq - h + (1 - e) * cq
        pill = QPainterPath()
        pill.addRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
        paint_glass(p, pill, self.glass_pm, (.40, .30, .36), shadow=(10, 30, .3), opacity=e)
        p.save()
        p.setOpacity(e)
        draw_center(p, text, f, INK, x + 2 * cq + fm.horizontalAdvance(text) / 2, y + cq)
        bx = x + w - 2 * cq - bar_w
        by = y + h / 2 - .25 * cq
        track = QPainterPath()
        track.addRoundedRect(QRectF(bx, by, bar_w, .5 * cq), .25 * cq, .25 * cq)
        p.fillPath(track, QColor(255, 255, 255, 51))
        p.setClipPath(track)
        p.fillRect(QRectF(bx, by, bar_w * self.esc, .5 * cq), QColor("#ffffff"))
        p.restore()


# --------------------------------------------------------------------------- ogohlantirish
class Banner(QWidget):
    """'1 daqiqa qoldi' xabari: 1-monitorning o'ng yuqori burchagida 4 soniya."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                         Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.WindowTransparentForInput |
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.title = self.text = ""
        self.icon = "1"
        self.backdrop = None
        self.anim = Anim()
        self.fade = Anim()
        self.tick = QTimer(self, interval=FPS_MS, timeout=self._frame)
        self.hide_at = 0.0

    def popup(self, title: str, text: str, icon: str = "1", seconds: float = 4.2) -> None:
        scr = QGuiApplication.primaryScreen()
        g = scr.geometry()
        cq = g.width() / 100
        self.cq = cq
        k = BANNER_SCALE
        self.k = k
        # kenglik matnga moslashadi (kamida dizayndagi o'lcham)
        need = max(QFontMetricsF(font(1.4 * cq * k, 500)).horizontalAdvance(title),
                   QFontMetricsF(font(1.2 * cq * k, 400)).horizontalAdvance(text))
        w = max(28 * cq * k, need + (1.8 + 3.4 + 1.3 + 1.8) * cq * k)
        h = (3.4 * cq + 3 * cq) * k
        m = 40  # soya uchun joy
        self.card = QRectF(m, m, w, h)
        x = g.x() + g.width() - 2.4 * cq * k - w - m
        y = g.y() + 2.4 * cq * k - m
        self.setGeometry(int(x), int(y), int(w + 2 * m), int(h + 2 * m))
        # orqa fonni bir marta olib blurlaymiz
        dpr = scr.devicePixelRatio()
        shot = scr.grabWindow(0, int(x - g.x()), int(y - g.y()), self.width(), self.height())
        rgb = to_np(shot.toImage())
        pm = to_pixmap(soften(rgb, 10 * dpr, 1.6, 1.05, down=2))
        pm.setDevicePixelRatio(dpr)
        self.backdrop = pm
        self.title, self.text, self.icon = title, text, icon
        self.anim = Anim(0, 1, .9, 0, BANNER_EASE)
        self.fade = Anim(0, 1, .6, 0, ease_out)
        self.hide_at = time.monotonic() + seconds
        self.leaving = False
        self.show()
        self.tick.start()

    def _frame(self) -> None:
        if not self.leaving and time.monotonic() >= self.hide_at:
            self.leaving = True
            self.anim = Anim(1, 0, .9, 0, ease_out)
            self.fade = Anim(1, 0, .6, 0, ease_out)
        self.update()
        if self.leaving and self.anim.done():
            self.tick.stop()
            self.hide()

    def paintEvent(self, _e) -> None:
        if self.backdrop is None:
            return
        cq = self.cq * self.k   # banner ichidagi hamma o'lcham kichraytirilgan
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a = self.anim.value()
        o = self.fade.value()
        p.translate(0, -(1 - a) * 1.4 * self.card.height())
        path = QPainterPath()
        path.addRoundedRect(self.card, 2.2 * cq, 2.2 * cq)
        # Oq oynalar ustida ham o'qilsin deb ozgina qoramtir (.dim ga yaqin).
        paint_glass(p, path, self.backdrop, (.40, .28, .36), shadow=(12, 36, .28), opacity=o)
        p.setOpacity(o)
        # belgi
        ic = QRectF(self.card.x() + 1.8 * cq, self.card.y() + 1.5 * cq, 3.4 * cq, 3.4 * cq)
        g = QLinearGradient(ic.topLeft(), ic.bottomRight())
        g.setColorAt(0, QColor("#6ee7c3"))
        g.setColorAt(1, QColor("#2b8f7a"))
        ip = QPainterPath()
        ip.addRoundedRect(ic, .9 * cq, .9 * cq)
        p.fillPath(ip, g)
        fi = font(1.6 * cq, 600)
        p.setFont(fi)
        p.setPen(QColor("#ffffff"))
        p.drawText(ic, Qt.AlignmentFlag.AlignCenter, self.icon)
        # matn
        tx = ic.right() + 1.3 * cq
        fb, fs = font(1.4 * cq, 500), font(1.2 * cq, 400)
        hb, hs = QFontMetricsF(fb).height(), QFontMetricsF(fs).height()
        y = self.card.center().y() - (hb + hs) / 2
        for txt, f, col, hh in ((self.title, fb, INK, hb), (self.text, fs, INK2, hs)):
            p.setFont(f)
            p.setPen(col)
            p.drawText(QPointF(tx, y + QFontMetricsF(f).ascent()), txt)
            y += hh
        p.end()


# --------------------------------------------------------------------------- ikkala monitor
class Overlays:
    """1-monitor (asosiy): taymer. 2-monitor: dam tugagach 'Dam olganingizga' soati."""

    def __init__(self):
        app = QGuiApplication.instance()
        prim = app.primaryScreen()
        self.main = ScreenOverlay(prim, main=True)
        self.sides = [ScreenOverlay(s, main=False) for s in app.screens() if s is not prim]
        self.all = [self.main, *self.sides]
        self.banner = Banner()

    @property
    def active(self) -> bool:
        return self.main.isVisible() and not self.main.leaving

    @property
    def side(self) -> "ScreenOverlay":
        return next((o for o in self.sides if not o.absent), self.main)

    def connect_click(self, fn) -> None:
        for o in self.all:
            o.clicked.connect(fn)

    def begin(self) -> None:
        for o in self.sides:
            o.show_card = False
        for o in self.all:
            o.begin()

    def end(self) -> None:
        for o in self.all:
            o.end()

    def over(self, num: str, progress: float) -> None:
        """Dam tugadi: 2-monitorda soat 5:00 dan oshib sanaydi."""
        for o in [o for o in self.sides if not o.absent] or [self.main]:
            o.hide_picker()
            o.set_timer("Dam olganingizga", num, "Qaytish uchun istalgan joyni bosing",
                        progress, sub_color=INK2)
            o.set_card_visible(True)
        for o in self.all:
            o.setCursor(Qt.CursorShape.PointingHandCursor)
