# -*- coding: utf-8 -*-
"""探针：真实桌面下看球的折射（先摆一块彩色"桌面"，再让球压在它上面拍）。"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import (QGuiApplication, QPainter, QLinearGradient, QColor,
                           QFont)
from PySide6.QtCore import Qt, QPointF, QRectF

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)
NAMES = list("甲乙丙丁戊己庚辛壬癸")


class Wall(QWidget):
    """假装是桌面壁纸：有渐变、条纹和文字，折射才看得出来。"""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(60, 60, 520, 330)

    def paintEvent(self, e):
        p = QPainter(self)
        r = self.rect()
        lg = QLinearGradient(0, 0, r.width(), r.height())
        lg.setColorAt(0.0, QColor("#20304a"))
        lg.setColorAt(0.45, QColor("#5b6f88"))
        lg.setColorAt(1.0, QColor("#a9c0d2"))
        p.fillRect(r, lg)
        p.setPen(Qt.NoPen)
        for i in range(9):
            p.setBrush(QColor(255, 255, 255, 28 if i % 2 else 12))
            p.drawRect(0, 30 + i * 34, r.width(), 17)
        p.setPen(QColor("#ffd9a0"))
        p.setFont(QFont("SimSun", 22))
        p.drawText(18, 62, "液态玻璃")
        p.setPen(QColor("#9fe0ff"))
        p.setFont(QFont("Consolas", 16))
        p.drawText(18, r.height() - 26, "LIQUID GLASS 26")
        p.end()


def pump(app, ms=80):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bg_", dir=str(ROOT / ".tmp")))
    wall = Wall()
    wall.show()
    pump(app, 300)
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
        pump(app, 250)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.user_visible = True
        ball = dock.ball
        ball.restore({"x": 280, "y": 200, "side": "left"})
        ball.move(270, 190)
        ball._rest_pos = ball.pos()
        ball.show_in(animate=False)
        pump(app, 200)
        wall.raise_()
        pump(app, 250)
        ball.capture_backdrop()
        pump(app, 300)
        print("  背景已拍:", ball._backdrop is not None,
              ball._backdrop.size() if ball._backdrop else None)

        scr = QGuiApplication.primaryScreen()
        g = ball.geometry()
        for tag, area in (("dry", 0.0), ("half", 0.5), ("full", 1.0)):
            ball._water_timer.stop()
            ball._water.set_level(area, instant=True)
            for _ in range(40):
                ball._water.step(0.04)
                app.processEvents()
                time.sleep(0.004)
            ball.raise_()
            ball.update()
            pump(app, 160)
            img = scr.grabWindow(0, g.x() - 24, g.y() - 24,
                                 g.width() + 48, g.height() + 48)
            img.save(str(OUT / f"glass_{tag}.png"))
            print(f"  {tag}: level={ball._water.level:.2f}")
        print("GLASS OK")
    finally:
        wall.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
