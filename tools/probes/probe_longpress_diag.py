# -*- coding: utf-8 -*-
"""探针：OS 级长按时，逐 150ms 打印 block_ball() 的分项，定位是谁把长按掐了/挡了。"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer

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


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lpd_", dir=str(ROOT / ".tmp")))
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
        win.show()
        app.processEvents()
        win._reload_class(name)
        app.processEvents()
        pump(app, 150)
        win.hide()
        pump(app, 300)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        dock.ball.show_in(animate=False)
        pump(app, 200)
        ball = dock.ball

        log = []

        def snap(tag):
            log.append(f"{tag}: hold={ball._hold.isActive()} drag={ball._dragging} "
                       f"press={ball._pressing} batch_t={ball._batch_t:.2f} "
                       f"block={dock.block_ball()} main_active={dock.main_active()} "
                       f"fg_ours={dock._fg_is_ours()} overlay={dock.overlay.active}")

        # monkeypatch 关键点
        orig_done = ball._batch_hold_done
        def done():
            snap("HOLD_FIRED")
            orig_done()
            snap("AFTER_OPEN")
        ball._batch_hold_done = done
        ball._hold.timeout.disconnect()
        ball._hold.timeout.connect(done)

        orig_open = dock.open_batch
        def openb():
            print("  open_batch 调用, block=", dock.block_ball(), " ready=", dock.ready)
            return orig_open()
        dock.open_batch = openb

        orig_cancel = ball._cancel_batch_press
        def cancel():
            snap("CANCEL_CALLED")
            return orig_cancel()
        ball._cancel_batch_press = cancel

        # 记录 press/move/release
        orig_press = ball.mousePressEvent
        def mp(e):
            snap("PRESS")
            return orig_press(e)
        ball.mousePressEvent = mp
        orig_move = ball.mouseMoveEvent
        def mm(e):
            print("  MOVE delta:", (e.globalPosition().toPoint() - ball._press_global))
            return orig_move(e)
        ball.mouseMoveEvent = mm
        orig_rel = ball.mouseReleaseEvent
        def mr(e):
            snap("RELEASE")
            return orig_rel(e)
        ball.mouseReleaseEvent = mr

        from ctypes import wintypes
        import ctypes
        u = ctypes.windll.user32
        c = ball.geometry().center()
        gp = QPoint(c.x() + 6, c.y() + 6)
        old = wintypes.POINT()
        u.GetCursorPos(ctypes.byref(old))
        u.SetCursorPos(gp.x(), gp.y())
        time.sleep(0.1)
        app.processEvents()
        u.mouse_event(0x0002, 0, 0, 0, 0)
        for i in range(24):
            pump(app, 150)
            if i % 4 == 3:
                snap(f"t={0.15*(i+1):.1f}s")
        u.mouse_event(0x0004, 0, 0, 0, 0)
        pump(app, 200)
        snap("END")
        u.SetCursorPos(old.x, old.y)

        for line in log:
            print("  " + line)
        print("  batch.is_open:", dock.batch.is_open, " card.is_open:", dock.card.is_open)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
