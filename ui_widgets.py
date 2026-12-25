# -*- coding: utf-8 -*-
"""Bespoke Obsidian Studio UI components and vector iconography for BigScreenTerminal."""

import math
import os

from PySide6.QtCore import (
    QEasingCurve, QPointF, QRectF, QSize, Qt, QTime, QTimer, QVariantAnimation,
)
from PySide6.QtGui import (
    QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QStyle,
    QStyleOption, QTimeEdit, QToolButton, QWidget,
)


THEME_QSS = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #e8eef7;
}
QMainWindow {
    background: transparent;
}
QWidget#root {
    background: transparent;
}
QWidget#titleBar {
    background: transparent;
}
QLabel {
    background: transparent;
}
QLabel#appTitle {
    font-size: 15px;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: 0.4px;
}
QLabel#appAuthor {
    font-size: 11px;
    color: #7c90ad;
    padding: 2px 7px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
}
QLabel#appSub {
    color: #8b9eb8;
    font-size: 12px;
    letter-spacing: 0.6px;
}
QLabel#field {
    color: #8b9eb8;
    font-size: 12px;
}
QLabel#sectionMeta {
    color: #6b7f9c;
    font-size: 11px;
    font-weight: 600;
}
QLabel#dateBadge {
    color: #8fa5c2;
    font-size: 12px;
    font-weight: 500;
    padding: 4px 10px;
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 8px;
}
QLabel#clock {
    font-size: 26px;
    font-weight: 700;
    color: #f8fafc;
    font-family: "Cascadia Mono", "Consolas", "Segoe UI", monospace;
    letter-spacing: 1px;
}
QLabel#cardTitle {
    font-size: 14px;
    font-weight: 700;
    color: #f1f5f9;
    letter-spacing: 0.3px;
}
QLabel#statusOk {
    color: #7dd3fc;
    font-size: 12px;
    font-weight: 500;
}
QLabel#statusMuted {
    color: #7c90ad;
    font-size: 12px;
}
QLabel#statusErr {
    color: #fda4af;
    font-size: 12px;
    font-weight: 500;
}
QLabel#footerLabel {
    color: #9cb0cb;
    font-size: 12px;
    font-weight: 500;
}
QLabel#versionLabel {
    color: #647792;
    font-size: 11px;
}
QFrame#panel {
    background: transparent;
    border: 0;
}
QFrame#scheduleRow {
    background: transparent;
    border: 0;
}
QFrame#scheduleRow[dimmed="true"] QLabel {
    color: #60728d;
}
QFrame#scheduleRow[dimmed="true"] QTimeEdit,
QFrame#scheduleRow[dimmed="true"] QComboBox {
    background: #0d1320;
    border-color: #1f2b40;
    color: #70829e;
}
QFrame#scheduleRow[dimmed="true"] QPushButton#dayChip:checked {
    background: #23324a;
    color: #7c93b2;
    border: 1px solid #304463;
}
QFrame#hairline {
    background: rgba(255, 255, 255, 0.06);
    max-height: 1px;
    min-height: 1px;
    border: 0;
}

/* Buttons & Inputs */
QPushButton {
    background: #182336;
    color: #e2ecf8;
    border: 1px solid #293a56;
    border-radius: 9px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background: #1f2e47;
    border-color: #3d5880;
    color: #ffffff;
}
QPushButton:pressed {
    background: #141e30;
    border-color: #38bdf8;
}
QPushButton:disabled {
    background: #131b2a;
    color: #54657f;
    border-color: #1e2a3f;
}

QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #56ccf2, stop:0.55 #38bdf8, stop:1 #0ea5e9);
    color: #041524;
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 10px;
    font-size: 14px;
    font-weight: 700;
    padding: 11px 16px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #7dd8f7, stop:0.55 #55cbff, stop:1 #22b8f8);
    border-color: rgba(255, 255, 255, 0.42);
    color: #03111e;
}
QPushButton#primary:pressed {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #2cb4ec, stop:1 #0284c7);
    color: #03111e;
}

QPushButton#subtleAdd {
    background: rgba(56, 189, 248, 0.08);
    color: #bae6fd;
    border: 1px dashed rgba(56, 189, 248, 0.34);
    border-radius: 9px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton#subtleAdd:hover {
    background: rgba(56, 189, 248, 0.16);
    border: 1px solid rgba(56, 189, 248, 0.58);
    color: #f0f9ff;
}
QPushButton#subtleAdd:pressed {
    background: rgba(56, 189, 248, 0.22);
}

QPushButton#danger {
    background: rgba(244, 63, 94, 0.13);
    color: #fda4af;
    border: 1px solid rgba(244, 63, 94, 0.35);
}
QPushButton#danger:hover {
    background: rgba(244, 63, 94, 0.24);
    border-color: rgba(251, 113, 133, 0.6);
    color: #ffe4e6;
}
QPushButton#danger:disabled {
    background: #131b2a;
    color: #4d5e78;
    border-color: #1e2a3f;
}

