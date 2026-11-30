"""Saved screen positions follow the Roblox window (app/client_space.py). Run: python -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import client_space as CS  # noqa: E402


class FakeRoblox:
    """Replaces the real window lookup: one Roblox window whose client rect we set."""
    def __init__(self, rect):
        self.rect = list(rect)

    def __enter__(self):
        self._old = CS.target_client
        CS.target_client = lambda near=None: list(self.rect)
        self._save = CS._save
        CS._save = lambda: None
        return self

    def __exit__(self, *a):
        CS.target_client = self._old
        CS._save = self._save


class ClientSpaceTests(unittest.TestCase):
    def test_map(self):
        old, new = [0, 0, 1000, 500], [100, 50, 1100, 550]          # moved by (100, 50)
        self.assertEqual(CS.map_value([10, 20, 30, 40], old, new), [110, 70, 130, 90])
        self.assertEqual(CS.map_value([500, 250], old, [0, 0, 2000, 1000]), [1000, 500])   # twice as big

    def test_first_read_anchors_without_moving(self):
        owner = {"minigame_bar": [700, 500, 900, 520]}
        with FakeRoblox([0, 31, 1920, 1022]):
            self.assertEqual(CS.resolve(owner, "minigame_bar"), [700, 500, 900, 520])
        self.assertEqual(owner["_minigame_bar_client"]["client"], [0, 31, 1920, 1022])
        self.assertEqual(owner["minigame_bar"], [700, 500, 900, 520])          # saved value untouched

    def test_follows_moved_window(self):
        owner = {"ok_click_pos": [960, 540]}
        with FakeRoblox([0, 31, 1920, 1022]) as rb:
            CS.resolve(owner, "ok_click_pos")
            rb.rect = [200, 131, 2120, 1122]                                     # window moved
            self.assertEqual(CS.resolve(owner, "ok_click_pos"), [1160, 640])
        self.assertEqual(owner["ok_click_pos"], [960, 540])

    def test_repicked_value_gets_new_anchor(self):
        owner = {"area": [10, 10, 50, 50]}
        with FakeRoblox([0, 0, 1000, 1000]) as rb:
            CS.resolve(owner, "area")
            rb.rect = [500, 0, 1500, 1000]
            owner["area"] = [600, 10, 640, 50]                                   # picked again after the move
            self.assertEqual(CS.resolve(owner, "area"), [600, 10, 640, 50])
            self.assertEqual(owner["_area_client"]["client"], [500, 0, 1500, 1000])

    def test_unset_values_pass_through(self):
        owner = {"area": [0, 0, 0, 0], "click": [0, 0]}
        with FakeRoblox([0, 0, 1000, 1000]):
            self.assertEqual(CS.resolve(owner, "area", [0, 0, 0, 0]), [0, 0, 0, 0])
            self.assertEqual(CS.resolve(owner, "click", [0, 0]), [0, 0])
            self.assertIsNone(CS.resolve(owner, "missing"))
        self.assertNotIn("_area_client", owner)

    def test_template_scale(self):
        import tempfile
        store = {}
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            path = f.name
        try:
            with FakeRoblox([0, 0, 1920, 990]) as rb:
                self.assertEqual(CS.template_scale(store, path), 1.0)            # first use: anchored
                rb.rect = [0, 0, 1280, 660]
                self.assertAlmostEqual(CS.template_scale(store, path), 660 / 990, places=3)
        finally:
            os.remove(path)


class TemplateSizeTests(unittest.TestCase):
    """A saved picture is looked for both resized to the window and as saved (some Roblox windows keep a fixed
    size when the game window shrinks)."""

    def setUp(self):
        import types
        import numpy as np
        import cv2
        import logic_base
        self.np, self.cv2 = np, cv2
        cls = next(c for c in vars(logic_base).values()
                   if isinstance(c, type) and hasattr(c, "_match_on_roblox") and hasattr(c, "_fit_template"))
        self.lg = cls.__new__(cls)
        self.lg.app = types.SimpleNamespace(settings=types.SimpleNamespace(
            settings={}, get=lambda k, d=None: d))
        rng = np.random.default_rng(3)
        self.tpl = (rng.random((40, 120)) * 255).astype(np.uint8)
        self.patch = unittest.mock.patch("utils.roblox_window_at", return_value=1)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def scene(self, picture):
        frame = self.np.zeros((400, 600), self.np.uint8)
        h, w = picture.shape
        frame[100:100 + h, 200:200 + w] = picture
        return frame

    def test_fixed_size_popup_found_after_window_shrank(self):
        smaller = self.cv2.resize(self.tpl, None, fx=0.6, fy=0.6, interpolation=self.cv2.INTER_AREA)
        hit = self.lg._match_on_roblox(self.scene(self.tpl), [smaller, self.tpl], (0, 0), threshold=0.8)
        self.assertIsNotNone(hit)
        self.assertEqual((hit[0], hit[1]), (260, 120))              # the full-size copy matched

    def test_shrinking_popup_found_through_the_resized_copy(self):
        smaller = self.cv2.resize(self.tpl, None, fx=0.6, fy=0.6, interpolation=self.cv2.INTER_AREA)
        hit = self.lg._match_on_roblox(self.scene(smaller), [smaller, self.tpl], (0, 0), threshold=0.8)
        self.assertIsNotNone(hit)
        self.assertGreater(hit[2], 0.95)

    def test_single_picture_still_works(self):
        self.assertIsNotNone(self.lg._match_on_roblox(self.scene(self.tpl), self.tpl, (0, 0), threshold=0.8))

    def test_fit_template_lists_both_sizes(self):
        with unittest.mock.patch.object(CS, "template_scale", return_value=0.6):
            got = self.lg._fit_template(self.tpl, "x.png")
        self.assertEqual([g.shape for g in got], [(24, 72), (40, 120)])
        with unittest.mock.patch.object(CS, "template_scale", return_value=1.0):
            self.assertEqual(len(self.lg._fit_template(self.tpl, "x.png")), 1)


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
