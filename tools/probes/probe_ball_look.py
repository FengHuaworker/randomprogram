# -*- coding: utf-8 -*-
"""悬浮球外观回归：静置 / 长按进度环 / 本轮进度弧 / hover。

回退液态玻璃后，球应该是原来的白色纸面圆盘 + 宋体「抽」+ 外圈进度弧，
长按时的指示就靠那条环。
"""
import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(r"E:/DeepseekHarness/qq-bridge/state/agents/random-picker")
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QImage, QPainter, QColor
from PySide6.QtCore import Qt, QPointF

from app.app_data import ClassManager, MODE_ADVANCED
from app import theme
from app.ui_main import MainWindow
from app.ui_float import FloatDock, BALL_WIN

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)

NAMES = list("甲乙丙丁戊己庚辛壬癸")


def pump(app, ms=120):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


app = QApplication(sys.argv)
fp = Path(r"C:\Windows\Fonts\simsun.ttc")
if fp.exists():
    QFontDatabase.addApplicationFont(str(fp))
theme.apply_theme(app)

tmp = Path(tempfile.mkdtemp(prefix="bl_", dir=str(ROOT / ".tmp")))
mgr = ClassManager(tmp)
mgr.ensure_dirs()
mgr.ensure_template()
n = mgr.create_class("测试班")
st = mgr.get_class(n)
st.roster_write(NAMES)
cfg = st.load_config()
cfg["mode"] = MODE_ADVANCED
cfg["total_count"] = len(NAMES)
st.save_config(cfg)

win = MainWindow(mgr)
win.resize(1100, 720)
win.show()
app.processEvents()
win._reload_class(n)
app.processEvents()
pump(app, 200)
win.hide()
pump(app, 250)

dock = FloatDock(win, enable_tray=False)
dock.ready = True
dock.user_visible = True
ball = dock.ball
ball.show_in(animate=False)
pump(app, 250)

shots = []


def snap(tag):
    ball.raise_()
    ball.update()
    pump(app, 180)
    img = ball.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    shots.append((tag, img))
    print(f"{tag}: {img.width()}x{img.height()}")


snap("idle")

# 长按进度：0.35 / 0.75
for t in (0.35, 0.75):
    ball.set_batch_t(t)
    snap(f"hold_{int(t * 100)}")
ball.set_batch_t(0.0)
pump(app, 120)

# 拼成一张对照（白底 + 深色底各一行）
gap = 16
S = 3
w, h = BALL_WIN * S, BALL_WIN * S
rows = 1
out = QImage((w + gap) * len(shots) + gap, (h + gap) * rows + gap,
             QImage.Format_ARGB32)
out.fill(QColor("#ffffff"))
p = QPainter(out)
p.setRenderHint(QPainter.SmoothPixmapTransform)
for i, (tag, im) in enumerate(shots):
    big = im.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p.drawImage(gap + i * (w + gap), gap, big)
p.end()
dst = ROOT / "docs" / "img" / "ball_look.png"
out.save(str(dst))
print("saved", dst, out.width(), out.height())

dock.ball.hide()
shutil.rmtree(tmp, ignore_errors=True)
