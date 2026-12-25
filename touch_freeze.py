# -*- coding: utf-8 -*-
"""Dual mouse button 1-second long-press gesture and touch-only screen freeze shield."""

import ctypes
from ctypes import wintypes
import os
import sys
import threading
import time
import uuid

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QWidget

from ui_widgets import StatusDot, make_vector_icon


WH_MOUSE_LL = 14
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MOUSEHWHEEL = 0x020E
WM_INPUT = 0x00FF
WM_TOUCH = 0x0240
WM_POINTERDOWN = 0x0246
WM_POINTERUPDATE = 0x0245
WM_POINTERUP = 0x0247
WM_POINTERENTER = 0x0249
WM_POINTERLEAVE = 0x024A
WM_DISPLAYCHANGE = 0x007E

MI_WP_SIGNATURE = 0xFF515700
SIGNATURE_MASK = 0xFFFFFF00

GWL_EXSTYLE = -20
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 0x00000002
HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
RIDEV_INPUTSINK = 0x00000100
HID_USAGE_PAGE_DIGITIZER = 0x0D
HID_USAGE_TOUCH_SCREEN = 0x04

HOLD_DURATION_SECONDS = 1.0
MOUSE_PASSTHROUGH_GRACE_SECONDS = 0.08


def is_touch_extra_info(extra_info):
    """Return True if a Windows mouse message was synthesized from touch or pen input."""
    return (int(extra_info or 0) & SIGNATURE_MASK) == MI_WP_SIGNATURE


