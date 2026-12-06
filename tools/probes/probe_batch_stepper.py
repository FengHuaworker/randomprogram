# -*- coding: utf-8 -*-
"""探针：悬浮球批量窗的 +/− 步进器外观与边界（不碰真实数据）。

输出：tools/_shots/batch_stepper.png / batch_stepper_min.png
用法：python tools/probes/probe_batch_stepper.py
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "probes"))

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtGui import QFontDatabase, QPixmap, QColor  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402

from _probe_env import temp_classes  # noqa: E402
from app import theme  # noqa: E402
from app.app_data import ClassManager, MODE_ADVANCED  # noqa: E402
from app.ui_main import MainWindow  # noqa: E402
from app.ui_float import FloatDock  # noqa: E402

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)


def pump(app, ms):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.005)


def main():
    app = QApplication(sys.argv)
    QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\simsun.ttc")
    theme.apply_theme(app)

    base = temp_classes("batch_stepper_")
    mgr = ClassManager(base)
    mgr.ensure_dirs()
    st = mgr.get_class(mgr.usable_classes()[0])
    cfg = st.load_config()
    names = st.roster_read() or [f"学生{i}" for i in range(1, 11)]
    st.roster_write(names)
    cfg["mode"] = MODE_ADVANCED
    cfg["total_count"] = len(names)
    st.save_config(cfg)

    win = MainWindow(mgr)
    win.resize(1100, 720)
    win.show()
    win._reload_class(st.name)
    app.processEvents()
    win.hide()

    dock = FloatDock(win, enable_tray=False)
    dock.ready = True
    dock.ball.move(0, 300)
    dock.ball._rest_pos = dock.ball.pos()
    dock.ball.show_in(animate=False)
    pump(app, 200)

    dock.open_batch()
    pump(app, 600)
    dock.batch.stepper.setValue(5)
    pump(app, 250)
    dock.batch.grab().save(str(OUT / "batch_stepper.png"))
    # README 用图：2x 透明渲染
    pm = QPixmap(dock.batch.width() * 2, dock.batch.height() * 2)
    pm.fill(QColor(0, 0, 0, 0))
    pm.setDevicePixelRatio(2)
    dock.batch.render(pm, QPoint(0, 0))
    pm.save(str(ROOT / "docs" / "img" / "float_batch.png"))

    dock.batch.stepper.setValue(1)
    pump(app, 200)
    dock.batch.grab().save(str(OUT / "batch_stepper_min.png"))
    print("saved batch_stepper.png / batch_stepper_min.png / docs/img/float_batch.png")


if __name__ == "__main__":
    main()
