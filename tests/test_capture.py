"""Screen capture without flicker (app/utils.py, app/logic_events.py). Offline: no real screen or Roblox needed.
Run: python -m unittest discover tests   (or pytest)"""
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import utils as U  # noqa: E402


def frame(w, h, value=90):
    img = np.full((h, w, 4), value, np.uint8)
    img[:, :, 3] = 255
    return img


class FakeSct:
    """Stands in for mss: returns a picture of the asked size, black while `black` is True."""
    def __init__(self):
        self.black = False
        self.calls = []

    def grab(self, mon):
        self.calls.append(dict(mon))
        return frame(mon["width"], mon["height"], 0 if self.black else 90)


class FakeUtils(U.SpatialUtils):
    sct = None          # replaces the per-thread mss property


def fresh_state():
    return {"mode": "screen", "black_streak": 0, "next_probe": 0.0}


class CaptureBltTests(unittest.TestCase):
    def test_flag_cleared_in_every_module_that_has_it(self):
        old_mss = types.SimpleNamespace(CAPTUREBLT=0x40000000)      # mss < 10: mss.windows
        gdi = types.SimpleNamespace(CAPTUREBLT=0x40000000)          # mss 10+: mss.windows.gdi
        other = types.SimpleNamespace()                             # an mss without the flag
        self.assertEqual(U.disable_captureblt([old_mss, gdi, other]), 2)
        self.assertEqual((old_mss.CAPTUREBLT, gdi.CAPTUREBLT), (0, 0))
        self.assertFalse(hasattr(other, "CAPTUREBLT"))
        self.assertEqual(U.disable_captureblt([gdi]), 0)            # already off: nothing to do

    def test_installed_mss_patched_on_windows(self):
        if not U.IS_WINDOWS:
            self.skipTest("Windows only")
        import importlib
        for name in ("mss.windows.gdi", "mss.windows"):
            try:
                m = importlib.import_module(name)
            except ImportError:
                continue
            if hasattr(m, "CAPTUREBLT"):
                self.assertEqual(m.CAPTUREBLT, 0, name)


class StateMachineTests(unittest.TestCase):
    def test_black_frames_switch_then_recover(self):
        st = fresh_state()
        self.assertEqual(U.capture_route(st, 0.0), "screen")
        self.assertEqual(U.capture_outcome(st, True, False, 0.0), ("screen", None))
        # A short black spell (alt-tab / UAC): the backup picture is used, but no switch yet.
        for i in range(U.CAPTURE_BLACK_LIMIT - 1):
            self.assertEqual(U.capture_outcome(st, False, True, 1.0 + i), ("window", None))
        self.assertEqual(st["mode"], "screen")
        use, msg = U.capture_outcome(st, False, True, 5.0)
        self.assertEqual((use, st["mode"]), ("window", "window"))
        self.assertIn("backup", msg)
        # Between probes: straight to the backup, no normal copy tried.
        self.assertEqual(U.capture_route(st, 5.0 + U.CAPTURE_PROBE_EVERY / 2), "window")
        # Probe time: the normal copy is tried again and works -> back to it, one message.
        self.assertEqual(U.capture_route(st, 5.0 + U.CAPTURE_PROBE_EVERY), "screen")
        use, msg = U.capture_outcome(st, True, False, 5.0 + U.CAPTURE_PROBE_EVERY)
        self.assertEqual((use, st["mode"]), ("screen", "screen"))
        self.assertIn("works again", msg)

    def test_always_black_pc_stays_on_backup_quietly(self):
        st, msgs, now = fresh_state(), [], 0.0
        for _ in range(200):
            if U.capture_route(st, now) == "screen":
                msgs.append(U.capture_outcome(st, False, True, now)[1])
            now += 1.0
        self.assertEqual(st["mode"], "window")
        self.assertEqual(len([m for m in msgs if m]), 1)            # one message when it switched, then quiet
        probes = len(msgs) - U.CAPTURE_BLACK_LIMIT
        self.assertLessEqual(probes, 200 / U.CAPTURE_PROBE_EVERY + 1)

    def test_nothing_better_than_black(self):
        self.assertEqual(U.capture_outcome(fresh_state(), False, False, 0.0), ("screen", None))


