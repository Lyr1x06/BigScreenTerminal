#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""大屏控制终端：按星期定时关屏/关机、任务栏自动隐藏监测、输入法锁定、大屏画笔与触控冻结。"""

import ctypes
import datetime
import os
import sys
import tempfile
import uuid
import winreg
from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSystemTrayIcon, QTimeEdit, QToolButton,
    QVBoxLayout, QWidget,
)

from annotation_pen import AnnotationController
from blackout import BlackoutController
from ime_guard import CHECK_INTERVAL_MS as IME_CHECK_INTERVAL_MS, InputMethodGuard
from make_icon import render_icon_pixmap
from power import shutdown
from schedule import ALL_DAYS, due_occurrence, next_occurrence, normalize_rule
from settings import Settings
from startup import StartupEntry, StartupManager
from startup_dialog import StartupDialog
from taskbar import CHECK_INTERVAL_MS, TaskbarAutoHideGuard
from touch_freeze import TouchFreezeController
from ui_widgets import (
    AmbientRootWidget, BrandMark, GlassPanel, ModernCheckBox, ModernComboBox,
    ModernDoubleSpinBox, ModernTimeEdit, StatusDot, THEME_QSS, Toggle,
    WindowControlButton, make_vector_icon,
)
from weather import WeatherWorker
from weather_dialog import WeatherDialog
from window_effects import disable_native_border, set_window_rounding


APP_NAME = "大屏控制终端"
VERSION = "3.0.0"
STARTUP_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_REG_VALUE = "BigScreenTerminal"
WEEKDAYS = ("一", "二", "三", "四", "五", "六", "日")
ACTION_LABELS = {"blackout": "关屏", "shutdown": "关机"}

QSS = THEME_QSS + """
QToolButton#iconGhost {
    background: #141e30;
    border: 1px solid #263652;
    border-radius: 8px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}
QToolButton#iconGhost:hover {
    background: #1c2b44;
    border-color: #3d5880;
}
QPushButton#freezeBadge {
    background: rgba(255, 255, 255, 0.05);
    color: #8b9eb8;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#freezeBadge:hover {
    background: rgba(255, 255, 255, 0.10);
    color: #e2ecf8;
}
QPushButton#freezeBadge[frozen="true"] {
    background: rgba(245, 158, 11, 0.16);
    color: #fcd34d;
    border: 1px solid rgba(245, 158, 11, 0.45);
}
QPushButton#freezeBadge[frozen="true"]:hover {
    background: rgba(245, 158, 11, 0.26);
    color: #fef3c7;
}
"""


