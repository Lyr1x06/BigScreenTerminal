# -*- coding: utf-8 -*-
"""Touch-first floating annotation pen overlay with calligraphic brush dynamics,
adaptive stroke stabilization, and adjustable-size partial erasing."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import math
import sys
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap, QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolButton,
    QVBoxLayout, QWidget,
)

from ui_widgets import make_vector_icon


# Curated 8-color studio ink palette: (pen_hex, highlighter_hex, chinese_name)
PEN_COLORS = (
    ("#e53935", "#ff6b6b", "朱砂红"),
    ("#f97316", "#ffa94d", "琥珀橘"),
    ("#eab308", "#fde047", "鎏金黄"),
    ("#0d9488", "#34d399", "松柏青"),
    ("#2563eb", "#60a5fa", "钴海蓝"),
    ("#7c3aed", "#a78bfa", "鸢尾紫"),
    ("#f8fafc", "#e2e8f0", "象牙白"),
    ("#18181b", "#94a3b8", "玄墨黑"),
)

PEN_WIDTHS = (
    (3.2, "极细"),
    (5.6, "细"),
    (9.2, "中"),
    (14.0, "粗"),
)

ERASER_SIZES = (
    (18.0, "小"),
    (34.0, "中"),
    (56.0, "大"),
    (88.0, "超大"),
)

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000


def _set_win32_click_through(widget, transparent):
    if sys.platform != "win32" or QApplication.instance().platformName() == "offscreen":
        return
    hwnd = int(widget.winId())
    if not hwnd:
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_long = user32.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.GetWindowLongW
    set_long = user32.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetWindowLongW
    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_long.restype = ctypes.c_ssize_t
    set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t
    style = get_long(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED | WS_EX_NOACTIVATE
    if transparent:
        style |= WS_EX_TRANSPARENT
    else:
        style &= ~WS_EX_TRANSPARENT
    set_long(hwnd, GWL_EXSTYLE, style)


def _point_to_segment_distance_sq(pt, a, b):
    dx = b.x() - a.x()
    dy = b.y() - a.y()
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-6:
        ex, ey = pt.x() - a.x(), pt.y() - a.y()
        return ex * ex + ey * ey
    t = max(0.0, min(1.0, ((pt.x() - a.x()) * dx + (pt.y() - a.y()) * dy) / len_sq))
    px = a.x() + t * dx
    py = a.y() + t * dy
    ex, ey = pt.x() - px, pt.y() - py
    return ex * ex + ey * ey


def highlighter_tint_for(pen_hex):
    for p_hex, h_hex, _ in PEN_COLORS:
        if p_hex.lower() == pen_hex.lower():
            return h_hex
    return pen_hex


@dataclass
class StrokePoint:
    x: float
    y: float
    t: float = 0.0
    pressure: float = -1.0

    def to_qpointf(self):
        return QPointF(self.x, self.y)


def _as_point(item):
    if isinstance(item, StrokePoint):
        return item
    return StrokePoint(float(item.x()), float(item.y()), 0.0, -1.0)


@dataclass
class Stroke:
    color: QColor
    width: float
    highlighter: bool = False
    calligraphy: bool = True
    eraser: bool = False
    finished: bool = False
    points: list = field(default_factory=list)
    _filter_x: float = field(default=0.0, init=False, repr=False, compare=False)
    _filter_y: float = field(default=0.0, init=False, repr=False, compare=False)
    _filter_t: float = field(default=0.0, init=False, repr=False, compare=False)
    _filter_ready: bool = field(default=False, init=False, repr=False, compare=False)
    _cached_path: object = field(default=None, init=False, repr=False, compare=False)
    _cached_key: object = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        self.points = [_as_point(p) for p in self.points]
        if self.points:
            last = self.points[-1]
            self._filter_x = last.x
            self._filter_y = last.y
            self._filter_t = last.t
            self._filter_ready = True

    def append_point(self, pos, t=None, pressure=-1.0, stabilize=True):
        """Append a point with gentle speed-adaptive stabilization so jitter is smoothed out."""
        now = time.monotonic() if t is None else float(t)
        raw_x, raw_y = float(pos.x()), float(pos.y())

        if not self._filter_ready:
            self._filter_x = raw_x
            self._filter_y = raw_y
            self._filter_t = now
            self._filter_ready = True
            self.points.append(StrokePoint(raw_x, raw_y, now, float(pressure)))
            self._cached_path = None
            return True

        dt = max(1e-4, now - self._filter_t)
        raw_dist = math.hypot(raw_x - self._filter_x, raw_y - self._filter_y)
        if stabilize:
            # Speed-adaptive exponential stabilization (One-Euro inspired):
            # irons out slow hand/mouse jitter while staying crisp and responsive on fast strokes.
            speed = raw_dist / dt
            if self.eraser:
                alpha = max(0.45, min(0.78, 0.45 + (speed / 2400.0) * 0.33))
            else:
                alpha = max(0.32, min(0.64, 0.32 + (speed / 2200.0) * 0.32))
            sx = self._filter_x + alpha * (raw_x - self._filter_x)
            sy = self._filter_y + alpha * (raw_y - self._filter_y)
        else:
            sx, sy = raw_x, raw_y

        self._filter_x = sx
        self._filter_y = sy
        self._filter_t = now

        min_step = 2.6 if not self.eraser else 2.2
        if self.points:
            last = self.points[-1]
            if math.hypot(sx - last.x, sy - last.y) < min_step:
                return False

        self.points.append(StrokePoint(sx, sy, now, float(pressure)))
        self._cached_path = None
        return True

    def finish(self, end_pos=None, t=None):
        if end_pos is not None and self.points:
            now = time.monotonic() if t is None else float(t)
            # Gently catch up toward final release position without snapping to raw tremor
            last = self.points[-1]
            fx = last.x + 0.55 * (float(end_pos.x()) - last.x)
            fy = last.y + 0.55 * (float(end_pos.y()) - last.y)
            if math.hypot(fx - last.x, fy - last.y) >= 1.5:
                self.points.append(StrokePoint(fx, fy, now, -1.0))
        self.finished = True
        self._cached_path = None

    def clone(self):
        return Stroke(
            color=QColor(self.color),
            width=float(self.width),
            highlighter=bool(self.highlighter),
            calligraphy=bool(self.calligraphy),
            eraser=bool(self.eraser),
            finished=bool(self.finished),
            points=[StrokePoint(p.x, p.y, p.t, p.pressure) for p in self.points],
        )

    @staticmethod
    def _smooth_vertices(coords, radii, passes=2):
        """Weighted Laplacian smoothing keeping endpoints anchored for liquid curves."""
        if len(coords) < 3:
            return coords, radii
        pts = list(coords)
        rads = list(radii)
        for _ in range(passes):
            new_pts = [pts[0]]
            new_rads = [rads[0]]
            for i in range(1, len(pts) - 1):
                p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
                new_pts.append(QPointF(
                    0.24 * p0.x() + 0.52 * p1.x() + 0.24 * p2.x(),
                    0.24 * p0.y() + 0.52 * p1.y() + 0.24 * p2.y(),
                ))
                new_rads.append(0.24 * rads[i - 1] + 0.52 * rads[i] + 0.24 * rads[i + 1])
            new_pts.append(pts[-1])
            new_rads.append(rads[-1])
            pts, rads = new_pts, new_rads
        return pts, rads

    def _compute_samples(self):
        """Return smoothed, densified (QPointF, half_radius) spine samples with calligraphic taper."""
        pts = self.points
        n = len(pts)
        if n == 0:
            return []
        base_r = max(0.9, float(self.width) * 0.5)
        if n == 1:
            return [(pts[0].to_qpointf(), base_r * (0.95 if self.calligraphy and not self.eraser else 1.0))]

        raw_radii = []
        cum_dist = [0.0]
        ema_factor = 1.0
        use_calligraphy = self.calligraphy and not self.highlighter and not self.eraser

        for i in range(n):
            if i > 0:
                seg_d = math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y)
                cum_dist.append(cum_dist[-1] + seg_d)
                dt = pts[i].t - pts[i - 1].t
            else:
                seg_d = 0.0
                dt = 0.0

            if not use_calligraphy:
                raw_radii.append(base_r)
                continue

            if pts[i].pressure > 0.02:
                target = 0.42 + 0.92 * min(1.0, pts[i].pressure)
            elif i > 0 and dt > 1e-4:
                velocity = seg_d / dt
                norm = max(0.0, min(1.0, (velocity - 110.0) / 1850.0))
                target = 1.24 - 0.80 * (norm ** 0.72)
            else:
                target = 1.04

            ema_factor = ema_factor * 0.65 + target * 0.35 if i > 0 else target
            raw_radii.append(base_r * ema_factor)

        total_len = cum_dist[-1]
        if use_calligraphy and total_len > 2.0:
            entry_len = min(total_len * 0.22, max(10.0, self.width * 2.2))
            exit_len = min(total_len * 0.36, max(18.0, self.width * 4.2))
            for i in range(n):
                d = cum_dist[i]
                if d < entry_len and entry_len > 0:
                    u = d / entry_len
                    raw_radii[i] *= 0.68 + 0.40 * math.sin(u * math.pi * 0.5)
                rem = total_len - d
                if rem < exit_len and exit_len > 0:
                    u = rem / exit_len
                    min_tip = 0.20 if self.finished else 0.42
                    raw_radii[i] *= min_tip + (1.0 - min_tip) * (u ** 0.78)

        # Gentle 2-pass geometric smoothing to remove micro-kinks before curve subdivision
        raw_coords = [p.to_qpointf() for p in pts]
        smooth_coords, smooth_radii = self._smooth_vertices(
            raw_coords, raw_radii, passes=1 if self.eraser else 2,
        )

        # Quadratic midpoint subdivision for silky anti-aliased curves
        samples = [(smooth_coords[0], smooth_radii[0])]
        m = len(smooth_coords)
        if m == 2:
            d01 = math.hypot(smooth_coords[1].x() - smooth_coords[0].x(),
                             smooth_coords[1].y() - smooth_coords[0].y())
            steps = max(2, min(14, int(d01 / 4.0)))
            for s in range(1, steps + 1):
                u = s / steps
                x = smooth_coords[0].x() + (smooth_coords[1].x() - smooth_coords[0].x()) * u
                y = smooth_coords[0].y() + (smooth_coords[1].y() - smooth_coords[0].y()) * u
                r = smooth_radii[0] + (smooth_radii[1] - smooth_radii[0]) * u
                samples.append((QPointF(x, y), r))
            return samples

        prev_mid = smooth_coords[0]
        prev_r = smooth_radii[0]
        for i in range(1, m - 1):
            ctrl = smooth_coords[i]
            ctrl_r = smooth_radii[i]
            nxt = smooth_coords[i + 1]
            nxt_r = smooth_radii[i + 1]
            mid = QPointF((ctrl.x() + nxt.x()) * 0.5, (ctrl.y() + nxt.y()) * 0.5)
            mid_r = (ctrl_r + nxt_r) * 0.5
            seg_est = (math.hypot(ctrl.x() - prev_mid.x(), ctrl.y() - prev_mid.y())
                       + math.hypot(mid.x() - ctrl.x(), mid.y() - ctrl.y()))
            steps = max(2, min(10, int(seg_est / 4.0)))
            for s in range(1, steps + 1):
                u = s / steps
                inv = 1.0 - u
                x = inv * inv * prev_mid.x() + 2.0 * inv * u * ctrl.x() + u * u * mid.x()
                y = inv * inv * prev_mid.y() + 2.0 * inv * u * ctrl.y() + u * u * mid.y()
                r = inv * inv * prev_r + 2.0 * inv * u * ctrl_r + u * u * mid_r
                samples.append((QPointF(x, y), r))
            prev_mid, prev_r = mid, mid_r

        last_pt = smooth_coords[-1]
        last_r = smooth_radii[-1]
        tail_d = math.hypot(last_pt.x() - prev_mid.x(), last_pt.y() - prev_mid.y())
        steps = max(1, min(8, int(tail_d / 4.0)))
        for s in range(1, steps + 1):
            u = s / steps
            x = prev_mid.x() + (last_pt.x() - prev_mid.x()) * u
            y = prev_mid.y() + (last_pt.y() - prev_mid.y()) * u
            r = prev_r + (last_r - prev_r) * u
            samples.append((QPointF(x, y), r))
        return samples

    def build_path(self):
        """Return smoothed center-line QPainterPath (used for eraser strokes & inspection)."""
        path = QPainterPath()
        count = len(self.points)
        if count == 0:
            return path
        coords = [p.to_qpointf() for p in self.points]
        if count >= 3:
            coords, _ = self._smooth_vertices(coords, [1.0] * count, passes=1 if self.eraser else 2)
        path.moveTo(coords[0])
        if count == 1:
            return path
        if count == 2:
            path.lineTo(coords[1])
            return path
        for idx in range(1, count - 1):
            curr = coords[idx]
            nxt = coords[idx + 1]
            mid = QPointF((curr.x() + nxt.x()) * 0.5, (curr.y() + nxt.y()) * 0.5)
            path.quadTo(curr, mid)
        path.lineTo(coords[-1])
        return path

    def build_ribbon_path(self):
        """Build a filled variable-width calligraphic ribbon (or chisel highlighter) path."""
        key = (len(self.points), self.finished, self.width, self.highlighter, self.calligraphy, self.eraser)
        if self._cached_path is not None and self._cached_key == key:
            return self._cached_path

        if self.eraser:
            path = self.build_path()
            self._cached_path = path
            self._cached_key = key
            return path

        samples = self._compute_samples()
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        if not samples:
            return path

        if self.highlighter:
            half_nib = max(6.0, float(self.width) * 1.15)
            angle = math.radians(-38.0)
            cx = math.cos(angle) * half_nib
            cy = math.sin(angle) * half_nib
            if len(samples) == 1:
                p0 = samples[0][0]
                thick = max(2.2, half_nib * 0.28)
                nx, ny = -math.sin(angle) * thick, math.cos(angle) * thick
                poly = QPolygonF([
                    QPointF(p0.x() - cx - nx, p0.y() - cy - ny),
                    QPointF(p0.x() + cx - nx, p0.y() + cy - ny),
                    QPointF(p0.x() + cx + nx, p0.y() + cy + ny),
                    QPointF(p0.x() - cx + nx, p0.y() - cy + ny),
                ])
                path.addPolygon(poly)
                path.closeSubpath()
            else:
                for i in range(len(samples) - 1):
                    p0 = samples[i][0]
                    p1 = samples[i + 1][0]
                    quad = QPolygonF([
                        QPointF(p0.x() - cx, p0.y() - cy),
                        QPointF(p0.x() + cx, p0.y() + cy),
                        QPointF(p1.x() + cx, p1.y() + cy),
                        QPointF(p1.x() - cx, p1.y() - cy),
                    ])
                    path.addPolygon(quad)
                    path.closeSubpath()
            self._cached_path = path
            self._cached_key = key
            return path

        if len(samples) == 1:
            p0, r0 = samples[0]
            path.addEllipse(p0, r0, r0)
            self._cached_path = path
            self._cached_key = key
            return path

        left_pts = []
        right_pts = []
        m = len(samples)
        last_nx, last_ny = 0.0, 1.0
        for i in range(m):
            p, r = samples[i]
            if i == 0:
                dx = samples[1][0].x() - p.x()
                dy = samples[1][0].y() - p.y()
            elif i == m - 1:
                dx = p.x() - samples[i - 1][0].x()
                dy = p.y() - samples[i - 1][0].y()
            else:
                dx = samples[i + 1][0].x() - samples[i - 1][0].x()
                dy = samples[i + 1][0].y() - samples[i - 1][0].y()
            length = math.hypot(dx, dy)
            if length > 1e-4:
                nx, ny = -dy / length, dx / length
                last_nx, last_ny = nx, ny
            else:
                nx, ny = last_nx, last_ny
            left_pts.append(QPointF(p.x() + nx * r, p.y() + ny * r))
            right_pts.append(QPointF(p.x() - nx * r, p.y() - ny * r))

        # Single continuous closed contour with seamless semicircular endcaps
        path.moveTo(left_pts[0])
        for i in range(1, m):
            path.lineTo(left_pts[i])

        p_end, r_end = samples[-1]
        if r_end > 0.35:
            a_start = math.atan2(left_pts[-1].y() - p_end.y(), left_pts[-1].x() - p_end.x())
            tx = p_end.x() - samples[-2][0].x()
            ty = p_end.y() - samples[-2][0].y()
            t_ang = math.atan2(ty, tx) if math.hypot(tx, ty) > 1e-4 else a_start - math.pi * 0.5
            diff = (t_ang - a_start + math.pi) % (2.0 * math.pi) - math.pi
            step_sign = 1.0 if diff >= 0 else -1.0
            cap_steps = 6
            for k in range(1, cap_steps):
                ang = a_start + step_sign * math.pi * (k / cap_steps)
                path.lineTo(QPointF(p_end.x() + math.cos(ang) * r_end,
                                    p_end.y() + math.sin(ang) * r_end))

        for i in range(m - 1, -1, -1):
            path.lineTo(right_pts[i])

        p_start, r_start = samples[0]
        if r_start > 0.35:
            a_start = math.atan2(right_pts[0].y() - p_start.y(), right_pts[0].x() - p_start.x())
            tx = p_start.x() - samples[1][0].x()
            ty = p_start.y() - samples[1][0].y()
            t_ang = math.atan2(ty, tx) if math.hypot(tx, ty) > 1e-4 else a_start - math.pi * 0.5
            diff = (t_ang - a_start + math.pi) % (2.0 * math.pi) - math.pi
            step_sign = 1.0 if diff >= 0 else -1.0
            cap_steps = 6
            for k in range(1, cap_steps):
                ang = a_start + step_sign * math.pi * (k / cap_steps)
                path.lineTo(QPointF(p_start.x() + math.cos(ang) * r_start,
                                    p_start.y() + math.sin(ang) * r_start))

        path.closeSubpath()

        self._cached_path = path
        self._cached_key = key
        return path

    def hits_point(self, pt, radius):
        if not self.points:
            return False
        effective = radius + (self.width * (1.3 if self.highlighter else 0.65))
        r_sq = effective * effective
        if len(self.points) == 1:
            dx = pt.x() - self.points[0].x
            dy = pt.y() - self.points[0].y
            return (dx * dx + dy * dy) <= r_sq
        xs = [p.x for p in self.points]
        ys = [p.y for p in self.points]
        if (pt.x() < min(xs) - effective or pt.x() > max(xs) + effective
                or pt.y() < min(ys) - effective or pt.y() > max(ys) + effective):
            return False
        for idx in range(len(self.points) - 1):
            a = self.points[idx].to_qpointf()
            b = self.points[idx + 1].to_qpointf()
            if _point_to_segment_distance_sq(pt, a, b) <= r_sq:
                return True
        return False


def paint_stroke_to_painter(painter, stroke):
    """Render a pen, highlighter, or partial-eraser stroke onto an active QPainter."""
    if not stroke.points:
        return
    if stroke.eraser:
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_Clear)
        if len(stroke.points) == 1:
            painter.setPen(Qt.NoPen)
            painter.setBrush(Qt.transparent)
            r = stroke.width * 0.5
            painter.drawEllipse(stroke.points[0].to_qpointf(), r, r)
        else:
            pen = QPen(Qt.transparent, stroke.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(stroke.build_path())
        painter.restore()
        return

    ribbon = stroke.build_ribbon_path()
    painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
    painter.setPen(Qt.NoPen)
    painter.setBrush(stroke.color)
    painter.drawPath(ribbon)


class AnnotationCanvas(QWidget):
    """Per-screen translucent overlay with offscreen ink compositing & partial erasing."""

    strokes_changed = Signal()

    def __init__(self, controller, screen):
        super().__init__(
            None,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.Tool | Qt.WindowDoesNotAcceptFocus,
        )
        self.controller = controller
        self._screen = screen
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.strokes = []
        self._active_strokes = {}
        self._undo_stack = []
        self._mouse_drawing = False
        self._eraser_pos = None
        self._interactive = False
        self._committed_layer = None
        self._committed_dirty = True
        self.setGeometry(screen.geometry())

    @property
    def has_strokes(self):
        return any(not s.eraser for s in self.strokes) or any(
            not s.eraser for s in self._active_strokes.values()
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._committed_layer = None
        self._committed_dirty = True

    def _ensure_committed_layer(self):
        dpr = max(1.0, float(self.devicePixelRatioF()))
        target_w = max(1, int(round(self.width() * dpr)))
        target_h = max(1, int(round(self.height() * dpr)))
        if (self._committed_layer is None
                or self._committed_layer.width() != target_w
                or self._committed_layer.height() != target_h):
            self._committed_layer = QPixmap(target_w, target_h)
            self._committed_layer.setDevicePixelRatio(dpr)
            self._committed_dirty = True
        if self._committed_dirty:
            self._committed_layer.fill(Qt.transparent)
            if self.strokes:
                p = QPainter(self._committed_layer)
                p.setRenderHint(QPainter.Antialiasing)
                for stroke in self.strokes:
                    paint_stroke_to_painter(p, stroke)
                p.end()
            self._committed_dirty = False
        return self._committed_layer

    def render_ink_image(self):
        """Return a QImage snapshot of current composited ink (useful for verification/export)."""
        layer = self._ensure_committed_layer()
        if not self._active_strokes:
            return layer.toImage()
        temp = QPixmap(layer)
        p = QPainter(temp)
        p.setRenderHint(QPainter.Antialiasing)
        for stroke in self._active_strokes.values():
            paint_stroke_to_painter(p, stroke)
        p.end()
        return temp.toImage()

    def sync_mode(self, mode):
        interactive = mode in ("pen", "highlighter", "eraser")
        self._interactive = interactive
        self._eraser_pos = None
        self.setGeometry(self._screen.geometry())
        if interactive:
            self.setWindowFlag(Qt.WindowTransparentForInput, False)
            self.setCursor(Qt.BlankCursor if mode == "eraser" else Qt.CrossCursor)
            self.show()
            _set_win32_click_through(self, False)
            self.raise_()
        else:
            self._finish_all_active()
            self.setCursor(Qt.ArrowCursor)
            if self.has_strokes:
                self.setWindowFlag(Qt.WindowTransparentForInput, True)
                self.show()
                _set_win32_click_through(self, True)
                self.raise_()
            else:
                self.hide()
        self.update()

    def _push_undo(self):
        snapshot = [stroke.clone() for stroke in self.strokes]
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)

    def can_undo(self):
        return bool(self._undo_stack)

    def undo(self):
        if not self._undo_stack:
            return False
        self._active_strokes.clear()
        self.strokes = self._undo_stack.pop()
        self._committed_dirty = True
        self.strokes_changed.emit()
        if not self._interactive and not self.has_strokes:
            self.hide()
        self.update()
        return True

    def clear(self):
        if not self.strokes and not self._active_strokes:
            return False
        self._push_undo()
        self._active_strokes.clear()
        self.strokes.clear()
        self._committed_dirty = True
        self.strokes_changed.emit()
        if not self._interactive:
            self.hide()
        self.update()
        return True

    def _make_stroke(self, pos, pressure=-1.0):
        mode = self.controller.mode
        if mode == "eraser":
            stroke = Stroke(
                color=QColor(0, 0, 0, 0),
                width=float(self.controller.eraser_size),
                highlighter=False,
                calligraphy=False,
                eraser=True,
                finished=False,
            )
            stroke.append_point(pos, time.monotonic(), pressure=-1.0)
            return stroke

        is_hl = mode == "highlighter"
        hex_color = (highlighter_tint_for(self.controller.pen_color)
                     if is_hl else self.controller.pen_color)
        color = QColor(hex_color)
        if is_hl:
            color.setAlpha(88)
        stroke = Stroke(
            color=color,
            width=float(self.controller.pen_width),
            highlighter=is_hl,
            calligraphy=(not is_hl and self.controller.calligraphy_enabled),
            eraser=False,
            finished=False,
        )
        stroke.append_point(pos, time.monotonic(), pressure=pressure)
        return stroke

    def _commit_stroke(self, stroke, end_pos=None):
        stroke.finish(end_pos=end_pos, t=time.monotonic())
        self.strokes.append(stroke)
        if self._committed_layer is not None and not self._committed_dirty:
            p = QPainter(self._committed_layer)
            p.setRenderHint(QPainter.Antialiasing)
            paint_stroke_to_painter(p, stroke)
            p.end()
        else:
            self._committed_dirty = True
        self.strokes_changed.emit()

    def _finish_all_active(self):
        for key in list(self._active_strokes.keys()):
            stroke = self._active_strokes.pop(key)
            if stroke.points:
                self._commit_stroke(stroke)
        self._mouse_drawing = False

    def wheelEvent(self, event):
        if self._interactive and self.controller.mode == "eraser" and event.angleDelta().y() != 0:
            step = 6.0 if event.angleDelta().y() > 0 else -6.0
            self.controller.set_eraser_size(max(12.0, min(120.0, self.controller.eraser_size + step)))
            self.update()
            event.accept()
            return
        super().wheelEvent(event)

    def event(self, ev):
        etype = ev.type()
        if etype in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            if not self._interactive or self.controller.touch_blocked:
                return False
            mode = self.controller.mode
            ev.accept()
            if etype == QEvent.TouchCancel:
                self._active_strokes.clear()
                self._eraser_pos = None
                self.update()
                return True
            now = time.monotonic()
            for tp in ev.points():
                tid = ("touch", tp.id())
                pos = tp.position()
                state = tp.state()
                raw_pressure = float(tp.pressure()) if hasattr(tp, "pressure") else -1.0
                pressure = raw_pressure if 0.02 < raw_pressure < 0.99 else -1.0
                if mode == "eraser":
                    self._eraser_pos = None if state == QEvent.TouchPoint.State.Released else pos
                if state == QEvent.TouchPoint.State.Pressed:
                    if not self._active_strokes:
                        self._push_undo()
                    self._active_strokes[tid] = self._make_stroke(pos, pressure=pressure)
                elif state == QEvent.TouchPoint.State.Updated:
                    stroke = self._active_strokes.get(tid)
                    if stroke is None:
                        self._push_undo()
                        self._active_strokes[tid] = self._make_stroke(pos, pressure=pressure)
                    else:
                        stroke.append_point(pos, now, pressure=pressure)
                elif state == QEvent.TouchPoint.State.Released:
                    stroke = self._active_strokes.pop(tid, None)
                    if stroke is not None:
                        self._commit_stroke(stroke, end_pos=pos)
            if etype == QEvent.TouchEnd:
                self._finish_all_active()
                self._eraser_pos = None
            self.update()
            return True
        return super().event(ev)

    def mousePressEvent(self, event):
        if not self._interactive:
            return
        if event.source() != Qt.MouseEventNotSynthesized:
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            pos = event.position()
            self._mouse_drawing = True
            if self.controller.mode == "eraser":
                self._eraser_pos = pos
            self._push_undo()
            self._active_strokes["mouse"] = self._make_stroke(pos)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._interactive:
            return
        if event.source() != Qt.MouseEventNotSynthesized:
            event.accept()
            return
        pos = event.position()
        if self.controller.mode == "eraser":
            self._eraser_pos = pos
        if self._mouse_drawing:
            stroke = self._active_strokes.get("mouse")
            if stroke is not None:
                stroke.append_point(pos, time.monotonic())
            self.update()
            event.accept()
            return
        if self.controller.mode == "eraser":
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if not self._interactive:
            return
        if event.source() != Qt.MouseEventNotSynthesized:
            event.accept()
            return
        if event.button() == Qt.LeftButton and self._mouse_drawing:
            self._mouse_drawing = False
            stroke = self._active_strokes.pop("mouse", None)
            if stroke is not None:
                self._commit_stroke(stroke, end_pos=event.position())
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._interactive:
            painter.fillRect(self.rect(), QColor(0, 0, 0, 1))

        layer = self._ensure_committed_layer()
        if self._active_strokes:
            # Composite live strokes (including partial eraser CompositionMode_Clear) over committed buffer
            live_buf = QPixmap(layer)
            lp = QPainter(live_buf)
            lp.setRenderHint(QPainter.Antialiasing)
            for stroke in self._active_strokes.values():
                paint_stroke_to_painter(lp, stroke)
            lp.end()
            painter.drawPixmap(0, 0, live_buf)
        else:
            painter.drawPixmap(0, 0, layer)

        if self._interactive and self.controller.mode == "eraser" and self._eraser_pos is not None:
            radius = self.controller.eraser_size * 0.5
            painter.setPen(QPen(QColor(248, 250, 252, 235), 1.8))
            painter.setBrush(QColor(255, 255, 255, 28))
            painter.drawEllipse(self._eraser_pos, radius, radius)
            painter.setPen(QPen(QColor(15, 23, 42, 160), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(self._eraser_pos, radius + 1.2, radius + 1.2)


class _BrushPreviewStrip(QWidget):
    """Live miniature calligraphic brushstroke or eraser-diameter preview."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = PEN_COLORS[0][0]
        self._width = PEN_WIDTHS[1][0]
        self._highlighter = False
        self._calligraphy = True
        self._eraser_mode = False
        self._eraser_size = ERASER_SIZES[1][0]
        self.setFixedHeight(48)

    def update_preview(self, color_hex, width_val, highlighter, calligraphy,
                       eraser_mode=False, eraser_size=34.0):
        self._color = color_hex
        self._width = float(width_val)
        self._highlighter = bool(highlighter)
        self._calligraphy = bool(calligraphy)
        self._eraser_mode = bool(eraser_mode)
        self._eraser_size = float(eraser_size)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        if self._eraser_mode:
            painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
            painter.setBrush(QColor("#0d1422"))
            painter.drawRoundedRect(rect, 9.0, 9.0)
            r = min(rect.height() * 0.40, max(6.0, self._eraser_size * 0.28))
            cx = rect.center().x() - 26.0
            cy = rect.center().y()
            painter.setPen(QPen(QColor("#f43f5e"), 1.6))
            painter.setBrush(QColor(244, 63, 94, 42))
            painter.drawEllipse(QPointF(cx, cy), r, r)
            painter.setPen(QColor("#cbd5e1"))
            painter.drawText(
                QRectF(cx + r + 12.0, rect.top(), rect.width() - (cx + r + 16.0), rect.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                f"直径 {int(round(self._eraser_size))} px",
            )
            return

        is_dark_ink = QColor(self._color).lightness() < 75
        bg = QColor("#e2e8f0") if is_dark_ink else QColor("#0d1422")
        border = QColor(148, 163, 184, 70) if is_dark_ink else QColor(255, 255, 255, 20)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 9.0, 9.0)

        hex_c = highlighter_tint_for(self._color) if self._highlighter else self._color
        color = QColor(hex_c)
        if self._highlighter:
            color.setAlpha(105)
        preview = Stroke(
            color=color,
            width=min(13.0, self._width),
            highlighter=self._highlighter,
            calligraphy=(not self._highlighter and self._calligraphy),
            finished=True,
        )
        w = self.width()
        h = self.height()
        t = 0.0
        steps = 28
        for i in range(steps + 1):
            u = i / steps
            x = 20.0 + (w - 40.0) * u
            y = h * 0.52 + math.sin(u * math.pi * 2.0 - 0.3) * (h * 0.22)
            dt = 0.018 if 0.35 < u < 0.65 else 0.038 if u < 0.82 else 0.012
            t += dt
            preview.points.append(StrokePoint(x, y, t, -1.0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(preview.color)
        painter.drawPath(preview.build_ribbon_path())


class _DockButton(QToolButton):
    """Touch-sized Obsidian Studio icon button for the floating pen dock."""

    def __init__(self, icon_name, tip, checkable=False, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._accent = QColor("#38bdf8")
        self._hovered = False
        self.setCheckable(checkable)
        self.setToolTip(tip)
        self.setFixedSize(44, 40)
        self.setCursor(Qt.PointingHandCursor)

    def set_accent(self, color):
        c = QColor(color)
        if c.lightness() < 65:
            c = QColor("#e2e8f0")
        self._accent = c
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        checked = self.isChecked()
        enabled = self.isEnabled()

        if checked:
            fill = QColor(self._accent)
            fill.setAlpha(46)
            border = QColor(self._accent)
            border.setAlpha(185)
            painter.setPen(QPen(border, 1.2))
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 10.0, 10.0)
        elif self._hovered and enabled:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 20))
            painter.drawRoundedRect(rect, 10.0, 10.0)

        fg = (self._accent.name() if checked
              else ("#e2ecf8" if self._hovered else "#a5b8d1") if enabled
              else "#4b5a72")
        icon = make_vector_icon(self._icon_name, fg, 18)
        pm = icon.pixmap(18, 18)
        painter.drawPixmap(int((self.width() - 18) / 2), int((self.height() - 18) / 2), pm)


