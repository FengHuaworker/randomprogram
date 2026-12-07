# -*- coding: utf-8 -*-
"""
弹窗层（全部为应用内自绘弹窗，无系统弹窗）：
- ClassNameDialog：班级名输入；
- SetupWizard：双模式配置引导向导（简易/高级）；
- RosterEditorDialog：名单编辑器；
- StudentPickDialog：屏蔽学生多选；
- 名单上传 / 重新上传：AppFilePickerDialog（应用内文件选择器）。
均支持：ESC 关闭、点遮罩关闭、触摸操作（触控目标 >= 44px、触屏滚动）。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QDateTime, QTime, QPropertyAnimation, QPoint, QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QListWidget, QListWidgetItem, QStackedWidget, QWidget,
                               QFrame, QAbstractItemView, QHeaderView, QRadioButton,
                               QDateTimeEdit)

from . import app_data, security
from .app_data import ClassStore, MODE_SIMPLE, MODE_ADVANCED, ANTI_DUP_DEFAULT_HOURS
from .lang import t, set_lang, get_lang
from .theme import COLORS, serif_style, standard
from .ui_widgets import (make_button, ask, inform, MaterialDialog,
                         AppFilePickerDialog, enable_touch_scroll, SwitchControl,
                         ChoiceChip, SegmentedControl, NumberStepper,
                         cross_fade, swap_text, swap_stack_page, pulse_opacity,
                         reveal_widget, fade_in, stagger_fade_in,
                         signature_label)
from .motion import (pop_in as m_pop_in, bounce as m_bounce,
                     stagger as m_stagger, flip_text as m_flip,
                     slide_switch as m_switch, burst as m_burst,
                     animate as m_animate, shake as m_shake)


class ClassNameDialog(MaterialDialog):
    """输入班级名称（新建/重命名共用）。"""

    def __init__(self, parent, title: str, initial: str = "", hint: str = ""):
        super().__init__(parent, title, card_width=380, scrim_cancel=True)
        lab = QLabel(hint or "请输入班级名称", self.body)
        lab.setStyleSheet(f"font-size:14px; color:{COLORS['ink']}; background:transparent;")
        self.body_lay.addWidget(lab)
        self.edit = QLineEdit(initial, self.body)
        self.edit.setPlaceholderText(t("classname_placeholder"))
        self.edit.setMaxLength(30)
        self.body_lay.addWidget(self.edit)
        self.add_action("取消", role="reject", primary=False)
        ok = self.add_action("确定", role="none", primary=True)
        ok.clicked.connect(self._on_ok)
        self.edit.returnPressed.connect(self._on_ok)
        self.name = ""
        QTimer.singleShot(260, self, self.edit.setFocus)

    def _on_ok(self):
        name = app_data.safe_name(self.edit.text())
        if not name or (name == "未命名班级" and not self.edit.text().strip()):
            self.edit.setFocus()
            m_bounce(self.edit, s=0.93, dur=380)   # 弹性回弹代替无反馈
            return
        self.name = name
        self.accept()


class _OptionCard(QFrame):
    """向导里的模式选择卡（简易 / 高级），点击切换选中态（触控友好）。
    on_clicked：可选回调（用于实现多卡互斥），回调参数 = 当前是否即将选中。"""

    def __init__(self, title: str, desc: str, selected: bool = False):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(92)
        self.setProperty("optCard", True)
        self._selected = bool(selected)
        self.on_clicked = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(6)
        self.t_lab = QLabel(title)
        self.t_lab.setStyleSheet(
            serif_style(17, COLORS["ink"], 600) + "; background:transparent;")
        self.d_lab = QLabel(desc)
        self.d_lab.setWordWrap(True)
        self.d_lab.setStyleSheet(f"font-size:12.5px; color:{COLORS['ink_soft']}; background:transparent;")
        lay.addWidget(self.t_lab)
        lay.addWidget(self.d_lab)
        self._apply_style()
        self.mousePressEvent = self._click

    def _click(self, ev):
        if self.on_clicked is not None:
            self.on_clicked(not self._selected)   # 业务层决定互斥
        else:
            self.set_selected(not self._selected)

    def set_selected(self, sel: bool):
        changed = self._selected != bool(sel)
        self._selected = bool(sel)
        self._apply_style()
        if changed:
            m_bounce(self, s=1.05, dur=440)  # 整张卡弹性回弹，选中更有反馈

    def is_checked(self) -> bool:
        return self._selected

    def _apply_style(self):
        if self._selected:
            self.setStyleSheet(
                f'QFrame[optCard="true"] {{ background:{COLORS["secondary_container"]};'
                f' border:2px solid {COLORS["primary"]}; border-radius:16px; }}')
        else:
            self.setStyleSheet(
                f'QFrame[optCard="true"] {{ background:{COLORS["surface_container_lowest"]};'
                f' border:1px solid {COLORS["outline_variant"]}; border-radius:16px; }}'
                f'QFrame[optCard="true"]:hover {{ background:{COLORS["surface_container_low"]}; }}')


class SetupWizard(MaterialDialog):
    """
    双模式配置引导向导：
    第 1 步：选择简易 / 高级；第 2 步（简易）：输入人数；
    第 2~3 步（高级）：人数 -> 上传名单（应用内文件选择器 + 模板下载）。
    完成后直接写入该班级配置（含人数、名单），重启自动加载。
    """

    def __init__(self, parent, store: ClassStore, existing_cfg: dict | None = None):
        self.store = store
        self.cfg = dict(existing_cfg) if existing_cfg else store.load_config()
        super().__init__(parent, t("wizard_title_fmt", name=store.name), card_width=560, scrim_cancel=True)
        self._roster: list[str] = []

        self.step_label = QLabel("", self.body)
        self.step_label.setAlignment(Qt.AlignCenter)
        self.step_label.setStyleSheet(f"font-size:12.5px; color:{COLORS['ink_soft']}; background:transparent;")
        self.body_lay.addWidget(self.step_label)

        self.stack = QStackedWidget(self.body)
        self.stack.setMinimumHeight(270)
        self.body_lay.addWidget(self.stack, 1)

        # ---------- 页面 0：选择模式 ----------
        p0 = QWidget()
        v0 = QVBoxLayout(p0)
        v0.setContentsMargins(8, 8, 8, 8)
        v0.setSpacing(12)
        self.card_simple = _OptionCard(t("mode_simple"), t("mode_simple_desc"))
        self.card_advanced = _OptionCard(t("mode_advanced"), t("mode_advanced_desc"))
        # 互斥：同时只能选中一种模式
        self.card_simple.on_clicked = lambda sel: self._select_mode("simple", sel)
        self.card_advanced.on_clicked = lambda sel: self._select_mode("advanced", sel)
        v0.addWidget(self.card_simple)
        v0.addWidget(self.card_advanced)
        p0.setLayout(v0)
        self.stack.addWidget(p0)

        # ---------- 页面 1：简易模式人数 ----------
        p1 = QWidget()
        v1 = QVBoxLayout(p1)
        v1.setContentsMargins(8, 8, 8, 8)
        v1.setSpacing(12)
        v1.addWidget(QLabel(t("wiz_total")))
        self.simple_count = QSpinBox()
        self.simple_count.setRange(1, 999)
        self.simple_count.setValue(max(1, int(self.cfg.get("total_count", 0)) or 1))
        self.simple_count.setSuffix(" 人")
        self.simple_count.setMinimumHeight(48)
        v1.addWidget(self.simple_count)
        v1.addStretch(1)
        p1.setLayout(v1)
        self.stack.addWidget(p1)

        # ---------- 页面 2：高级模式人数 ----------
        p2 = QWidget()
        v2 = QVBoxLayout(p2)
        v2.setContentsMargins(8, 8, 8, 8)
        v2.setSpacing(12)
        v2.addWidget(QLabel(t("wiz_total_adv")))
        self.adv_count = QSpinBox()
        self.adv_count.setRange(1, 999)
        self.adv_count.setValue(max(1, int(self.cfg.get("total_count", 0)) or 1))
        self.adv_count.setSuffix(" 人")
        self.adv_count.setMinimumHeight(48)
        v2.addWidget(self.adv_count)
        v2.addStretch(1)
        p2.setLayout(v2)
        self.stack.addWidget(p2)

        # ---------- 页面 3：高级模式上传名单 ----------
        p3 = QWidget()
        v3 = QVBoxLayout(p3)
        v3.setContentsMargins(8, 8, 8, 8)
        v3.setSpacing(10)
        tip = QLabel(t("wiz_roster_tip"))
        tip.setWordWrap(True)
        tip.setStyleSheet(f"font-size:12px; color:{COLORS['ink_soft']}; background:transparent;")
        v3.addWidget(tip)
        row = QHBoxLayout()
        self.btn_pick = make_button(t("wiz_pick_file") + "(.txt)", "primary", min_height=48)
        self.btn_tpl = make_button(t("wiz_download_tpl"), "ghost", min_height=44)
        row.addWidget(self.btn_pick, 1)
        row.addWidget(self.btn_tpl)
        v3.addLayout(row)
        self.roster_info = QLabel(t("wiz_roster_none"))
        self.roster_info.setWordWrap(True)
        self.roster_info.setStyleSheet(f"font-size:13px; color:{COLORS['green_dark']}; background:transparent;")
        v3.addWidget(self.roster_info)
        self.roster_prev = QLabel("")
        # 预览改成「一行顿号分隔」：宋体的 lineSpacing 正好等于字号，多行中文
        # 会一行压一行（看着像姓名互相遮挡）。单段文字自动换行就不会有行距问题。
        self.roster_prev.setWordWrap(True)
        self.roster_prev.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.roster_prev.setMinimumHeight(62)
        self.roster_prev.setMaximumHeight(92)
        self.roster_prev.setStyleSheet(
            f"font-size:12.5px; color:{COLORS['ink_soft']}; background:{COLORS['paper_deep']};"
            "border-radius:8px; padding:8px 10px;")
        v3.addWidget(self.roster_prev)
        v3.addStretch(1)
        p3.setLayout(v3)
        self.stack.addWidget(p3)

        # ---------- 操作 ----------
        self.btn_back = self.add_action(t("wiz_prev"), role="none", primary=False)
        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        self.btn_next = self.add_action(t("wiz_next"), role="none", primary=True)
        self.btn_back.clicked.connect(self._back)
        self.btn_next.clicked.connect(self._next)
        self.btn_pick.clicked.connect(self._pick_roster)
        self.btn_tpl.clicked.connect(self._download_template)

        self._state = "mode"
        self._refresh()

    def _select_mode(self, which: str, sel: bool):
        """互斥选择：选中的卡高亮，另一张强制取消。"""
        if sel:
            self.card_simple.set_selected(which == "simple")
            self.card_advanced.set_selected(which == "advanced")
        else:
            # 允许点击已选中卡“取消选择”（但保证状态一致）
            if which == "simple":
                self.card_simple.set_selected(False)
            else:
                self.card_advanced.set_selected(False)
        self._refresh()

    # ---------- 状态机 ----------
    def _refresh(self):
        """步骤切换：淡出 → 换页/改文案 → 淡入（同页刷新不闪）。"""
        st = self._state
        if st == "mode":
            idx = 0
            step = t("wiz_step1")
            next_txt = t("wiz_next")
            back_on, next_on = False, True
        elif st == "count":
            is_adv = self.card_advanced.is_checked()
            idx = 2 if is_adv else 1
            step = t("wiz_step2", total=(3 if is_adv else 2))
            next_txt = t("wiz_next")
            back_on, next_on = True, True
        else:  # roster
            idx = 3
            step = t("wiz_step3")
            next_txt = t("wiz_done")
            back_on, next_on = True, bool(self._roster)

        def _apply_state():
            self.stack.setCurrentIndex(idx)   # on_mid 里切页，配合侧向滑动
            self.step_label.setText(step)
            self.btn_back.setEnabled(back_on)
            self.btn_next.setText(next_txt)
            self.btn_next.setEnabled(next_on)

        old_idx = self.stack.currentIndex()
        if old_idx != idx:
            m_switch(self.stack, _apply_state, forward=(idx > old_idx), dur=620)
        else:
            _apply_state()

    def _next(self):
        st = self._state
        if st == "mode":
            if not self.card_simple.is_checked() and not self.card_advanced.is_checked():
                inform(self, t("app_title"), t("wiz_pick_mode"))
                return
            self._state = "count"
        elif st == "count":
            if self.card_advanced.is_checked():
                self._state = "roster"
            else:
                self._apply()
                return
        elif st == "roster":
            self._apply()
            return
        self._refresh()

    def _back(self):
        if self._state == "count":
            self._state = "mode"
            self._refresh()
        elif self._state == "roster":
            self._state = "count"
            self._refresh()

    # ---------- 名单 ----------
    def _load_names_from(self, path: Path) -> list[str] | None:
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            try:
                raw = path.read_text(encoding="gbk")
            except Exception:
                inform(self, t("app_title"), t("wiz_read_fail"), warn=True)
                return None
        names = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if not names:
            inform(self, t("app_title"), t("wiz_no_names"), warn=True)
            return None
        return names

    def _pick_roster(self):
        dlg = AppFilePickerDialog(self, "选择班级名单文件",
                                  start_dir=self.store.dir.parent.parent, suffixes=(".txt",))
        if dlg.exec():
            names = self._load_names_from(Path(dlg.selected_path))
            if names is None:
                return
            self._roster = names
            shown = "、".join(names[:10]) + ("……" if len(names) > 10 else "")
            m_flip(self.roster_info, t("wiz_roster_loaded", n=len(names)))
            self.roster_prev.setText(shown)
            m_pop_in(self.roster_prev, dy=16, s=0.94, dur=460)
            self._refresh()

    def _download_template(self):
        p = self.store.dir.parent.parent / "template" / "template.txt"
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_text(app_data.TEMPLATE_CONTENT, encoding="utf-8")
            inform(self, t("app_title"), t("wiz_tpl_done", path=p))
        except Exception:
            inform(self, t("app_title"), t("wiz_tpl_fail"), warn=True)

    # ---------- 完成：写入配置 ----------
    def _apply(self):
        cfg = self.store.load_config()
        is_adv = self.card_advanced.is_checked()
        if is_adv:
            cfg["mode"] = MODE_ADVANCED
            cfg["total_count"] = self.adv_count.value()
            if self._roster:
                cfg["total_count"] = len(self._roster)
                self.store.roster_write(self._roster)
        else:
            cfg["mode"] = MODE_SIMPLE
            cfg["total_count"] = self.simple_count.value()
        cfg.setdefault("anti_dup_enabled", True)
        cfg.setdefault("anti_dup_hours", ANTI_DUP_DEFAULT_HOURS)
        self.store.save_config(cfg)
        self.store.needs_setup = False
        self.accept()


class RosterEditorDialog(MaterialDialog):
    """
    名单编辑器：
    - 表格直接改姓名；追加 / 删除 / 上移 / 下移；学号 = 行号（自动顺延）；
    - “重新上传”= 应用内文件选择器覆盖导入；保存时自动同步总人数。
    """

    def __init__(self, parent, store: ClassStore):
        super().__init__(parent, t("roster_title_fmt", name=store.name), card_width=620, scrim_cancel=True)
        self.store = store
        self._names = store.roster_read()

        hint = QLabel(t("roster_edit_hint"), self.body)
        hint.setStyleSheet(f"font-size:12.5px; color:{COLORS['ink_soft']}; background:transparent;")
        self.body_lay.addWidget(hint)

        self.table = QTableWidget(0, 2, self.body)
        self.table.setHorizontalHeaderLabels([t("col_num"), t("col_name")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setMinimumHeight(290)
        enable_touch_scroll(self.table)
        self._fill()
        self.body_lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_add = make_button(t("roster_add"), "", min_height=44)
        self.btn_del = make_button(t("roster_del"), "danger", min_height=44)
        self.btn_up = make_button(t("roster_up"), "ghost", min_height=44)
        self.btn_down = make_button(t("roster_down"), "ghost", min_height=44)
        self.btn_reupload = make_button(t("roster_reupload"), "ghost", min_height=44)
        row.addWidget(self.btn_add)
        row.addWidget(self.btn_del)
        row.addWidget(self.btn_up)
        row.addWidget(self.btn_down)
        row.addStretch(1)
        row.addWidget(self.btn_reupload)
        self.body_lay.addLayout(row)

        self.count_label = QLabel(t("roster_count_fmt", n=len(self._names)), self.body)
        self.count_label.setStyleSheet(f"font-size:13px; color:{COLORS['ink_soft']}; background:transparent;")
        self.body_lay.addWidget(self.count_label)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        save = self.add_action(t("roster_save"), role="none", primary=True)
        save.clicked.connect(self._save)
        self.btn_add.clicked.connect(self._add)
        self.btn_del.clicked.connect(self._del)
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down.clicked.connect(lambda: self._move(1))
        self.btn_reupload.clicked.connect(self._reupload)

    def _fill(self):
        self.table.setRowCount(len(self._names))
        for i, n in enumerate(self._names):
            c0 = QTableWidgetItem(str(i + 1))
            c0.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(i, 0, c0)
            self.table.setItem(i, 1, QTableWidgetItem(n))
        # 重填后表格弹性淡入（构造时未显示会自动跳过，不会有多余动画）
        m_pop_in(self.table.viewport(), dy=14, s=0.975, dur=420)

    def _sync_count(self, with_fade: bool = True):
        m_flip(self.count_label, t("roster_count_fmt", n=self.table.rowCount()))
        if with_fade:
            m_pop_in(self.table.viewport(), dy=8, s=0.99, dur=340)

    def _collect(self) -> list[str]:
        names = []
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 1)
            name = (item.text().strip() if item else "").strip()
            if not name:
                name = f"学生{i + 1}"
            names.append(name)
        return names

    def _add(self):
        r = self.table.rowCount()
        self.table.insertRow(r)
        c0 = QTableWidgetItem(str(r + 1))
        c0.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.table.setItem(r, 0, c0)
        self.table.setItem(r, 1, QTableWidgetItem(f"学生{r + 1}"))
        self.table.setCurrentCell(r, 1)
        self.table.editItem(self.table.item(r, 1))
        self._sync_count(with_fade=False)   # 编辑态不做整表淡入，只让计数过渡

    def _del(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        if not rows:
            return
        for r in rows:
            self.table.removeRow(r)
        self._renumber()
        self._sync_count()

    def _renumber(self):
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item:
                item.setText(str(i + 1))

    def _move(self, delta: int):
        items = self.table.selectedItems()
        if not items:
            return
        row = items[0].row()
        new = row + delta
        if new < 0 or new >= self.table.rowCount():
            return
        self._swap_rows(row, new)
        self.table.selectRow(new)
        m_pop_in(self.table.viewport(), dy=8, s=0.99, dur=340)  # 行交换弹性淡入

    def _swap_rows(self, a: int, b: int):
        c0, c1 = self.table.item(a, 0), self.table.item(a, 1)
        n0, n1 = self.table.item(b, 0), self.table.item(b, 1)
        self.table.setItem(a, 0, n0)
        self.table.setItem(a, 1, n1)
        self.table.setItem(b, 0, c0)
        self.table.setItem(b, 1, c1)
        self._renumber()

    def _reupload(self):
        dlg = AppFilePickerDialog(self, t("roster_reupload_title"), start_dir=self.store.dir.parent.parent,
                                  suffixes=(".txt",))
        if dlg.exec():
            path = Path(dlg.selected_path)
            try:
                raw = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                try:
                    raw = path.read_text(encoding="gbk")
                except Exception:
                    inform(self, "错误", "无法读取文件。", warn=True)
                    return
            names = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            if not names:
                inform(self, "错误", "文件中没有有效姓名。", warn=True)
                return
            self._names = names
            self._fill()
            m_flip(self.count_label, t("roster_count_fmt", n=len(names)))

    def _save(self):
        names = self._collect()
        self.store.roster_write(names)
        cfg = self.store.load_config()
        cfg["total_count"] = len(names)
        self.store.save_config(cfg)
        self.accept()


class StudentPickDialog(MaterialDialog):
    """屏蔽管理用的学生多选对话框（选中项 = 要加入屏蔽的号码）。"""

    def __init__(self, parent, title: str, students: list[dict], preselected: set[int]):
        super().__init__(parent, title, card_width=440, scrim_cancel=True)
        self.students = students
        self._pre = set(preselected)

        self.search = QLineEdit(self.body)
        self.search.setPlaceholderText(t("pick_search"))
        self.search.setClearButtonEnabled(True)
        self.body_lay.addWidget(self.search)

        self.listw = QListWidget(self.body)
        self.listw.setSelectionMode(QAbstractItemView.NoSelection)
        self.listw.setMinimumHeight(320)
        enable_touch_scroll(self.listw)
        self.body_lay.addWidget(self.listw, 1)

        quick = QHBoxLayout()
        all_btn = make_button(t("pick_all"), "ghost", min_height=40)
        none_btn = make_button(t("pick_clear"), "ghost", min_height=40)
        quick.addWidget(all_btn)
        quick.addWidget(none_btn)
        quick.addStretch(1)
        self.body_lay.addLayout(quick)

        self.count_label = QLabel("", self.body)
        self.count_label.setStyleSheet(f"font-size:13px; color:{COLORS['ink_soft']}; background:transparent;")
        self.body_lay.addWidget(self.count_label)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        self.add_action(t("dlg_ok"), role="accept", primary=True)

        self.search.textChanged.connect(lambda t: self._fill(t))
        all_btn.clicked.connect(lambda: self._set_all(Qt.Checked))
        none_btn.clicked.connect(lambda: self._set_all(Qt.Unchecked))
        self.listw.itemChanged.connect(lambda _: self._refresh_count())

        # 填充并刷新计数（count_label 已就绪；此前该顺序错误会导致构造抛异常）
        self._fill("")

    def _fill(self, needle: str):
        self.listw.clear()
        needle = needle.strip()
        for s in self.students:
            num, name = s["num"], s.get("name", "") or ""
            hay = f"{num} {name}"
            if needle and needle not in hay:
                continue
            item = QListWidgetItem(f"{num:02d}　{name if name else t('unnamed')}")
            item.setData(Qt.UserRole, num)
            item.setSizeHint(QSize(0, 46))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if num in self._pre else Qt.Unchecked)
            self.listw.addItem(item)
        self._refresh_count()
        # 搜索过滤是高频操作：动画自带重入保护，连打字不会反复闪
        m_pop_in(self.listw.viewport(), dy=10, s=0.985, dur=360)

    def _refresh_count(self):
        lbl = getattr(self, "count_label", None)
        if lbl is None:
            return
        m_flip(lbl, t("pick_count_fmt", n=len(self.selected())))

    def _set_all(self, state):
        # 逐项 setCheckState 会触发 N 次 itemChanged；先屏蔽，最后只刷新一次
        self.listw.blockSignals(True)
        for i in range(self.listw.count()):
            self.listw.item(i).setCheckState(state)
        self.listw.blockSignals(False)
        self._refresh_count()
        m_pop_in(self.listw.viewport(), dy=12, s=0.975, dur=420)

    def selected(self) -> set[int]:
        out = set()
        for i in range(self.listw.count()):
            it = self.listw.item(i)
            if it.checkState() == Qt.Checked:
                out.add(int(it.data(Qt.UserRole)))
        return out


# ===========================================================================
# 设置弹窗：界面语言 / 引导模式入口 / 防重设置（应用内，即时生效）
# ===========================================================================

class AppSettingsDialog(MaterialDialog):
    """
    应用内设置：
    - 语言：中文 / English（切换后主窗口文案即时更新）；
    - 引导模式：可直接进入配置向导（模式 / 人数 / 名单）；
    - 防重设置：开关 + 时间窗口（与配置页联动）。
    保存后 applied=True，由主窗口做全局联动刷新。
    """

    def __init__(self, parent, store: ClassStore, cfg: dict):
        super().__init__(parent, t("settings_title"), card_width=540, scrim_cancel=True)
        self.store = store
        self.cfg = dict(cfg)
        self.applied = False

        # ---- 界面语言 ----
        lang_lab = QLabel(t("set_lang"), self.body)
        lang_lab.setStyleSheet(serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        self.body_lay.addWidget(lang_lab)
        self.seg_lang = SegmentedControl([t("lang_zh"), t("lang_en")],
                                         0 if get_lang() == "zh" else 1)
        self.body_lay.addWidget(self.seg_lang, 0, Qt.AlignLeft)

        # ---- 引导模式入口 ----
        mode_lab = QLabel(t("set_mode"), self.body)
        mode_lab.setStyleSheet(serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        self.body_lay.addWidget(mode_lab)
        self.btn_wizard = make_button(t("run_wizard"), "tonal", min_height=44)
        self.btn_wizard.clicked.connect(self._run_wizard)
        self.body_lay.addWidget(self.btn_wizard, 0, Qt.AlignLeft)

        # ---- 防重设置 ----
        anti_lab = QLabel(t("set_anti"), self.body)
        anti_lab.setStyleSheet(serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        self.body_lay.addWidget(anti_lab)
        # 说明文字单独占一整行：放在开关那一行里会被挤成三行，最后一行
        # 还会被行高裁掉一半（看着像「文字被控件压住」）。
        self.sw_anti = SwitchControl(bool(cfg.get("anti_dup_enabled", True)))
        self.spin_anti = QSpinBox(self.body)
        self.spin_anti.setRange(app_data.ANTI_DUP_MIN_HOURS, app_data.ANTI_DUP_MAX_HOURS)
        self.spin_anti.setValue(int(cfg.get("anti_dup_hours", 24)))
        self.spin_anti.setSuffix(" " + t("unit_hours"))
        # 跟着 QSS 的输入框最小高度（52）走：压到 44 会把上下内边距吃掉，
        # 文字贴着框顶、下方只剩一条 1px 底线，看着像被裁过。
        self.spin_anti.setMinimumHeight(52)
        self.spin_anti.setEnabled(self.sw_anti.isChecked())
        antial = QLabel(t("anti_label"), self.body)
        antial.setWordWrap(True)
        antial.setStyleSheet(f"color:{COLORS['ink']}; font-size:14px; background:transparent;")
        self.body_lay.addWidget(antial)
        anti_row = QHBoxLayout()
        anti_row.addStretch(1)
        anti_row.addWidget(self.spin_anti)
        anti_row.addSpacing(10)
        anti_row.addWidget(self.sw_anti)
        self.body_lay.addLayout(anti_row)
        self.sw_anti.toggled.connect(lambda ch: (self.spin_anti.setEnabled(ch),
                                                 m_bounce(self.spin_anti, s=0.90, dur=380)))

        # ---- 管理员密码（用户自己设置，存在程序目录 admin.json） ----
        # 标题和按钮同一行：设置弹窗本来就长，再堆四行会把底部的密码
        # 区块挤出可视区（滚动条一出现，用户根本看不到「修改密码」）。
        admin_head = QHBoxLayout()
        admin_head.setSpacing(10)
        admin_lab = QLabel(t("set_admin"), self.body)
        admin_lab.setStyleSheet(serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        admin_head.addWidget(admin_lab)
        admin_head.addStretch(1)
        self.btn_admin = make_button(t("btn_admin_set"), "tonal", min_height=44)
        self.btn_admin.clicked.connect(self._edit_admin)
        admin_head.addWidget(self.btn_admin)
        self.body_lay.addLayout(admin_head)

        self.admin_state = QLabel("", self.body)
        self.admin_state.setWordWrap(True)
        self.admin_state.setStyleSheet(
            f"color:{COLORS['ink_faint']}; font-size:13px; background:transparent;")
        self.body_lay.addWidget(self.admin_state)
        self._refresh_admin_state()

        # ---- 关于：项目地址 + 签名 ----
        about_lab = QLabel(t("set_github"), self.body)
        about_lab.setStyleSheet(serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        self.body_lay.addWidget(about_lab)
        # Qt 的富文本对 <a style> 支持不稳，颜色写在 <font> 上最可靠
        self.link = QLabel(
            f'<a href="{app_data.PROJECT_URL}" style="text-decoration:none;">'
            f'<font color="{COLORS["primary"]}">{app_data.PROJECT_URL}</font></a>',
            self.body)
        self.link.setOpenExternalLinks(True)
        self.link.setToolTip(t("set_github_hint"))
        self.link.setCursor(Qt.PointingHandCursor)
        self.link.setStyleSheet(
            f"font-size:13px; background:transparent; color:{COLORS['primary']};")
        self.link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.body_lay.addWidget(self.link)

        sig_row = QHBoxLayout()
        sig_row.setContentsMargins(0, 2, 0, 0)
        sig_row.addStretch(1)
        self.signature = signature_label(self.body, 13)
        sig_row.addWidget(self.signature)
        self.body_lay.addLayout(sig_row)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        save = self.add_action(t("set_save"), role="none", primary=True)
        save.clicked.connect(self._save)

    # ------------------------------------------------------------------
    def _refresh_admin_state(self):
        configured = security.is_configured(self.store.base_dir)
        self.admin_state.setText(t("set_admin_on") if configured else t("set_admin_unset"))
        self.btn_admin.setText(t("btn_admin_change") if configured else t("btn_admin_set"))

    def _edit_admin(self):
        """设置 / 修改管理员密码；改完刷新这一行的状态。"""
        if security.is_configured(self.store.base_dir):
            dlg = AdminChangeDialog(self, self.store.base_dir)
        else:
            dlg = AdminPasswordDialog(self, self.store.base_dir, title=t("admin_set_title"))
        if dlg.exec():
            if getattr(dlg, "changed", False):
                inform(self, t("admin_changed"))
            elif getattr(dlg, "verified", False):
                inform(self, t("admin_set_done"))
            self._refresh_admin_state()

    def _save(self):
        """保存：语言 + 防重设置，写盘并标记 applied。"""
        set_lang("en" if self.seg_lang.currentIndex() == 1 else "zh")
        cfg = self.store.load_config()
        cfg["anti_dup_enabled"] = self.sw_anti.isChecked()
        cfg["anti_dup_hours"] = self.spin_anti.value()
        self.store.save_config(cfg)
        self.cfg = cfg
        self.applied = True
        self.accept()

    def _run_wizard(self):
        """从设置进入配置向导（嵌套应用内弹窗）。"""
        wiz = SetupWizard(self.window(), self.store, self.store.load_config())
        if wiz.exec():
            self.cfg = self.store.load_config()
            self.applied = True


# ===========================================================================
# 管理员验证（删除记录前的密码门；首次使用时引导用户自己设置密码）
# ===========================================================================

def _make_pwd_edit(parent, placeholder: str) -> QLineEdit:
    """统一样式的密码输入框（与设置弹窗里的输入框同高）。"""
    edit = QLineEdit(parent)
    edit.setEchoMode(QLineEdit.Password)
    edit.setPlaceholderText(placeholder)
    edit.setMinimumHeight(56)
    edit.setMaxLength(security.MAX_LEN)
    edit.setStyleSheet(
        f"QLineEdit {{ font-size:17px; letter-spacing:2px; padding:0 16px;"
        f" background:{COLORS['surface_container_lowest']};"
        f" border:1.4px solid {COLORS['outline']};"
        f" border-radius:12px; min-height:54px; }}"
        f"QLineEdit:focus {{ border-color:{COLORS['primary']};"
        f" background:{COLORS['surface_container_low']}; }}")
    return edit


class AdminPasswordDialog(MaterialDialog):
    """管理员密码门。

    - 程序目录里没有 admin.json（首次使用）时，自动切换为「设置密码」形态：
      两次输入，保存后直接通过验证，不需要用户再输一遍；
    - 已经有密码时是验证形态：输入错误会抖动并提示。
    """

    def __init__(self, parent, base_dir, title: str | None = None, hint: str | None = None):
        self.base_dir = base_dir
        self.verified = False
        self.first_time = not security.is_configured(base_dir)
        super().__init__(parent,
                         title or (t("admin_set_title") if self.first_time else t("admin_title")),
                         card_width=460, scrim_cancel=True)

        tip = QLabel(hint or (t("admin_set_hint") if self.first_time else t("admin_hint")),
                     self.body)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"font-size:14px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(tip)

        self.edit = _make_pwd_edit(self.body,
                                   t("admin_placeholder") if not self.first_time
                                   else t("admin_new_placeholder"))
        self.body_lay.addWidget(self.edit)

        self.edit2 = None
        if self.first_time:
            self.edit2 = _make_pwd_edit(self.body, t("admin_pwd2_placeholder"))
            self.body_lay.addWidget(self.edit2)
            self.edit.returnPressed.connect(lambda: self.edit2.setFocus())
            self.edit2.returnPressed.connect(self._check)
        else:
            self.edit.returnPressed.connect(self._check)

        self.err = QLabel("", self.body)
        self.err.setStyleSheet(
            f"font-size:13px; color:{COLORS['error']}; background:transparent;")
        self.err.setVisible(False)
        self.body_lay.addWidget(self.err)

        if not self.first_time:
            # 忘记密码的出口放在这里：老师想起来要密码时，打开的正是这个框。
            forgot = QLabel(t("set_admin_forgot"), self.body)
            forgot.setWordWrap(True)
            forgot.setStyleSheet(
                f"font-size:12.5px; color:{COLORS['ink_faint']}; background:transparent;")
            self.body_lay.addWidget(forgot)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        ok = self.add_action(t("admin_ok_set") if self.first_time else t("admin_ok"),
                             role="none", primary=True)
        ok.clicked.connect(self._check)
        QTimer.singleShot(260, self, self.edit.setFocus)

    # ------------------------------------------------------------------
    def _fail(self, message: str, target: QLineEdit | None = None):
        self.err.setText(message)
        self.err.setVisible(True)
        m_pop_in(self.err, dy=12, s=0.92, dur=420)     # 错误提示弹入
        box = target or self.edit
        m_bounce(box, s=0.955, dur=360)                # 输入框弹性回弹
        m_burst(box, COLORS["error"], max_r=120, dur=560)  # 红色光环扩散
        box.selectAll()
        box.setFocus()
        self._shake()

    def _check(self):
        if self.first_time:
            pwd = self.edit.text().strip()
            again = self.edit2.text().strip() if self.edit2 else ""
            if not security.valid_password(pwd):
                self._fail(t("admin_short"), self.edit)
                return
            if pwd != again:
                self._fail(t("admin_mismatch"), self.edit2 or self.edit)
                return
            if not security.set_password(self.base_dir, pwd):
                self.err.setText(t("admin_save_fail"))
                self.err.setVisible(True)
                return
            self.verified = True
            security.unlock()
            self.accept()
            return

        if security.verify(self.base_dir, self.edit.text().strip()):
            self.verified = True
            security.unlock()
            self.accept()
            return
        self._fail(t("admin_wrong"))

    def _shake(self):
        """错误反馈：卡片左右轻微抖动（M3 错误态）。

        走 MotionEffect 的 dx（像素位移），不再动画化布局管理的 pos——
        后者会被布局重排"拽回"原位，看起来就是横向突然跳一下。
        """
        m_shake(self.card, amp=10, dur=320)


def require_admin(parent, base_dir, hint: str | None = None,
                  title: str | None = None) -> bool:
    """统一的管理员密码门：解锁中直接放行，否则弹密码框（未设置则引导设置）。

    所有配置类操作（设置、配置页、屏蔽、名单、班级管理、重置本轮）都走这里，
    通过一次后 10 分钟内免密，离开讲台想立刻上锁可点配置页的「立即锁定」。
    """
    if security.is_unlocked():
        security.touch()
        return True
    dlg = AdminPasswordDialog(parent, base_dir, title=title or t("admin_config_title"),
                              hint=hint)
    ok = bool(dlg.exec()) and dlg.verified
    return ok


class AdminChangeDialog(MaterialDialog):
    """修改管理员密码：当前密码 + 新密码 + 确认（设置弹窗入口）。"""

    def __init__(self, parent, base_dir):
        super().__init__(parent, t("admin_change_title"), card_width=460, scrim_cancel=True)
        self.base_dir = base_dir
        self.changed = False

        tip = QLabel(t("admin_change_hint"), self.body)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"font-size:14px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(tip)

        self.edit_old = _make_pwd_edit(self.body, t("admin_old_placeholder"))
        self.edit_new = _make_pwd_edit(self.body, t("admin_new_pwd_ph"))
        self.edit_new2 = _make_pwd_edit(self.body, t("admin_pwd2_placeholder"))
        for w in (self.edit_old, self.edit_new, self.edit_new2):
            self.body_lay.addWidget(w)
        self.edit_old.returnPressed.connect(lambda: self.edit_new.setFocus())
        self.edit_new.returnPressed.connect(lambda: self.edit_new2.setFocus())
        self.edit_new2.returnPressed.connect(self._check)

        self.err = QLabel("", self.body)
        self.err.setStyleSheet(
            f"font-size:13px; color:{COLORS['error']}; background:transparent;")
        self.err.setVisible(False)
        self.body_lay.addWidget(self.err)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        ok = self.add_action(t("admin_change_ok"), role="none", primary=True)
        ok.clicked.connect(self._check)
        QTimer.singleShot(260, self, self.edit_old.setFocus)

    def _fail(self, message: str, target: QLineEdit | None = None):
        self.err.setText(message)
        self.err.setVisible(True)
        m_pop_in(self.err, dy=12, s=0.92, dur=420)
        box = target or self.edit_old
        m_bounce(box, s=0.955, dur=360)
        m_burst(box, COLORS["error"], max_r=120, dur=560)
        box.selectAll()
        box.setFocus()
        m_shake(self.card, amp=10, dur=320)

    def _check(self):
        old = self.edit_old.text().strip()
        new = self.edit_new.text().strip()
        again = self.edit_new2.text().strip()
        if not security.verify(self.base_dir, old):
            self._fail(t("admin_old_wrong"), self.edit_old)
            return
        if not security.valid_password(new):
            self._fail(t("admin_short"), self.edit_new)
            return
        if new != again:
            self._fail(t("admin_mismatch"), self.edit_new2)
            return
        if not security.set_password(self.base_dir, new):
            self.err.setText(t("admin_save_fail"))
            self.err.setVisible(True)
            return
        self.changed = True
        security.unlock()
        self.accept()


# ===========================================================================
# 记录清理：按时间段删除（先归档，再移除）
# ===========================================================================

class HistoryCleanupDialog(MaterialDialog):
    """选择时间范围 → 预览条数 → 归档删除。所有控件按触摸大屏设计（>=48px）。"""

    def __init__(self, parent, store: ClassStore):
        super().__init__(parent, t("clean_title"), card_width=640, scrim_cancel=True)
        self.store = store
        self.deleted_count = 0
        self.archive_path = None
        self._preset = "today"

        bounds = store.history_bounds()
        self._bounds = bounds
        total = len(store.history())

        info = QLabel(f"该班级共 {total} 条记录" +
                      (f" · {bounds[0][:10]} ~ {bounds[1][:10]}" if bounds else ""), self.body)
        info.setStyleSheet(
            f"font-size:13px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(info)

        range_lab = QLabel(t("clean_range"), self.body)
        range_lab.setStyleSheet(
            f"font-size:15px; font-weight:600; color:{COLORS['on_surface']}; background:transparent;")
        self.body_lay.addWidget(range_lab)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chips = {}
        for key, label in (("today", t("clean_today")), ("7d", t("clean_7d")),
                           ("30d", t("clean_30d")), ("all", t("clean_all")),
                           ("custom", t("clean_custom"))):
            c = ChoiceChip(label, checked=(key == "today"), parent=self.body)
            c.clicked.connect(lambda _=False, k=key: self._use_preset(k))
            self.chips[key] = c
            chips.addWidget(c)
        chips.addStretch(1)
        self.body_lay.addLayout(chips)

        grid = QHBoxLayout()
        grid.setSpacing(12)
        col1 = QVBoxLayout()
        col1.setSpacing(6)
        l1 = QLabel(t("clean_start"), self.body)
        l1.setStyleSheet(f"font-size:12.5px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.dt_start = QDateTimeEdit(self.body)
        self.dt_start.setDisplayFormat("yyyy-MM-dd  HH:mm:ss")
        self.dt_start.setButtonSymbols(QDateTimeEdit.NoButtons)
        self.dt_start.setCalendarPopup(True)
        self.dt_start.setMinimumHeight(52)
        self.dt_start.setMinimumWidth(240)
        col1.addWidget(l1)
        col1.addWidget(self.dt_start)

        col2 = QVBoxLayout()
        col2.setSpacing(6)
        l2 = QLabel(t("clean_end"), self.body)
        l2.setStyleSheet(f"font-size:12.5px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.dt_end = QDateTimeEdit(self.body)
        self.dt_end.setDisplayFormat("yyyy-MM-dd  HH:mm:ss")
        self.dt_end.setButtonSymbols(QDateTimeEdit.NoButtons)
        self.dt_end.setCalendarPopup(True)
        self.dt_end.setMinimumHeight(52)
        self.dt_end.setMinimumWidth(240)
        col2.addWidget(l2)
        col2.addWidget(self.dt_end)

        grid.addLayout(col1, 1)
        grid.addLayout(col2, 1)
        self.body_lay.addLayout(grid)

        self.preview = QLabel("", self.body)
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet(
            f"font-size:15px; font-weight:500; color:{COLORS['vermilion']};"
            f" background:{COLORS['vermilion_soft']}; border-radius:8px; padding:12px 16px;")
        self.body_lay.addWidget(self.preview)

        warn = QLabel(t("clean_warn"), self.body)
        warn.setWordWrap(True)
        warn.setStyleSheet(
            f"font-size:12.5px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(warn)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        self.btn_delete = make_button(t("clean_btn"), "error", min_height=48)
        self.btn_delete.clicked.connect(self._do_delete)
        self.action_lay.addWidget(self.btn_delete)

        self.dt_start.dateTimeChanged.connect(lambda _: self._on_custom())
        self.dt_end.dateTimeChanged.connect(lambda _: self._on_custom())
        self._use_preset("today")

    # ------------------------------------------------------------ 区间
    def _use_preset(self, key: str):
        self._preset = key
        for k, c in self.chips.items():
            c.setChecked(k == key)
        now = QDateTime.currentDateTime()
        if key == "today":
            start = QDateTime(now.date(), QTime(0, 0, 0))
            end = QDateTime(now.date(), QTime(23, 59, 59))
        elif key == "7d":
            start = QDateTime(now.date().addDays(-6), QTime(0, 0, 0))
            end = QDateTime(now.date(), QTime(23, 59, 59))
        elif key == "30d":
            start = QDateTime(now.date().addDays(-29), QTime(0, 0, 0))
            end = QDateTime(now.date(), QTime(23, 59, 59))
        elif key == "all" and self._bounds:
            start = QDateTime.fromString(self._bounds[0], "yyyy-MM-dd HH:mm:ss")
            end = QDateTime.fromString(self._bounds[1], "yyyy-MM-dd HH:mm:ss")
        else:
            return self._update_preview()
        for w, v in ((self.dt_start, start), (self.dt_end, end)):
            w.blockSignals(True)
            w.setDateTime(v)
            w.blockSignals(False)
        self._update_preview()

    def _on_custom(self):
        self._preset = "custom"
        for k, c in self.chips.items():
            c.setChecked(k == "custom")
        self._update_preview()

    def _range(self) -> tuple[str, str]:
        return (self.dt_start.dateTime().toString("yyyy-MM-dd HH:mm:ss"),
                self.dt_end.dateTime().toString("yyyy-MM-dd HH:mm:ss"))

    def _update_preview(self):
        start, end = self._range()
        total = len(self.store.history())
        if start > end:
            text, enabled = t("clean_invalid"), False
        else:
            n = self.store.count_history_range(start, end)
            if n <= 0:
                text, enabled = t("clean_preview_none"), False
            else:
                text, enabled = t("clean_preview_fmt", n=n, total=total), True
        m_flip(self.preview, text)   # 预览文案翻转切换；相同文案不闪
        if self.btn_delete.isEnabled() != enabled:
            self.btn_delete.setEnabled(enabled)
            m_bounce(self.btn_delete, s=0.90, dur=360)

    # ------------------------------------------------------------ 删除
    def _do_delete(self):
        start, end = self._range()
        if start > end:
            inform(self, t("clean_title"), t("clean_invalid"), warn=True)
            return
        n = self.store.count_history_range(start, end)
        if n <= 0:
            return
        if not ask(self, t("clean_title"), t("clean_confirm_fmt", n=n, start=start, end=end),
                   yes=t("clean_btn"), no=t("dlg_cancel")):
            return
        try:
            count, path = self.store.delete_history_range(start, end)
        except Exception:
            inform(self, t("clean_title"), t("clean_fail"), warn=True)
            return
        self.deleted_count = count
        self.archive_path = path
        self.accept()


# ===========================================================================
# 筛选抽号：先配性别，再按 性别 / 座号区间 / 历史抽中次数 收窄范围
# ===========================================================================

class GenderEditorDialog(MaterialDialog):
    """配置性别。

    交互：点「性别」列循环 男 → 女 → 未设置；也可选中多行后批量设置。
    只写班级目录下的 genders.json，不动名单本身。
    """

    def __init__(self, parent, store: ClassStore, cfg: dict):
        super().__init__(parent, t("gender_title"), card_width=620, scrim_cancel=True)
        self.store = store
        self.cfg = cfg
        self.saved = False
        self._students = store.get_students(cfg)
        self._draft: dict[int, str] = dict(store.genders())

        # 右侧留 10px：正文万一要滚动，外层滚动条不会压住表格最后一列
        self.body_lay.setContentsMargins(0, 6, 10, 2)

        tip = QLabel(t("gender_hint"), self.body)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"font-size:13.5px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(tip)

        self.count = QLabel("", self.body)
        self.count.setMinimumHeight(20)
        self.count.setStyleSheet(
            f"font-size:13px; color:{COLORS['primary']}; background:transparent;")
        self.body_lay.addWidget(self.count)

        self.table = QTableWidget(len(self._students), 3, self.body)
        self.table.setHorizontalHeaderLabels(
            [t("gender_col_num"), t("gender_col_name"), t("gender_col_gender")])
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 78)
        self.table.setColumnWidth(2, 132)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setShowGrid(False)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setFrameShape(QFrame.NoFrame)
        self.table.viewport().setAutoFillBackground(False)
        self.table.viewport().setStyleSheet("background:transparent;")
        enable_touch_scroll(self.table)
        # 高度不再写死 360：窗口只有 600 高时，卡片可用高减去标题/按钮区
        # 只剩不到 300px，写死 360 会把下面一排「全选/设男生/设女生/清除」
        # 推到卡片外面，只露出上半截——就是用户看到的「界面显示有问题」。
        self.table.setFixedHeight(240)
        self.table.cellClicked.connect(self._on_cell)
        self.body_lay.addWidget(self.table)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_all = make_button(t("gender_select_all"), "text", min_height=44)
        self.btn_all.clicked.connect(self.table.selectAll)
        self.btn_male = make_button(t("gender_set_male"), "", min_height=44)
        self.btn_female = make_button(t("gender_set_female"), "ghost", min_height=44)
        self.btn_clear = make_button(t("gender_clear"), "ghost", min_height=44)
        self.btn_male.clicked.connect(lambda: self._apply_selected(app_data.GENDER_MALE))
        self.btn_female.clicked.connect(lambda: self._apply_selected(app_data.GENDER_FEMALE))
        self.btn_clear.clicked.connect(lambda: self._apply_selected(""))
        bar.addWidget(self.btn_all)
        bar.addWidget(self.btn_male)
        bar.addWidget(self.btn_female)
        bar.addWidget(self.btn_clear)
        bar.addStretch(1)
        self.body_lay.addLayout(bar)

        sel_hint = QLabel(t("gender_bulk_hint"), self.body)
        sel_hint.setWordWrap(True)
        sel_hint.setMinimumHeight(18)
        sel_hint.setStyleSheet(
            f"font-size:12px; color:{COLORS['ink_faint']}; background:transparent;")
        self.body_lay.addWidget(sel_hint)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        ok = self.add_action(t("dlg_ok"), role="none", primary=True)
        ok.clicked.connect(self._save)

        self._rebuild()

    # ------------------------------------------------------------------
    def _fit_table(self):
        """把表格高度调到「整行、且整块正文不超出卡片可视区」。

        写死高度会出两种毛病：窗口矮时下面那排批量按钮被挤出卡片，
        窗口高时最后一行被切一半。这里按卡片可用高度算行数再吸附到整行。
        """
        row = 46                                   # 与 setDefaultSectionSize 一致
        head = self.table.horizontalHeader().sizeHint().height()
        top = self.parentWidget().window() if self.parentWidget() else None
        h = top.size().height() if top is not None else 720
        # 卡片可用高 0.86*h，减去标题/落款/按钮行与正文里除表格外的固定内容
        budget = int(max(320, h) * 0.86) - 150 - 176
        rows = int(max(3, (budget - head) // row))
        rows = min(rows, max(1, len(self._students)))
        self.table.setFixedHeight(int(head + rows * row + 1))
        self._card_lay.activate()
        lay = self.layout()
        if lay is not None:
            lay.activate()

    def _prepare_show(self):
        self._fit_table()
        super()._prepare_show()

    # ------------------------------------------------------------------
    def _gtext(self, g: str) -> str:
        if g == app_data.GENDER_MALE:
            return t("gender_male")
        if g == app_data.GENDER_FEMALE:
            return t("gender_female")
        return t("gender_unset")

    def _gcolor(self, g: str) -> str:
        if g == app_data.GENDER_MALE:
            return COLORS["primary"]
        if g == app_data.GENDER_FEMALE:
            return COLORS["tertiary"]
        return COLORS["outline"]

    def _rebuild(self):
        for r, s in enumerate(self._students):
            num, name = s["num"], s.get("name", "")
            c0 = QTableWidgetItem(f"{num:02d}")
            c1 = QTableWidgetItem(name or t("unnamed"))
            c2 = QTableWidgetItem(self._gtext(self._draft.get(num, "")))
            c2.setForeground(QColor(self._gcolor(self._draft.get(num, ""))))
            c2.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(r, 0, c0)
            self.table.setItem(r, 1, c1)
            self.table.setItem(r, 2, c2)
        self._refresh_count()

    def _refresh_count(self):
        m = sum(1 for v in self._draft.values() if v == app_data.GENDER_MALE)
        f = sum(1 for v in self._draft.values() if v == app_data.GENDER_FEMALE)
        total = len(self._students)
        self.count.setText(t("gender_count_fmt", n=min(total, m + f), total=total, m=m, f=f))

    def _on_cell(self, row: int, col: int):
        """点「性别」列循环 男 → 女 → 未设置；点其他列只是选中。"""
        if col != 2 or not (0 <= row < len(self._students)):
            return
        num = self._students[row]["num"]
        cur = self._draft.get(num, "")
        nxt = {app_data.GENDER_MALE: app_data.GENDER_FEMALE,
               app_data.GENDER_FEMALE: ""}.get(cur, app_data.GENDER_MALE)
        if nxt:
            self._draft[num] = nxt
        else:
            self._draft.pop(num, None)
        item = self.table.item(row, 2)
        item.setText(self._gtext(nxt))
        item.setForeground(QColor(self._gcolor(nxt)))
        m_bounce(item and self.table, s=0.995, dur=260)
        self._refresh_count()

    def _apply_selected(self, g: str):
        rows = sorted({i.row() for i in self.table.selectedItems()})
        if not rows:
            inform(self, t("gender_title"), t("gender_pick_first"), warn=True)
            return
        for r in rows:
            if not (0 <= r < len(self._students)):
                continue
            num = self._students[r]["num"]
            if g:
                self._draft[num] = g
            else:
                self._draft.pop(num, None)
            item = self.table.item(r, 2)
            item.setText(self._gtext(g))
            item.setForeground(QColor(self._gcolor(g)))
        self._refresh_count()

    def _save(self):
        self.store.set_genders(self._draft)
        self.saved = True
        self.accept()


class FilterDrawDialog(MaterialDialog):
    """筛选抽号：性别 + 座号区间 + 历史抽中次数 → 预览可抽人数 → 抽取 1~N 人。

    性别筛选必须先把全班性别配好（配置展示 → 筛选设置），否则男生/女生
    两项不可点，并给出「去配置」入口。
    """

    def __init__(self, parent, store: ClassStore, cfg: dict):
        super().__init__(parent, t("filter_title"), card_width=620, scrim_cancel=True)
        self.store = store
        self.cfg = cfg
        self.result: dict | None = None
        self._students = store.get_students(cfg)
        self._total = max(1, len(self._students))
        self._gender = ""
        self._drawn_mode = "all"
        self._pool_n = 0

        # 小窗（686x600）也尽量一屏放下：收紧行距，提示压成一行
        self.body_lay.setSpacing(10)
        tip = QLabel(t("filter_hint"), self.body)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"font-size:13.5px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(tip)

        # ---- 性别未配置提示 ----
        self.notice = QWidget(self.body)
        nl = QHBoxLayout(self.notice)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(10)
        self.notice_lab = QLabel("", self.notice)
        self.notice_lab.setWordWrap(True)
        self.notice_lab.setStyleSheet(
            f"font-size:12.5px; color:{COLORS['camel']}; background:transparent;")
        self.btn_go_gender = make_button(t("filter_go_config"), "tonal", min_height=40)
        self.btn_go_gender.clicked.connect(self._edit_genders)
        nl.addWidget(self.notice_lab, 1)
        nl.addWidget(self.btn_go_gender)
        self.body_lay.addWidget(self.notice)

        # ---- 性别 ----
        self.body_lay.addWidget(self._sec(t("filter_gender")))
        self.g_chips: dict[str, ChoiceChip] = {}
        grow = QHBoxLayout()
        grow.setSpacing(8)
        for key, label in (("", t("filter_all")), (app_data.GENDER_MALE, t("filter_male")),
                           (app_data.GENDER_FEMALE, t("filter_female"))):
            c = ChoiceChip(label, key == "", self.body)
            c.clicked.connect(lambda _=False, k=key: self._pick_gender(k))
            self.g_chips[key] = c
            grow.addWidget(c)
        grow.addStretch(1)
        self.body_lay.addLayout(grow)

        # ---- 座号区间 ----
        self.body_lay.addWidget(self._sec(t("filter_range")))
        rrow = QHBoxLayout()
        rrow.setSpacing(8)
        self.range_lab = QLabel(t("filter_range_all"), self.body)
        self.range_lab.setStyleSheet(
            f"font-size:13px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.sw_range = SwitchControl(True)          # True = 不限座号
        self.sp_lo = self._num_spin(1)
        self.sp_hi = self._num_spin(self._total)
        self.sp_hi.setValue(self._total)
        self.range_word = QLabel(t("filter_to"), self.body)
        self.range_word.setStyleSheet(
            f"font-size:13px; color:{COLORS['on_surface_variant']}; background:transparent;")
        rrow.addWidget(self.range_lab)
        rrow.addWidget(self.sw_range)
        rrow.addSpacing(6)
        rrow.addWidget(self.sp_lo)
        rrow.addWidget(self.range_word)
        rrow.addWidget(self.sp_hi)
        rrow.addStretch(1)
        self.body_lay.addLayout(rrow)
        self.sw_range.toggled.connect(self._on_range_toggle)

        # ---- 历史抽中次数 ----
        self.body_lay.addWidget(self._sec(t("filter_drawn")))
        drow = QHBoxLayout()
        drow.setSpacing(8)
        self.d_chips: dict[str, ChoiceChip] = {}
        for key, label in (("all", t("filter_drawn_all")), ("never", t("filter_drawn_never")),
                           ("max", t("filter_drawn_max_any"))):
            c = ChoiceChip(label, key == "all", self.body)
            c.clicked.connect(lambda _=False, k=key: self._pick_drawn(k))
            self.d_chips[key] = c
            drow.addWidget(c)
        self.sp_drawn = self._num_spin(0, suffix=t("filter_times_suffix"))
        self.sp_drawn.setValue(3)
        self.sp_drawn.setFixedWidth(110)
        self.sp_drawn.setVisible(False)
        drow.addWidget(self.sp_drawn)
        drow.addStretch(1)
        self.body_lay.addLayout(drow)

        # ---- 预览 + 人数 ----
        self.preview = QLabel("", self.body)
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet(
            f"font-size:13px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.body_lay.addWidget(self.preview)

        crow = QHBoxLayout()
        crow.setSpacing(10)
        pick_lab = QLabel(t("filter_pick_count"), self.body)
        pick_lab.setStyleSheet(
            f"font-size:13px; color:{COLORS['on_surface_variant']}; background:transparent;")
        self.stepper = NumberStepper(1, 1, 1, self.body)
        self.stepper.valueChanged.connect(lambda n: self._sync_start())
        crow.addWidget(pick_lab)
        crow.addWidget(self.stepper)
        crow.addStretch(1)
        self.body_lay.addLayout(crow)

        self.add_action(t("dlg_cancel"), role="reject", primary=False)
        self.btn_start = self.add_action(t("filter_start_n", n=1), role="none", primary=True)
        self.btn_start.clicked.connect(self._start)

        self.sp_lo.valueChanged.connect(lambda _: self._refresh())
        self.sp_hi.valueChanged.connect(lambda _: self._refresh())
        self.sp_drawn.valueChanged.connect(lambda _: self._refresh())
        self._refresh_gender_state()
        self._on_range_toggle(self.sw_range.isChecked())
        self._refresh()

    # ------------------------------------------------------------------
    def _sec(self, text: str) -> QLabel:
        lab = QLabel(text, self.body)
        lab.setStyleSheet(
            serif_style(16, COLORS["ink"], 600) + "; background:transparent;")
        return lab

    def _num_spin(self, value: int, suffix: str = "") -> QSpinBox:
        sp = QSpinBox(self.body)
        sp.setRange(0 if suffix else 1, max(1, self._total))
        sp.setValue(value)
        if suffix:
            sp.setSuffix(" " + suffix)
        else:
            sp.setSuffix(" " + t("filter_num_suffix"))
        sp.setMinimumHeight(48)
        sp.setFixedWidth(110 if not suffix else 110)
        return sp

    def _on_range_toggle(self, unlimited: bool):
        # SwitchControl(True) = 不限座号；关掉才按区间筛
        self.sp_lo.setEnabled(not unlimited)
        self.sp_hi.setEnabled(not unlimited)
        self.range_word.setEnabled(not unlimited)
        self._refresh()

    def _pick_gender(self, key: str):
        if key and not self._gender_ready():
            return
        self._gender = key
        for k, chip in self.g_chips.items():
            chip.blockSignals(True)
            chip.setChecked(k == key)
            chip.blockSignals(False)
        self._refresh()

    def _pick_drawn(self, key: str):
        self._drawn_mode = key
        for k, chip in self.d_chips.items():
            chip.blockSignals(True)
            chip.setChecked(k == key)
            chip.blockSignals(False)
        self.sp_drawn.setVisible(key == "max")
        self._refresh()

    def _gender_ready(self) -> bool:
        return self.store.gender_ready(self._students)

    def _refresh_gender_state(self):
        ready = self._gender_ready()
        summ = self.store.gender_summary(self._students)
        for key in (app_data.GENDER_MALE, app_data.GENDER_FEMALE):
            self.g_chips[key].setEnabled(ready)
        self.notice.setVisible(not ready)
        if not ready:
            self.notice_lab.setText(
                t("filter_gender_unset_fmt", n=summ["configured"], total=summ["total"]))
            if self._gender:
                self._gender = ""
                self.g_chips[""].setChecked(True)
                for k in (app_data.GENDER_MALE, app_data.GENDER_FEMALE):
                    self.g_chips[k].setChecked(False)

    def _edit_genders(self):
        if not require_admin(self, self.store.base_dir, hint=t("admin_gender_hint")):
            return
        dlg = GenderEditorDialog(self, self.store, self.cfg)
        if dlg.exec() and dlg.saved:
            self._students = self.store.get_students(self.cfg)
            self._refresh_gender_state()
            self._refresh()

    def _collect_filter(self) -> dict:
        f: dict = {"gender": self._gender}
        if not self.sw_range.isChecked():
            lo, hi = self.sp_lo.value(), self.sp_hi.value()
            if lo > hi:
                lo, hi = hi, lo
            f["num_min"], f["num_max"] = lo, hi
        if self._drawn_mode == "never":
            f["max_drawn"] = 0
        elif self._drawn_mode == "max":
            f["max_drawn"] = self.sp_drawn.value()
        return f

    def _refresh(self):
        flt = self._collect_filter()
        snap = self.store.pool_snapshot(self.cfg, flt)
        cand, pool = len(snap["candidates"]), len(snap["pool"])
        self._pool_n = pool
        self.preview.setText(t("filter_preview_fmt", c=cand, p=pool))
        self.preview.setStyleSheet(
            f"font-size:13px; background:transparent; color:"
            f"{COLORS['error'] if pool == 0 else COLORS['on_surface_variant']};")
        self.stepper.setMaximum(max(1, pool))
        if self.stepper.value() > max(1, pool):
            self.stepper.setValue(max(1, pool))
        self.btn_start.setEnabled(pool > 0)
        self._sync_start()

    def _sync_start(self):
        n = self.stepper.value()
        self.btn_start.setText(t("filter_start_n", n=n))

    def _start(self):
        if self._pool_n <= 0:
            inform(self, t("filter_title"), t("filter_empty"), warn=True)
            return
        self.result = {"filter": self._collect_filter(),
                       "want": min(self.stepper.value(), self._pool_n)}
        self.accept()
