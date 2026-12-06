# -*- coding: utf-8 -*-
"""
探针：筛选抽号（性别 / 座号区间 / 历史抽中次数）+ 性别配置
=========================================================================
覆盖：
1) 配置页「筛选设置」状态文案（未配置 / 已配置）；
2) 筛选弹窗：性别未配置时男生/女生不可点，配完可用；
3) 预览人数 = store.pool_snapshot(cfg, flt) 的真实可抽人数；
4) 筛选抽 1 人：只从符合条件的人里出（走大数字滚动）；
5) 筛选抽 N 人：批量揭晓卡片数正确，且不改写批量人数的偏好；
6) 截图：抽号页按钮、筛选弹窗（已配置/未配置）、性别配置弹窗、配置页卡片、窄窗抽号页。

用法：python tools/probes/probe_filter_draw.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "probes"))

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402

from _probe_env import temp_classes  # noqa: E402
from app import theme, security, app_data  # noqa: E402
from app.lang import t  # noqa: E402
from app.app_data import ClassManager, MODE_ADVANCED  # noqa: E402
from app.ui_main import MainWindow  # noqa: E402
from app.ui_dialogs import FilterDrawDialog, GenderEditorDialog  # noqa: E402

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)
LOG = OUT / "filter_probe.log"
PASS, FAIL = [], []


def log_line(line: str):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    try:
        print(line)
        sys.stdout.flush()
    except Exception:
        pass


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    log_line(("  [OK] " if ok else "  [FAIL] ") + name + (f"  {detail}" if detail else ""))


def pump(app, ms=250):
    import time as _t
    end = _t.perf_counter() + ms / 1000.0
    while _t.perf_counter() < end:
        app.processEvents()
        _t.sleep(0.005)


def main():
    app = QApplication(sys.argv)
    QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\simsun.ttc")
    theme.apply_theme(app)

    base = temp_classes("filter_probe_")
    mgr = ClassManager(base)
    mgr.ensure_dirs()
    mgr.ensure_template()
    names = mgr.usable_classes()
    target = names[0] if names else mgr.create_class("三年级1班")
    st = mgr.get_class(target)
    cfg = st.load_config()
    roster = st.roster_read() or [f"学生{i:02d}" for i in range(1, 31)]
    if not st.roster_read():
        st.roster_write(roster)
    cfg["mode"] = MODE_ADVANCED
    cfg["total_count"] = len(roster)
    cfg["anti_dup_enabled"] = True
    st.save_config(cfg)
    # 临时副本里用干净的记录做断言（不改动真实数据）
    from app import app_data as ad
    ad.json_write(st.history_path, [])
    ad.json_write(st.round_path, [])
    ad.json_write(st.anti_path, [])
    ad.reset_cache()
    cfg = st.load_config()
    total = len(roster)

    win = MainWindow(mgr)
    win.resize(1280, 800)
    win.show()
    win._reload_class(target)
    security.unlock()
    app.processEvents()
    dp = win.draw_page

    # ---- 1) 未配置性别：状态文案 + 过滤按钮存在 ----
    check("抽号页有「筛选抽号」按钮", dp.btn_filter.text() == t("btn_filter_draw"),
          dp.btn_filter.text())
    check("配置页显示「性别未配置」",
          "未配置" in win.config_page.filter_status.text() or
          "not configured" in win.config_page.filter_status.text(),
          win.config_page.filter_status.text())
    dlg0 = FilterDrawDialog(win, st, cfg)
    check("未配置时男生不可点", not dlg0.g_chips[app_data.GENDER_MALE].isEnabled())
    check("未配置时出现「去配置」提示", dlg0.notice.isVisibleTo(dlg0))
    dlg0.show()
    pump(app, 1200)
    dlg0.grab().save(str(OUT / "filter_unset.png"))
    dlg0.close()

    # ---- 2) 配性别（奇数男、偶数女） ----
    st.set_genders({n: (app_data.GENDER_MALE if n % 2 else app_data.GENDER_FEMALE)
                    for n in range(1, total + 1)})
    summ = st.gender_summary(st.get_students(cfg))
    check("性别统计正确", summ["unset"] == 0 and summ["male"] + summ["female"] == total,
          str(summ))

    dlg = FilterDrawDialog(win, st, cfg)
    check("配完后男生可点", dlg.g_chips[app_data.GENDER_MALE].isEnabled())
    check("配完后不再提示去配置", not dlg.notice.isVisibleTo(dlg))

    # 性别 = 男生
    dlg._pick_gender(app_data.GENDER_MALE)
    flt_male = dlg._collect_filter()
    pool_male = st.pool_snapshot(cfg, flt_male)["pool"]
    check("性别筛选后全是男生",
          pool_male and all(n % 2 == 1 for n in (s["num"] for s in pool_male)),
          str([s["num"] for s in pool_male])[:40])
    check("预览人数与真实池一致", str(len(pool_male)) in dlg.preview.text(),
          dlg.preview.text())

    # 座号 5~12
    dlg._pick_gender("")
    dlg.sw_range.setChecked(False)
    dlg.sp_lo.setValue(5)
    dlg.sp_hi.setValue(12)
    pump(app, 60)
    flt_r = dlg._collect_filter()
    nums_r = [s["num"] for s in st.pool_snapshot(cfg, flt_r)["pool"]]
    check("座号区间 5~12 只在该区间", nums_r and all(5 <= n <= 12 for n in nums_r),
          str(nums_r))
    check("预览人数与区间池一致", str(len(nums_r)) in dlg.preview.text(),
          dlg.preview.text())

    # 从未抽中 + 至多 N 次
    st.record_draws([{"num": 5, "name": roster[4]}, {"num": 5, "name": roster[4]}],
                    MODE_ADVANCED, anti_dup=False)
    dlg.sw_range.setChecked(True)
    dlg._pick_drawn("never")
    pump(app, 60)
    flt_never = dlg._collect_filter()
    nums_never = [s["num"] for s in st.pool_snapshot(cfg, flt_never)["pool"]]
    check("从未抽中排除已抽 2 次的 5 号", 5 not in nums_never and nums_never,
          str(nums_never)[:60])
    dlg._pick_drawn("max")
    dlg.sp_drawn.setValue(1)
    pump(app, 60)
    flt_max = dlg._collect_filter()
    nums_max = [s["num"] for s in st.pool_snapshot(cfg, flt_max)["pool"]]
    check("至多 1 次也排除 5 号", 5 not in nums_max, str(nums_max)[:60])

    # ---- 3) 截图：筛选弹窗已配置态 ----
    dlg._pick_drawn("never")
    dlg.sw_range.setChecked(False)
    dlg.sp_lo.setValue(5)
    dlg.sp_hi.setValue(12)
    dlg.show()
    pump(app, 1200)
    dlg.grab().save(str(OUT / "filter_ready.png"))
    dlg.close()
    win.grab().save(str(OUT / "draw_filter_button.png"))

    # 配置页卡片（滚到筛选设置）
    win.stack.setCurrentIndex(3)
    win.config_page.refresh()
    pump(app, 500)
    win.config_page.scroll.ensureWidgetVisible(win.config_page.filter_card, 20, 40)
    pump(app, 500)
    win.grab().save(str(OUT / "config_filter_card.png"))
    win.stack.setCurrentIndex(0)

    # 性别配置弹窗
    ged = GenderEditorDialog(win, st, cfg)
    ged.show()
    pump(app, 900)
    ged.table.selectRow(0)
    pump(app, 100)
    ged.grab().save(str(OUT / "gender_editor.png"))
    ged.btn_male.click()
    ged._save()
    check("性别弹窗保存生效", st.genders().get(1) == app_data.GENDER_MALE,
          str(st.genders().get(1)))

    # ---- 4) 筛选抽 1 人 ----
    before_round = len(st.round_list())
    dp._filtered_draw({"gender": app_data.GENDER_MALE}, 1)
    pump(app, 200)
    check("筛选抽 1 人开始滚动", dp._running is True)
    dp.stop()                      # 立刻定格，省去等 1.3s
    pump(app, 260)
    round_now = st.round_list()
    check("筛选抽 1 人落盘", len(round_now) == before_round + 1,
          f"{before_round} -> {len(round_now)}")
    last = round_now[-1] if round_now else {}
    check("抽中的是男生", int(last.get("num", 0)) % 2 == 1, str(last))

    # ---- 5) 筛选抽 N 人（批量揭晓） ----
    cfg_before_batch = dict(st.load_config())
    before_round = len(st.round_list())
    dp._filtered_draw({"gender": app_data.GENDER_FEMALE}, 3)
    pump(app, 300)
    ov = dp._batch_overlay
    check("筛选抽 3 人生成了批量层", ov is not None and len(ov._cards) == 3,
          str(len(ov._cards)) if ov else "None")
    picks_nums = [int(r["num"]) for r in st.round_list()[before_round:]]
    check("批量抽中的都是女生", picks_nums and all(n % 2 == 0 for n in picks_nums),
          str(picks_nums))
    check("筛选批量不改写批量人数偏好",
          st.load_config().get("batch_count") == cfg_before_batch.get("batch_count"))
    if ov:
        ov.finish_all()
        ov.close_overlay()
    pump(app, 200)

    # ---- 6) 窄窗：快捷档隐藏，按钮不挤 ----
    win.resize(686, 600)
    pump(app, 700)
    dp._apply_layout()
    dp._stretch_grid()
    pump(app, 300)
    check("窄窗隐藏 3/5/10 快捷档",
          all(not c.isVisible() for c in dp.chips.values()))
    check("窄窗仍显示筛选按钮", dp.btn_filter.isVisible())
    win.grab().save(str(OUT / "draw_filter_narrow.png"))

    log_line("-" * 56)
    log_line(f"通过 {len(PASS)} / 失败 {len(FAIL)}")
    for n in FAIL:
        log_line("  FAILED: " + n)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        import traceback
        log_line(traceback.format_exc())
        raise
    sys.exit(code)
