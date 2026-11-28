# -*- coding: utf-8 -*-
"""Shared frameless dialog chrome matching the main window obsidian finish."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ui_widgets import BrandMark, DialogSurfaceFrame, THEME_QSS, WindowControlButton


DIALOG_CHROME_QSS = THEME_QSS + """
QDialog {
    background: transparent;
    color: #e8eef7;
}
QFrame#dialogSurface {
    background: transparent;
    border: 0;
}
QWidget#dialogBody {
    background: transparent;
}
QWidget#dialogTitleBar {
    background: transparent;
}
QLabel#dialogAppTitle {
    color: #f8fafc;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.3px;
}
QLabel#dialogAppAuthor {
    color: #7c90ad;
    font-size: 11px;
    padding: 2px 7px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
}
"""


class DialogTitleBar(QWidget):
    def __init__(self, window, title):
        super().__init__()
        self.window = window
        self.setObjectName("dialogTitleBar")
        self.setFixedHeight(48)
        self._drag_origin = None
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 6, 10, 6)
        row.setSpacing(9)
        row.addWidget(BrandMark(20), 0, Qt.AlignVCenter)
        heading = QLabel(title)
        heading.setObjectName("dialogAppTitle")
        row.addWidget(heading, 0, Qt.AlignVCenter)
        author = QLabel("by Lyr1x")
        author.setObjectName("dialogAppAuthor")
        row.addWidget(author, 0, Qt.AlignVCenter)
        row.addStretch()
        close = WindowControlButton("close")
        close.setToolTip("关闭")
        close.setObjectName("dialogCloseButton")
        close.clicked.connect(window.reject)
        row.addWidget(close)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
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


__all__ = ["DIALOG_CHROME_QSS", "DialogSurfaceFrame", "DialogTitleBar"]
