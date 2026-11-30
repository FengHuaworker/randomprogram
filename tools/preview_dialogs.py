# -*- coding: utf-8 -*-
"""设置弹窗离屏截图（检查 GitHub 行与签名排版）。

用法：QT_QPA_PLATFORM=offscreen python tools/preview_dialogs.py
输出：video/float_check/settings.png
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "video" / "float_check"
OUT.mkdir(parents=True, exist_ok=True)

from PySide6.QtWidgets import QApplication  # noqa: E402
from PySide6.QtGui import QFontDatabase, QPixmap, QColor  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402

from app.app_data import ClassManager  # noqa: E402
from app import theme  # noqa: E402
from app.ui_main import MainWindow  # noqa: E402
from app.ui_dialogs import AppSettingsDialog  # noqa: E402


def main():
    app = QApplication(sys.argv)
    for p in (r"C:\Windows\Fonts\simsun.ttc",):
        if Path(p).exists():
            QFontDatabase.addApplicationFont(p)
    theme.register_fonts(str(ROOT))
    theme.apply_theme(app)

    (ROOT / ".tmp").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="dlg_", dir=str(ROOT / ".tmp")))
    mgr = ClassManager(tmp)
    mgr.ensure_dirs()
    mgr.ensure_template()
    name = mgr.create_class("三年级1班")
    st = mgr.get_class(name)
    cfg = st.load_config()
    cfg["total_count"] = 12
    st.save_config(cfg)

    win = MainWindow(mgr)
    win.resize(1280, 800)
    win.show()
    app.processEvents()
    win._reload_class(name)
    app.processEvents()

    dlg = AppSettingsDialog(win, st, st.load_config())
    dlg.show()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 0.5:
        app.processEvents()
    pm = QPixmap(dlg.size())
    pm.fill(QColor(0, 0, 0, 0))
    dlg.render(pm, QPoint(0, 0))
    pm.save(str(OUT / "settings.png"))
    print("saved settings.png", dlg.size().width(), "x", dlg.size().height())


if __name__ == "__main__":
    main()
