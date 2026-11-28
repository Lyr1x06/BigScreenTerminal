# -*- coding: utf-8 -*-
"""Obsidian Studio startup manager UI; scanning never changes startup settings."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from dialog_chrome import DIALOG_CHROME_QSS, DialogSurfaceFrame, DialogTitleBar
from startup import StartupManager
from ui_widgets import make_vector_icon


class StartupDialog(QDialog):
    def __init__(self, parent=None, manager=None):
        super().__init__(parent)
        self.manager = manager or StartupManager()
        self.entries = []
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("开机启动项管理")
        self.resize(940, 560)
        self.setMinimumSize(720, 440)
        self.setStyleSheet(DIALOG_CHROME_QSS + """
            QLabel#noteLabel {
                color: #8b9eb8;
                font-size: 12px;
            }
            QLabel#statusLine {
                color: #7c90ad;
                font-size: 12px;
            }
            QTableWidget {
                background: #0f1726;
                alternate-background-color: #121c2e;
                color: #e2ecf8;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                gridline-color: transparent;
                outline: 0;
                selection-background-color: rgba(56, 189, 248, 0.18);
                selection-color: #f8fafc;
            }
            QTableWidget::item {
                padding: 6px 10px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.05);
            }
            QTableWidget::item:selected {
                background: rgba(56, 189, 248, 0.18);
                color: #f8fafc;
            }
            QHeaderView::section {
                background: #141f33;
                color: #93a7c4;
                font-size: 12px;
                font-weight: 700;
                border: 0;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08);
                padding: 9px 10px;
                text-align: left;
            }
            QTableCornerButton::section {
                background: #141f33;
                border: 0;
            }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        surface = DialogSurfaceFrame()
        surface_layout = QVBoxLayout(surface)
        surface_layout.setContentsMargins(0, 0, 0, 0)
        surface_layout.setSpacing(0)
        surface_layout.addWidget(DialogTitleBar(self, "开机启动项管理"))

        body = QWidget()
        body.setObjectName("dialogBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(12)

        note = QLabel("管理登录 Windows 时启动的注册表、启动文件夹项目；不包含系统服务和计划任务。")
        note.setObjectName("noteLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索名称、来源或启动命令")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(make_vector_icon("search", "#6b7f9c", 14), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        toolbar.addWidget(self.search, 1)

        refresh = QPushButton("刷新")
        refresh.setIcon(make_vector_icon("refresh", "#94b3d4", 14))
        refresh.setIconSize(QSize(14, 14))
        refresh.setCursor(Qt.PointingHandCursor)
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(refresh)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["软件 / 启动项", "状态", "来源", "启动命令 / 文件"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setWordWrap(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(True)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for column, width in enumerate((215, 86, 195)):
            self.table.setColumnWidth(column, width)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.table, 1)

        self.status = QLabel()
        self.status.setObjectName("statusLine")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.enable_button = QPushButton("启用所选")
        self.enable_button.setObjectName("success")
        self.enable_button.setIcon(make_vector_icon("check", "#6ee7b7", 14))
        self.enable_button.setIconSize(QSize(14, 14))
        self.enable_button.setCursor(Qt.PointingHandCursor)

        self.disable_button = QPushButton("禁用所选")
        self.disable_button.setObjectName("danger")
        self.disable_button.setIcon(make_vector_icon("ban", "#fda4af", 14))
        self.disable_button.setIconSize(QSize(14, 14))
        self.disable_button.setCursor(Qt.PointingHandCursor)

        self.enable_button.clicked.connect(lambda: self._change(True))
        self.disable_button.clicked.connect(lambda: self._change(False))
        actions.addWidget(self.enable_button)
        actions.addWidget(self.disable_button)
        actions.addStretch()

        close = QPushButton("关闭")
        close.setCursor(Qt.PointingHandCursor)
        close.setMinimumWidth(84)
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)

        surface_layout.addWidget(body, 1)
        outer.addWidget(surface, 1)
        self.refresh()

    def selected_entry(self):
        row = self.table.currentRow()
        return self.entries[row] if 0 <= row < len(self.entries) and not self.table.isRowHidden(row) else None

    def refresh(self):
        previous = self.selected_entry()
        self.entries = self.manager.scan()
        self.table.setRowCount(0)
        bold_font = QFont()
        bold_font.setWeight(QFont.DemiBold)
        for row, entry in enumerate(self.entries):
            self.table.insertRow(row)
            state = "已启用" if entry.enabled is True else "已禁用" if entry.enabled is False else "未知"
            for column, value in enumerate((entry.name, state, entry.source, entry.command)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 0:
                    item.setFont(bold_font)
                    item.setForeground(QBrush(QColor("#f1f5f9")))
                elif column == 1:
                    item.setFont(bold_font)
                    color = ("#34d399" if entry.enabled is True
                             else "#7c90ad" if entry.enabled is False
                             else "#fbbf24")
                    item.setForeground(QBrush(QColor(color)))
                elif column == 2:
                    item.setForeground(QBrush(QColor("#94a9c4")))
                else:
                    item.setForeground(QBrush(QColor("#7e93b0")))
                self.table.setItem(row, column, item)
            if previous and entry.identity == previous.identity:
                self.table.selectRow(row)
        self._filter()
        self.status.setText(f"检测到 {len(self.entries)} 个启动项。更改在下次登录时生效，不会关闭正在运行的软件。"
                            + ("\n部分位置无法读取：" + "；".join(self.manager.errors)
                               if self.manager.errors else ""))

    def _filter(self):
        query = self.search.text().strip().casefold()
        for row, entry in enumerate(self.entries):
            self.table.setRowHidden(row, query not in
                                    f"{entry.name} {entry.source} {entry.command}".casefold())
        self._selection_changed()

    def _selection_changed(self):
        entry = self.selected_entry()
        self.enable_button.setEnabled(entry is not None and entry.enabled is False)
        self.disable_button.setEnabled(entry is not None and entry.enabled is True)

    def _change(self, enabled):
        entry = self.selected_entry()
        if entry is None:
            return
        try:
            self.manager.set_enabled(entry, enabled)
        except PermissionError:
            QMessageBox.warning(self, "权限不足", "无法更改此启动项。所有用户的启动项通常需要以管理员身份运行本软件后管理。")
        except OSError as exc:
            QMessageBox.warning(self, "更改失败", str(exc))
        self.refresh()
