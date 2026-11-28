# -*- coding: utf-8 -*-
"""生成应用图标 icon.ico（ICO 容器 + PNG 数据），供 PyInstaller --icon 与托盘使用。

用法：python make_icon.py
"""

import os
import struct
import tempfile

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication


def render_icon_pixmap(size=256):
    """绘制应用图标：深曜玻璃圆角底 + 冰蓝发光电源符号。"""
    app = QApplication.instance() or QApplication([])
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    s = float(size)
    margin = s * 0.03
    rect = QRectF(margin, margin, s - margin * 2, s - margin * 2)
    radius = s * 0.24
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)

    # Obsidian-sapphire metallic surface
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#17253d"))
    grad.setColorAt(0.5, QColor("#0d1524"))
    grad.setColorAt(1.0, QColor("#080d17"))
    p.fillPath(path, QBrush(grad))

    # Subtle ambient cyan glow behind symbol
    p.save()
    p.setClipPath(path)
    glow = QRadialGradient(QPointF(s * 0.5, s * 0.44), s * 0.46)
    glow.setColorAt(0.0, QColor(56, 189, 248, 95))
    glow.setColorAt(0.55, QColor(14, 165, 233, 35))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(rect, glow)

    # Subtle upper glass specular sheen
    sheen = QLinearGradient(0, rect.top(), 0, rect.top() + rect.height() * 0.42)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 34))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.42), sheen)
    p.restore()

    # Crisp glass rim highlight
    rim_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    rim_grad.setColorAt(0.0, QColor(125, 211, 252, 160))
    rim_grad.setColorAt(0.5, QColor(255, 255, 255, 45))
    rim_grad.setColorAt(1.0, QColor(56, 189, 248, 90))
    p.setPen(QPen(QBrush(rim_grad), max(1.0, s * 0.025)))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(rect, radius, radius)

    # Luminous sky-cyan power symbol
    sym_grad = QLinearGradient(s * 0.25, s * 0.2, s * 0.75, s * 0.8)
    sym_grad.setColorAt(0.0, QColor("#e0f2fe"))
    sym_grad.setColorAt(0.45, QColor("#56ccf2"))
    sym_grad.setColorAt(1.0, QColor("#0ea5e9"))
    pen = QPen(QBrush(sym_grad), max(2.0, s * 0.078))
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)

    cx = cy = s * 0.5
    rad = s * 0.24
    # Gap centered symmetrically at top (90 deg): 132 deg -> +276 deg = 48 deg
    p.drawArc(QRectF(cx - rad, cy - rad + s * 0.02, rad * 2, rad * 2), 132 * 16, 276 * 16)
    p.drawLine(QPointF(cx, cy - rad * 1.12), QPointF(cx, cy + rad * 0.06))
    p.end()
    return pm


def build_ico(sizes=(16, 24, 32, 48, 64, 128, 256), out="icon.ico"):
    """把多个尺寸的 PNG 封装成 Windows ICO 文件（PNG 压缩条目）。"""
    files = []
    for s in sizes:
        pm = render_icon_pixmap(s)
        path = os.path.join(tempfile.gettempdir(), f"_bst_icon_{s}.png")
        pm.save(path, "PNG")
        files.append((s, path))

    entries = []
    data = b""
    offset = 6 + 16 * len(files)
    for s, path in files:
        with open(path, "rb") as f:
            blob = f.read()
        w = s if s < 256 else 0
        entries.append(struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), offset))
        data += blob
        offset += len(blob)

    with open(out, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(files)))
        f.write(b"".join(entries))
        f.write(data)

    for _, path in files:
        try:
            os.remove(path)
        except OSError:
            pass
    print(f"已生成 {out}（{len(files)} 个尺寸）")


if __name__ == "__main__":
    build_ico()
