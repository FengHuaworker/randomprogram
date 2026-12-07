# -*- coding: utf-8 -*-
"""探针：悬浮球水位渲染（0 / 1/4 / 1/2 / 3/4 / 满）出图，顺带检查物理步进。"""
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
from PySide6.QtCore import QPointF

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock
from app.ball_water import WaterSim

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)
NAMES = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸", "子", "丑"]


def pump(app, ms=60):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bw_", dir=str(ROOT / ".tmp")))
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
        win.hide()
        pump(app, 200)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        dock.ball.show_in(animate=False)
        pump(app, 200)
        ball = dock.ball
        ball._water_timer.stop()      # 探针自己喂水位，别让计时器把进度刷回 0

        print("  height_for_area:",
              [round(WaterSim.height_for_area(a), 3) for a in
               (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)])

        def shot(tag, area, tilt=0.0, settle=2.2):
            w = ball._water
            w.set_level(area, instant=True)
            w.tilt = tilt
            end = time.perf_counter() + settle
            while time.perf_counter() < end:
                w.step(0.04)
                app.processEvents()
                time.sleep(0.004)
            ball.update()
            app.processEvents()
            ball.grab().save(str(OUT / f"ball_water_{tag}.png"))
            print(f"  {tag}: area={area:.2f} base={w.base:.3f} "
                  f"used={w.used_height():.3f} tilt={w.tilt:+.3f}")

        shot("00", 0.0)
        shot("25", 0.25)
        shot("50", 0.50)
        shot("75", 0.75)
        shot("100", 1.0, settle=1.6)
        shot("tilt", 0.45, tilt=0.26)

        # 物理自检：撒手后会不会自己回到水平
        w = ball._water
        w.set_level(0.5, instant=True)
        w.tilt = 0.28
        for _ in range(160):
            w.step(0.04)
        print(f"  6.4s 后 tilt={w.tilt:+.4f} calm={w.calm()}")
        # 抽号冲击：中间抬起后应左右散开
        w.splash(0.3)
        hs = [round(x, 3) for x in w._h]
        for _ in range(6):
            w.step(0.04)
        hs2 = [round(x, 3) for x in w._h]
        print("  splash 前中列:", hs[14:17], " 后中列:", hs2[14:17])
        print("  splash 后首尾:", hs2[:2], hs2[-2:])
        print("\nBALL WATER OK")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
