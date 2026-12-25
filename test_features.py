# -*- coding: utf-8 -*-
"""Comprehensive tests for time input fix, forced IME lock, annotation pen, and touch freeze."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import main
from annotation_pen import (
    AnnotationController, PEN_COLORS, Stroke, StrokePoint, highlighter_tint_for,
)
from ime_guard import (
    InputMethodGuard, InputMethodProfile, TF_PROFILETYPE_INPUTPROCESSOR,
    TF_PROFILETYPE_KEYBOARDLAYOUT, make_profile_id, parse_profile_id,
)
from settings import Settings
from touch_freeze import DualButtonHoldDetector, TouchFreezeBanner, is_touch_extra_info


class FakeImeBackend:
    def __init__(self, profiles=None, fg_lang=0x0804):
        self.profiles = list(profiles or [
            InputMethodProfile(
                profile_id=make_profile_id(
                    TF_PROFILETYPE_INPUTPROCESSOR, 0x0804,
                    "81d4e9c9-1d3b-41bc-9e6c-4b40bf79e35e",
                    "fa550b04-5ad7-411f-a5ac-ca038ec515d7",
                ),
                display_name="微软拼音 · 简体中文(中国大陆)",
                profile_type=TF_PROFILETYPE_INPUTPROCESSOR,
                langid=0x0804,
                clsid="81d4e9c9-1d3b-41bc-9e6c-4b40bf79e35e",
                guid_profile="fa550b04-5ad7-411f-a5ac-ca038ec515d7",
                active=True,
            ),
            InputMethodProfile(
                profile_id=make_profile_id(TF_PROFILETYPE_KEYBOARDLAYOUT, 0x0409, hkl=0x04090409),
                display_name="英语(美国) · US",
                profile_type=TF_PROFILETYPE_KEYBOARDLAYOUT,
                langid=0x0409,
                hkl=0x04090409,
                active=False,
            ),
        ])
        self.fg_lang = fg_lang
        self.activations = []

    def list_profiles(self):
        return list(self.profiles)

    def foreground_langid(self):
        return self.fg_lang

    def activate_profile(self, profile, set_default=True):
        self.activations.append((profile.profile_id, set_default))
        self.fg_lang = profile.langid & 0xFFFF
        updated = []
        for item in self.profiles:
            updated.append(InputMethodProfile(
                profile_id=item.profile_id,
                display_name=item.display_name,
                profile_type=item.profile_type,
                langid=item.langid,
                clsid=item.clsid,
                guid_profile=item.guid_profile,
                hkl=item.hkl,
                active=(item.profile_id == profile.profile_id),
            ))
        self.profiles = updated
        return True


class TimeInputFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "--selftest"])
        cls.app.setStyleSheet(main.QSS)

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        settings = Settings(path=os.path.join(self.tempdir.name, "settings.json"))
        self.window = main.MainWindow(
            settings=settings, selftest=True,
            ime_guard=InputMethodGuard(FakeImeBackend()),
        )
        self.window._add_default_rule()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window._quitting = True
        self.window.close()
        self.tempdir.cleanup()

    def test_direct_four_digit_and_right_arrow_time_entry(self):
        row = self.window.schedule_rows[0]
        te = row.time_edit
        self.assertFalse(te.testAttribute(Qt.WA_InputMethodEnabled))
        te.setFocus()
        self.app.processEvents()

        # Type 1845 directly
        QTest.keyClicks(te, "1845")
        self.assertEqual(row.to_rule()["time"], "18:45")

        # Left to hour, type 09, Right to minute, type 30 (previously dropped!)
        QTest.keyClick(te, Qt.Key_Left)
        QTest.keyClicks(te, "09")
        QTest.keyClick(te, Qt.Key_Right)
        QTest.keyClicks(te, "30")
        self.assertEqual(row.to_rule()["time"], "09:30")

    def test_short_hour_colon_and_fullwidth_digits(self):
        row = self.window.schedule_rows[0]
        te = row.time_edit
        te.setFocus()
        self.app.processEvents()

        # Typing 8:05 auto-advances on hour >= 3
        QTest.keyClicks(te, "8:05")
        self.assertEqual(row.to_rule()["time"], "08:05")

        # Full-width Chinese IME characters: ２１：４５
        QTest.keyClick(te, Qt.Key_Left)
        for ch in "２１：４５":
            ev = QKeyEvent(QKeyEvent.Type.KeyPress, 0, Qt.NoModifier, ch)
            QApplication.sendEvent(te, ev)
        self.assertEqual(row.to_rule()["time"], "21:45")

        # Saved cleanly to settings.json
        reloaded = Settings(path=self.window.settings.path)
        self.assertEqual(reloaded.schedule[0]["time"], "21:45")

    def test_click_left_or_right_half_selects_expected_section(self):
        row = self.window.schedule_rows[0]
        te = row.time_edit
        QTest.mouseClick(te, Qt.LeftButton, pos=QPoint(te.width() - 8, te.height() // 2))
        QTest.keyClicks(te, "55")
        self.assertEqual(row.to_rule()["time"], "22:55")

        QTest.mouseClick(te, Qt.LeftButton, pos=QPoint(8, te.height() // 2))
        QTest.keyClicks(te, "07")
        self.assertEqual(row.to_rule()["time"], "07:55")


class ImeGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "--selftest"])
        cls.app.setStyleSheet(main.QSS)

    def test_profile_id_roundtrip(self):
        tip_id = make_profile_id(
            TF_PROFILETYPE_INPUTPROCESSOR, 0x0804,
            "81d4e9c9-1d3b-41bc-9e6c-4b40bf79e35e",
            "fa550b04-5ad7-411f-a5ac-ca038ec515d7",
        )
        parsed_tip = parse_profile_id(tip_id)
        self.assertIsNotNone(parsed_tip)
        self.assertEqual(parsed_tip.profile_id, tip_id)
        self.assertEqual(parsed_tip.langid, 0x0804)

        hkl_id = make_profile_id(TF_PROFILETYPE_KEYBOARDLAYOUT, 0x0409, hkl=0x04090409)
        parsed_hkl = parse_profile_id(hkl_id)
        self.assertIsNotNone(parsed_hkl)
        self.assertEqual(parsed_hkl.profile_id, hkl_id)
        self.assertEqual(parsed_hkl.hkl, 0x04090409)

    def test_enforce_detects_drift_and_switches_back(self):
        backend = FakeImeBackend()
        guard = InputMethodGuard(backend)
        us_id = backend.profiles[1].profile_id
        cn_id = backend.profiles[0].profile_id

        # Already active CN -> no switch needed
        self.assertFalse(guard.enforce(cn_id))
        self.assertEqual(backend.activations, [])

        # Enforce US -> switches immediately
        self.assertTrue(guard.enforce(us_id))
        self.assertEqual(len(backend.activations), 1)
        self.assertEqual(backend.activations[0][0], us_id)

        # Already active US -> no redundant switch
        self.assertFalse(guard.enforce(us_id))

        # Foreground window drifted to CN -> re-enforces US
        backend.fg_lang = 0x0804
        self.assertTrue(guard.enforce(us_id))
        self.assertEqual(len(backend.activations), 2)

    def test_mainwindow_remembers_and_applies_ime_across_restart(self):
        backend = FakeImeBackend()
        us_id = backend.profiles[1].profile_id
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.json")
            win = main.MainWindow(
                settings=Settings(path=path), selftest=True,
                ime_guard=InputMethodGuard(backend),
            )
            win._selftest = False
            idx = win.ime_combo.findData(us_id)
            self.assertGreaterEqual(idx, 0)
            win.ime_combo.setCurrentIndex(idx)
            win.ime_lock_toggle.setChecked(True)
            self.assertEqual(backend.activations[-1], (us_id, True))
            win._quitting = True
            win.close()

            # Reopen and verify memory restored
            win2 = main.MainWindow(
                settings=Settings(path=path), selftest=True,
                ime_guard=InputMethodGuard(backend),
            )
            self.assertTrue(win2.ime_lock_toggle.isChecked())
            self.assertEqual(win2.ime_combo.currentData(), us_id)
            win2._quitting = True
            win2.close()


class AnnotationPenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "--selftest"])

    def test_stroke_hit_detection_and_bezier_path(self):
        stroke = Stroke(
            color=QColor("#e53935"), width=6.0, finished=True,
            points=[
                StrokePoint(10, 10, 0.00),
                StrokePoint(35, 10, 0.08),
                StrokePoint(65, 10, 0.10),
                StrokePoint(110, 10, 0.115),
            ],
        )
        self.assertFalse(stroke.build_path().isEmpty())
        ribbon = stroke.build_ribbon_path()
        self.assertFalse(ribbon.isEmpty())
        # Calligraphic ribbon has variable radii (tapered tip narrower than body)
        samples = stroke._compute_samples()
        radii = [r for _, r in samples]
        self.assertGreater(max(radii), min(radii) * 2.0)
        self.assertTrue(stroke.hits_point(QPointF(50, 14), 10.0))
        self.assertFalse(stroke.hits_point(QPointF(50, 80), 10.0))

        # Chisel highlighter builds non-empty oblique ribbon and resolves curated tint
        hl = Stroke(
            color=QColor(highlighter_tint_for(PEN_COLORS[0][0])),
            width=9.0, highlighter=True, finished=True,
            points=[StrokePoint(10, 30, 0.0), StrokePoint(120, 30, 0.1)],
        )
        self.assertFalse(hl.build_ribbon_path().isEmpty())
        self.assertEqual(len(PEN_COLORS), 8)

    def test_dock_toggle_collapse_draw_undo_erase_and_clear(self):
        ctrl = AnnotationController(self.app)
        ctrl.set_dock_enabled(True)
        self.assertTrue(ctrl.dock_enabled)
        self.assertIsNotNone(ctrl.dock)
        self.assertTrue(ctrl.dock.isVisible())
        self.assertFalse(ctrl.dock.is_collapsed())

        ctrl.dock.set_collapsed(True)
        self.assertTrue(ctrl.dock.is_collapsed())
        self.assertEqual(ctrl.dock.width(), 54)
        ctrl.dock.set_collapsed(False)
        self.assertFalse(ctrl.dock.is_collapsed())

        # Partial eraser removes ONLY the touched middle region, leaving both ends intact!
        ctrl.set_mode("pen")
        ctrl.set_width(12.0)
        canvas = ctrl.canvases[0]
        self.assertTrue(canvas.isVisible())
        QTest.mousePress(canvas, Qt.LeftButton, pos=QPoint(40, 60))
        for x in range(52, 205, 12):
            QTest.mouseMove(canvas, pos=QPoint(x, 60))
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(205, 60))
        self.assertEqual(len(canvas.strokes), 1)
        self.assertTrue(ctrl.has_strokes())
        self.assertTrue(ctrl.can_undo())

        img_before = canvas.render_ink_image()
        dpr = max(1.0, float(canvas.devicePixelRatioF()))
        self.assertGreater(img_before.pixelColor(int(65 * dpr), int(60 * dpr)).alpha(), 150)
        self.assertGreater(img_before.pixelColor(int(120 * dpr), int(60 * dpr)).alpha(), 150)
        self.assertGreater(img_before.pixelColor(int(180 * dpr), int(60 * dpr)).alpha(), 150)

        # Adjustable partial eraser cuts only through x=120
        ctrl.set_mode("eraser")
        ctrl.set_eraser_size(26.0)
        self.assertAlmostEqual(ctrl.eraser_size, 26.0)
        QTest.mousePress(canvas, Qt.LeftButton, pos=QPoint(120, 35))
        for y in range(42, 86, 8):
            QTest.mouseMove(canvas, pos=QPoint(120, y))
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(120, 86))

        img_erased = canvas.render_ink_image()
        self.assertGreater(img_erased.pixelColor(int(65 * dpr), int(60 * dpr)).alpha(), 150)
        self.assertEqual(img_erased.pixelColor(int(120 * dpr), int(60 * dpr)).alpha(), 0)
        self.assertGreater(img_erased.pixelColor(int(180 * dpr), int(60 * dpr)).alpha(), 150)

        # Undo restores the partially erased middle segment
        self.assertTrue(ctrl.undo())
        img_undone = canvas.render_ink_image()
        self.assertGreater(img_undone.pixelColor(int(120 * dpr), int(60 * dpr)).alpha(), 150)

        # Clear removes ink; undo restores again
        self.assertTrue(ctrl.clear())
        self.assertFalse(ctrl.has_strokes())
        self.assertTrue(ctrl.undo())
        self.assertTrue(ctrl.has_strokes())

        # Cursor passthrough keeps drawn canvas visible and hides when empty
        ctrl.set_mode("cursor")
        self.assertTrue(canvas.isVisible())
        ctrl.clear()
        self.assertFalse(canvas.isVisible())

        ctrl.close()

    def test_adaptive_stroke_smoothing_dampens_raw_cursor_jitter(self):
        noisy = Stroke(color=QColor("#2563eb"), width=8.0, calligraphy=True)
        for i in range(25):
            raw_x = 20.0 + i * 8.0
            raw_y = 60.0 + (6.0 if i % 2 == 0 else -6.0)
            noisy.append_point(QPointF(raw_x, raw_y), t=i * 0.025, stabilize=True)
        noisy.finish()
        ys = [pt.y() for pt, _ in noisy._compute_samples()]
        # Raw jitter amplitude is 12px peak-to-peak; smoothed ribbon should dampen it significantly
        self.assertLess(max(ys) - min(ys), 7.5)


class TouchFreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "--selftest"])

    def test_touch_extra_info_classification(self):
        self.assertTrue(is_touch_extra_info(0xFF515780))
        self.assertTrue(is_touch_extra_info(0xFF515701))
        self.assertFalse(is_touch_extra_info(0))
        self.assertFalse(is_touch_extra_info(0x12345678))

    def test_dual_button_one_second_hold_detector(self):
        det = DualButtonHoldDetector(hold_seconds=1.0)
        # Single button never triggers
        det.on_button("left", True, is_touch=False, now=0.0)
        self.assertEqual(det.poll(now=2.0), (False, 0.0))

        # Touch events ignored
        det.on_button("right", True, is_touch=True, now=2.0)
        self.assertEqual(det.poll(now=4.0), (False, 0.0))

        # Both physical buttons held for 0.9s then released -> does not trigger
        det.on_button("right", True, is_touch=False, now=5.0)
        triggered, progress = det.poll(now=5.5)
        self.assertFalse(triggered)
        self.assertAlmostEqual(progress, 0.5, places=2)
        det.on_button("right", False, is_touch=False, now=5.9)
        self.assertEqual(det.poll(now=6.5), (False, 0.0))

        # Both physical buttons held >= 1.0s -> triggers exactly once until released
        det.on_button("right", True, is_touch=False, now=10.0)
        self.assertEqual(det.poll(now=10.99)[0], False)
        self.assertEqual(det.poll(now=11.00), (True, 1.0))
        self.assertEqual(det.poll(now=11.50), (False, 1.0))  # latched!

        # Release and hold again -> triggers unlock toggle
        det.on_button("left", False, is_touch=False, now=12.0)
        det.on_button("left", True, is_touch=False, now=12.5)
        self.assertEqual(det.poll(now=13.5), (True, 1.0))

    def test_mainwindow_touch_freeze_badge_and_pen_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "settings.json")
            win = main.MainWindow(
                settings=Settings(path=path), selftest=True,
                ime_guard=InputMethodGuard(FakeImeBackend()),
            )
            self.assertEqual(win.freeze_badge.text(), "未冻结")
            win.touch_freeze.set_frozen(True, show_banner=False)
            self.assertTrue(win.touch_freeze.frozen)
            self.assertTrue(win.annotation.touch_blocked)
            self.assertIn("已冻结", win.freeze_badge.text())

            win.freeze_badge.click()
            self.assertFalse(win.touch_freeze.frozen)
            self.assertFalse(win.annotation.touch_blocked)

            win.pen_dock_toggle.setChecked(True)
            self.assertTrue(win.annotation.dock_enabled)
            self.assertTrue(Settings(path=path).data["pen_dock_enabled"])

            banner = TouchFreezeBanner()
            banner.show_status(True)
            self.assertTrue(banner.isVisible())
            banner.close()

            win._quitting = True
            win.close()


if __name__ == "__main__":
    unittest.main()
