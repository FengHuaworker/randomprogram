# -*- coding: utf-8 -*-
"""齿轮滚轮 + 批量抽号窗（从悬浮球长按 3 秒弹出）。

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

BATCH_W, BATCH_H = 404, 528
GEAR_H = 132          # 齿轮控件高度（两条齿条 + 数字带）
GEAR_ITEM_W = 58.0    # 每转一格，号码横向移动的距离
GEAR_BAND_H = 74.0    # 中间选中格的高度
GEAR_TICK_GAP = 12.0  # 齿条间距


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


class GearWheel(QWidget):
    """横向齿轮：一排 │││││ 齿条 + 横向排列的号码，左右拖动转动。

    - 拖动改值，松手按速度带一点惯性再吸附到整数；
    - 滚轮一次一格；
    - 到边界有 0.22 格的橡皮筋，松手弹回。
    """

    valueChanged = Signal(int)

    def __init__(self, parent=None, lo: int = 1, hi: int = 10, value: int = 1):
        super().__init__(parent)
        self._lo = int(lo)
        self._hi = max(int(lo), int(hi))
        self._value = _clamp(int(value), self._lo, self._hi)
        self._offset = float(self._value - self._lo)   # 以「格」为单位
        self._dragging = False
        self._press_x = 0.0
        self._press_off = 0.0
        self._last_x = 0.0
        self._last_t = 0.0
        self._vel = 0.0            # 格/秒
        self._anim: QVariantAnimation | None = None
        self.setMinimumHeight(GEAR_H)
        self.setCursor(Qt.SizeHorCursor)
        # 触摸屏：直接吃 touch 事件，不依赖「合成鼠标」——一体机上合成鼠标
        # 常被上层滚动区截走，齿轮就转不动了。
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)
        self._touch_id = None

    # ---- 值 ----
    def value(self) -> int:
        return self._value

    def setRange(self, lo: int, hi: int):
        self._lo = int(lo)
        self._hi = max(int(lo), int(hi))
        self._value = _clamp(self._value, self._lo, self._hi)
        self._offset = float(self._value - self._lo)
        self.update()

    def setValue(self, v: int, animate: bool = False):
        v = _clamp(int(v), self._lo, self._hi)
        if v == self._value and not animate:
            return
        self._value = v
        target = float(v - self._lo)
        if animate:
            self._animate_to(target, 220)
        else:
            self._offset = target
            self.update()
        self.valueChanged.emit(self._value)

    # ---- 动画 ----
    def _animate_to(self, target: float, dur: int = 260):
        if self._anim is not None:
            self._anim.stop()
        a = QVariantAnimation(self)
        a.setStartValue(float(self._offset))
        a.setEndValue(float(target))
        a.setDuration(dur)
        a.setEasingCurve(QEasingCurve.OutQuint)
        a.valueChanged.connect(lambda v: self._set_offset(float(v)))
        a.finished.connect(self._settle)
        a.start()
        self._anim = a

    def _set_offset(self, v: float):
        self._offset = v
        self.update()

    def _settle(self):
        target = _clamp(round(self._offset), 0, self._hi - self._lo)
        self._offset = float(target)
        self._value = self._lo + target
        self.update()
        self.valueChanged.emit(self._value)

    # ---- 交互 ----
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self._dragging = True
        self._press_x = e.position().x()
        self._press_off = self._offset
        self._last_x = e.position().x()
        self._last_t = time.monotonic()
        self._vel = 0.0

    def mouseMoveEvent(self, e):
        if not self._dragging:
            return
        self._drag_to(e.position().x())

    def _drag_to(self, x: float):
        dx = x - self._press_x
        raw = self._press_off - dx / GEAR_ITEM_W
        n = self._hi - self._lo
        if raw < 0:
            raw *= 0.22
        elif raw > n:
            raw = n + (raw - n) * 0.22
        self._offset = raw
        now = time.monotonic()
        dt = max(1e-3, now - self._last_t)
        self._vel = ((x - self._last_x) / GEAR_ITEM_W) / dt
        self._last_x = x
        self._last_t = now
        # 拖动过程中就把「当前人数」报上去：上面那个大数字要跟着转
        nv = _clamp(int(round(self._offset)) + self._lo, self._lo, self._hi)
        if nv != self._value:
            self._value = nv
            self.valueChanged.emit(nv)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._dragging:
            return
        self._finish_drag()

    def _finish_drag(self):
        if not self._dragging:
            return
        self._dragging = False
        n = self._hi - self._lo
        fling = _clamp(self._vel * 0.16, -6.0, 6.0)
        if abs(fling) < 0.02:
            fling = 0.0
            target = round(self._offset)
        else:
            target = round(self._offset + fling)
        target = _clamp(target, 0, n)
        self._animate_to(float(target), 300 if fling else 220)

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        self.setValue(self._value + (1 if dy < 0 else -1), animate=True)

    # ---- 触摸 ----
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
                if self._anim is not None:
                    self._anim.stop()
                    self._anim = None
                self._dragging = True
                self._press_x = pt.position().x()
                self._press_off = self._offset
                self._last_x = pt.position().x()
                self._last_t = time.monotonic()
                self._vel = 0.0
                return True
            if pt.id() != self._touch_id:
                return True
            if et == QEvent.TouchUpdate:
                self._drag_to(pt.position().x())
                return True
            self._touch_id = None
            self._finish_drag()
            return True
        return super().event(e)

    # ---- 绘制 ----
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing | QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        frac = self._offset

        # 选中窗口：一块几乎看不见的浅底 + 左右两条裁切线，界定「这一格」
        band = QRectF(cx - GEAR_BAND_H / 2, cy - GEAR_BAND_H / 2,
                      GEAR_BAND_H, GEAR_BAND_H)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLORS["surface_container_low"]))
        p.drawRoundedRect(band, 16, 16)
        p.setPen(QPen(QColor(168, 182, 200, 90), 1.0))
        p.drawLine(QPointF(band.left(), band.top() + 10),
                   QPointF(band.left(), band.bottom() - 10))
        p.drawLine(QPointF(band.right(), band.top() + 10),
                   QPointF(band.right(), band.bottom() - 10))

        # 齿条：一整排 │││││ 从中间穿过，随转动横向平移；越靠边越矮越淡
        phase = (frac * GEAR_ITEM_W) % GEAR_TICK_GAP
        p.setPen(Qt.NoPen)
        k = -16
        while k <= 16:
            x = cx + k * GEAR_TICK_GAP + phase
            if 10 <= x <= w - 10:
                d = abs(x - cx) / (w / 2.0)
                a = int(185 * (1.0 - d) ** 1.35)
                if a > 3:
                    th = 18 + 16 * (1.0 - d)
                    p.setBrush(QColor(104, 128, 152, a))
                    p.drawRoundedRect(
                        QRectF(x - 1.4, cy - th / 2, 2.8, th), 1.4, 1.4)
            k += 1

        # 两端：一对向内的短横线，像夹具把齿轮夹在中间
        p.setPen(QPen(QColor(COLORS["accent"]), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(8, cy), QPointF(20, cy))
        p.drawLine(QPointF(w - 20, cy), QPointF(w - 8, cy))
        p.end()


class BatchCard(QWidget):
    """批量抽号小窗：齿轮选人数 → 抽号 → 就地出结果。"""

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

        self.wheel = GearWheel(self, 1, 10, 3)
        self.wheel.setGeometry(30, 176, BATCH_W - 60, GEAR_H)
        self.wheel.valueChanged.connect(self._on_value)

        self._btn = QRectF(78, 396, BATCH_W - 156, 52)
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
        self.wheel.show()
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
        self.wheel.setRange(1, hi)
        self.wheel.setValue(min(self.wheel.value(), hi), animate=False)
        self.update()

    def show_result(self, picks: list[dict]):
        """切到结果态：收起滚轮，逐行淡入名单。"""
        self._picks = list(picks)
        self._state = "result"
        self.wheel.hide()          # 结果页不留滚轮，否则会压在名单上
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
        want = min(max(1, self.wheel.value()), len(pool))
        picks = random.sample(pool, want)
        win = self.dock.win
        anti = bool(win.cfg.get("anti_dup_enabled", True))
        try:
            win.store.record_draws(
                [{"num": int(p.get("num", 0)), "name": str(p.get("name", "") or "")}
                 for p in picks],
                win.cfg.get("mode", "simple"), anti_dup=anti)
        except Exception:
            pass
        self.show_result(picks)
        QTimer.singleShot(80, win.notify_external_draw)
        # 抽完本轮可能空了：交给 dock 走与主界面一致的自动重置
        self.dock._schedule_auto_reset(win.store)

    # ---- 鼠标 ----
    def _hit_btn(self, pos: QPointF) -> bool:
        if self._state == "pick":
            return self._btn.contains(pos)
        return QRectF(78, 396, BATCH_W - 156, 52).contains(pos)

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
        # 大数字：当前选中的人数
        n = self.wheel.value()
        p.setPen(QColor(COLORS["primary"]))
        p.setFont(_font(64, 600))
        txt = str(n)
        fm = QFontMetrics(p.font())
        tw = fm.horizontalAdvance(txt)
        p.drawText(QRectF(0, 60, BATCH_W, 80), Qt.AlignCenter, txt)
        p.setPen(QColor(COLORS["ink_faint"]))
        p.setFont(_font(15, 400, 2.0))
        p.drawText(QRectF(BATCH_W / 2 + tw / 2 + 8, 92, 60, 30),
                   Qt.AlignLeft | Qt.AlignVCenter, t("batch_unit_person"))

        # 滚轮（子控件自己画，这里只补一条说明）
        p.setPen(QColor(COLORS["ink_faint"]))
        p.setFont(_font(11.5, 400, 0.6))
        p.drawText(QRectF(0, 336, BATCH_W, 18), Qt.AlignCenter, t("batch_wheel_hint"))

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
        top = 112 + max(0.0, (250 - rows * 34) / 2)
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

        btn = QRectF(78, 396, BATCH_W - 156, 52)
        self._paint_button(p, btn, t("float_batch_close"), enabled=True,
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