QPushButton#success {
    background: rgba(52, 211, 153, 0.14);
    color: #6ee7b7;
    border: 1px solid rgba(52, 211, 153, 0.36);
}
QPushButton#success:hover {
    background: rgba(52, 211, 153, 0.24);
    border-color: rgba(52, 211, 153, 0.62);
    color: #ecfdf5;
}
QPushButton#success:disabled {
    background: #131b2a;
    color: #4d5e78;
    border-color: #1e2a3f;
}

QTimeEdit, QComboBox, QLineEdit, QDoubleSpinBox {
    background: #0d1422;
    color: #f1f5f9;
    border: 1px solid #24334d;
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: #0ea5e9;
    selection-color: #ffffff;
}
QTimeEdit {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 14px;
    font-weight: 700;
    padding: 5px 10px;
}
QTimeEdit:hover, QComboBox:hover, QLineEdit:hover, QDoubleSpinBox:hover {
    background: #10192b;
    border-color: #3a5278;
}
QTimeEdit:focus, QComboBox:focus, QLineEdit:focus, QDoubleSpinBox:focus {
    background: #101a2d;
    border-color: #38bdf8;
}
QComboBox {
    padding-right: 26px;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: 0;
    background: transparent;
}
QComboBox::down-arrow {
    image: none;
    width: 0px;
    height: 0px;
}
QDoubleSpinBox {
    padding-right: 24px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-weight: 600;
}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    border: 0;
    background: transparent;
}
QDoubleSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: 7px;
}
QDoubleSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: 7px;
}
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: rgba(56, 189, 248, 0.14);
}
QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {
    image: none;
    width: 0px;
    height: 0px;
}
QTimeEdit::up-button, QTimeEdit::down-button {
    width: 0;
    border: 0;
}

QPushButton#dayChip {
    min-width: 28px;
    max-width: 28px;
    min-height: 25px;
    max-height: 25px;
    padding: 0;
    border-radius: 7px;
    font-size: 12px;
    font-weight: 600;
    background: #0e1626;
    color: #798eab;
    border: 1px solid #223048;
}
QPushButton#dayChip:hover {
    background: #18253d;
    border-color: #3a537a;
    color: #e2ecf8;
}
QPushButton#dayChip:checked {
    background: #38bdf8;
    color: #051929;
    border: 1px solid #5bd0ff;
    font-weight: 700;
}
QPushButton#dayChip:checked:hover {
    background: #67d1ff;
}

QToolButton#windowButton, QToolButton#closeButton, QToolButton#dialogCloseButton {
    border: 0;
    background: transparent;
    border-radius: 7px;
    min-width: 34px;
    max-width: 34px;
    min-height: 28px;
    max-height: 28px;
}
QToolButton#removeButton {
    border: 0;
    background: transparent;
    border-radius: 7px;
    min-width: 26px;
    max-width: 26px;
    min-height: 26px;
    max-height: 26px;
    color: #7c90ad;
}
QToolButton#removeButton:hover {
    background: rgba(244, 63, 94, 0.16);
    color: #fda4af;
}

/* Popups, Menus, Tooltips, MessageBoxes */
QComboBox QAbstractItemView {
    background: #141e30;
    color: #e8eef7;
    border: 1px solid #2e4263;
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    selection-background-color: #1f3958;
    selection-color: #7dd3fc;
}
QComboBox QAbstractItemView::item {
    color: #e8eef7;
    padding: 6px 10px;
    border-radius: 5px;
    min-height: 24px;
}
QComboBox QAbstractItemView::item:selected {
    background: #1f3958;
    color: #7dd3fc;
}
QScrollArea {
    border: 0;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 2px 0 2px 0;
}
QScrollBar::handle:vertical {
    background: rgba(148, 163, 184, 0.28);
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(56, 189, 248, 0.55);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: transparent;
}
QScrollBar:horizontal {
    height: 6px;
    background: transparent;
}
QScrollBar::handle:horizontal {
    background: rgba(148, 163, 184, 0.28);
    border-radius: 3px;
    min-width: 24px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(56, 189, 248, 0.55);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    width: 0;
    background: transparent;
}
QToolTip {
    background: #141e30;
    color: #e8eef7;
    border: 1px solid #334a6e;
    border-radius: 6px;
    padding: 5px 8px;
}
QMenu {
    background: #131c2e;
    color: #e8eef7;
    border: 1px solid #2b3d5c;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    color: #e2ecf8;
    background: transparent;
    padding: 7px 26px 7px 14px;
    border-radius: 6px;
}
QMenu::item:selected {
    color: #ffffff;
    background: rgba(56, 189, 248, 0.18);
}
QMessageBox {
    background: #131c2e;
    color: #e8eef7;
}
QMessageBox QLabel {
    color: #e8eef7;
}
QMessageBox QPushButton {
    background: #1c2a42;
    color: #f1f5f9;
    border: 1px solid #334a6e;
    border-radius: 7px;
    padding: 6px 18px;
    min-width: 68px;
}
QMessageBox QPushButton:hover {
    background: #243654;
    border-color: #38bdf8;
}
"""


def _paint_ambient_surface(painter, rect, radius, border_alpha=24):
    """Paint deep obsidian glass canvas with subtle ambient aurora lighting."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)

    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.setClipPath(clip)

    base = QLinearGradient(rect.topLeft(), rect.bottomRight())
    base.setColorAt(0.0, QColor("#0b101b"))
    base.setColorAt(0.5, QColor("#0d1422"))
    base.setColorAt(1.0, QColor("#0a0f19"))
    painter.fillRect(rect, base)

    # Subtle top-right cool sapphire ambient glow
    glow1 = QRadialGradient(
        QPointF(rect.right() - rect.width() * 0.14, rect.top() + rect.height() * 0.08),
        max(rect.width(), rect.height()) * 0.58,
    )
    glow1.setColorAt(0.0, QColor(56, 189, 248, 28))
    glow1.setColorAt(0.45, QColor(30, 88, 155, 14))
    glow1.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, glow1)

    # Subtle bottom-left indigo depth glow
    glow2 = QRadialGradient(
        QPointF(rect.left() + rect.width() * 0.12, rect.bottom() - rect.height() * 0.05),
        max(rect.width(), rect.height()) * 0.50,
    )
    glow2.setColorAt(0.0, QColor(59, 130, 246, 18))
    glow2.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, glow2)

    # Subtle top title-band luminance
    top_band = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + 52)
    top_band.setColorAt(0.0, QColor(255, 255, 255, 10))
    top_band.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 52), top_band)

    painter.setClipping(False)

    # Crisp 1px outer frame hairline
    pen = QPen(QColor(255, 255, 255, border_alpha), 1.0)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)

    # Subtle top catchlight
    if radius > 0:
        catch = QLinearGradient(rect.left() + radius, rect.top(),
                                rect.right() - radius, rect.top())
        catch.setColorAt(0.0, QColor(255, 255, 255, 0))
        catch.setColorAt(0.5, QColor(186, 230, 253, 42))
        catch.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(QBrush(catch), 1.0))
        painter.drawLine(
            QPointF(rect.left() + radius, rect.top() + 0.5),
            QPointF(rect.right() - radius, rect.top() + 0.5),
        )
    painter.restore()