class DualButtonHoldDetector:
    """Detect simultaneous physical left + right mouse button hold for 1 second."""

    def __init__(self, hold_seconds=HOLD_DURATION_SECONDS):
        self.hold_seconds = float(hold_seconds)
        self.left_down = False
        self.right_down = False
        self.both_since = None
        self.latched = False

    def reset(self):
        self.left_down = False
        self.right_down = False
        self.both_since = None
        self.latched = False

    def on_button(self, button, down, is_touch=False, now=None):
        if is_touch:
            return
        now = time.monotonic() if now is None else float(now)
        if button == "left":
            self.left_down = bool(down)
        elif button == "right":
            self.right_down = bool(down)
        if self.left_down and self.right_down:
            if self.both_since is None:
                self.both_since = now
        else:
            self.both_since = None
            self.latched = False

    def poll(self, now=None):
        """Return (triggered: bool, progress: float in [0.0, 1.0])."""
        if self.both_since is None or not (self.left_down and self.right_down):
            return False, 0.0
        now = time.monotonic() if now is None else float(now)
        elapsed = max(0.0, now - self.both_since)
        progress = min(1.0, elapsed / self.hold_seconds) if self.hold_seconds > 0 else 1.0
        if elapsed >= self.hold_seconds and not self.latched:
            self.latched = True
            return True, 1.0
        return False, progress


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", _POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class TouchFreezeNativeEngine:
    """Win32 WH_MOUSE_LL + topmost touch-shield window allowing mouse while blocking touch."""

    def __init__(self, on_toggle):
        self._on_toggle = on_toggle
        self._lock = threading.Lock()
        self._frozen = False
        self._hotkey_enabled = True
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = None
        self._detector = DualButtonHoldDetector()
        self._physical_buttons_held = 0
        self._mouse_passthrough_until = 0.0
        self._shield_transparent = False
        self._shield_hwnd = None

    @property
    def frozen(self):
        with self._lock:
            return self._frozen

    def set_frozen(self, frozen):
        with self._lock:
            self._frozen = bool(frozen)

    def set_hotkey_enabled(self, enabled):
        with self._lock:
            self._hotkey_enabled = bool(enabled)
            if not enabled:
                self._detector.reset()

    def start(self):
        if sys.platform != "win32" or self._thread is not None:
            return False
        self._stop.clear()
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="TouchFreezeEngine", daemon=True)
        self._thread.start()
        return self._ready.wait(timeout=3.0)

    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def _run(self):
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        is_64 = ctypes.sizeof(ctypes.c_void_p) == 8

        get_long = user32.GetWindowLongPtrW if is_64 else user32.GetWindowLongW
        set_long = user32.SetWindowLongPtrW if is_64 else user32.SetWindowLongW
        get_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t

        user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
        user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
        user32.MoveWindow.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        user32.PeekMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = ctypes.c_ssize_t
        user32.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, wintypes.DWORD]
        user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD
        user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(_RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
        user32.RegisterRawInputDevices.restype = wintypes.BOOL

        hook_proc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hook_proc_t, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HANDLE
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t

        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        wndproc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT), ("lpfnWndProc", wndproc_t),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
            ]

        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASS)]
        user32.RegisterClassW.restype = wintypes.WORD
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HANDLE, wintypes.HINSTANCE, ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND

        def virtual_rect():
            return (
                user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
                user32.GetSystemMetrics(78), user32.GetSystemMetrics(79),
            )

        def set_shield_transparent(transparent):
            hwnd = self._shield_hwnd
            if not hwnd or self._shield_transparent == transparent:
                return
            style = get_long(hwnd, GWL_EXSTYLE)
            if transparent:
                style |= WS_EX_TRANSPARENT
            else:
                style &= ~WS_EX_TRANSPARENT
            set_long(hwnd, GWL_EXSTYLE, style)
            self._shield_transparent = transparent

        def on_wndproc(hwnd, msg, wparam, lparam):
            if msg in (WM_TOUCH, WM_POINTERDOWN, WM_POINTERUPDATE, WM_POINTERUP, WM_POINTERENTER, WM_POINTERLEAVE):
                return 0
            if msg == WM_INPUT:
                # Any touch screen HID frame immediately makes the shield solid so touch is swallowed.
                if self.frozen:
                    set_shield_transparent(False)
                return 0
            if msg == WM_DISPLAYCHANGE:
                vx, vy, vw, vh = virtual_rect()
                user32.MoveWindow(hwnd, vx, vy, vw, vh, False)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        def on_mouse_ll(n_code, wparam, lparam):
            if n_code >= 0 and lparam:
                info = ctypes.cast(lparam, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                touch_msg = is_touch_extra_info(info.dwExtraInfo)
                now = time.monotonic()

                with self._lock:
                    frozen = self._frozen
                    hotkey_on = self._hotkey_enabled
                    if not touch_msg:
                        if wparam == WM_LBUTTONDOWN:
                            self._physical_buttons_held |= 1
                            if hotkey_on:
                                self._detector.on_button("left", True, False, now)
                        elif wparam == WM_LBUTTONUP:
                            self._physical_buttons_held &= ~1
                            if hotkey_on:
                                self._detector.on_button("left", False, False, now)
                        elif wparam == WM_RBUTTONDOWN:
                            self._physical_buttons_held |= 2
                            if hotkey_on:
                                self._detector.on_button("right", True, False, now)
                        elif wparam == WM_RBUTTONUP:
                            self._physical_buttons_held &= ~2
                            if hotkey_on:
                                self._detector.on_button("right", False, False, now)
                        elif wparam == WM_MBUTTONDOWN:
                            self._physical_buttons_held |= 4
                        elif wparam == WM_MBUTTONUP:
                            self._physical_buttons_held &= ~4
                        elif wparam == WM_XBUTTONDOWN:
                            self._physical_buttons_held |= 8
                        elif wparam == WM_XBUTTONUP:
                            self._physical_buttons_held &= ~8

                if frozen:
                    if touch_msg:
                        set_shield_transparent(False)
                        return 1  # Swallow all touch-synthesized mouse events globally.
                    # Real physical mouse: immediately allow passthrough for this event.
                    self._mouse_passthrough_until = now + MOUSE_PASSTHROUGH_GRACE_SECONDS
                    set_shield_transparent(True)
            return user32.CallNextHookEx(None, n_code, wparam, lparam)

        instance = kernel32.GetModuleHandleW(None)
        class_name = "BigScreenTouchShield_" + uuid.uuid4().hex
        wnd_cb = wndproc_t(on_wndproc)
        hook_cb = hook_proc_t(on_mouse_ll)
        registered = False
        hook = None
        hwnd = None
        last_visible = False

        try:
            wc = WNDCLASS()
            wc.lpfnWndProc = wnd_cb
            wc.hInstance = instance
            wc.lpszClassName = class_name
            if user32.RegisterClassW(ctypes.byref(wc)):
                registered = True
                vx, vy, vw, vh = virtual_rect()
                ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
                hwnd = user32.CreateWindowExW(
                    ex_style, class_name, "TouchFreezeShield", WS_POPUP,
                    vx, vy, vw, vh, None, None, instance, None,
                )
                if hwnd:
                    self._shield_hwnd = hwnd
                    user32.SetLayeredWindowAttributes(hwnd, 0, 1, LWA_ALPHA)
                    rid = _RAWINPUTDEVICE(
                        HID_USAGE_PAGE_DIGITIZER, HID_USAGE_TOUCH_SCREEN,
                        RIDEV_INPUTSINK, hwnd,
                    )
                    user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid))

            hook = user32.SetWindowsHookExW(WH_MOUSE_LL, hook_cb, None, 0)
            self._ready.set()

            msg = wintypes.MSG()
            while not self._stop.is_set():
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))

                now = time.monotonic()
                triggered = False
                with self._lock:
                    if self._hotkey_enabled:
                        triggered, _ = self._detector.poll(now)
                    frozen = self._frozen
                    held = self._physical_buttons_held

                if triggered:
                    new_state = not frozen
                    with self._lock:
                        self._frozen = new_state
                        frozen = new_state
                    self._on_toggle(new_state)

                if hwnd:
                    if frozen != last_visible:
                        if frozen:
                            vx, vy, vw, vh = virtual_rect()
                            set_shield_transparent(False)
                            user32.SetWindowPos(
                                hwnd, HWND_TOPMOST, vx, vy, vw, vh,
                                SWP_NOACTIVATE | SWP_SHOWWINDOW,
                            )
                        else:
                            user32.ShowWindow(hwnd, 0)
                        last_visible = frozen
                    elif frozen:
                        if self._shield_transparent and held == 0 and now >= self._mouse_passthrough_until:
                            set_shield_transparent(False)
                            user32.SetWindowPos(
                                hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                            )

                user32.MsgWaitForMultipleObjects(0, None, False, 15, 0x04FF)
        finally:
            if hook:
                user32.UnhookWindowsHookEx(hook)
            if hwnd:
                user32.DestroyWindow(hwnd)
                self._shield_hwnd = None
            if registered:
                user32.UnregisterClassW(class_name, instance)
            self._ready.set()