class ScheduleRow(QFrame):
    changed = Signal()
    removed = Signal(object)

    def __init__(self, rule, parent=None):
        super().__init__(parent)
        self.rule = rule
        self._last_dimmed = None
        self.setObjectName("scheduleRow")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 11, 12, 11)
        outer.setSpacing(9)
        top = QHBoxLayout()
        top.setSpacing(8)

        self.time_edit = ModernTimeEdit()
        hour, minute = map(int, rule["time"].split(":"))
        self.time_edit.setTime(QTime(hour, minute))
        self.time_edit.setFixedWidth(82)
        self.time_edit.setToolTip("支持直接键盘键入时间（如 2200 或 8:30）、方向键或滚轮调整。")
        top.addWidget(self.time_edit)

        self.action_combo = ModernComboBox()
        for value, label in ACTION_LABELS.items():
            self.action_combo.addItem(label, value)
        self.action_combo.setCurrentIndex(self.action_combo.findData(rule["action"]))
        self.action_combo.setFixedWidth(104)
        top.addWidget(self.action_combo)
        top.addStretch()

        enable_label = QLabel("启用")
        enable_label.setObjectName("field")
        top.addWidget(enable_label)
        self.enabled_toggle = Toggle(checked=rule["enabled"])
        self.enabled_toggle.setAccessibleName("启用定时规则")
        top.addWidget(self.enabled_toggle)

        remove = QToolButton()
        remove.setObjectName("removeButton")
        remove.setIcon(make_vector_icon("remove", "#8b9eb8", 13))
        remove.setIconSize(QSize(13, 13))
        remove.setToolTip("删除规则")
        remove.setCursor(Qt.PointingHandCursor)
        remove.clicked.connect(lambda: self.removed.emit(self))
        top.addWidget(remove)
        outer.addLayout(top)

        days_row = QHBoxLayout()
        days_row.setSpacing(5)
        days_label = QLabel("星期")
        days_label.setObjectName("field")
        days_row.addWidget(days_label)
        self.day_buttons = []
        for index, label in enumerate(WEEKDAYS):
            button = QPushButton(label)
            button.setObjectName("dayChip")
            button.setCheckable(True)
            button.setChecked(index in rule["days"])
            button.setAccessibleName(f"星期{label}")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(self._on_day_changed)
            self.day_buttons.append(button)
            days_row.addWidget(button)
        days_row.addStretch()
        outer.addLayout(days_row)

        self.once_checkbox = ModernCheckBox("仅执行一次")
        self.once_checkbox.setChecked(rule.get("once", False))
        self.once_checkbox.setToolTip("在下一次符合时间和星期的时刻执行，触发后自动停用。")
        outer.addWidget(self.once_checkbox)

        self.time_edit.timeChanged.connect(self._changed)
        self.action_combo.currentIndexChanged.connect(self._changed)
        self.enabled_toggle.toggled.connect(self._changed)
        self.once_checkbox.toggled.connect(self._changed)
        self._apply_dim(force=True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        enabled = self.enabled_toggle.isChecked()
        action = self.action_combo.currentData()

        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if enabled:
            grad.setColorAt(0.0, QColor("#1a253b"))
            grad.setColorAt(1.0, QColor("#151f32"))
            border_color = QColor(148, 163, 184, 34)
        else:
            grad.setColorAt(0.0, QColor("#121a2a"))
            grad.setColorAt(1.0, QColor("#101726"))
            border_color = QColor(148, 163, 184, 18)

        painter.setPen(QPen(border_color, 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        if not enabled:
            stripe_color = QColor("#2a3952")
        elif action == "shutdown":
            stripe_color = QColor("#f59e0b")
        else:
            stripe_color = QColor("#38bdf8")

        painter.setPen(Qt.NoPen)
        painter.setBrush(stripe_color)
        stripe = QRectF(rect.left() + 4.5, rect.top() + 11.0, 3.0, max(12.0, rect.height() - 22.0))
        painter.drawRoundedRect(stripe, 1.5, 1.5)

    def _on_day_changed(self):
        if not any(button.isChecked() for button in self.day_buttons):
            self.sender().setChecked(True)
        self._changed()

    def _changed(self, *_):
        self.rule.update(self.to_rule())
        self._apply_dim()
        self.changed.emit()

    def _apply_dim(self, force=False):
        dimmed = not self.enabled_toggle.isChecked()
        if not force and dimmed == self._last_dimmed:
            self.update()
            return
        self._last_dimmed = dimmed
        self.setProperty("dimmed", dimmed)
        self.style().unpolish(self)
        self.style().polish(self)
        for child in self.findChildren(QWidget):
            if child is self.time_edit or child is self.time_edit.lineEdit():
                if self.time_edit.hasFocus():
                    continue
            child.style().unpolish(child)
            child.style().polish(child)
        self.update()

    def to_rule(self):
        return {
            "id": self.rule["id"],
            "time": self.time_edit.time().toString("HH:mm"),
            "action": self.action_combo.currentData(),
            "days": [index for index, button in enumerate(self.day_buttons)
                     if button.isChecked()],
            "enabled": self.enabled_toggle.isChecked(),
            "once": self.once_checkbox.isChecked(),
        }


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setObjectName("titleBar")
        self.setFixedHeight(50)
        self._drag_origin = None
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 6, 12, 6)
        row.setSpacing(10)

        row.addWidget(BrandMark(22), 0, Qt.AlignVCenter)

        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        row.addWidget(title, 0, Qt.AlignVCenter)

        author = QLabel("by Lyr1x")
        author.setObjectName("appAuthor")
        row.addWidget(author, 0, Qt.AlignVCenter)

        row.addStretch()

        self.min_button = WindowControlButton("minimize")
        self.min_button.setToolTip("最小化")
        self.min_button.setObjectName("windowButton")
        self.min_button.clicked.connect(window._minimize)
        row.addWidget(self.min_button)

        self.max_button = WindowControlButton("maximize")
        self.max_button.setToolTip("最大化或还原")
        self.max_button.setObjectName("windowButton")
        self.max_button.clicked.connect(window._toggle_maximize)
        row.addWidget(self.max_button)

        self.close_button = WindowControlButton("close")
        self.close_button.setToolTip("关闭")
        self.close_button.setObjectName("closeButton")
        self.close_button.clicked.connect(window.close)
        row.addWidget(self.close_button)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.window._custom_maximized:
                return
            self._drag_origin = event.globalPosition().toPoint() - self.window.pos()
            handle = self.window.windowHandle()
            if handle and handle.startSystemMove():
                self._drag_origin = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None and event.buttons() & Qt.LeftButton:
            self.window.move(event.globalPosition().toPoint() - self._drag_origin)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window._toggle_maximize()
        super().mouseDoubleClickEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, start_minimized=False, settings=None, selftest=None, ime_guard=None):
        super().__init__()
        self._selftest = ("--selftest" in sys.argv) if selftest is None else bool(selftest)
        self._quitting = False
        self._custom_maximized = False
        self._restore_geometry = None
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(840, 620)
        self.resize(960, 680)
        self.settings = settings or Settings()
        self.schedule_rows = []
        self._fired = set()
        self._weather_started = set()
        self._weather_workers = []
        self._weather_alerts = []
        self.tray = None
        self._tray_pen_action = None
        self._tray_freeze_action = None
        self.blackout = BlackoutController()
        self.taskbar_guard = TaskbarAutoHideGuard()
        self.ime_guard = ime_guard if ime_guard is not None else InputMethodGuard()
        self.annotation = AnnotationController(parent=self)
        self.touch_freeze = TouchFreezeController(
            parent=self,
            enable_native=(not self._selftest and sys.platform == "win32"
                           and os.environ.get("QT_QPA_PLATFORM") != "offscreen"),
        )
        self.touch_freeze.frozen_changed.connect(self._on_touch_freeze_changed)
        self.annotation.dock_position_changed.connect(self._on_pen_dock_moved)
        self._pending_save = QTimer(self)
        self._pending_save.setSingleShot(True)
        self._pending_save.setInterval(400)
        self._pending_save.timeout.connect(self._save_settings)

        self._init_ui()
        self._init_tray()
        self._apply_saved()
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._on_tick)
        self._clock_timer.start(1000)
        self._on_tick()
        if not self._selftest:
            self._taskbar_timer = QTimer(self)
            self._taskbar_timer.timeout.connect(self._check_taskbar)
            self._taskbar_timer.setTimerType(Qt.PreciseTimer)
            self._taskbar_timer.start(CHECK_INTERVAL_MS)
            self._check_taskbar()

            self._ime_timer = QTimer(self)
            self._ime_timer.timeout.connect(self._check_ime)
            self._ime_timer.start(IME_CHECK_INTERVAL_MS)
            self._check_ime(initial=True)

            self.touch_freeze.start()
        if start_minimized and not self._selftest:
            QTimer.singleShot(0, self._show_tray_only)

    def _init_ui(self):
        root = AmbientRootWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title_bar = TitleBar(self)
        outer.addWidget(self.title_bar)

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(20, 14, 20, 16)
        body.setSpacing(13)

        header = QHBoxLayout()
        header.setSpacing(10)
        sub = QLabel("按星期定时 · 关屏 · 自动关机 · 输入法锁定 · 大屏批注")
        sub.setObjectName("appSub")
        header.addWidget(sub, 0, Qt.AlignVCenter)
        header.addStretch()
        self.date_label = QLabel()
        self.date_label.setObjectName("dateBadge")
        header.addWidget(self.date_label, 0, Qt.AlignVCenter)
        self.clock_label = QLabel()
        self.clock_label.setObjectName("clock")
        header.addWidget(self.clock_label, 0, Qt.AlignVCenter)
        body.addLayout(header)

        panels = QHBoxLayout()
        panels.setSpacing(16)
        panels.addWidget(self._build_schedule_panel(), 3)
        panels.addWidget(self._build_control_panel(), 2)
        body.addLayout(panels, 1)

        footer = QHBoxLayout()
        footer.setSpacing(9)
        auto_lbl = QLabel("开机自启动")
        auto_lbl.setObjectName("footerLabel")
        footer.addWidget(auto_lbl)
        self.autostart_toggle = Toggle()
        self.autostart_toggle.setAccessibleName("开机自启动")
        self.autostart_toggle.toggled.connect(self._on_autostart_toggled)
        footer.addWidget(self.autostart_toggle)
        footer.addSpacing(16)
        tray_lbl = QLabel("最小化到托盘")
        tray_lbl.setObjectName("footerLabel")
        footer.addWidget(tray_lbl)
        self.tray_toggle = Toggle()
        self.tray_toggle.setAccessibleName("最小化到托盘")
        self.tray_toggle.setToolTip("开启后，最小化或关闭窗口会收起到系统托盘。")
        self.tray_toggle.toggled.connect(self._on_tray_toggled)
        footer.addWidget(self.tray_toggle)
        footer.addStretch()
        version = QLabel(f"v{VERSION} · Windows 10/11")
        version.setObjectName("versionLabel")
        footer.addWidget(version)
        body.addLayout(footer)
        outer.addWidget(content, 1)
        self.setCentralWidget(root)

    def _build_schedule_panel(self):
        panel = GlassPanel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 15, 16, 14)
        layout.setSpacing(11)

        title_row = QHBoxLayout()
        title = QLabel("定时规则")
        title.setObjectName("cardTitle")
        title_row.addWidget(title)
        title_row.addStretch()
        self.rule_count_label = QLabel("0 条规则")
        self.rule_count_label.setObjectName("sectionMeta")
        title_row.addWidget(self.rule_count_label)
        layout.addLayout(title_row)

        self.schedule_scroll = QScrollArea()
        self.schedule_scroll.setWidgetResizable(True)
        list_box = QWidget()
        self.schedule_layout = QVBoxLayout(list_box)
        self.schedule_layout.setContentsMargins(0, 2, 4, 2)
        self.schedule_layout.setSpacing(9)
        self.schedule_layout.addStretch()
        self.schedule_scroll.setWidget(list_box)
        layout.addWidget(self.schedule_scroll, 1)

        add = QPushButton("添加规则")
        add.setObjectName("subtleAdd")
        add.setIcon(make_vector_icon("plus", "#7dd3fc", 14))
        add.setIconSize(QSize(14, 14))
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self._add_default_rule)
        layout.addWidget(add)

        next_row = QHBoxLayout()
        next_row.setSpacing(6)
        self.next_dot = StatusDot("#475569")
        next_row.addWidget(self.next_dot, 0, Qt.AlignVCenter)
        self.next_label = QLabel("暂无定时规则")
        self.next_label.setObjectName("statusOk")
        next_row.addWidget(self.next_label, 1)
        layout.addLayout(next_row)
        return panel

    def _build_control_panel(self):
        panel = GlassPanel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 13)
        layout.setSpacing(9)

        title = QLabel("屏幕与启动项")
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        description = QLabel("关屏时覆盖所有显示器，电脑保持运行。\n仅鼠标右键退出关屏。")
        description.setObjectName("field")
        description.setWordWrap(True)
        layout.addWidget(description)

        black = QPushButton("立即关屏")
        black.setObjectName("primary")
        black.setIcon(make_vector_icon("screen_off", "#041524", 16))
        black.setIconSize(QSize(16, 16))
        black.setCursor(Qt.PointingHandCursor)
        black.clicked.connect(self._show_blackout)
        layout.addWidget(black)

        divider_1 = QFrame()
        divider_1.setObjectName("hairline")
        layout.addWidget(divider_1)

        # Touch big-screen pen floating dock + dual-button 1s touch freeze
        pen_row = QHBoxLayout()
        pen_row.setSpacing(8)
        pen_lbl = QLabel("大屏画笔悬浮窗")
        pen_lbl.setToolTip("开启后在桌面边缘显示可拖动/折叠的触摸批注画笔悬浮窗。")
        pen_row.addWidget(pen_lbl)
        pen_row.addStretch()
        self.pen_dock_toggle = Toggle()
        self.pen_dock_toggle.setAccessibleName("大屏画笔悬浮窗")
        self.pen_dock_toggle.setToolTip("控制大屏触摸画笔悬浮窗的开启与关闭。")
        self.pen_dock_toggle.toggled.connect(self._on_pen_dock_toggled)
        pen_row.addWidget(self.pen_dock_toggle)
        layout.addLayout(pen_row)

        freeze_row = QHBoxLayout()
        freeze_row.setSpacing(7)
        freeze_lbl = QLabel("左右键长按1秒冻结触控")
        freeze_lbl.setToolTip("同时按住物理鼠标左右键 1 秒，冻结屏幕触摸操作（仅允许鼠标操作），再次长按解除。")
        freeze_row.addWidget(freeze_lbl)
        freeze_row.addStretch()
        self.freeze_badge = QPushButton("未冻结")
        self.freeze_badge.setObjectName("freezeBadge")
        self.freeze_badge.setCursor(Qt.PointingHandCursor)
        self.freeze_badge.setToolTip("点击可直接使用鼠标切换冻结/解除触摸屏状态。")
        self.freeze_badge.clicked.connect(self.touch_freeze.toggle)
        freeze_row.addWidget(self.freeze_badge)
        self.touch_freeze_toggle = Toggle(checked=True)
        self.touch_freeze_toggle.setAccessibleName("左右键长按1秒冻结触控")
        self.touch_freeze_toggle.setToolTip("开启后支持同时长按鼠标左右键 1 秒冻结或解除触控。")
        self.touch_freeze_toggle.toggled.connect(self._on_touch_freeze_hotkey_toggled)
        freeze_row.addWidget(self.touch_freeze_toggle)
        layout.addLayout(freeze_row)

        divider_2 = QFrame()
        divider_2.setObjectName("hairline")
        layout.addWidget(divider_2)

        # Forced system input method
        ime_head = QHBoxLayout()
        ime_head.setSpacing(8)
        ime_lbl = QLabel("强制系统输入法")
        ime_lbl.setToolTip("开启后自动将 Windows 系统输入法强制切换并锁定为下方所选输入法，重启后自动记忆。")
        ime_head.addWidget(ime_lbl)
        ime_head.addStretch()
        self.ime_lock_toggle = Toggle()
        self.ime_lock_toggle.setAccessibleName("强制系统输入法")
        self.ime_lock_toggle.toggled.connect(self._on_ime_lock_toggled)
        ime_head.addWidget(self.ime_lock_toggle)
        layout.addLayout(ime_head)

        ime_select_row = QHBoxLayout()
        ime_select_row.setSpacing(6)
        self.ime_combo = ModernComboBox()
        self.ime_combo.setToolTip("选择需要强制锁定的 Windows 系统输入法。")
        self.ime_combo.currentIndexChanged.connect(self._on_ime_selected)
        ime_select_row.addWidget(self.ime_combo, 1)
        self.ime_refresh_button = QToolButton()
        self.ime_refresh_button.setObjectName("iconGhost")
        self.ime_refresh_button.setIcon(make_vector_icon("refresh", "#94b3d4", 14))
        self.ime_refresh_button.setIconSize(QSize(14, 14))
        self.ime_refresh_button.setToolTip("刷新系统已安装的输入法列表")
        self.ime_refresh_button.setCursor(Qt.PointingHandCursor)
        self.ime_refresh_button.clicked.connect(self._refresh_ime_profiles)
        ime_select_row.addWidget(self.ime_refresh_button)
        layout.addLayout(ime_select_row)

        divider_3 = QFrame()
        divider_3.setObjectName("hairline")
        layout.addWidget(divider_3)

        # Weather reminder section
        weather_row = QHBoxLayout()
        self.weather_toggle = ModernCheckBox("关机前天气提醒")
        self.weather_toggle.setChecked(True)
        self.weather_toggle.setToolTip("关机前一分钟检查今明两天天气；有明显温差或雨雪时弹窗提醒。")
        self.weather_toggle.toggled.connect(self._on_weather_changed)
        weather_row.addWidget(self.weather_toggle)
        weather_row.addStretch()
        layout.addLayout(weather_row)

        location_row = QHBoxLayout()
        location_row.setSpacing(8)
        loc_lbl = QLabel("位置")
        loc_lbl.setObjectName("field")
        location_row.addWidget(loc_lbl)
        self.weather_location = QLineEdit()
        self.weather_location.setPlaceholderText("城市（留空使用本机定位）")
        self.weather_location.setToolTip("留空时优先使用 Windows 本机定位，失败后使用公网 IP 定位。")
        self.weather_location.setClearButtonEnabled(True)
        self.weather_location.textChanged.connect(self._on_weather_changed)
        location_row.addWidget(self.weather_location, 1)
        layout.addLayout(location_row)

        threshold_row = QHBoxLayout()
        threshold_row.setSpacing(8)
        thresh_lbl = QLabel("温差阈值")
        thresh_lbl.setObjectName("field")
        threshold_row.addWidget(thresh_lbl)
        self.weather_threshold = ModernDoubleSpinBox()
        self.weather_threshold.setRange(1.0, 20.0)
        self.weather_threshold.setSingleStep(0.5)
        self.weather_threshold.setDecimals(1)
        self.weather_threshold.setSuffix(" °C")
        self.weather_threshold.setValue(5.0)
        self.weather_threshold.setFixedWidth(110)
        self.weather_threshold.setToolTip("明日与今日平均温度变化达到此数值时提醒。")
        self.weather_threshold.valueChanged.connect(self._on_weather_changed)
        threshold_row.addWidget(self.weather_threshold)
        self.weather_now_button = QPushButton("立即查看天气")
        self.weather_now_button.setIcon(make_vector_icon("weather", "#7dd3fc", 15))
        self.weather_now_button.setIconSize(QSize(15, 15))
        self.weather_now_button.setCursor(Qt.PointingHandCursor)
        self.weather_now_button.setToolTip("立即查询本机位置或指定城市的今明两天天气。")
        self.weather_now_button.clicked.connect(self._check_weather_now)
        threshold_row.addWidget(self.weather_now_button, 1)
        layout.addLayout(threshold_row)

        layout.addStretch()

        divider_bottom = QFrame()
        divider_bottom.setObjectName("hairline")
        layout.addWidget(divider_bottom)

        startup = QPushButton("开机启动项管理")
        startup.setIcon(make_vector_icon("startup", "#94b3d4", 15))
        startup.setIconSize(QSize(15, 15))
        startup.setCursor(Qt.PointingHandCursor)
        startup.clicked.connect(self._show_startup_manager)
        layout.addWidget(startup)

        taskbar_row = QHBoxLayout()
        taskbar_row.setSpacing(6)
        self.taskbar_dot = StatusDot("#34d399")
        taskbar_row.addWidget(self.taskbar_dot, 0, Qt.AlignVCenter)
        self.taskbar_status = QLabel("任务栏自动隐藏监测中")
        self.taskbar_status.setObjectName("field")
        self.taskbar_status.setWordWrap(True)
        taskbar_row.addWidget(self.taskbar_status, 1)
        layout.addLayout(taskbar_row)

        self.action_status = QLabel("")
        self.action_status.setObjectName("statusErr")
        self.action_status.setWordWrap(True)
        self.action_status.setVisible(False)
        layout.addWidget(self.action_status)
        return panel

    def _init_tray(self):
        from PySide6.QtGui import QIcon
        icon = QIcon(render_icon_pixmap(64))
        self.setWindowIcon(icon)
        if self._selftest or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self._show_main)
        menu.addAction(show_action)

        blackout_action = QAction("立即关屏", self)
        blackout_action.triggered.connect(self._show_blackout)
        menu.addAction(blackout_action)

        menu.addSeparator()

        self._tray_pen_action = QAction("大屏画笔悬浮窗", self)
        self._tray_pen_action.setCheckable(True)
        self._tray_pen_action.toggled.connect(self.pen_dock_toggle.setChecked)
        menu.addAction(self._tray_pen_action)

        self._tray_freeze_action = QAction("冻结触控（仅鼠标）", self)
        self._tray_freeze_action.setCheckable(True)
        self._tray_freeze_action.triggered.connect(lambda checked: self.touch_freeze.set_frozen(checked))
        menu.addAction(self._tray_freeze_action)

        menu.addSeparator()

        quit_action = QAction("退出程序", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_main() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def _refresh_ime_profiles(self, preferred_id=None, preferred_name=None):
        target_id = preferred_id if preferred_id is not None else self.ime_combo.currentData()
        fallback_name = preferred_name or self.settings.data.get("ime_profile_name", "")
        try:
            profiles = self.ime_guard.list_profiles()
        except OSError:
            profiles = []
        self.ime_combo.blockSignals(True)
        self.ime_combo.clear()
        for profile in profiles:
            self.ime_combo.addItem(profile.display_name, profile.profile_id)
        if target_id:
            idx = self.ime_combo.findData(target_id)
            if idx < 0:
                label = fallback_name or target_id
                self.ime_combo.addItem(f"{label}（已记忆）", target_id)
                idx = self.ime_combo.count() - 1
            self.ime_combo.setCurrentIndex(idx)
        elif profiles:
            active_idx = next((i for i, p in enumerate(profiles) if p.active), 0)
            self.ime_combo.setCurrentIndex(active_idx)
        else:
            self.ime_combo.addItem("未检测到系统输入法", "")
        self.ime_combo.blockSignals(False)

    def _on_ime_lock_toggled(self, enabled):
        self._save_settings()
        if enabled and not self._selftest:
            self._apply_selected_ime(set_default=True)

    def _on_ime_selected(self, *_):
        self._save_settings()
        if self.ime_lock_toggle.isChecked() and not self._selftest:
            self._apply_selected_ime(set_default=True)

    def _apply_selected_ime(self, set_default=True):
        profile_id = self.ime_combo.currentData()
        if not profile_id:
            return
        try:
            self.ime_guard.apply_target(profile_id, set_default=set_default)
            self._set_action_error("")
        except OSError as exc:
            self._set_action_error(f"切换系统输入法失败：{exc}")

    def _check_ime(self, initial=False):
        if self._selftest or not self.ime_lock_toggle.isChecked():
            return
        profile_id = self.ime_combo.currentData()
        if not profile_id:
            return
        try:
            if initial:
                self.ime_guard.apply_target(profile_id, set_default=True)
            else:
                self.ime_guard.enforce(profile_id)
        except OSError as exc:
            self._set_action_error(f"输入法锁定检查失败：{exc}")

    def _on_pen_dock_toggled(self, enabled):
        self.annotation.set_dock_enabled(enabled)
        if self._tray_pen_action is not None:
            self._tray_pen_action.blockSignals(True)
            self._tray_pen_action.setChecked(enabled)
            self._tray_pen_action.blockSignals(False)
        self._save_settings()

    def _on_pen_dock_moved(self, pos_list):
        self.settings.data["pen_dock_pos"] = list(pos_list)
        self._pending_save.start()

    def _on_touch_freeze_hotkey_toggled(self, enabled):
        self.touch_freeze.set_hotkey_enabled(enabled)
        if not enabled and self.touch_freeze.frozen:
            self.touch_freeze.set_frozen(False, show_banner=False)
        self._save_settings()

    def _on_touch_freeze_changed(self, frozen):
        self.annotation.set_touch_blocked(frozen)
        self.freeze_badge.setText("已冻结 · 点击解除" if frozen else "未冻结")
        self.freeze_badge.setProperty("frozen", frozen)
        self.freeze_badge.style().unpolish(self.freeze_badge)
        self.freeze_badge.style().polish(self.freeze_badge)
        if self._tray_freeze_action is not None:
            self._tray_freeze_action.blockSignals(True)
            self._tray_freeze_action.setChecked(frozen)
            self._tray_freeze_action.blockSignals(False)

    def _show_main(self):
        self.showNormal()
        if self._custom_maximized:
            self.setGeometry(self.screen().availableGeometry())
        self.raise_()
        self.activateWindow()

    def _show_tray_only(self):
        if self.tray is not None and self.tray.isVisible():
            self.hide()

    def _minimize(self):
        if self.tray_toggle.isChecked() and self.tray is not None and self.tray.isVisible():
            self.hide()
        else:
            self.showMinimized()

    def _toggle_maximize(self):
        if self._custom_maximized:
            self._custom_maximized = False
            if self._restore_geometry is not None:
                self.setGeometry(self._restore_geometry)
        else:
            self._restore_geometry = self.geometry()
            self._custom_maximized = True
            self.setGeometry(self.screen().availableGeometry())
        self.title_bar.max_button.set_maximized_state(self._custom_maximized)
        for widget in (self.centralWidget(), self.title_bar):
            widget.setProperty("maximized", self._custom_maximized)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        self._update_window_shape()

    def showEvent(self, event):
        super().showEvent(event)
        if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            disable_native_border(int(self.winId()))
            self._update_window_shape()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_window_shape()

    def _update_window_shape(self):
        if sys.platform == "win32" and self.isVisible() and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            set_window_rounding(int(self.winId()), not self._custom_maximized)

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and not self._custom_maximized:
            msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            if msg.message == 0x0084:  # WM_NCHITTEST
                rect = wintypes.RECT()
                get_rect = ctypes.windll.user32.GetWindowRect
                get_rect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
                get_rect.restype = wintypes.BOOL
                get_rect(int(self.winId()), ctypes.byref(rect))
                x = ctypes.c_short(msg.lParam & 0xFFFF).value
                y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                left, right = x < rect.left + 6, x >= rect.right - 6
                top, bottom = y < rect.top + 6, y >= rect.bottom - 6
                hits = {(True, False, True, False): 13,
                        (False, True, True, False): 14,
                        (True, False, False, True): 16,
                        (False, True, False, True): 17}
                for edges, code in hits.items():
                    if edges == (left, right, top, bottom):
                        return True, code
                if left or right or top or bottom:
                    return True, 10 if left else 11 if right else 12 if top else 15
        return super().nativeEvent(event_type, message)

    def _apply_saved(self):
        for rule in self.settings.schedule:
            self._add_rule(rule, save=False)
        for control, checked in (
            (self.autostart_toggle, self.is_autostart()),
            (self.tray_toggle, self.settings.minimize_to_tray),
        ):
            control.blockSignals(True)
            control.setChecked(checked)
            control.blockSignals(False)

        # Input method lock & remembered profile
        saved_ime_id = str(self.settings.data.get("ime_profile_id", "") or "")
        saved_ime_name = str(self.settings.data.get("ime_profile_name", "") or "")
        self._refresh_ime_profiles(preferred_id=saved_ime_id or None, preferred_name=saved_ime_name)
        self.ime_lock_toggle.blockSignals(True)
        self.ime_lock_toggle.setChecked(bool(self.settings.data.get("ime_lock_enabled", False)))
        self.ime_lock_toggle.blockSignals(False)

        # Floating pen dock
        self.annotation.set_saved_position(self.settings.data.get("pen_dock_pos"))
        pen_enabled = bool(self.settings.data.get("pen_dock_enabled", False))
        self.pen_dock_toggle.blockSignals(True)
        self.pen_dock_toggle.setChecked(pen_enabled)
        self.pen_dock_toggle.blockSignals(False)
        if self._tray_pen_action is not None:
            self._tray_pen_action.blockSignals(True)
            self._tray_pen_action.setChecked(pen_enabled)
            self._tray_pen_action.blockSignals(False)
        if pen_enabled and not self._selftest:
            self.annotation.set_dock_enabled(True)

        # Touch freeze dual-button gesture
        freeze_hotkey = bool(self.settings.data.get("touch_freeze_hotkey_enabled", True))
        self.touch_freeze_toggle.blockSignals(True)
        self.touch_freeze_toggle.setChecked(freeze_hotkey)
        self.touch_freeze_toggle.blockSignals(False)
        self.touch_freeze.set_hotkey_enabled(freeze_hotkey)

        # Weather settings
        self.weather_toggle.blockSignals(True)
        self.weather_toggle.setChecked(bool(self.settings.data.get("weather_enabled", True)))
        self.weather_toggle.blockSignals(False)
        self.weather_location.blockSignals(True)
        self.weather_location.setText(str(self.settings.data.get("weather_location", "") or ""))
        self.weather_location.blockSignals(False)
        self.weather_threshold.blockSignals(True)
        try:
            threshold = float(self.settings.data.get("weather_temperature_threshold", 5.0))
        except (TypeError, ValueError):
            threshold = 5.0
        self.weather_threshold.setValue(max(1.0, min(20.0, threshold)))
        self.weather_threshold.blockSignals(False)
        geometry = self.settings.data.get("geometry")
        if isinstance(geometry, list) and len(geometry) == 4:
            try:
                position = QPoint(int(geometry[0]), int(geometry[1]))
                candidate = QRect(position, self.size())
                if any(candidate.intersects(screen.availableGeometry())
                       for screen in QApplication.instance().screens()):
                    self.move(position)
            except (TypeError, ValueError):
                pass
        self._update_rule_count()

    def _update_rule_count(self):
        total = len(self.schedule_rows)
        active = sum(1 for row in self.schedule_rows if row.enabled_toggle.isChecked())
        if total == 0:
            self.rule_count_label.setText("0 条规则")
        else:
            self.rule_count_label.setText(f"{active} / {total} 条已启用")

    def _set_action_error(self, text):
        self.action_status.setText(text)
        self.action_status.setObjectName("statusErr")
        self.action_status.setVisible(bool(text))
        self.action_status.style().unpolish(self.action_status)
        self.action_status.style().polish(self.action_status)

    def _add_default_rule(self):
        self._add_rule({
            "id": uuid.uuid4().hex, "time": "22:00",
            "action": "blackout", "days": ALL_DAYS, "enabled": True,
        })

    def _add_rule(self, value, save=True):
        rule = normalize_rule(value)
        if rule is None:
            return
        row = ScheduleRow(rule)
        row.changed.connect(self._on_rule_changed)
        row.removed.connect(self._remove_rule)
        self.schedule_layout.insertWidget(self.schedule_layout.count() - 1, row)
        self.schedule_rows.append(row)
        if save:
            self._save_settings()
        self._update_rule_count()
        self._update_next(datetime.datetime.now())

    def _remove_rule(self, row):
        self.schedule_rows.remove(row)
        self.schedule_layout.removeWidget(row)
        row.deleteLater()
        self._save_settings()
        self._update_rule_count()
        self._update_next(datetime.datetime.now())

    def _on_rule_changed(self):
        self._save_settings()
        self._update_rule_count()
        self._update_next(datetime.datetime.now())

    def _on_weather_changed(self, *_):
        self._save_settings()

    def _on_tick(self):
        now = datetime.datetime.now()
        self.clock_label.setText(now.strftime("%H:%M:%S"))
        self.date_label.setText(f"{now:%m月%d日} · 周{WEEKDAYS[now.weekday()]}")
        for row in tuple(self.schedule_rows):
            rule = row.to_rule()
            self._check_weather_before_shutdown(rule, now)
            key = due_occurrence(rule, now, self._fired)
            if key and not self._selftest:
                self._fired.add(key)
                if rule["once"]:
                    row.enabled_toggle.blockSignals(True)
                    row.enabled_toggle.setChecked(False)
                    row.enabled_toggle.blockSignals(False)
                    row.rule.update(row.to_rule())
                    row._apply_dim()
                    self._update_rule_count()
                    if not self._save_settings():
                        self._set_action_error("仅执行一次规则保存失败，本次未执行，请检查设置目录。")
                        continue
                self._run_rule(rule)
        self._update_next(now)

    def _check_weather_before_shutdown(self, rule, now):
        if (self._selftest or not self.weather_toggle.isChecked()
                or not rule["enabled"] or rule["action"] != "shutdown"):
            return
        hour, minute = map(int, rule["time"].split(":"))
        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        remaining = (scheduled - now).total_seconds()
        if not 0 <= remaining <= 60:
            return
        key = f"{rule['id']}:{scheduled.date().isoformat()}"
        if key in self._weather_started:
            return
        self._weather_started.add(key)
        worker = WeatherWorker(self.weather_location.text().strip(), parent=self)
        worker.completed.connect(lambda report, w=worker: self._weather_completed(w, report))
        worker.failed.connect(lambda error, w=worker: self._weather_failed(w, error))
        self._weather_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._weather_worker_finished(w))
        worker.start()

    def _weather_worker_finished(self, worker):
        if worker in self._weather_workers:
            self._weather_workers.remove(worker)
        worker.deleteLater()

    def _weather_completed(self, worker, report):
        if report.needs_reminder(self.weather_threshold.value()):
            self._show_weather_report(report, "关机前天气提醒")

    def _check_weather_now(self):
        if any(worker.isRunning() for worker in self._weather_workers):
            return
        self.weather_now_button.setEnabled(False)
        self.weather_now_button.setText("查询中…")
        worker = WeatherWorker(self.weather_location.text().strip(), parent=self)
        worker.completed.connect(lambda report, w=worker: self._weather_manual_completed(w, report))
        worker.failed.connect(lambda error, w=worker: self._weather_manual_failed(w, error))
        worker.finished.connect(lambda w=worker: self._weather_manual_finished(w))
        self._weather_workers.append(worker)
        worker.start()

    def _weather_manual_completed(self, worker, report):
        self._show_weather_report(report, "天气查询结果")

    def _weather_manual_failed(self, worker, error):
        QMessageBox.warning(self, "天气查询失败", error)

    def _weather_manual_finished(self, worker):
        self._weather_worker_finished(worker)
        self.weather_now_button.setEnabled(True)
        self.weather_now_button.setText("立即查看天气")

    def _show_weather_report(self, report, title):
        message = WeatherDialog(report, title, self.weather_threshold.value(), self)
        message.show()
        self._weather_alerts.append(message)
        message.finished.connect(lambda *_: self._forget_weather_alert(message))

    def _forget_weather_alert(self, message):
        if message in self._weather_alerts:
            self._weather_alerts.remove(message)

    def _weather_failed(self, worker, error):
        self._set_action_error(f"天气提醒检查失败：{error}")

    def _update_next(self, now):
        upcoming = []
        for row in self.schedule_rows:
            rule = row.to_rule()
            due = next_occurrence(rule, now)
            if due is not None:
                upcoming.append((due, rule["action"]))
        if upcoming:
            due, action = min(upcoming)
            self.next_label.setText(
                f"下次：{due:%m月%d日 %H:%M} · {ACTION_LABELS[action]}")
            self.next_label.setObjectName("statusOk")
            self.next_dot.set_color("#f59e0b" if action == "shutdown" else "#38bdf8")
        else:
            self.next_label.setText("暂无启用的定时规则")
            self.next_label.setObjectName("statusMuted")
            self.next_dot.set_color("#475569")
        self.next_label.style().unpolish(self.next_label)
        self.next_label.style().polish(self.next_label)

    def _run_rule(self, rule):
        try:
            if rule["action"] == "blackout":
                self._show_blackout()
            else:
                shutdown()
                self._notify("已发出定时关机请求")
        except Exception as exc:
            self._set_action_error(f"定时任务失败：{exc}")
            self._notify(self.action_status.text())

    def _show_blackout(self):
        self.blackout.show()

    def _show_startup_manager(self):
        StartupDialog(self).exec()
        self.autostart_toggle.blockSignals(True)
        self.autostart_toggle.setChecked(self.is_autostart())
        self.autostart_toggle.blockSignals(False)
        self._save_settings()

    def _check_taskbar(self):
        try:
            changed = self.taskbar_guard.enforce()
            self.taskbar_status.setText(
                "已关闭任务栏自动隐藏" if changed else "任务栏自动隐藏：关闭")
            self.taskbar_dot.set_color("#34d399")
        except OSError as exc:
            self.taskbar_status.setText(f"任务栏设置检查失败：{exc}")
            self.taskbar_dot.set_color("#fb7185")

    def _notify(self, text):
        if self.tray is not None and self.tray.isVisible():
            self.tray.showMessage(APP_NAME, text, QSystemTrayIcon.Information, 3000)

    @staticmethod
    def _startup_command(target, arguments):
        return f'"{target}" {arguments}'.strip()

    def _launcher(self):
        if getattr(sys, "frozen", False):
            return sys.executable, "--minimized"
        return sys.executable, f'"{os.path.abspath(__file__)}" --minimized'

    def _set_autostart(self, enabled):
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY) as key:
                if enabled:
                    target, arguments = self._launcher()
                    winreg.SetValueEx(key, STARTUP_REG_VALUE, 0, winreg.REG_SZ,
                                      self._startup_command(target, arguments))
                else:
                    try:
                        winreg.DeleteValue(key, STARTUP_REG_VALUE)
                    except FileNotFoundError:
                        pass
            if enabled:
                manager = StartupManager()
                target, arguments = self._launcher()
                manager.set_enabled(StartupEntry(
                    STARTUP_REG_VALUE, self._startup_command(target, arguments),
                    "当前用户 · 注册表", winreg.HKEY_CURRENT_USER, manager.native_view,
                    "Run", STARTUP_REG_VALUE, None, value_type=winreg.REG_SZ), True)
            return True
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"设置开机自启动失败：{exc}")
            return False

    @staticmethod
    def is_autostart():
        try:
            return StartupManager().app_enabled(STARTUP_REG_VALUE)
        except OSError:
            return False

    def _on_autostart_toggled(self, enabled):
        if not self._set_autostart(enabled):
            self.autostart_toggle.blockSignals(True)
            self.autostart_toggle.setChecked(not enabled)
            self.autostart_toggle.blockSignals(False)
        self._save_settings()

    def _on_tray_toggled(self, *_):
        self._save_settings()

    def _save_settings(self):
        self.settings.data["schedule"] = [row.to_rule() for row in self.schedule_rows]
        self.settings.data["autostart"] = self.autostart_toggle.isChecked()
        self.settings.data["minimize_to_tray"] = self.tray_toggle.isChecked()
        self.settings.data["weather_enabled"] = self.weather_toggle.isChecked()
        self.settings.data["weather_location"] = self.weather_location.text().strip()
        self.settings.data["weather_temperature_threshold"] = self.weather_threshold.value()
        self.settings.data["ime_lock_enabled"] = self.ime_lock_toggle.isChecked()
        self.settings.data["ime_profile_id"] = str(self.ime_combo.currentData() or "")
        self.settings.data["ime_profile_name"] = self.ime_combo.currentText().replace("（已记忆）", "")
        self.settings.data["pen_dock_enabled"] = self.pen_dock_toggle.isChecked()
        self.settings.data["touch_freeze_hotkey_enabled"] = self.touch_freeze_toggle.isChecked()
        if self._custom_maximized and self._restore_geometry is not None:
            geo = self._restore_geometry
            self.settings.data["geometry"] = [geo.x(), geo.y(), geo.width(), geo.height()]
        elif not self.isMinimized():
            self.settings.data["geometry"] = [self.x(), self.y(), self.width(), self.height()]
        return self.settings.save()

    def _quit(self):
        self._quitting = True
        for worker in tuple(self._weather_workers):
            if worker.isRunning():
                worker.wait(1000)
        self.touch_freeze.close()
        self.annotation.close()
        self.blackout.close()
        self._save_settings()
        if self.tray is not None:
            self.tray.hide()
        QApplication.instance().quit()

    def closeEvent(self, event):
        if (not self._quitting and self.tray_toggle.isChecked()
                and self.tray is not None and self.tray.isVisible()
                and not self._selftest):
            self.hide()
            event.ignore()
        else:
            self._quit()
            event.accept()


def run_selftest():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    with tempfile.TemporaryDirectory(prefix="bst-selftest-") as directory:
        settings = Settings(path=os.path.join(directory, "settings.json"))
        settings.data["schedule"] = [{
            "id": "test", "time": "22:00", "days": ALL_DAYS,
            "action": "blackout", "enabled": True, "once": False,
        }]
        assert settings.save()
        assert Settings(path=settings.path).schedule == settings.schedule
        app = QApplication.instance() or QApplication([sys.argv[0]])
        app.setStyleSheet(QSS)
        window = MainWindow(settings=settings)
        app.processEvents()
        assert window.schedule_rows[0].to_rule()["days"] == ALL_DAYS
        assert window.title_bar.findChildren(QToolButton)
        window._quitting = True
        window.close()
        print("[selftest] 设置、定时规则和界面构建 OK")
    marker = os.path.join(tempfile.gettempdir(), "bst_selftest_result.txt")
    with open(marker, "w", encoding="utf-8") as file:
        file.write("PASS")
    return True


def main():
    if "--selftest" in sys.argv:
        sys.exit(0 if run_selftest() else 1)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)
    window = MainWindow(start_minimized="--minimized" in sys.argv)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