class AmbientRootWidget(QWidget):
    """Frameless main window root surface with ambient depth and crisp hairline."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("root")

    def paintEvent(self, event):
        painter = QPainter(self)
        maximized = bool(self.property("maximized"))
        radius = 0.0 if maximized else 12.0
        _paint_ambient_surface(painter, QRectF(self.rect()), radius,
                               border_alpha=0 if maximized else 26)


class DialogSurfaceFrame(QFrame):
    """Frameless dialog surface matching the main window obsidian finish."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dialogSurface")

    def paintEvent(self, event):
        painter = QPainter(self)
        _paint_ambient_surface(painter, QRectF(self.rect()), 12.0, border_alpha=34)


class GlassPanel(QFrame):
    """Elevated precision card panel with subtle vertical gradient and top catchlight."""

    def __init__(self, parent=None, radius=13.0):
        super().__init__(parent)
        self.setObjectName("panel")
        self._radius = float(radius)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = self._radius

        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, QColor("#131c2e"))
        grad.setColorAt(1.0, QColor("#0f1726"))

        painter.setPen(QPen(QColor(255, 255, 255, 19), 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, r, r)

        # Delicate top specular catchlight
        highlight = QLinearGradient(rect.left() + r, rect.top(),
                                    rect.right() - r, rect.top())
        highlight.setColorAt(0.0, QColor(255, 255, 255, 0))
        highlight.setColorAt(0.5, QColor(255, 255, 255, 26))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(QBrush(highlight), 1.0))
        painter.drawLine(
            QPointF(rect.left() + r, rect.top() + 0.5),
            QPointF(rect.right() - r, rect.top() + 0.5),
        )


class Toggle(QCheckBox):
    """Smoothly animated pill toggle switch with luminous active track."""

    def __init__(self, parent=None, checked=False):
        super().__init__(parent)
        self.setFixedSize(42, 24)
        self.setCursor(Qt.PointingHandCursor)
        self._progress = 1.0 if checked else 0.0
        self._hovered = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.setChecked(checked)
        self.toggled.connect(self._animate_to)

    def _on_anim_value(self, value):
        self._progress = float(value)
        self.update()

    def _animate_to(self, checked):
        target = 1.0 if checked else 0.0
        if (not self.isVisible()
                or os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
            self._anim.stop()
            self._progress = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(target)
        self._anim.start()

    def setChecked(self, checked):
        super().setChecked(checked)
        target = 1.0 if self.isChecked() else 0.0
        if not self.isVisible() or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._anim.stop()
            self._progress = target
            self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        t = self._progress
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() / 2.0

        # Track color interpolation
        if t <= 0.01:
            track_brush = QBrush(QColor("#2c3b54" if self._hovered else "#233046"))
            border_color = QColor("#41587a" if self._hovered else "#334563")
        else:
            grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            c1 = QColor(
                int(35 + (56 - 35) * t),
                int(48 + (189 - 48) * t),
                int(70 + (248 - 70) * t),
            )
            c2 = QColor(
                int(35 + (14 - 35) * t),
                int(48 + (165 - 48) * t),
                int(70 + (233 - 70) * t),
            )
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            track_brush = QBrush(grad)
            border_color = QColor(125, 211, 252, int(70 + 80 * t))

        painter.setPen(QPen(border_color, 1.0))
        painter.setBrush(track_brush)
        painter.drawRoundedRect(rect, radius, radius)

        # Thumb with subtle shadow
        knob_d = 18.0
        knob_x = 3.0 + (self.width() - knob_d - 6.0) * t
        knob_y = (self.height() - knob_d) / 2.0

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 55))
        painter.drawEllipse(QRectF(knob_x, knob_y + 1.0, knob_d, knob_d))

        knob_grad = QLinearGradient(knob_x, knob_y, knob_x, knob_y + knob_d)
        knob_grad.setColorAt(0.0, QColor("#ffffff"))
        knob_grad.setColorAt(1.0, QColor("#e2edf8"))
        painter.setBrush(knob_grad)
        painter.drawEllipse(QRectF(knob_x, knob_y, knob_d, knob_d))


