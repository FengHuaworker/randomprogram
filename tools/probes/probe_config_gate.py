# -*- coding: utf-8 -*-
"""
探针：所有配置都要管理员密码验证
=========================================================================
验证内容（offscreen，不碰真实数据）：
1) 锁定状态下点「配置展示 / 屏蔽管理」→ 导航停在原页，密码框被弹出；
2) 验证通过 → 进入页面，并进入 10 分钟免密窗口；
3) 配置页右上角状态：已解锁显示「管理已解锁 · 10 分钟内免密 / 立即锁定」，
   上锁后显示「配置已锁定 · 需管理员验证 / 解锁」；
4) 锁定状态下改防重开关 → 开关回弹、配置未写盘；
5) 截图：密码框、配置页已解锁 / 已锁定两态。

用法：python tools/probes/probe_config_gate.py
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
from app import theme, security  # noqa: E402
from app.lang import t  # noqa: E402
from app.app_data import ClassManager  # noqa: E402
from app.ui_main import MainWindow  # noqa: E402
from app.ui_dialogs import AdminPasswordDialog  # noqa: E402

OUT = ROOT / "tools" / "_shots"
OUT.mkdir(parents=True, exist_ok=True)
LOG = OUT / "gate_probe.log"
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


def main():
    app = QApplication(sys.argv)
    QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\simsun.ttc")
    theme.apply_theme(app)

    base = temp_classes("gate_probe_")
    mgr = ClassManager(base)
    mgr.ensure_dirs()
    mgr.ensure_template()
    from app.app_data import MODE_ADVANCED
    names = mgr.usable_classes()
    target = names[0] if names else mgr.create_class("三年级1班")
    st = mgr.get_class(target)
    cfg = st.load_config()
    if int(cfg.get("total_count", 0)) <= 0:
        # 真实数据副本里可能是空班级：补一份名单/人数，避免加载时弹首次向导
        roster = st.roster_read() or [f"学生{i:02d}" for i in range(1, 31)]
        if not st.roster_read():
            st.roster_write(roster)
        cfg["mode"] = MODE_ADVANCED
        cfg["total_count"] = len(roster)
        cfg["anti_dup_enabled"] = True
        cfg["anti_dup_hours"] = 24
        st.save_config(cfg)
    if not st.long_exempt() and not st.short_exempt():
        st.set_long_exempt([1, 2])
        st.set_short_exempt([3])
    win = MainWindow(mgr)
    win.resize(1280, 800)
    win.show()
    win._reload_class(target)
    app.processEvents()

    security.set_password(base, "2468")
    security.lock()

    # ---- 1) 锁定态：点配置页被拦回，弹密码框 ----
    shown = {"n": 0}
    orig_exec = AdminPasswordDialog.exec

    def reject_exec(self):
        shown["n"] += 1
        return 0

    AdminPasswordDialog.exec = reject_exec
    win.nav.setCurrentIndex(3)
    app.processEvents()
    check("锁定态点配置页被拦下", win.stack.currentIndex() == 0,
          f"stack={win.stack.currentIndex()}")
    check("确实弹出了密码框", shown["n"] == 1, f"n={shown['n']}")
    check("取消后仍未解锁", security.is_unlocked() is False)
    check("导航回到原页", win.nav.currentIndex() == 0, f"nav={win.nav.currentIndex()}")

    # 屏蔽页同样被拦
    win.nav.setCurrentIndex(4)
    app.processEvents()
    check("锁定态点屏蔽页被拦下", win.stack.currentIndex() == 0,
          f"stack={win.stack.currentIndex()}")

    # ---- 2) 验证通过：进入页面并解锁 ----
    def accept_exec(self):
        shown["n"] += 1
        self.verified = True
        security.unlock()
        return 1

    AdminPasswordDialog.exec = accept_exec
    win.nav.setCurrentIndex(3)
    app.processEvents()
    check("验证通过后进入配置页", win.stack.currentIndex() == 3,
          f"stack={win.stack.currentIndex()}")
    check("验证通过后处于免密窗口", security.is_unlocked() is True)
    check("免密窗口有时长（约 10 分钟）", 590 < security.unlock_left() <= 600,
          f"{security.unlock_left():.0f}s")

    # ---- 3) 配置页锁定状态 UI ----
    win.config_page._refresh_lock_ui()
    app.processEvents()
    check("已解锁文案", "已解锁" in win.config_page.lock_state.text(),
          win.config_page.lock_state.text())
    check("已解锁按钮为「立即锁定」",
          win.config_page.btn_lock.text() == t("admin_lock_now"))

    QTimer.singleShot(300, lambda: win.grab().save(str(OUT / "gate_config_unlocked.png")))
    QTimer.singleShot(700, app.quit)
    app.exec()

    # 上锁后重画一次
    security.lock()
    win.config_page._refresh_lock_ui()
    app.processEvents()
    check("已锁定文案", "已锁定" in win.config_page.lock_state.text(),
          win.config_page.lock_state.text())
    check("已锁定按钮为「解锁」",
          win.config_page.btn_lock.text() == t("admin_unlock_btn"))
    win.grab().save(str(OUT / "gate_config_locked.png"))

    # ---- 4) 锁定态改防重：开关回弹、不写盘 ----
    AdminPasswordDialog.exec = reject_exec     # 这次模拟「输入了但取消」
    cfg_before = win.store.load_config()
    before = bool(cfg_before.get("anti_dup_enabled", True))
    win.config_page.chk_anti.setChecked(before, animate=False)
    n_before_toggle = shown["n"]
    win.config_page.chk_anti.click()            # 模拟触摸点击 → 触发 toggled
    app.processEvents()
    cfg_after = win.store.load_config()
    check("锁定态改防重会要求密码", shown["n"] == n_before_toggle + 1)
    check("取消验证后防重配置不变",
          bool(cfg_after.get("anti_dup_enabled", True)) == before,
          f"{before} vs {cfg_after.get('anti_dup_enabled')}")
    check("取消验证后开关回到原位",
          win.config_page.chk_anti.isChecked() == before)

    # ---- 5) 设置 / 班级管理 / 重置本轮：锁定态一律先弹密码 ----
    import app.ui_main as ui_main_mod

    class _StubDlg:            # 只用于计数，exec 立即返回「取消」
        applied = False

        def exec(self):
            return 0

    calls = {"settings": 0, "class": 0}
    real_settings, real_class = ui_main_mod.AppSettingsDialog, ui_main_mod.ClassNameDialog
    ui_main_mod.AppSettingsDialog = (
        lambda *a, **k: (calls.__setitem__("settings", calls["settings"] + 1),
                         _StubDlg())[1])
    ui_main_mod.ClassNameDialog = (
        lambda *a, **k: (calls.__setitem__("class", calls["class"] + 1),
                         _StubDlg())[1])

    security.lock()
    AdminPasswordDialog.exec = reject_exec
    n0 = shown["n"]
    win._open_settings()
    check("锁定态打开设置被拦（设置窗未创建）",
          calls["settings"] == 0 and shown["n"] == n0 + 1)
    win._create_class()
    check("锁定态新建班级被拦（命名窗未创建）",
          calls["class"] == 0 and shown["n"] == n0 + 2)

    if len(win.store.round_list()) == 0:
        win.store.record_draws([{"num": 1, "name": "学生01"}],
                               win.cfg.get("mode", "advanced"), anti_dup=False)
    before_round = len(win.store.round_list())
    win.draw_page._reset_round()
    check("锁定态重置本轮被拦", len(win.store.round_list()) == before_round,
          f"{before_round} -> {len(win.store.round_list())}")

    # 解锁后设置窗可正常创建（stub 不真开界面）
    security.unlock()
    win._open_settings()
    check("解锁后设置窗可打开", calls["settings"] == 1)
    win._create_class()
    check("解锁后班级命名窗可打开", calls["class"] == 1)
    ui_main_mod.AppSettingsDialog, ui_main_mod.ClassNameDialog = real_settings, real_class

    # ---- 6) 没有父窗口时也一样能弹（悬浮球重置走这条路） ----
    from app.ui_dialogs import require_admin
    security.lock()
    AdminPasswordDialog.exec = reject_exec
    check("无父窗口的密码门可正常取消", require_admin(None, base) is False)
    AdminPasswordDialog.exec = accept_exec
    check("无父窗口的密码门可通过", require_admin(None, base) is True)
    security.lock()

    # ---- 7) 密码框截图 ----
    AdminPasswordDialog.exec = orig_exec
    dlg = AdminPasswordDialog(win, base, title=t("admin_config_title"),
                              hint=t("admin_config_hint"))
    dlg.show()
    QTimer.singleShot(1200, lambda: dlg.grab().save(str(OUT / "gate_admin_dialog.png")))
    QTimer.singleShot(1500, dlg.close)
    QTimer.singleShot(1900, app.quit)
    app.exec()

    print("-" * 56)
    print(f"通过 {len(PASS)} / 失败 {len(FAIL)}")
    for n in FAIL:
        print("  FAILED:", n)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    try:
        code = main()
    except BaseException:
        import traceback
        log_line(traceback.format_exc())
        raise
    sys.exit(code)
