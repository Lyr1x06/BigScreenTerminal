# -*- coding: utf-8 -*-
"""Large, serene weather result dialog with bespoke vector weather artwork."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

from dialog_chrome import DIALOG_CHROME_QSS, DialogSurfaceFrame, DialogTitleBar
from ui_widgets import WeatherArtwork, make_vector_icon


class _DayCardFrame(QFrame):
    """Elevated weather day card with subtle highlight for tomorrow."""

    def __init__(self, highlighted=False, parent=None):
        super().__init__(parent)
        self._highlighted = highlighted
        self.setObjectName("tomorrowCard" if highlighted else "dayCard")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._highlighted:
            grad.setColorAt(0.0, QColor("#172742"))
            grad.setColorAt(1.0, QColor("#101b30"))
            border = QColor(56, 189, 248, 105)
        else:
            grad.setColorAt(0.0, QColor("#141e32"))
            grad.setColorAt(1.0, QColor("#101829"))
            border = QColor(255, 255, 255, 24)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 13.0, 13.0)


class WeatherDialog(QDialog):
    def __init__(self, report, title="天气查询结果", threshold=5.0, parent=None):
        super().__init__(parent)
        self.report = report
        self.threshold = threshold
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(title)
        self.setMinimumSize(700, 430)
        self.resize(760, 476)
        self.setModal(False)
        needs_alert = report.needs_reminder(threshold)
        notice_bg = "rgba(56, 189, 248, 0.11)" if needs_alert else "rgba(255, 255, 255, 0.04)"
        notice_border = "rgba(56, 189, 248, 0.38)" if needs_alert else "rgba(255, 255, 255, 0.09)"
        notice_color = "#bae6fd" if needs_alert else "#cbd5e1"
        self.setStyleSheet(DIALOG_CHROME_QSS + f"""
            QLabel#eyebrow {{ color: #7c90ad; font-size: 12px; letter-spacing: 0.4px; }}
            QFrame#locationPill {{
                background: rgba(255, 255, 255, 0.05);
                border: 1px solid rgba(255, 255, 255, 0.09);
                border-radius: 11px;
            }}
            QLabel#location {{
                color: #dbe7f5; font-size: 12px; font-weight: 600;
            }}
            QLabel#dayName {{ color: #f1f5f9; font-size: 14px; font-weight: 700; }}
            QLabel#dayNameHighlight {{ color: #7dd3fc; font-size: 14px; font-weight: 700; }}
            QLabel#date {{ color: #7c90ad; font-size: 12px; }}
            QLabel#condition {{ color: #e2ecf8; font-size: 16px; font-weight: 600; }}
            QLabel#temperature {{
                color: #ffffff; font-size: 25px; font-weight: 700;
                font-family: "Cascadia Mono", "Consolas", "Segoe UI", monospace;
            }}
            QLabel#avgTemp {{ color: #8fa5c2; font-size: 12px; }}
            QLabel#metricKey {{ color: #7084a1; font-size: 12px; }}
            QLabel#metricVal {{ color: #dbe7f5; font-size: 12px; font-weight: 600; }}
            QFrame#metricBar {{
                background: rgba(255, 255, 255, 0.04);
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 8px;
            }}
            QFrame#notice {{
                background: {notice_bg};
                border: 1px solid {notice_border};
                border-radius: 10px;
            }}
            QLabel#noticeText {{ color: {notice_color}; font-size: 13px; font-weight: 500; }}
            QPushButton#weatherConfirm {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #56ccf2, stop:0.55 #38bdf8, stop:1 #0ea5e9);
                color: #041524; border: 1px solid rgba(255, 255, 255, 0.25);
                border-radius: 9px; padding: 8px 26px; font-weight: 700;
            }}
            QPushButton#weatherConfirm:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #7dd8f7, stop:1 #22b8f8);
            }}
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        surface = DialogSurfaceFrame()
        surface_layout = QVBoxLayout(surface)
        surface_layout.setContentsMargins(0, 0, 0, 0)
        surface_layout.setSpacing(0)
        surface_layout.addWidget(DialogTitleBar(self, title))

        body = QWidget()
        body.setObjectName("dialogBody")
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 18, 24, 20)
        root.setSpacing(15)

        header = QHBoxLayout()
        eyebrow = QLabel("今明两天天气预报")
        eyebrow.setObjectName("eyebrow")
        header.addWidget(eyebrow, 0, Qt.AlignVCenter)
        header.addStretch()
        loc_pill = QFrame()
        loc_pill.setObjectName("locationPill")
        loc_row = QHBoxLayout(loc_pill)
        loc_row.setContentsMargins(10, 4, 11, 4)
        loc_row.setSpacing(5)
        pin_lbl = QLabel()
        pin_lbl.setPixmap(make_vector_icon("location", "#7dd3fc", 13).pixmap(13, 13))
        loc_row.addWidget(pin_lbl, 0, Qt.AlignVCenter)
        location = QLabel(report.location)
        location.setObjectName("location")
        loc_row.addWidget(location, 0, Qt.AlignVCenter)
        header.addWidget(loc_pill, 0, Qt.AlignVCenter)
        root.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        cards.addWidget(self._day_card(
            "今天", report.today_date, report.today_code, report.today_label,
            report.today_min, report.today_max, False,
            report.today_average, None, None), 1)
        cards.addWidget(self._day_card(
            "明天", report.tomorrow_date, report.tomorrow_code, report.tomorrow_label,
            report.tomorrow_min, report.tomorrow_max, True,
            report.tomorrow_average, report.tomorrow_precipitation,
            report.tomorrow_snowfall), 1)
        root.addLayout(cards, 1)

        notice = QFrame()
        notice.setObjectName("notice")
        notice_row = QHBoxLayout(notice)
        notice_row.setContentsMargins(15, 11, 15, 11)
        notice_text = QLabel(self._notice_text())
        notice_text.setObjectName("noticeText")
        notice_text.setWordWrap(True)
        notice_row.addWidget(notice_text, 1)
        root.addWidget(notice)

        footer = QHBoxLayout()
        source_lbl = QLabel(f"数据来源：{report.source}")
        source_lbl.setObjectName("eyebrow")
        footer.addWidget(source_lbl)
        footer.addStretch()
        close = QPushButton("知道了")
        close.setObjectName("weatherConfirm")
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)

        surface_layout.addWidget(body, 1)
        outer.addWidget(surface, 1)

    def _day_card(self, name, date, code, label, low, high, tomorrow,
                  average, precipitation, snowfall):
        card = _DayCardFrame(highlighted=tomorrow)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        top = QHBoxLayout()
        day_name = QLabel(name)
        day_name.setObjectName("dayNameHighlight" if tomorrow else "dayName")
        top.addWidget(day_name)
        top.addStretch()
        date_label = QLabel(date.strftime("%m月%d日"))
        date_label.setObjectName("date")
        top.addWidget(date_label)
        layout.addLayout(top)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        artwork = WeatherArtwork(code, size=66)
        middle.addWidget(artwork, 0, Qt.AlignVCenter)

        text = QVBoxLayout()
        text.setSpacing(3)
        condition = QLabel(label)
        condition.setObjectName("condition")
        text.addWidget(condition)
        temperature = QLabel(f"{low:.1f}° / {high:.1f}°C")
        temperature.setObjectName("temperature")
        text.addWidget(temperature)
        average_label = QLabel(f"日均 {average:.1f}°C")
        average_label.setObjectName("avgTemp")
        text.addWidget(average_label)
        middle.addLayout(text, 1)
        layout.addLayout(middle)

        metric_bar = QFrame()
        metric_bar.setObjectName("metricBar")
        metrics = QGridLayout(metric_bar)
        metrics.setContentsMargins(12, 8, 12, 8)
        metrics.setHorizontalSpacing(14)
        metrics.setVerticalSpacing(4)
        for row_idx, (k_text, v_text) in enumerate((
            ("降水", "--" if precipitation is None else f"{precipitation:.1f} mm"),
            ("降雪", "--" if snowfall is None else f"{snowfall:.1f} cm"),
        )):
            k_lbl = QLabel(k_text)
            k_lbl.setObjectName("metricKey")
            v_lbl = QLabel(v_text)
            v_lbl.setObjectName("metricVal")
            v_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            metrics.addWidget(k_lbl, row_idx, 0)
            metrics.addWidget(v_lbl, row_idx, 1)
        layout.addWidget(metric_bar)
        return card

    def _notice_text(self):
        reasons = []
        if self.report.temperature_change >= self.threshold:
            reasons.append(f"今明平均温度变化 {self.report.temperature_change:.1f}°C")
        if self.report.has_rain_or_snow:
            reasons.append("明天有雨雪或明显降水")
        if reasons:
            return "天气提醒：" + "，".join(reasons)
        return "天气提醒：今明两天天气变化不大"