class GrabTests(unittest.TestCase):
    def setUp(self):
        self._state = dict(U.CAPTURE)
        U.CAPTURE.update(fresh_state())
        self.u = FakeUtils()
        self.u.sct = FakeSct()
        self.backup = mock.patch.object(U, "window_region", side_effect=lambda l, t, r, b: frame(r - l, b - t, 120))
        self.wr = self.backup.start()

    def tearDown(self):
        self.backup.stop()
        U.CAPTURE.update(self._state)

    def grab(self, l, t, w, h, bounds=None):
        return self.u._grab({"left": l, "top": t, "width": w, "height": h}, bounds=bounds)

    def test_normal_copy_first_no_redraw(self):
        img = self.grab(100, 50, 1104, 750)
        self.assertEqual(img.shape[:2], (750, 1104))
        self.assertEqual(int(img[0, 0, 0]), 90)
        self.wr.assert_not_called()                                 # no PrintWindow when the screenshot works

    def test_black_screen_uses_backup_then_recovers(self):
        self.u.sct.black = True
        for _ in range(U.CAPTURE_BLACK_LIMIT):
            self.assertEqual(int(self.grab(0, 0, 800, 600)[0, 0, 0]), 120)
        self.assertEqual(U.CAPTURE["mode"], "window")
        n = len(self.u.sct.calls)
        self.grab(0, 0, 800, 600)
        self.assertEqual(len(self.u.sct.calls), n)                  # on the backup: no normal copy until the probe
        self.u.sct.black = False
        U.CAPTURE["next_probe"] = 0.0                               # probe time
        self.assertEqual(int(self.grab(0, 0, 800, 600)[0, 0, 0]), 90)
        self.assertEqual(U.CAPTURE["mode"], "screen")

    def test_minimized_window_is_not_a_black_screenshot(self):
        for w, h in ((0, 0), (0, 600), (800, 0), (-5, 10)):
            img = self.grab(-32000, -32000, w, h)
            self.assertEqual(img.ndim, 3)
        self.assertEqual(self.u.sct.calls, [])                      # mss never asked for a 0-size area
        self.assertEqual(U.CAPTURE["black_streak"], 0)
        self.wr.assert_not_called()

    def test_any_size(self):
        for w, h in ((1280, 720), (1366, 768), (1920, 1080), (2560, 1440), (3440, 1440), (1104, 750), (640, 37)):
            self.assertEqual(self.grab(0, 0, w, h).shape[:2], (h, w))

    def test_negative_monitor_offsets(self):
        # Two monitors: one left of the main one (x -1920..0), the main one 0..2560.
        bounds = (-1920, 0, 2560, 1440)
        img = self.grab(-1500, 100, 800, 600, bounds)
        self.assertEqual(img.shape[:2], (600, 800))
        self.assertEqual(self.u.sct.calls[-1]["left"], -1500)       # negative coordinates passed through
        # Half off the left edge of the desktop: the visible half is copied, the rest black, same size.
        img = self.grab(-2120, 100, 400, 300, bounds)
        self.assertEqual(img.shape[:2], (300, 400))
        self.assertEqual(self.u.sct.calls[-1]["left"], -1920)
        self.assertEqual(self.u.sct.calls[-1]["width"], 200)
        self.assertEqual(int(img[0, 0, 0]), 0)
        self.assertEqual(int(img[0, 399, 0]), 90)
        # Completely off-screen: black, nothing grabbed.
        n = len(self.u.sct.calls)
        self.assertEqual(int(self.grab(5000, 5000, 100, 100, bounds).max(axis=(0, 1))[0]), 0)
        self.assertEqual(len(self.u.sct.calls), n)

    def test_clamp_region(self):
        self.assertEqual(U.clamp_region(-10, -10, 50, 50, (0, 0, 100, 100)), (0, 0, 50, 50))
        self.assertIsNone(U.clamp_region(200, 0, 300, 50, (0, 0, 100, 100)))
        self.assertEqual(U.clamp_region(10, 10, 20, 20, None), (10, 10, 20, 20))


class UnobscuredTests(unittest.TestCase):
    def test_visible_when_every_sample_point_is_the_window(self):
        self.assertTrue(U.region_unobscured(7, (0, 0, 400, 200), top_at=lambda x, y: 7))

    def test_covered_corner(self):
        top = lambda x, y: 9 if x > 300 and y > 150 else 7        # another window over the lower right
        self.assertFalse(U.region_unobscured(7, (0, 0, 400, 200), top_at=top))

    def test_own_badge_counts_as_covering(self):
        # The macro's badge is in a normal screenshot too, so a chat area under it is read with the backup.
        top = lambda x, y: 42 if y < 30 else 7
        self.assertFalse(U.region_unobscured(7, (0, 0, 400, 200), top_at=top))

    def test_negative_coordinates(self):
        seen = []
        U.region_unobscured(7, (-1800, 100, -1400, 300), top_at=lambda x, y: seen.append((x, y)) or 7)
        self.assertTrue(all(-1800 < x < -1400 and 100 < y < 300 for x, y in seen))

    def test_bad_input(self):
        self.assertFalse(U.region_unobscured(0, (0, 0, 100, 100)))
        self.assertFalse(U.region_unobscured(7, (0, 0, 1, 1), top_at=lambda x, y: 7))


class EventWatcherTests(unittest.TestCase):
    def setUp(self):
        import logic_events as LE
        self.LE = LE
        self.ew = LE.EventWatcher()
        self.win = types.SimpleNamespace(getHandle=lambda: 7, left=100, top=50)
        self.region = (110, 60, 410, 260)

    def snap(self, visible, screen_value):
        rgb = lambda r: np.full((r[3] - r[1], r[2] - r[0], 3), screen_value, np.uint8)
        with mock.patch.object(U, "region_unobscured", return_value=visible), \
                mock.patch.object(self.ew.utils, "capture_screen", side_effect=rgb) as screen, \
                mock.patch.object(self.LE, "grab_window", return_value=np.full((700, 1000, 3), 120, np.uint8)) as pw:
            img = self.ew._snap(self.win, self.region)
        return img, screen.call_count, pw.call_count

    def test_visible_window_uses_normal_screenshot(self):
        img, screen, pw = self.snap(True, 90)
        self.assertEqual((screen, pw), (1, 0))                      # no PrintWindow redraw
        self.assertEqual(img.shape[:2], (200, 300))

    def test_covered_window_uses_printwindow(self):
        img, screen, pw = self.snap(False, 90)
        self.assertEqual((screen, pw), (0, 1))
        self.assertEqual(img.shape[:2], (200, 300))                 # cropped to the chat area
        self.assertEqual(int(img[0, 0, 0]), 120)

    def test_black_screenshot_falls_back_to_printwindow(self):
        img, screen, pw = self.snap(True, 0)
        self.assertEqual((screen, pw), (1, 1))
        self.assertEqual(int(img[0, 0, 0]), 120)


if __name__ == "__main__":
    unittest.main()