class ModernCheckBox(QCheckBox):
    """Minimalist custom-painted checkbox replacing the harsh native Win32 box."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self._hovered = False

    def sizeHint(self):
        fm = self.fontMetrics()
        text_w = fm.horizontalAdvance(self.text()) if self.text() else 0
        return QSize(18 + (8 + text_w if text_w else 0) + 4, max(22, fm.height() + 4))

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        box_size = 16.0
        box_y = (self.height() - box_size) / 2.0
        box_rect = QRectF(0.5, box_y + 0.5, box_size - 1.0, box_size - 1.0)
        checked = self.isChecked()
        enabled = self.isEnabled()

        if checked:
            fill = QColor("#38bdf8" if enabled else "#2e4866")
            if self._hovered and enabled:
                fill = QColor("#67d1ff")
            painter.setPen(QPen(QColor("#7dd3fc" if enabled else "#3c587a"), 1.0))
            painter.setBrush(fill)
            painter.drawRoundedRect(box_rect, 4.5, 4.5)

            pen = QPen(QColor("#041524" if enabled else "#93adc9"), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            path.moveTo(box_rect.left() + 3.6, box_rect.top() + 7.8)
            path.lineTo(box_rect.left() + 6.4, box_rect.top() + 10.6)
            path.lineTo(box_rect.left() + 11.4, box_rect.top() + 4.8)
            painter.drawPath(path)
        else:
            bg = QColor("#141f33" if self._hovered else "#0d1524")
            border = QColor("#4b6791" if self._hovered else "#2d3f5e")
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(box_rect, 4.5, 4.5)

        if self.text():
            text_color = QColor("#cbd5e1" if enabled else "#60728d")
            if self._hovered and enabled:
                text_color = QColor("#f8fafc")
            painter.setPen(text_color)
            painter.setFont(self.font())
            text_rect = QRectF(box_size + 8.0, 0, self.width() - box_size - 8.0, self.height())
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, self.text())


class WindowControlButton(QToolButton):
    """Precision vector window chrome button (minimize, maximize/restore, close)."""

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind  # "minimize", "maximize", "close"
        self._restored = False
        self._hovered = False
        self._pressed = False
        self.setCursor(Qt.PointingHandCursor)

    def set_maximized_state(self, maximized):
        self._restored = bool(maximized)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        if self._hovered or self._pressed:
            if self.kind == "close":
                bg = QColor("#be123c" if self._pressed else "#e11d48")
            else:
                bg = QColor(255, 255, 255, 30 if self._pressed else 18)
            painter.setPen(Qt.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 7.0, 7.0)

        fg = QColor("#ffffff" if (self._hovered or self.kind == "close" and self._hovered)
                    else "#9fb2cc")
        if self._hovered:
            fg = QColor("#ffffff")
        pen = QPen(fg, 1.45)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)

        cx = rect.center().x()
        cy = rect.center().y()

        if self.kind == "minimize":
            painter.drawLine(QPointF(cx - 5.0, cy + 0.5), QPointF(cx + 5.0, cy + 0.5))
        elif self.kind == "maximize":
            if self._restored:
                # Overlapping restore squares
                painter.drawRoundedRect(QRectF(cx - 5.0, cy - 3.0, 7.5, 7.5), 1.3, 1.3)
                path = QPainterPath()
                path.moveTo(cx - 2.5, cy - 3.0)
                path.lineTo(cx - 2.5, cy - 5.0)
                path.lineTo(cx + 5.0, cy - 5.0)
                path.lineTo(cx + 5.0, cy + 2.5)
                path.lineTo(cx + 2.5, cy + 2.5)
                painter.drawPath(path)
            else:
                painter.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0), 1.6, 1.6)
        elif self.kind == "close":
            painter.drawLine(QPointF(cx - 4.2, cy - 4.2), QPointF(cx + 4.2, cy + 4.2))
            painter.drawLine(QPointF(cx + 4.2, cy - 4.2), QPointF(cx - 4.2, cy + 4.2))


class ModernComboBox(QComboBox):
    """QComboBox with crisp anti-aliased vector chevron."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor("#94a3b8" if self.isEnabled() else "#4b5a72")
        pen = QPen(color, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 14.0
        cy = self.height() / 2.0
        path = QPainterPath()
        path.moveTo(cx - 3.5, cy - 1.5)
        path.lineTo(cx, cy + 2.2)
        path.lineTo(cx + 3.5, cy - 1.5)
        painter.drawPath(path)


class ModernTimeEdit(QTimeEdit):
    """Bulletproof HH:mm keyboard & touch time editor immune to IME/section-cursor traps."""

    _FULLWIDTH_MAP = str.maketrans("０１２３４５６７８９：．", "0123456789:.")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDisplayFormat("HH:mm")
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setWrapping(True)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_InputMethodEnabled, False)
        self.setInputMethodHints(Qt.ImhDigitsOnly | Qt.ImhPreferNumbers)
        self.setFocusPolicy(Qt.StrongFocus)
        self._active_section = QTimeEdit.Section.HourSection
        self._pending_digit = None
        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setAttribute(Qt.WA_InputMethodEnabled, False)
            line_edit.setInputMethodHints(Qt.ImhDigitsOnly | Qt.ImhPreferNumbers)
            line_edit.setReadOnly(False)

    def _select_section(self, section):
        self._active_section = section
        self.setCurrentSection(section)
        self.setSelectedSection(section)

    def _reselect_active(self):
        if self.hasFocus():
            self._select_section(self._active_section)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._pending_digit = None
        self._select_section(self._active_section)
        QTimer.singleShot(0, self, self._reselect_active)

    def focusOutEvent(self, event):
        self._pending_digit = None
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setFocus(Qt.MouseFocusReason)
            section = (QTimeEdit.Section.HourSection
                       if event.position().x() < self.width() * 0.5
                       else QTimeEdit.Section.MinuteSection)
            self._pending_digit = None
            self._select_section(section)
            event.accept()
            return
        super().mousePressEvent(event)

    def _step_active(self, delta):
        t = self.time()
        h, m = t.hour(), t.minute()
        if self._active_section == QTimeEdit.Section.HourSection:
            h = (h + delta) % 24
        else:
            m = (m + delta) % 60
        self.setTime(QTime(h, m))
        self._pending_digit = None
        self._select_section(self._active_section)

    def wheelEvent(self, event):
        delta = 1 if event.angleDelta().y() > 0 else -1
        if event.angleDelta().y() != 0:
            self._step_active(delta)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        raw_text = (event.text() or "").translate(self._FULLWIDTH_MAP)

        if key in (Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self._pending_digit = None
            super().keyPressEvent(event)
            return

        if key == Qt.Key_Left:
            self._pending_digit = None
            self._select_section(QTimeEdit.Section.HourSection)
            event.accept()
            return

        if key in (Qt.Key_Right, Qt.Key_Colon, Qt.Key_Period) or raw_text in (":", "."):
            self._pending_digit = None
            self._select_section(QTimeEdit.Section.MinuteSection)
            event.accept()
            return

        if key == Qt.Key_Up:
            self._step_active(1)
            event.accept()
            return

        if key == Qt.Key_Down:
            self._step_active(-1)
            event.accept()
            return

        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            t = self.time()
            h, m = t.hour(), t.minute()
            if self._active_section == QTimeEdit.Section.MinuteSection:
                if self._pending_digit is None and m == 0 and key == Qt.Key_Backspace:
                    self._select_section(QTimeEdit.Section.HourSection)
                else:
                    self._pending_digit = None
                    self.setTime(QTime(h, 0))
                    self._select_section(QTimeEdit.Section.MinuteSection)
            else:
                self._pending_digit = None
                self.setTime(QTime(0, m))
                self._select_section(QTimeEdit.Section.HourSection)
            event.accept()
            return

        if len(raw_text) == 1 and "0" <= raw_text <= "9":
            digit = int(raw_text)
            t = self.time()
            h, m = t.hour(), t.minute()
            if self._active_section == QTimeEdit.Section.HourSection:
                if self._pending_digit is None:
                    self.setTime(QTime(digit, m))
                    if digit >= 3:
                        self._pending_digit = None
                        self._select_section(QTimeEdit.Section.MinuteSection)
                    else:
                        self._pending_digit = raw_text
                        self._select_section(QTimeEdit.Section.HourSection)
                else:
                    combined = int(self._pending_digit) * 10 + digit
                    new_h = combined if combined <= 23 else digit
                    self.setTime(QTime(new_h, m))
                    self._pending_digit = None
                    self._select_section(QTimeEdit.Section.MinuteSection)
            else:
                if self._pending_digit is None:
                    self.setTime(QTime(h, digit))
                    if digit >= 6:
                        self._pending_digit = None
                    else:
                        self._pending_digit = raw_text
                    self._select_section(QTimeEdit.Section.MinuteSection)
                else:
                    combined = int(self._pending_digit) * 10 + digit
                    self.setTime(QTime(h, min(59, combined)))
                    self._pending_digit = None
                    self._select_section(QTimeEdit.Section.MinuteSection)
            event.accept()
            return

        super().keyPressEvent(event)


class ModernDoubleSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox with sleek vector up/down steppers instead of raw native arrows."""

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        # Subtle vertical divider before steppers
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        painter.drawLine(QPointF(w - 22.5, 5.0), QPointF(w - 22.5, h - 5.0))

        pen = QPen(QColor("#8ba3c4"), 1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx = w - 11.5
        up_y = h * 0.34
        dn_y = h * 0.68

        up = QPainterPath()
        up.moveTo(cx - 3.0, up_y + 1.5)
        up.lineTo(cx, up_y - 1.8)
        up.lineTo(cx + 3.0, up_y + 1.5)
        painter.drawPath(up)

        dn = QPainterPath()
        dn.moveTo(cx - 3.0, dn_y - 1.5)
        dn.lineTo(cx, dn_y + 1.8)
        dn.lineTo(cx + 3.0, dn_y - 1.5)
        painter.drawPath(dn)


class StatusDot(QWidget):
    """Luminous status indicator dot with soft ambient halo."""

    def __init__(self, color="#34d399", parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(12, 12)

    def set_color(self, color):
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        halo = QColor(self._color)
        halo.setAlpha(60)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), 5.2, 5.2)
        painter.setBrush(self._color)
        painter.drawEllipse(QPointF(cx, cy), 2.8, 2.8)


class BrandMark(QWidget):
    """Compact luminous emblem for window title bars."""

    def __init__(self, size=22, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        s = float(min(self.width(), self.height()))
        rect = QRectF(0.5, 0.5, s - 1.0, s - 1.0)
        grad = QLinearGradient(0, 0, s, s)
        grad.setColorAt(0.0, QColor("#38bdf8"))
        grad.setColorAt(1.0, QColor("#0284c7"))
        painter.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, s * 0.28, s * 0.28)

        # Crisp minimalist power emblem (gap centered at 90 deg top)
        pen = QPen(QColor("#041524"), max(1.6, s * 0.095))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        cx = cy = s * 0.5
        rad = s * 0.24
        painter.drawArc(QRectF(cx - rad, cy - rad + 0.6, rad * 2, rad * 2), 132 * 16, 276 * 16)
        painter.drawLine(QPointF(cx, cy - rad * 1.15), QPointF(cx, cy + rad * 0.05))


class WeatherArtwork(QWidget):
    """Minimalist multi-layer vector weather illustration for WeatherDialog."""

    def __init__(self, code=0, size=68, parent=None):
        super().__init__(parent)
        self.code = code
        self.setFixedSize(size, size)

    def _draw_sun(self, painter, cx, cy, r):
        halo = QRadialGradient(QPointF(cx, cy), r * 2.1)
        halo.setColorAt(0.0, QColor(251, 191, 36, 95))
        halo.setColorAt(0.6, QColor(245, 158, 11, 25))
        halo.setColorAt(1.0, QColor(245, 158, 11, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(cx, cy), r * 2.1, r * 2.1)

        # Delicate rays
        pen = QPen(QColor(253, 224, 71, 200), 2.0)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        for i in range(8):
            angle = i * math.pi / 4.0
            x1 = cx + math.cos(angle) * (r * 1.32)
            y1 = cy + math.sin(angle) * (r * 1.32)
            x2 = cx + math.cos(angle) * (r * 1.65)
            y2 = cy + math.sin(angle) * (r * 1.65)
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        sun = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        sun.setColorAt(0.0, QColor("#fde047"))
        sun.setColorAt(1.0, QColor("#f59e0b"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(sun)
        painter.drawEllipse(QPointF(cx, cy), r, r)

    def _draw_cloud(self, painter, x, y, w, h, light=True):
        grad = QLinearGradient(x, y, x, y + h)
        if light:
            grad.setColorAt(0.0, QColor("#f8fafc"))
            grad.setColorAt(1.0, QColor("#94b3d4"))
        else:
            grad.setColorAt(0.0, QColor("#94a3b8"))
            grad.setColorAt(1.0, QColor("#475569"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(grad)
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        base_h = h * 0.46
        base_y = y + h - base_h
        path.addRoundedRect(QRectF(x, base_y, w, base_h), base_h / 2.0, base_h / 2.0)
        path.addEllipse(QRectF(x + w * 0.13, y + h * 0.22, w * 0.42, h * 0.58))
        path.addEllipse(QRectF(x + w * 0.36, y + h * 0.04, w * 0.45, h * 0.68))
        painter.drawPath(path)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        s = float(min(self.width(), self.height()))
        code = self.code

        is_thunder = code in {95, 96, 99}
        is_snow = code in set(range(71, 78)) | {85, 86}
        is_rain = code in set(range(51, 68)) | {80, 81, 82}
        is_fog = code in {45, 48}
        is_partly = code in {1, 2}
        is_overcast = code == 3

        if is_thunder:
            self._draw_cloud(painter, s * 0.12, s * 0.14, s * 0.76, s * 0.46, light=False)
            bolt = QPainterPath()
            bolt.moveTo(s * 0.52, s * 0.52)
            bolt.lineTo(s * 0.38, s * 0.72)
            bolt.lineTo(s * 0.50, s * 0.72)
            bolt.lineTo(s * 0.42, s * 0.90)
            bolt.lineTo(s * 0.63, s * 0.66)
            bolt.lineTo(s * 0.51, s * 0.66)
            bolt.closeSubpath()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#fbbf24"))
            painter.drawPath(bolt)
        elif is_snow:
            self._draw_cloud(painter, s * 0.12, s * 0.14, s * 0.76, s * 0.46, light=True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#bae6fd"))
            for fx, fy, fr in ((0.30, 0.74, 2.8), (0.50, 0.80, 3.2), (0.70, 0.73, 2.8),
                               (0.40, 0.89, 2.2), (0.61, 0.89, 2.2)):
                painter.drawEllipse(QPointF(s * fx, s * fy), fr, fr)
        elif is_rain:
            self._draw_cloud(painter, s * 0.12, s * 0.14, s * 0.76, s * 0.46, light=True)
            pen = QPen(QColor("#38bdf8"), 2.4)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            for rx, ry in ((0.31, 0.69), (0.50, 0.73), (0.68, 0.69)):
                painter.drawLine(QPointF(s * rx, s * ry), QPointF(s * (rx - 0.05), s * (ry + 0.14)))
        elif is_fog:
            self._draw_cloud(painter, s * 0.15, s * 0.14, s * 0.70, s * 0.42, light=True)
            pen = QPen(QColor("#94a3b8"), 2.4)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            for y_ratio, x1, x2 in ((0.68, 0.18, 0.82), (0.78, 0.25, 0.75), (0.88, 0.32, 0.68)):
                painter.drawLine(QPointF(s * x1, s * y_ratio), QPointF(s * x2, s * y_ratio))
        elif is_partly:
            self._draw_sun(painter, s * 0.64, s * 0.36, s * 0.16)
            self._draw_cloud(painter, s * 0.12, s * 0.34, s * 0.72, s * 0.44, light=True)
        elif is_overcast:
            self._draw_cloud(painter, s * 0.24, s * 0.18, s * 0.62, s * 0.38, light=False)
            self._draw_cloud(painter, s * 0.10, s * 0.34, s * 0.74, s * 0.44, light=True)
        else:
            self._draw_sun(painter, s * 0.50, s * 0.50, s * 0.21)


def make_vector_icon(name, color="#e2ecf8", size=16):
    """Generate a crisp 2x DPI vector QIcon via QPainter (zero external files)."""
    scale = 2
    px = size * scale
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(scale)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.65)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    s = float(size)
    if name == "screen_off":
        # Minimalist display with standby power notch
        painter.drawRoundedRect(QRectF(1.8, 2.4, s - 3.6, s - 6.8), 2.2, 2.2)
        painter.drawLine(QPointF(s * 0.5, s - 4.4), QPointF(s * 0.5, s - 2.0))
        painter.drawLine(QPointF(s * 0.32, s - 2.0), QPointF(s * 0.68, s - 2.0))
        # Crescent / sleep dot inside monitor
        painter.drawLine(QPointF(s * 0.36, s * 0.42), QPointF(s * 0.64, s * 0.42))
    elif name == "plus":
        c = s * 0.5
        painter.drawLine(QPointF(c, 3.0), QPointF(c, s - 3.0))
        painter.drawLine(QPointF(3.0, c), QPointF(s - 3.0, c))
    elif name == "weather":
        # Crisp sun + cloud outline
        painter.drawArc(QRectF(7.2, 2.5, 5.2, 5.2), -20 * 16, 220 * 16)
        path = QPainterPath()
        path.moveTo(4.2, 12.6)
        path.lineTo(11.6, 12.6)
        path.arcTo(QRectF(9.6, 8.2, 4.4, 4.4), -90, 180)
        path.arcTo(QRectF(4.8, 5.8, 5.4, 5.4), 0, 170)
        path.arcTo(QRectF(2.2, 8.4, 4.2, 4.2), 110, 160)
        painter.drawPath(path)
    elif name == "startup":
        # Clean sliders / launch control icon
        for y, dot_x in ((4.2, 6.0), (8.0, 10.5), (11.8, 7.2)):
            painter.drawLine(QPointF(2.2, y), QPointF(dot_x - 2.0, y))
            painter.drawLine(QPointF(dot_x + 2.0, y), QPointF(s - 2.2, y))
            painter.drawEllipse(QPointF(dot_x, y), 1.6, 1.6)
    elif name == "refresh":
        painter.drawArc(QRectF(2.6, 2.6, s - 5.2, s - 5.2), 35 * 16, 290 * 16)
        painter.drawLine(QPointF(s - 3.2, 2.8), QPointF(s - 2.8, 6.2))
        painter.drawLine(QPointF(s - 6.2, 5.8), QPointF(s - 2.8, 6.2))
    elif name == "check":
        path = QPainterPath()
        path.moveTo(3.2, s * 0.54)
        path.lineTo(s * 0.43, s - 3.6)
        path.lineTo(s - 2.8, 3.8)
        painter.drawPath(path)
    elif name == "ban":
        painter.drawEllipse(QRectF(2.4, 2.4, s - 4.8, s - 4.8))
        painter.drawLine(QPointF(4.6, 4.6), QPointF(s - 4.6, s - 4.6))
    elif name == "search":
        painter.drawEllipse(QRectF(2.5, 2.5, 8.6, 8.6))
        painter.drawLine(QPointF(10.0, 10.0), QPointF(13.6, 13.6))
    elif name == "remove":
        painter.drawLine(QPointF(4.4, 4.4), QPointF(s - 4.4, s - 4.4))
        painter.drawLine(QPointF(s - 4.4, 4.4), QPointF(4.4, s - 4.4))
    elif name == "location":
        # Clean minimalist map pin
        path = QPainterPath()
        path.addEllipse(QPointF(s * 0.5, s * 0.39), s * 0.24, s * 0.24)
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.30, s * 0.52), QPointF(s * 0.5, s * 0.86))
        painter.drawLine(QPointF(s * 0.70, s * 0.52), QPointF(s * 0.5, s * 0.86))
        painter.setBrush(QColor(color))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(s * 0.5, s * 0.39), 1.4, 1.4)
    elif name == "pen":
        path = QPainterPath()
        path.moveTo(s * 0.18, s * 0.82)
        path.lineTo(s * 0.28, s * 0.58)
        path.lineTo(s * 0.72, s * 0.14)
        path.lineTo(s * 0.86, s * 0.28)
        path.lineTo(s * 0.42, s * 0.72)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.61, s * 0.25), QPointF(s * 0.75, s * 0.39))
    elif name == "highlighter":
        path = QPainterPath()
        path.moveTo(s * 0.22, s * 0.78)
        path.lineTo(s * 0.36, s * 0.74)
        path.lineTo(s * 0.80, s * 0.30)
        path.lineTo(s * 0.66, s * 0.16)
        path.lineTo(s * 0.22, s * 0.60)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.18, s * 0.86), QPointF(s * 0.78, s * 0.86))
    elif name == "eraser":
        path = QPainterPath()
        path.moveTo(s * 0.22, s * 0.64)
        path.lineTo(s * 0.56, s * 0.24)
        path.lineTo(s * 0.84, s * 0.48)
        path.lineTo(s * 0.54, s * 0.82)
        path.lineTo(s * 0.32, s * 0.82)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.42, s * 0.42), QPointF(s * 0.68, s * 0.64))
        painter.drawLine(QPointF(s * 0.24, s * 0.82), QPointF(s * 0.82, s * 0.82))
    elif name == "cursor":
        path = QPainterPath()
        path.moveTo(s * 0.24, s * 0.16)
        path.lineTo(s * 0.24, s * 0.78)
        path.lineTo(s * 0.44, s * 0.61)
        path.lineTo(s * 0.60, s * 0.85)
        path.lineTo(s * 0.70, s * 0.80)
        path.lineTo(s * 0.54, s * 0.56)
        path.lineTo(s * 0.78, s * 0.54)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "undo":
        painter.drawArc(QRectF(s * 0.24, s * 0.32, s * 0.56, s * 0.48), -90 * 16, 200 * 16)
        painter.drawLine(QPointF(s * 0.24, s * 0.44), QPointF(s * 0.46, s * 0.44))
        painter.drawLine(QPointF(s * 0.24, s * 0.44), QPointF(s * 0.38, s * 0.28))
        painter.drawLine(QPointF(s * 0.24, s * 0.44), QPointF(s * 0.38, s * 0.58))
    elif name == "trash":
        painter.drawLine(QPointF(s * 0.20, s * 0.30), QPointF(s * 0.80, s * 0.30))
        painter.drawLine(QPointF(s * 0.38, s * 0.20), QPointF(s * 0.62, s * 0.20))
        painter.drawRoundedRect(QRectF(s * 0.28, s * 0.30, s * 0.44, s * 0.52), 1.5, 1.5)
        painter.drawLine(QPointF(s * 0.43, s * 0.44), QPointF(s * 0.43, s * 0.68))
        painter.drawLine(QPointF(s * 0.57, s * 0.44), QPointF(s * 0.57, s * 0.68))
    elif name == "collapse":
        painter.drawLine(QPointF(s * 0.28, s * 0.50), QPointF(s * 0.72, s * 0.50))
        painter.drawLine(QPointF(s * 0.56, s * 0.32), QPointF(s * 0.72, s * 0.50))
        painter.drawLine(QPointF(s * 0.56, s * 0.68), QPointF(s * 0.72, s * 0.50))
    elif name == "lock":
        painter.drawRoundedRect(QRectF(s * 0.24, s * 0.46, s * 0.52, s * 0.38), 2.0, 2.0)
        painter.drawArc(QRectF(s * 0.34, s * 0.18, s * 0.32, s * 0.38), 0, 180 * 16)
    elif name == "keyboard":
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.26, s * 0.72, s * 0.48), 2.0, 2.0)
        for x in (0.30, 0.44, 0.58, 0.70):
            painter.drawPoint(QPointF(s * x, s * 0.42))
        painter.drawLine(QPointF(s * 0.32, s * 0.58), QPointF(s * 0.68, s * 0.58))

    painter.end()
    return QIcon(pm)
