# -*- coding: utf-8 -*-
"""探针：水位跟随抽号 + 拖拽时的晃荡（出帧看倾斜/回摆）。"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)
NAMES = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]


def pump(app, ms=60):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bwm_", dir=str(ROOT / ".tmp")))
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
        cfg["anti_dup_enabled"] = True
        st.save_config(cfg)

        win = MainWindow(mgr)
        win.show()
        app.processEvents()
        win._reload_class(name)
        app.processEvents()
        win.hide()
        pump(app, 200)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        dock.ball.show_in(animate=False)
        pump(app, 200)
        ball = dock.ball

        print("  初始水位:", round(ball.water_level(), 3))
        st.record_draws([{"num": 1, "name": "甲"}, {"num": 2, "name": "乙"},
                         {"num": 3, "name": "丙"}], cfg.get("mode"), anti_dup=True)
        pump(app, 400)
        lv = ball.water_level()
        print("  抽 3/10 后水位:", round(lv, 3), "期望≈0.30")
        ball.update()
        ball.grab().save(str(OUT / "ball_water_after3.png"))
        assert abs(lv - 0.3) < 0.02, lv

        # 拖拽：连续右移 10 帧（每帧 8px），看液面是否被甩向左侧
        frames = []
        x0, y0 = ball.x(), ball.y()
        for i in range(10):
            ball.move(x0 + i * 9, y0)
            pump(app, 40)
        for i in range(6):
            pump(app, 40)
            ball.grab().save(str(OUT / f"drag_{i}.png"))
            frames.append((round(ball._water.tilt, 3),
                           round(ball._water.height_at(0.0), 3),
                           round(ball._water.height_at(1.0), 3)))
        print("  拖拽中 (tilt, 左高, 右高):", frames[:3])
        assert frames[0][0] < -0.05, frames[0]

        # 松手静止：液面回平
        for i in range(80):
            pump(app, 40)
        print("  静止后 tilt:", round(ball._water.tilt, 4),
              "左右差:", round(ball._water.height_at(0.0) - ball._water.height_at(1.0), 4))
        ball.grab().save(str(OUT / "drag_settle.png"))

        # 上下猛甩
        for i in range(8):
            ball.move(ball.x(), y0 - 14 if i % 2 == 0 else y0)
            pump(app, 45)
        print("  上下甩 offset:", round(ball._water.offset, 3))
        print("\nBALL WATER MOTION OK")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
