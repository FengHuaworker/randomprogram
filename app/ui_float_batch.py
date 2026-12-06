# -*- coding: utf-8 -*-
"""人数步进器 + 批量抽号窗（从悬浮球长按 3 秒弹出）。

单独成文件是为了不把 ui_float.py 再撑大一圈：这里只放「选人数」和「批量结果」，
球、卡片、全屏层的交互仍在 ui_float.py。
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import (Qt, QPoint, QPointF, QRectF, QTimer, QEvent,
                            QPropertyAnimation, QVariantAnimation,
                            QEasingCurve, Property, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPen, QBrush,
                           QLinearGradient)
from PySide6.QtWidgets import QWidget

from .lang import t
from .theme import COLORS, display_font, art_style

BATCH_W, BATCH_H = 404, 448
STEPPER_H = 112       # 人数步进器高度：左减 / 中大数字 / 右加


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _ease_out_cubic(x):
    x = _clamp(x, 0.0, 1.0)
    return 1.0 - (1.0 - x) ** 3


def _font(px: float, weight: int = 400, spacing: float = 0.0) -> QFont:
    f = display_font(max(8, int(round(px))), weight)
    if spacing:
        try:
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(spacing))
        except Exception:
            pass
    return f


class CountStepper(QWidget):
    """大数字 + / − 步进器。

    - 点一下 ±1；按住 0.36 秒后连续调（每 110ms 一格），到边界自动停；
    - 鼠标、触摸、滚轮都能用；触摸直接吃事件，不依赖合成鼠标；
    - 减到 1 / 加到上限时按钮变灰，不会出负数或越界。
    """

    valueChanged = Signal(int)

    def __init__(self, parent=None, lo: int = 1, hi: int = 10, value: int = 1):
        super().__init__(parent)
        self._lo = int(lo)
        self._hi = max(int(lo), int(hi))
        self._value = _clamp(int(value), self._lo, self._hi)
        self._press = 0            # 0 无 / -1 减 / +1 加
        self._hover = 0
        self._touch_id = None
        self.setMinimumHeight(STEPPER_H)
        self.setCursor(Qt.ArrowCursor)
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)

        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(360)
        self._delay.timeout.connect(self._start_repeat)
        self._repeat = QTimer(self)
        self._repeat.setInterval(110)
        self._repeat.timeout.connect(lambda: self._step(self._press))

    # ---- 值 ----
    def value(self) -> int:
        return self._value

    def setRange(self, lo: int, hi: int):
        self._lo = int(lo)
        self._hi = max(int(lo), int(hi))
        self.setValue(self._value)

    def setValue(self, v: int):
        v = _clamp(int(v), self._lo, self._hi)
        if v == self._value:
            return
        self._value = v
        self.update()
        self.valueChanged.emit(v)

    # ---- 交互 ----
    def _rects(self) -> tuple[QRectF, QRectF]:
        w, h = self.width(), self.height()
        size = min(64.0, float(h - 16))
        y = (h - size) / 2.0
        return QRectF(8, y, size, size), QRectF(w - size - 8, y, size, size)

    def _which(self, pos) -> int:
        minus, plus = self._rects()
        if minus.contains(pos):
            return -1
        if plus.contains(pos):
            return 1
        return 0

    def _step(self, d: int):
        if d:
            self.setValue(self._value + d)

    def _begin(self, which: int):
        if not which:
            return
        self._press = which
        self._step(which)              # 按下即响应，不用等松手
        self._delay.start()
        self.update()

    def _end(self):
        self._delay.stop()
        self._repeat.stop()
        self._press = 0
        self.update()

    def _start_repeat(self):
        if self._press:
            self._repeat.start()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._begin(self._which(e.position()))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._end()

    def mouseMoveEvent(self, e):
        which = self._which(e.position())
        if which != self._hover:
            self._hover = which
            self.setCursor(Qt.PointingHandCursor if which else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self._hover = 0
        self.update()
        super().leaveEvent(e)

    def wheelEvent(self, e):
        self._step(-1 if e.angleDelta().y() > 0 else 1)

    def event(self, e):
        et = e.type()
        if et in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd):
            pts = e.points()
            if not pts:
                return True
            pt = pts[0]
            if et == QEvent.TouchBegin:
                if self._touch_id is not None:
                    return True
                self._touch_id = pt.id()
                self._begin(self._which(pt.position()))
                return True
            if pt.id() != self._touch_id:
                return True
            if et == QEvent.TouchEnd:
                self._touch_id = None
                self._end()
            return True
        return super().event(e)

    # ---- 绘制 ----
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
        w, h = self.width(), self.height()

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLORS["surface_container_low"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 22, 22)

        minus, plus = self._rects()
        self._draw_button(p, minus, -1)
        self._draw_button(p, plus, 1)

        # 中间大数字（按钮之间唯一的主角）
        p.setPen(QColor(COLORS["primary"]))
        p.setFont(_font(62, 600))
        txt = str(self._value)
        tw = QFontMetrics(p.font()).horizontalAdvance(txt)
        p.drawText(QRectF(0, (h - 78) / 2, w, 78), Qt.AlignCenter, txt)
        p.setPen(QColor(COLORS["ink_faint"]))
        p.setFont(_font(15, 400, 1.5))
        p.drawText(QRectF(w / 2 + tw / 2 + 8, (h - 30) / 2, 60, 30),
                   Qt.AlignLeft | Qt.AlignVCenter, t("batch_unit_person"))
        p.end()

    def _draw_button(self, p, rect: QRectF, d: int):
        enabled = (d < 0 and self._value > self._lo) or (d > 0 and self._value < self._hi)
        if self._press == d:
            base = QColor(COLORS["primary"]).darker(112)
        elif enabled:
            base = QColor(COLORS["primary"])
            if self._hover == d:
                base = base.lighter(108)
        else:
            base = QColor(COLORS["surface_container_highest"])
        p.setPen(Qt.NoPen)
        p.setBrush(base)
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.setPen(QColor(COLORS["on_primary"] if enabled else COLORS["outline"]))
        p.setFont(_font(34, 500))
        p.drawText(rect, Qt.AlignCenter, "−" if d < 0 else "+")


class BatchCard(QWidget):
    """批量抽号小窗：+ / − 选人数 → 抽号 → 就地出结果。"""

    def __init__(self, dock):
        super().__init__(None)
        self.dock = dock
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                            Qt.Tool | Qt.WindowDoesNotAcceptFocus |
                            Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(BATCH_W, BATCH_H)
        self.setCursor(Qt.ArrowCursor)

        self._open = False
        self._reveal = 0.0
        self._side = "left"
        self._anim = None
        self._state = "pick"        # pick / result
        self._picks: list[dict] = []
        self._reveal_t = 0.0
        self._hover_btn = False
        self._pressed_btn = False

        self.stepper = CountStepper(self, 1, 10, 3)
        self.stepper.setGeometry(30, 96, BATCH_W - 60, STEPPER_H)
        self.stepper.valueChanged.connect(self._on_value)

        self._btn = QRectF(78, 318, BATCH_W - 156, 52)
        self._reveal_anim = QPropertyAnimation(self, b"reveal", self)
        self._reveal_anim.setEasingCurve(QEasingCurve.OutQuint)
        self._close_connected = False

        self._ticker = QTimer(self)
        self._ticker.setInterval(38)
        self._ticker.timeout.connect(self._tick_reveal)

    # ---- 属性 ----
    def get_reveal(self): return self._reveal
    def set_reveal(self, v):
        self._reveal = float(v)
        self.update()
    reveal = Property(float, get_reveal, set_reveal)

    @property
    def is_open(self) -> bool:
        return self._open

    # ---- 开关 ----
    def open_for(self, ball):
        if self._open:
            return
        self._open = True
        self._state = "pick"
        self._picks = []
        self._reveal_t = 0.0
        self._side = ball.side()
        self._place(ball)
        self._sync_range()
        self._reveal = 0.0
        self.stepper.show()
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        ball.raise_()
        self._reveal_anim.stop()
        if self._close_connected:
            try:
                self._reveal_anim.finished.disconnect()
            except Exception:
                pass
            self._close_connected = False
        self._reveal_anim.setStartValue(0.0)
        self._reveal_anim.setEndValue(1.0)
        self._reveal_anim.setDuration(320)
        self._reveal_anim.start()

    def close(self, instant: bool = False):
        if not self._open and not self.isVisible():
            return
        self._open = False
        self._ticker.stop()
        self._reveal_anim.stop()
        if instant:
            self.hide()
            self._reveal = 0.0
            return
        self._reveal_anim.setStartValue(self._reveal)
        self._reveal_anim.setEndValue(0.0)
        self._reveal_anim.setDuration(220)
        self._reveal_anim.setEasingCurve(QEasingCurve.InCubic)
        if not self._close_connected:
            self._reveal_anim.finished.connect(self._close_done)
            self._close_connected = True
        self._reveal_anim.start()

    def _close_done(self):
        if self._open:
            return
        self.hide()
        self._reveal = 0.0
        if self._close_connected:
            try:
                self._reveal_anim.finished.disconnect()
            except Exception:
                pass
            self._close_connected = False

    def _place(self, ball):
        scr = self.dock.screen_at(ball.geometry().center())
        avail = scr.availableGeometry()
        if self._side == "left":
            x = ball.x() + ball.width() - 1
        else:
            x = ball.x() - BATCH_W + 1
        y = ball.y() + ball.height() // 2 - BATCH_H // 2
        x = int(_clamp(x, avail.left() + 8, avail.right() - BATCH_W - 8))
        y = int(_clamp(y, avail.top() + 8, avail.bottom() - BATCH_H - 8))
        self.move(x, y)

    # ---- 数据 ----
    def _pool(self) -> list[dict]:
        win = self.dock.win
        if win.store is None or not win.cfg:
            return []
        try:
            return list(win.store.pool_snapshot(win.cfg)["pool"])
        except Exception:
            return []

    def _sync_range(self):
        n = len(self._pool())
        hi = max(1, n)
        self.stepper.setRange(1, hi)
        self.stepper.setValue(min(self.stepper.value(), hi))
        self.update()

    def show_result(self, picks: list[dict]):
        """切到结果态：收起步进器，逐行淡入名单。"""
        self._picks = list(picks)
        self._state = "result"
        self.stepper.hide()        # 结果页不留步进器，否则会压在名单上
        self._reveal_t = 0.0
        self._ticker.start()
        self.update()

    def _on_value(self, v: int):
        self.update()

    def retranslate(self):
        self.update()

    def _tick_reveal(self):
        self._reveal_t = min(1.0, self._reveal_t + 0.075)
        self.update()
        if self._reveal_t >= 1.0:
            self._ticker.stop()

    # ---- 抽号 ----
    def _draw(self):
        pool = self._pool()
        if not pool:
            self.dock.toast(t("float_pool_empty"))
            return
        want = min(max(1, self.stepper.value()), len(pool))
        picks = [
            {"num": int(p.get("num", 0)), "name": str(p.get("name", "") or "")}
            for p in random.sample(pool, want)
        ]
        # 交给全屏层：号码一起乱滚 → 一格一格落定 → 落盘
        self.dock.overlay.play_batch(picks)

    # ---- 鼠标 ----
    def _hit_btn(self, pos: QPointF) -> bool:
        if self._state == "pick":
            return self._btn.contains(pos)
        return self._btn.contains(pos)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self._hit_btn(e.position()):
            self._pressed_btn = True
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        was = self._pressed_btn
        self._pressed_btn = False
        self.update()
        if not was:
            return
        if not self._hit_btn(e.position()):
            return
        if self._state == "pick":
            self._draw()
        else:
            self.dock.close_batch()

    def mouseMoveEvent(self, e):
        hov = self._hit_btn(e.position())
        if hov != self._hover_btn:
            self._hover_btn = hov
            self.setCursor(Qt.PointingHandCursor if hov else Qt.ArrowCursor)
            self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.dock.close_batch()

    # ---- 绘制 ----
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
        rv = _clamp(self._reveal, 0.0, 1.0)
        k = _ease_out_cubic(rv)

        # 卡片：从球的侧面「长出来」——横向裁切 + 轻微位移
        p.save()
        clip_w = 40 + (BATCH_W - 40) * k
        p.setClipRect(QRectF(0, 0, clip_w, BATCH_H) if self._side == "left"
                      else QRectF(BATCH_W - clip_w, 0, clip_w, BATCH_H))
        p.setOpacity(0.25 + 0.75 * k)
        p.translate(0, (1.0 - k) * 10)

        body = QRectF(0.5, 0.5, BATCH_W - 1, BATCH_H - 1)
        p.setPen(QPen(QColor(COLORS["card_border"]), 1.0))
        p.setBrush(QColor(COLORS["surface_container_lowest"]))
        p.drawRoundedRect(body, 22, 22)

        # 顶部：栏目标记 + 细线
        p.setPen(QColor(COLORS["primary_container"]))
        p.setFont(_font(11.5, 500, 5.2))
        p.drawText(QRectF(0, 26, BATCH_W, 20), Qt.AlignCenter, t("batch_title"))
        p.setPen(QPen(QColor(207, 228, 247, 150), 1.0))
        p.drawLine(QPointF(BATCH_W / 2 - 22, 52), QPointF(BATCH_W / 2 + 22, 52))

        if self._state == "pick":
            self._paint_pick(p, k)
        else:
            self._paint_result(p, k)

        # 落款：右下角两行，和迷你卡 / 顶栏同一套写法
        p.setPen(QColor(COLORS["outline"]))
        p.setFont(_art_font(9))
        p.drawText(QRectF(0, BATCH_H - 62, BATCH_W - 24, 18),
                   Qt.AlignRight | Qt.AlignVCenter, "LUCKY  DRAW")
        p.drawText(QRectF(0, BATCH_H - 44, BATCH_W - 24, 18),
                   Qt.AlignRight | Qt.AlignVCenter, "BY YERINWORKER")
        p.restore()
        p.end()

    def _paint_pick(self, p, k):
        # 步进器自己画「−  大数字  +」，这里只补标题与说明
        p.setPen(QColor(COLORS["on_surface_variant"]))
        p.setFont(_font(13, 500, 1.2))
        p.drawText(QRectF(0, 62, BATCH_W, 22), Qt.AlignCenter, t("batch_pick_hint"))

        p.setPen(QColor(COLORS["ink_faint"]))
        p.setFont(_font(11.5, 400, 0.6))
        p.drawText(QRectF(0, 216, BATCH_W, 18), Qt.AlignCenter, t("batch_stepper_hint"))

        p.setPen(QColor(COLORS["primary"]))
        p.setFont(_font(12.5, 500, 0.8))
        p.drawText(QRectF(0, 252, BATCH_W, 22), Qt.AlignCenter,
                   t("batch_available_fmt", n=len(self._pool())))

        self._paint_button(p, self._btn, t("float_batch_start"),
                           enabled=True, primary=True)

    def _paint_result(self, p, k):
        picks = self._picks
        p.setPen(QColor(COLORS["ink"]))
        p.setFont(_font(17, 500))
        p.drawText(QRectF(0, 66, BATCH_W, 26), Qt.AlignCenter,
                   t("float_batch_done", n=len(picks)))
        p.setPen(QPen(QColor(COLORS["outline_variant"]), 1.0))
        p.drawLine(QPointF(34, 100), QPointF(BATCH_W - 34, 100))

        # 结果列表：两列，最多 10 人（批量上限就是 10）
        col_w = (BATCH_W - 68) / 2
        p.setFont(_font(15, 400))
        rows = max(1, (min(len(picks), 10) + 1) // 2)
        # 人少时不要顶在上沿：整块在「表头以下、按钮以上」居中，空态也不显空
        top = 112 + max(0.0, (180 - rows * 34) / 2)
        for i, s in enumerate(picks[:10]):
            a = _clamp((self._reveal_t * 12 - i) / 3.0, 0.0, 1.0)
            if a <= 0:
                continue
            cx = 34 + (i % 2) * col_w
            cy = top + (i // 2) * 34
            num = f"{int(s.get('num', 0)):02d}"
            p.setPen(QColor(COLORS["primary"]))
            p.setFont(_font(15, 600, 0.5))
            p.drawText(QRectF(cx, cy, 34, 28), Qt.AlignLeft | Qt.AlignVCenter, num)
            name = str(s.get("name", "") or "")
            if name:
                p.setPen(QColor(int(26 + (1 - a) * 120), int(28 + (1 - a) * 120),
                                int(30 + (1 - a) * 120)))
                p.setFont(_font(15, 400))
                p.drawText(QRectF(cx + 36, cy, col_w - 44, 28),
                           Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(p.font()).elidedText(
                               name, Qt.ElideRight, int(col_w - 44)))

        self._paint_button(p, self._btn, t("float_batch_close"), enabled=True,
                           primary=False)

    def _paint_button(self, p, rect: QRectF, text: str, enabled: bool,
                      primary: bool):
        hov = self._hover_btn
        press = self._pressed_btn
        if primary:
            base = QColor(COLORS["primary"])
            if hov:
                base = base.lighter(106)
            fg = QColor(COLORS["on_primary"])
        else:
            base = QColor(COLORS["secondary_container"])
            if hov:
                base = base.lighter(104)
            fg = QColor(COLORS["on_secondary_container"])
        p.setPen(Qt.NoPen)
        p.setBrush(base)
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.setPen(fg)
        p.setFont(_font(15.5, 500, 1.2))
        p.drawText(rect, Qt.AlignCenter, text)


def _art_font(px: int) -> QFont:
    from .theme import art_font
    return art_font(px, 2.2)
