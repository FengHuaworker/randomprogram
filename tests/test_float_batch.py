# -*- coding: utf-8 -*-
"""批量抽号（长按 3 秒 → +/− 步进器选人数）的自动化测试（离屏）。

覆盖：长按 3 秒开窗、拖动取消、单击窗与批量窗互斥、步进器点按/长按/边界、
批量落盘人数正确、结果页收起滚轮。
"""

import os
import sys
import time
import tempfile
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402

from app.app_data import ClassManager, MODE_ADVANCED  # noqa: E402
from app import theme  # noqa: E402
from app.ui_main import MainWindow  # noqa: E402
from app.ui_float import FloatDock  # noqa: E402

NAMES = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]


def pump(app, ms=120):
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def check(label, cond, detail=""):
    print(("  PASS  " if cond else "  FAIL  ") + label + (f"  [{detail}]" if detail else ""))
    if not cond:
        raise AssertionError(label)


def mouse(widget, typ, pos, button=Qt.LeftButton):
    gp = widget.mapToGlobal(QPoint(int(pos.x()), int(pos.y())))
    return QMouseEvent(typ, pos, QPointF(gp), QPointF(gp),
                       button, button, Qt.NoModifier)


def main():
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    (ROOT / ".tmp").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="batch_test_", dir=str(ROOT / ".tmp")))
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
        win.resize(1100, 720)
        win.show()
        app.processEvents()
        win._reload_class(name)
        app.processEvents()
        win.hide()
        pump(app)

        dock = FloatDock(win, enable_tray=False)
        dock.ready = True
        dock.ball.move(0, 300)
        dock.ball._rest_pos = dock.ball.pos()
        dock.ball.show_in(animate=False)
        pump(app, 200)

        print("— 长按 3 秒 → 批量窗 —")
        # 把 3 秒压到 220ms，只验证链路，不真的等三秒
        dock.ball._hold.setInterval(220)
        dock.ball._press_anim.setDuration(220)
        dock.ball.mousePressEvent(mouse(dock.ball, QMouseEvent.MouseButtonPress,
                                        QPointF(38, 38)))
        pump(app, 120)
        check("按住时进度在走", dock.ball.get_batch_t() > 0.15,
              f"t={dock.ball.get_batch_t():.2f}")
        check("松手前窗口还没弹", not dock.batch.is_open)
        pump(app, 260)
        check("3 秒到点弹出批量窗", dock.batch.is_open)
        check("进度已清零", dock.ball.get_batch_t() < 0.01)

        print("— 人数步进器 —")
        stepper = dock.batch.stepper
        check("范围=1..池内人数", (stepper._lo, stepper._hi) == (1, len(NAMES)),
              f"{stepper._lo}..{stepper._hi}")
        check("步进器吃触摸事件", stepper.testAttribute(Qt.WA_AcceptTouchEvents))
        stepper.setValue(4)
        check("setValue 生效", stepper.value() == 4)
        stepper.setValue(99)
        check("超过上限被夹住", stepper.value() == len(NAMES), str(stepper.value()))

        def tap(which):
            pos = stepper._rects()[0 if which < 0 else 1].center()
            stepper.mousePressEvent(mouse(stepper, QMouseEvent.MouseButtonPress, pos))
            stepper.mouseReleaseEvent(mouse(stepper, QMouseEvent.MouseButtonRelease, pos))

        stepper.setValue(4)
        tap(1)
        check("点 + 加 1", stepper.value() == 5, str(stepper.value()))
        tap(-1)
        check("点 − 减 1", stepper.value() == 4, str(stepper.value()))
        stepper.setValue(1)
        tap(-1)
        check("到 1 再减不出负数", stepper.value() == 1, str(stepper.value()))
        stepper._begin(1)               # 按下先 +1
        stepper._delay.timeout.emit()   # 0.36s 后开始连加
        stepper._repeat.timeout.emit()  # 每 110ms 再加 1
        stepper._end()
        check("按住连续加", stepper.value() == 3, str(stepper.value()))

        print("— 单击窗与批量窗互斥 —")
        dock.close_batch()
        pump(app, 260)
        check("批量窗已收起", not dock.batch.is_open)
        dock.toggle_card()
        pump(app, 200)
        check("单击展开迷你卡", dock.card.is_open)
        dock.open_batch()
        pump(app, 260)
        check("批量窗打开", dock.batch.is_open)
        check("迷你卡同时收起", not dock.card.is_open)
        dock.toggle_card()
        pump(app, 260)
        check("球上单击收起批量窗", not dock.batch.is_open)
        check("此时不会又弹出迷你卡", not dock.card.is_open)

        print("— 拖动不触发长按 —")
        dock.ball._hold.setInterval(200)
        dock.ball._press_anim.setDuration(200)
        dock.ball.mousePressEvent(mouse(dock.ball, QMouseEvent.MouseButtonPress,
                                        QPointF(38, 38)))
        for dy in (10, 20):
            dock.ball.mouseMoveEvent(mouse(dock.ball, QMouseEvent.MouseMove,
                                           QPointF(38, 38 + dy)))
        pump(app, 300)
        check("拖动中不弹批量窗", not dock.batch.is_open)
        check("拖动时进度清零", dock.ball.get_batch_t() < 0.01)
        dock.ball.mouseReleaseEvent(mouse(dock.ball, QMouseEvent.MouseButtonRelease,
                                          QPointF(38, 58)))
        pump(app, 320)

        print("— 批量落盘 —")
        dock.open_batch()
        pump(app, 220)
        before = len(st.round_list())
        dock.batch.stepper.setValue(3)
        dock.batch._draw()
        pump(app, 140)
        check("批量抽号走全屏层", dock.overlay.active)
        check("批量窗让位并收起", not dock.batch.is_open)
        check("全屏层拿到 3 个格", len(dock.overlay._cells) == 3,
              str(len(dock.overlay._cells)))
        pump(app, 1800)          # 0.62 + 2×0.075 + 0.30 ≈ 1.07s 落定
        after = len(st.round_list())
        check("一次写进 3 条记录", after - before == 3, f"{before}->{after}")
        check("落定后仍停留可看结果", dock.overlay.active)
        dock.overlay.fade_out_now()
        pump(app, 800)
        check("点一下淡出并关闭", not dock.overlay.active)
        check("主界面读到的条数一致",
              len(win.store.round_list()) == after,
              f"{len(win.store.round_list())} vs {after}")

        print("— 池空时不出负数 —")
        st.reset_round()
        for s in sorted(st.pool_snapshot(st.load_config())["pool"],
                        key=lambda x: x["num"])[:len(NAMES) - 1]:
            st.record_draws([{"num": s["num"], "name": s["name"]}],
                            MODE_ADVANCED, True)
        dock.batch._sync_range()
        check("剩 1 人时上限=1", dock.batch.stepper._hi == 1,
              str(dock.batch.stepper._hi))
        check("当前值不超过上限", dock.batch.stepper.value() == 1)

        dock.close_batch(instant=True)
        dock.card.close(instant=True)
        print("\nALL PASS")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