class TouchFreezeBanner(QWidget):
    """Non-intrusive, click-through top-center pill showing touch-freeze status."""

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._frozen_style = True
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 7, 16, 7)
        layout.setSpacing(8)

        self.dot = StatusDot("#f59e0b")
        layout.addWidget(self.dot, 0, Qt.AlignVCenter)

        self.icon_label = QLabel()
        self.icon_label.setPixmap(make_vector_icon("lock", "#fde68a", 14).pixmap(14, 14))
        layout.addWidget(self.icon_label, 0, Qt.AlignVCenter)

        self.text_label = QLabel("触控已冻结 · 仅允许鼠标操作（同时长按左右键 1 秒解除）")
        self.text_label.setStyleSheet("color: #f8fafc; font-size: 12px; font-weight: 600;")
        layout.addWidget(self.text_label, 0, Qt.AlignVCenter)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_status(self, frozen):
        self._hide_timer.stop()
        self._frozen_style = bool(frozen)
        if frozen:
            self.dot.set_color("#f59e0b")
            self.icon_label.setPixmap(make_vector_icon("lock", "#fde68a", 14).pixmap(14, 14))
            self.text_label.setText("触控已冻结 · 仅允许鼠标操作（同时长按左右键 1 秒解除）")
        else:
            self.dot.set_color("#34d399")
            self.icon_label.setPixmap(make_vector_icon("check", "#6ee7b7", 14).pixmap(14, 14))
            self.text_label.setText("已解除触控冻结 · 恢复触摸屏操作")
            self._hide_timer.start(1800)
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.left() + (avail.width() - self.width()) // 2
            y = avail.top() + 14
            self.move(x, y)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(17, 25, 41, 232))
        grad.setColorAt(1.0, QColor(11, 17, 29, 238))
        border = QColor(245, 158, 11, 165) if self._frozen_style else QColor(52, 211, 153, 155)
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)


class TouchFreezeController(QObject):
    """Qt coordinator for global touch freeze state, native hook, and HUD banner."""

    frozen_changed = Signal(bool)
    _native_toggled = Signal(bool)

    def __init__(self, parent=None, enable_native=None):
        super().__init__(parent)
        self._frozen = False
        self._hotkey_enabled = True
        self._banner = None
        if enable_native is None:
            enable_native = (
                sys.platform == "win32"
                and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
            )
        self._engine = TouchFreezeNativeEngine(self._native_toggled.emit) if enable_native else None
        self._native_toggled.connect(self._apply_frozen_ui)

    @property
    def frozen(self):
        return self._frozen

    @property
    def hotkey_enabled(self):
        return self._hotkey_enabled

    def start(self):
        if self._engine is not None:
            self._engine.set_hotkey_enabled(self._hotkey_enabled)
            self._engine.start()

    def set_hotkey_enabled(self, enabled):
        self._hotkey_enabled = bool(enabled)
        if self._engine is not None:
            self._engine.set_hotkey_enabled(self._hotkey_enabled)

    def set_frozen(self, frozen, show_banner=True):
        frozen = bool(frozen)
        if frozen == self._frozen:
            return
        if self._engine is not None:
            self._engine.set_frozen(frozen)
        self._apply_frozen_ui(frozen, show_banner=show_banner)

    def toggle(self):
        self.set_frozen(not self._frozen)

    def _apply_frozen_ui(self, frozen, show_banner=True):
        self._frozen = bool(frozen)
        if show_banner and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            if self._banner is None:
                self._banner = TouchFreezeBanner()
            self._banner.show_status(self._frozen)
        self.frozen_changed.emit(self._frozen)

    def close(self):
        if self._engine is not None:
            self._engine.set_frozen(False)
            self._engine.stop()
        if self._banner is not None:
            self._banner.hide()
            self._banner.deleteLater()
            self._banner = None
        self._frozen = False