class _SwatchButton(QToolButton):
    """Current ink color / thickness preview button (or eraser size indicator in eraser mode)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor(PEN_COLORS[0][0])
        self._thickness = PEN_WIDTHS[1][0]
        self._eraser_mode = False
        self._eraser_size = ERASER_SIZES[1][0]
        self._hovered = False
        self.setFixedSize(44, 38)
        self.setToolTip("颜色、粗细与橡皮大小设置")
        self.setCursor(Qt.PointingHandCursor)

    def update_style(self, color, thickness, eraser_mode=False, eraser_size=34.0):
        self._color = QColor(color)
        self._thickness = float(thickness)
        self._eraser_mode = bool(eraser_mode)
        self._eraser_size = float(eraser_size)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        if self._hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 18))
            painter.drawRoundedRect(rect, 10.0, 10.0)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        if self._eraser_mode:
            r = max(4.5, min(11.5, 3.0 + self._eraser_size * 0.10))
            painter.setPen(QPen(QColor("#f43f5e"), 1.6))
            painter.setBrush(QColor(244, 63, 94, 48))
            painter.drawEllipse(QPointF(cx, cy), r, r)
            return

        painter.setPen(QPen(QColor(255, 255, 255, 135), 1.4))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), 11.5, 11.5)

        dot_r = max(4.2, min(8.8, 2.8 + self._thickness * 0.42))
        painter.setPen(QPen(QColor(255, 255, 255, 70), 0.8))
        painter.setBrush(self._color)
        painter.drawEllipse(QPointF(cx, cy), dot_r, dot_r)


class _ColorChip(QToolButton):
    def __init__(self, color_hex, label, parent=None):
        super().__init__(parent)
        self.color_hex = color_hex
        self.setCheckable(True)
        self.setToolTip(label)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.isChecked():
            painter.setPen(QPen(QColor("#38bdf8"), 2.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), 14.5, 14.5)
        c = QColor(self.color_hex)
        rim = QColor(255, 255, 255, 145) if c.lightness() < 65 else QColor(255, 255, 255, 65)
        painter.setPen(QPen(rim, 1.1))
        painter.setBrush(c)
        painter.drawEllipse(QPointF(cx, cy), 10.5, 10.5)


class _WidthChip(QToolButton):
    def __init__(self, width_val, label, dot_radius=None, accent="#38bdf8", parent=None):
        super().__init__(parent)
        self.width_val = width_val
        self._dot_radius = dot_radius
        self._accent = QColor(accent)
        self.setCheckable(True)
        self.setToolTip(label)
        self.setFixedSize(38, 34)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        if self.isChecked():
            fill = QColor(self._accent)
            fill.setAlpha(46)
            border = QColor(self._accent)
            border.setAlpha(185)
            painter.setPen(QPen(border, 1.2))
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 8.0, 8.0)
        r = (self._dot_radius if self._dot_radius is not None
             else max(2.2, min(7.6, 1.2 + self.width_val * 0.44)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#f8fafc" if self.isChecked() else "#94a9c4"))
        painter.drawEllipse(rect.center(), r, r)


class PenStylePopover(QWidget):
    """Studio ink palette / width / calligraphy popover AND adjustable eraser-size popover."""

    color_picked = Signal(str)
    width_picked = Signal(float)
    eraser_size_picked = Signal(float)
    calligraphy_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.Tool | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 12, 13, 12)
        layout.setSpacing(10)

        self.preview_strip = _BrushPreviewStrip()
        layout.addWidget(self.preview_strip)

        # Pen / Highlighter controls container
        self._pen_group = QWidget(self)
        pen_layout = QVBoxLayout(self._pen_group)
        pen_layout.setContentsMargins(0, 0, 0, 0)
        pen_layout.setSpacing(9)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self.color_chips = []
        for idx, (hex_code, _hl_hex, name) in enumerate(PEN_COLORS):
            chip = _ColorChip(hex_code, name)
            chip.clicked.connect(lambda _=False, c=hex_code: self.color_picked.emit(c))
            self.color_chips.append(chip)
            grid.addWidget(chip, idx // 4, idx % 4, Qt.AlignCenter)
        pen_layout.addLayout(grid)

        widths_row = QHBoxLayout()
        widths_row.setSpacing(6)
        widths_row.addStretch()
        self.width_chips = []
        for width_val, name in PEN_WIDTHS:
            chip = _WidthChip(width_val, f"{name}笔触")
            chip.clicked.connect(lambda _=False, w=width_val: self.width_picked.emit(w))
            self.width_chips.append(chip)
            widths_row.addWidget(chip)
        widths_row.addStretch()
        pen_layout.addLayout(widths_row)

        taper_row = QHBoxLayout()
        taper_row.setSpacing(6)
        taper_lbl = QLabel("笔锋压感")
        taper_lbl.setStyleSheet("color: #94a9c4; font-size: 12px;")
        taper_row.addWidget(taper_lbl)
        taper_row.addStretch()
        self.calligraphy_btn = QPushButton("已开启")
        self.calligraphy_btn.setCheckable(True)
        self.calligraphy_btn.setChecked(True)
        self.calligraphy_btn.setCursor(Qt.PointingHandCursor)
        self.calligraphy_btn.setFixedHeight(26)
        self.calligraphy_btn.setStyleSheet("""
            QPushButton {
                background: #141e30; color: #8b9eb8; border: 1px solid #293a56;
                border-radius: 7px; padding: 2px 10px; font-size: 11px; font-weight: 600;
            }
            QPushButton:checked {
                background: rgba(56, 189, 248, 0.20); color: #7dd3fc;
                border: 1px solid rgba(56, 189, 248, 0.55);
            }
        """)
        self.calligraphy_btn.toggled.connect(self._on_calligraphy_toggled)
        taper_row.addWidget(self.calligraphy_btn)
        pen_layout.addLayout(taper_row)
        layout.addWidget(self._pen_group)

        # Eraser size controls container
        self._eraser_group = QWidget(self)
        er_layout = QVBoxLayout(self._eraser_group)
        er_layout.setContentsMargins(0, 0, 0, 0)
        er_layout.setSpacing(8)
        er_title = QLabel("部分橡皮擦大小（滚轮也可微调）")
        er_title.setStyleSheet("color: #94a9c4; font-size: 12px;")
        er_layout.addWidget(er_title)
        er_row = QHBoxLayout()
        er_row.setSpacing(8)
        er_row.addStretch()
        self.eraser_chips = []
        for idx, (sz, name) in enumerate(ERASER_SIZES):
            dot_r = 3.2 + idx * 2.5
            chip = _WidthChip(sz, f"{name}橡皮（{int(sz)}px）", dot_radius=dot_r, accent="#f43f5e")
            chip.clicked.connect(lambda _=False, s=sz: self.eraser_size_picked.emit(s))
            self.eraser_chips.append(chip)
            er_row.addWidget(chip)
        er_row.addStretch()
        er_layout.addLayout(er_row)
        self._eraser_group.setVisible(False)
        layout.addWidget(self._eraser_group)

    def _on_calligraphy_toggled(self, checked):
        self.calligraphy_btn.setText("已开启" if checked else "均匀线条")
        self.calligraphy_toggled.emit(checked)

    def sync(self, color_hex, width_val, highlighter=False, calligraphy=True,
             eraser_mode=False, eraser_size=34.0):
        self._pen_group.setVisible(not eraser_mode)
        self._eraser_group.setVisible(bool(eraser_mode))
        for chip in self.color_chips:
            chip.setChecked(chip.color_hex.lower() == color_hex.lower())
        for chip in self.width_chips:
            chip.setChecked(abs(chip.width_val - width_val) < 0.2)
        for chip in self.eraser_chips:
            chip.setChecked(abs(chip.width_val - eraser_size) < 4.0)
        self.calligraphy_btn.blockSignals(True)
        self.calligraphy_btn.setChecked(bool(calligraphy))
        self.calligraphy_btn.setText("已开启" if calligraphy else "均匀线条")
        self.calligraphy_btn.blockSignals(False)
        self.preview_strip.update_preview(
            color_hex, width_val, highlighter, calligraphy,
            eraser_mode=eraser_mode, eraser_size=eraser_size,
        )
        self.adjustSize()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(18, 26, 42, 246))
        grad.setColorAt(1.0, QColor(11, 17, 29, 250))
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 15.0, 15.0)


class _DragHandle(QWidget):
    """Subtle 6-dot tactile grip for dragging the floating pen dock."""

    def __init__(self, dock):
        super().__init__(dock)
        self.dock = dock
        self.setFixedHeight(18)
        self.setCursor(Qt.OpenHandCursor)
        self._origin = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(148, 163, 184, 125))
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        for dx in (-7.0, 0.0, 7.0):
            for dy in (-2.5, 2.5):
                painter.drawEllipse(QPointF(cx + dx, cy + dy), 1.4, 1.4)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._origin = event.globalPosition().toPoint() - self.dock.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        if self._origin is not None and event.buttons() & Qt.LeftButton:
            self.dock.move_clamped(event.globalPosition().toPoint() - self._origin)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._origin is not None:
            self._origin = None
            self.setCursor(Qt.OpenHandCursor)
            self.dock.position_changed.emit(self.dock.pos())
            event.accept()


class PenFloatingDock(QWidget):
    """Draggable Obsidian Studio floating pen capsule with collapse-to-orb support."""

    position_changed = Signal(QPoint)

    def __init__(self, controller):
        super().__init__(
            None,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.Tool | Qt.WindowDoesNotAcceptFocus,
        )
        self.controller = controller
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._collapsed = False
        self._orb_press_global = None
        self._orb_origin = None
        self._orb_dragged = False

        self.popover = PenStylePopover()
        self.popover.color_picked.connect(self._on_color_picked)
        self.popover.width_picked.connect(self._on_width_picked)
        self.popover.eraser_size_picked.connect(self.controller.set_eraser_size)
        self.popover.calligraphy_toggled.connect(self.controller.set_calligraphy)

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(7, 8, 7, 8)
        self._root_layout.setSpacing(4)

        self._expanded_box = QWidget(self)
        exp = QVBoxLayout(self._expanded_box)
        exp.setContentsMargins(0, 0, 0, 0)
        exp.setSpacing(4)

        exp.addWidget(_DragHandle(self))

        self.cursor_btn = _DockButton("cursor", "鼠标操作（穿透桌面）", checkable=True)
        self.pen_btn = _DockButton("pen", "笔锋画笔批注（再次点击调样式）", checkable=True)
        self.hl_btn = _DockButton("highlighter", "斜角荧光笔高亮（再次点击调样式）", checkable=True)
        self.eraser_btn = _DockButton("eraser", "部分橡皮擦（再次点击调大小）", checkable=True)
        self.swatch_btn = _SwatchButton()
        self.undo_btn = _DockButton("undo", "撤销上一步")
        self.clear_btn = _DockButton("trash", "清空全部批注")
        self.collapse_btn = _DockButton("collapse", "收起悬浮窗")

        self.cursor_btn.clicked.connect(self._on_cursor_clicked)
        self.pen_btn.clicked.connect(lambda: self._on_tool_clicked("pen"))
        self.hl_btn.clicked.connect(lambda: self._on_tool_clicked("highlighter"))
        self.eraser_btn.clicked.connect(lambda: self._on_tool_clicked("eraser"))
        self.swatch_btn.clicked.connect(self._toggle_popover)
        self.undo_btn.clicked.connect(self.controller.undo)
        self.clear_btn.clicked.connect(self.controller.clear)
        self.collapse_btn.clicked.connect(lambda: self.set_collapsed(True))

        for btn in (self.cursor_btn, self.pen_btn, self.hl_btn, self.eraser_btn):
            exp.addWidget(btn, 0, Qt.AlignHCenter)
        exp.addSpacing(3)
        exp.addWidget(self.swatch_btn, 0, Qt.AlignHCenter)
        exp.addSpacing(3)
        for btn in (self.undo_btn, self.clear_btn, self.collapse_btn):
            exp.addWidget(btn, 0, Qt.AlignHCenter)

        self._root_layout.addWidget(self._expanded_box)
        self.set_collapsed(False)
        self.sync_state()

    def _on_cursor_clicked(self):
        self.popover.hide()
        self.controller.set_mode("cursor")

    def _on_tool_clicked(self, target_mode):
        already_active = (self.controller.mode == target_mode)
        self.controller.set_mode(target_mode)
        if already_active:
            self._toggle_popover()
        elif self.popover.isVisible():
            self._position_popover()

    def set_collapsed(self, collapsed):
        self._collapsed = bool(collapsed)
        self.popover.hide()
        self._expanded_box.setVisible(not self._collapsed)
        if self._collapsed:
            self.setFixedSize(54, 54)
            self.setToolTip("点击展开大屏画笔工具栏（可拖动）")
        else:
            self.setFixedSize(58, 396)
            self.setToolTip("")
        self.move_clamped(self.pos())
        self.update()

    def is_collapsed(self):
        return self._collapsed

    def sync_state(self):
        mode = self.controller.mode
        color = self.controller.pen_color
        width = self.controller.pen_width
        is_eraser = (mode == "eraser")
        self.cursor_btn.setChecked(mode == "cursor")
        self.pen_btn.setChecked(mode == "pen")
        self.pen_btn.set_accent(color)
        self.hl_btn.setChecked(mode == "highlighter")
        self.hl_btn.set_accent(highlighter_tint_for(color))
        self.eraser_btn.setChecked(is_eraser)
        self.eraser_btn.set_accent("#f43f5e")
        self.swatch_btn.update_style(
            color, width,
            eraser_mode=is_eraser,
            eraser_size=self.controller.eraser_size,
        )
        self.popover.sync(
            color, width,
            highlighter=(mode == "highlighter"),
            calligraphy=self.controller.calligraphy_enabled,
            eraser_mode=is_eraser,
            eraser_size=self.controller.eraser_size,
        )
        self.undo_btn.setEnabled(self.controller.can_undo())
        self.clear_btn.setEnabled(self.controller.has_strokes())
        self.update()

    def _position_popover(self):
        self.popover.adjustSize()
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        pop_w, pop_h = self.popover.width(), self.popover.height()
        x = self.x() - pop_w - 10
        if x < avail.left() + 8:
            x = self.x() + self.width() + 10
        y = max(avail.top() + 8, min(avail.bottom() - pop_h - 8,
                                     self.y() + self.swatch_btn.y() - pop_h // 2 + 20))
        self.popover.move(x, y)

    def _toggle_popover(self):
        if self.popover.isVisible():
            self.popover.hide()
            return
        self._position_popover()
        self.popover.show()
        self.popover.raise_()

    def _on_color_picked(self, hex_code):
        self.controller.set_color(hex_code)
        if self.controller.mode not in ("pen", "highlighter"):
            self.controller.set_mode("pen")

    def _on_width_picked(self, width_val):
        self.controller.set_width(width_val)

    def move_clamped(self, pos):
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        if screen is None:
            self.move(pos)
            return
        avail = screen.availableGeometry()
        x = max(avail.left() + 6, min(avail.right() - self.width() - 6, pos.x()))
        y = max(avail.top() + 6, min(avail.bottom() - self.height() - 6, pos.y()))
        self.move(x, y)
        if self.popover.isVisible():
            self.popover.hide()

    def mousePressEvent(self, event):
        if self._collapsed and event.button() == Qt.LeftButton:
            self._orb_press_global = event.globalPosition().toPoint()
            self._orb_origin = self.pos()
            self._orb_dragged = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._collapsed and self._orb_press_global is not None and event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._orb_press_global
            if abs(delta.x()) + abs(delta.y()) > 7:
                self._orb_dragged = True
                self.move_clamped(self._orb_origin + delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._collapsed and self._orb_press_global is not None:
            dragged = self._orb_dragged
            self._orb_press_global = None
            self._orb_origin = None
            self._orb_dragged = False
            if dragged:
                self.position_changed.emit(self.pos())
            else:
                self.set_collapsed(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        if self._collapsed:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(22, 33, 54, 240))
            grad.setColorAt(1.0, QColor(11, 17, 29, 245))
            active_mode = self.controller.mode != "cursor"
            rim = QColor("#f43f5e" if self.controller.mode == "eraser"
                         else self.controller.pen_color if active_mode else "#38bdf8")
            if rim.lightness() < 65:
                rim = QColor("#cbd5e1")
            rim.setAlpha(200 if active_mode else 120)
            painter.setPen(QPen(rim, 1.5))
            painter.setBrush(grad)
            painter.drawRoundedRect(rect, 17.0, 17.0)

            glow = QRadialGradient(rect.center(), rect.width() * 0.45)
            glow.setColorAt(0.0, QColor(56, 189, 248, 45))
            glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(glow)
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 15.0, 15.0)

            pm = make_vector_icon("pen", "#e2ecf8", 22).pixmap(22, 22)
            painter.drawPixmap(int((self.width() - 22) / 2), int((self.height() - 22) / 2), pm)

            dot_c = QColor("#f43f5e" if self.controller.mode == "eraser"
                           else self.controller.pen_color if active_mode else "#64748b")
            painter.setPen(QPen(QColor(255, 255, 255, 110), 0.9))
            painter.setBrush(dot_c)
            painter.drawEllipse(QPointF(self.width() - 12.0, self.height() - 12.0), 3.8, 3.8)
            return

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(17, 25, 41, 244))
        grad.setColorAt(1.0, QColor(11, 17, 29, 248))
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 18.0, 18.0)


class AnnotationController(QObject):
    """Coordinates multi-screen annotation canvases and the floating pen dock."""

    dock_enabled_changed = Signal(bool)
    dock_position_changed = Signal(list)
    mode_changed = Signal(str)

    def __init__(self, app=None, parent=None):
        super().__init__(parent)
        self.app = app or QApplication.instance()
        self.mode = "cursor"
        self.pen_color = PEN_COLORS[0][0]
        self.pen_width = PEN_WIDTHS[1][0]
        self.eraser_size = ERASER_SIZES[1][0]
        self.calligraphy_enabled = True
        self.touch_blocked = False
        self._dock_enabled = False
        self._saved_pos = None
        self.canvases = []
        self.dock = None
        if self.app is not None:
            self.app.screenAdded.connect(self._rebuild_canvases)
            self.app.screenRemoved.connect(self._rebuild_canvases)

    @property
    def dock_enabled(self):
        return self._dock_enabled

    def set_saved_position(self, pos):
        if isinstance(pos, (list, tuple)) and len(pos) == 2:
            try:
                self._saved_pos = QPoint(int(pos[0]), int(pos[1]))
            except (TypeError, ValueError):
                self._saved_pos = None

    def set_touch_blocked(self, blocked):
        self.touch_blocked = bool(blocked)

    def _ensure_ui(self):
        if not self.canvases and self.app is not None:
            for screen in self.app.screens():
                canvas = AnnotationCanvas(self, screen)
                canvas.strokes_changed.connect(self._on_strokes_changed)
                self.canvases.append(canvas)
        if self.dock is None:
            self.dock = PenFloatingDock(self)
            self.dock.position_changed.connect(self._on_dock_moved)
            self._place_dock_initial()

    def _place_dock_initial(self):
        if self.dock is None:
            return
        if self._saved_pos is not None:
            self.dock.move_clamped(self._saved_pos)
            return
        screen = self.app.primaryScreen() if self.app else None
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.right() - self.dock.width() - 16
            y = avail.top() + max(24, (avail.height() - self.dock.height()) // 2)
            self.dock.move_clamped(QPoint(x, y))

    def _on_dock_moved(self, pos):
        self._saved_pos = QPoint(pos)
        self.dock_position_changed.emit([pos.x(), pos.y()])

    def _on_strokes_changed(self):
        if self.dock is not None:
            self.dock.sync_state()

    def _rebuild_canvases(self, *_):
        if not self._dock_enabled:
            return
        for canvas in self.canvases:
            canvas.hide()
            canvas.deleteLater()
        self.canvases = []
        self._ensure_ui()
        self._sync_all()

    def set_dock_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self._dock_enabled and (not enabled or self.dock is not None):
            return
        self._dock_enabled = enabled
        if enabled:
            self._ensure_ui()
            self._sync_all()
            self.dock.show()
            self.dock.raise_()
        else:
            self.mode = "cursor"
            if self.dock is not None:
                self.dock.popover.hide()
                self.dock.hide()
            for canvas in self.canvases:
                canvas.hide()
        self.dock_enabled_changed.emit(enabled)

    def set_mode(self, mode):
        if mode not in ("cursor", "pen", "highlighter", "eraser"):
            return
        self.mode = mode
        self._sync_all()
        self.mode_changed.emit(mode)

    def set_color(self, hex_code):
        self.pen_color = hex_code
        if self.dock is not None:
            self.dock.sync_state()

    def set_width(self, width_val):
        self.pen_width = float(width_val)
        if self.dock is not None:
            self.dock.sync_state()

    def set_eraser_size(self, size_val):
        self.eraser_size = max(12.0, min(120.0, float(size_val)))
        if self.dock is not None:
            self.dock.sync_state()
        for canvas in self.canvases:
            canvas.update()

    def set_calligraphy(self, enabled):
        self.calligraphy_enabled = bool(enabled)
        if self.dock is not None:
            self.dock.sync_state()

    def has_strokes(self):
        return any(canvas.has_strokes for canvas in self.canvases)

    def can_undo(self):
        return any(canvas.can_undo() for canvas in self.canvases)

    def undo(self):
        changed = False
        for canvas in reversed(self.canvases):
            if canvas.undo():
                changed = True
                break
        if self.dock is not None:
            self.dock.sync_state()
        return changed

    def clear(self):
        changed = False
        for canvas in self.canvases:
            if canvas.clear():
                changed = True
        if self.dock is not None:
            self.dock.sync_state()
        return changed

    def _sync_all(self):
        for canvas in self.canvases:
            canvas.sync_mode(self.mode)
        if self.dock is not None:
            self.dock.sync_state()
            if self._dock_enabled:
                self.dock.raise_()
                if self.dock.popover.isVisible():
                    self.dock.popover.raise_()

    def close(self):
        self._dock_enabled = False
        if self.dock is not None:
            self.dock.popover.hide()
            self.dock.popover.deleteLater()
            self.dock.hide()
            self.dock.deleteLater()
            self.dock = None
        for canvas in self.canvases:
            canvas.hide()
            canvas.deleteLater()
        self.canvases = []
