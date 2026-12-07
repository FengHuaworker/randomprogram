# -*- coding: utf-8 -*-
"""探针：悬浮球长按 3 秒是否弹出批量抽号窗（离屏）。"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, QPointF, Qt, QEvent
from PySide6.QtGui import QMouseEvent

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock

NAMES = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛"]


def pump(app, ms=120):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def press(w, pos):
    gp = w.mapToGlobal(QPoint(int(pos.x()), int(pos.y())))
    return QMouseEvent(QEvent.MouseButtonPress, QPointF(pos), QPointF(gp),
                       QPointF(gp), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)


def release(w, pos):
    gp = w.mapToGlobal(QPoint(int(pos.x()), int(pos.y())))
    return QMouseEvent(QEvent.MouseButtonRelease, QPointF(pos), QPointF(gp),
                       QPointF(gp), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="lp_", dir=str(ROOT / ".tmp")))
    ok = True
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
        win.resize(1000, 700)
        win.show()
        app.processEvents()
        win._reload_class(name)
        app.processEvents()
        win.hide()
        pump(app)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        dock.ball.show_in(animate=False)
        pump(app, 80)
        ball = dock.ball

        # 先确认单击路径正常（会开卡）
        center = QPointF(ball.width() / 2, ball.height() / 2)
        app.sendEvent(ball, press(ball, center))
        pump(app, 60)
        app.sendEvent(ball, release(ball, center))
        pump(app, 300)
        print("  单击后卡片打开:", dock.card.is_open)
        if dock.card.is_open:
            dock.card.close(instant=True)
            pump(app, 80)

        # 关键：按住不放 3.4 秒
        print("  _hold active before:", ball._hold.isActive())
        app.sendEvent(ball, press(ball, center))
        pump(app, 200)
        print("  press 后 hold active:", ball._hold.isActive(),
              "batch_t:", round(ball._batch_t, 3))
        pump(app, 3300)
        print("  release 前 batch.is_open:", dock.batch.is_open)
        print("  batch_t:", round(ball._batch_t, 3))
        if not dock.batch.is_open:
            ok = False
            print("  FAIL 长按没有弹出批量窗")
        app.sendEvent(ball, release(ball, center))
        pump(app, 60)
        if dock.batch.is_open:
            print("  PASS 长按弹出批量窗")
            dock.batch.close(instant=True)

        print("\nLONGPRESS", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
