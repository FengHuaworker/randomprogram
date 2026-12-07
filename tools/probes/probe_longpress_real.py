# -*- coding: utf-8 -*-
"""探针：真实桌面下检查 block_ball / activeWindow，并做一次 OS 级长按。

可选参数：
  --os      用 mouse_event 真按住 3.4 秒（会临时借用鼠标，结束后还原位置）
"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, QPointF, Qt, QEvent
from PySide6.QtGui import QMouseEvent

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock

NAMES = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]


def pump(app, ms=120):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def os_hold(x, y, ms):
    import ctypes
    u = ctypes.windll.user32
    old = ctypes.wintypes.POINT() if hasattr(ctypes, "wintypes") else None
    from ctypes import wintypes
    old = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(old))
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.08)
    u.mouse_event(0x0002, 0, 0, 0, 0)          # LEFTDOWN
    t_end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < t_end:
        QApplication.processEvents()
        time.sleep(0.01)
    u.mouse_event(0x0004, 0, 0, 0, 0)          # LEFTUP
    time.sleep(0.05)
    u.SetCursorPos(old.x, old.y)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpr_", dir=str(ROOT / ".tmp")))
    try:
        mgr = ClassManager(tmp)
        mgr.ensure_dirs()
        mgr.ensure_template()
        name = mgr.create_class("测试班")
        st = mgr.get_class(name)
        st.roster_write(NAMES)
        cfg = st.load_config()
        cfg["mode"] = MODE_ADVANCED
        cfg["total_count"] = len(NAMES)
        st.save_config(cfg)

        win = MainWindow(mgr)
        win.resize(900, 640)
        win.move(120, 120)
        win.show()
        app.processEvents()
        win._reload_class(name)
        app.processEvents()
        pump(app, 200)
        print("  主窗可见:", win.isVisible(), "activeWindow:", QApplication.activeWindow())
        win.hide()
        pump(app, 300)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        dock.ball.show_in(animate=False)
        pump(app, 200)
        ball = dock.ball
        print("  球可见:", ball.isVisible(), "透明鼠标:", ball.testAttribute(Qt.WA_TransparentForMouseEvents))
        print("  activeWindow:", QApplication.activeWindow())
        print("  main_active():", dock.main_active(), " _fg_is_ours:", dock._fg_is_ours())
        print("  block_ball():", dock.block_ball())

        # Qt 事件级长按
        center = QPointF(ball.width() / 2, ball.height() / 2)
        gp = ball.mapToGlobal(QPoint(int(center.x()), int(center.y())))
        ball.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, center, QPointF(gp),
                                         QPointF(gp), Qt.LeftButton, Qt.LeftButton,
                                         Qt.NoModifier))
        pump(app, 3300)
        print("  Qt 级长按后 batch.is_open:", dock.batch.is_open)
        ball.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, center, QPointF(gp),
                                           QPointF(gp), Qt.LeftButton, Qt.NoButton,
                                           Qt.NoModifier))
        pump(app, 100)
        if dock.batch.is_open:
            dock.batch.close(instant=True)
            pump(app, 100)

        if "--os" in sys.argv:
            print("  >>> OS 级长按 3.4s（鼠标会被临时占用）")
            os_hold(gp.x(), gp.y(), 3400)
            pump(app, 200)
            print("  OS 级长按后 batch.is_open:", dock.batch.is_open,
                  " hold active:", ball._hold.isActive(),
                  " batch_t:", round(ball._batch_t, 3),
                  " dragging:", ball._dragging)
            if dock.batch.is_open:
                dock.batch.close(instant=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
