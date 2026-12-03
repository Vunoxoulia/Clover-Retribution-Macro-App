"""Offline checks for the Library macro's screen reading and settings.

Run from the repo root:   python -m pytest tests      (or: python -m unittest discover tests)
The frame tests use pictures in tests/frames/ (taken from a gameplay recording, 1918x990 client area).
They're skipped when the pictures aren't there.
"""
import os
import sys
import threading
import unittest

import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))

import geom as G  # noqa: E402
import library_vision as V  # noqa: E402

FRAMES = os.path.join(HERE, "frames")

# name -> (state, [(x, y) of clovers that must be found], timer range or None)
EXPECT = {
    "world_village_0000": (V.WORLD, [], None),
    "world_castle_0316": (V.WORLD, [], None),
    "dialogue_root_0020": (V.DIALOGUE, [], None),
    "dialogue_t2_price_0025": (V.DIALOGUE, [], None),
    "dialogue_spells_0050": (V.DIALOGUE, [], None),
    "dialogue_bank_0240": (V.DIALOGUE, [], None),
    "study_village_0056": (V.STUDY, [(1481, 594)], (0.85, 1.0)),
    "study_two_clovers_0137": (V.STUDY, [], (0.0, 0.15)),
    "study_castle_0347": (V.STUDY, [(733, 797)], (0.85, 0.95)),
    "study_restart_0432": (V.STUDY, [], (0.9, 1.0)),
    # From a real run (1920x991 client, the macro's status badge drawn in the top black bar,
    # plus the debug boxes the macro draws): a silver and a red clover, then a red one.
    "study_badge_silver_live": (V.STUDY, [(737, 787), (1370, 690)], (0.85, 0.95)),
    "study_badge_live": (V.STUDY, [(1244, 372)], (0.5, 0.6)),
    # Snapped (narrow) Roblox window, 1104x750: "Close the book" at full size, panel pushed down by the bars.
    "study_snapped_live": (V.STUDY, [(630, 580), (876, 585)], (0.85, 0.95)),
    "study_snapped2_live": (V.STUDY, [(361, 349), (807, 510)], (0.85, 0.97)),
    "results_snapped_live": (V.RESULTS, [], None),
    "results_village_0141": (V.RESULTS, [], None),
    "results_castle_0429": (V.RESULTS, [], None),
    "results_no_gold_shot": (V.RESULTS, [], None),
    "loading_0204": (V.LOADING, [], None),
}


def load(name):
    for ext in (".jpg", ".png"):
        p = os.path.join(FRAMES, name + ext)
        if os.path.exists(p):
            return cv2.imread(p)
    return None


def vp_of(img):
    h, w = img.shape[:2]
    return G.Viewport([0, 0, w, h])


class FrameTests(unittest.TestCase):
    def _each(self):
        found = 0
        for name, exp in EXPECT.items():
            img = load(name)
            if img is None:
                continue
            found += 1
            yield name, img, exp
        if not found:
            self.skipTest("no frames in tests/frames")

    def test_classify(self):
        for name, img, (state, _, _) in self._each():
            with self.subTest(name=name):
                self.assertEqual(V.classify(img, vp_of(img)), state)

    def test_classify_other_sizes(self):
        for name, img, (state, _, _) in self._each():
            if "snapped" in name:           # a real narrow window: its fixed-size button doesn't resize like this
                continue
            for w in (1280, 2560):
                h = int(round(img.shape[0] * w / img.shape[1]))
                small = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
                with self.subTest(name=name, width=w):
                    self.assertEqual(V.classify(small, vp_of(small)), state)

    def test_status_badge_in_black_bar(self):
        """The macro's own badge is drawn 70 px below the Roblox window's top: inside the top black bar, at a
        different height with or without a title bar. It must not hide the minigame / results."""
        for name, img, (state, _, _) in self._each():
            if state not in (V.STUDY, V.RESULTS) or "live" in name:   # live shots already have the real badge
                continue
            for top in (33, 70, 100):
                fake = img.copy()
                cv2.rectangle(fake, (560, top), (1360, top + 32), (40, 35, 31), -1)
                cv2.putText(fake, "> Picking Rift Snatch (Lv 0, 7%) - what the macro saw: C:/Users/...",
                            (575, top + 23), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (239, 236, 233), 2)
                with self.subTest(name=name, badge_top=top):
                    self.assertEqual(V.classify(fake, vp_of(fake)), state)

    def test_anchors_decide(self):
        """'Close the book' = minigame, 'Study finished' = results - even when the black bars are covered."""
        for name, img, (state, _, _) in self._each():
            vp = vp_of(img)
            with self.subTest(name=name):
                self.assertEqual(V.close_book(img, vp), state == V.STUDY)
                self.assertEqual(V.study_finished(img, vp), state == V.RESULTS)
                if state in (V.STUDY, V.RESULTS):
                    fake = img.copy()
                    fake[:vp.ly(0.16), :] = (90, 120, 160)     # top bar no longer black
                    self.assertEqual(V.classify(fake, vp), state)

    def test_clovers(self):
        for name, img, (state, must, _) in self._each():
            if state != V.STUDY:
                continue
            got = V.find_clovers(img, vp_of(img))
            with self.subTest(name=name):
                self.assertTrue(got, "no clover found")
                for x, y in must:
                    self.assertTrue(any(abs(gx - x) < 45 and abs(gy - y) < 45 for gx, gy, _, _ in got),
                                    f"clover at {(x, y)} not found, got {got}")
        img = load("study_two_clovers_0137")
        if img is not None:
            self.assertGreaterEqual(len(V.find_clovers(img, vp_of(img))), 2)

    def test_results_window_located(self):
        """The results window keeps its size: the button band / body are found around its real title."""
        img = load("results_snapped_live")
        if img is None:
            self.skipTest("no snapped results frame")
        rv = V.results_view(img, vp_of(img))
        x1, y1, x2, y2 = rv.lrect(G.MODAL_BUTTON_BAND)
        for bx, by in ((400, 481), (783, 481)):          # Study again / Leave in that shot
            self.assertTrue(x1 < bx < x2 and y1 < by < y2, ((x1, y1, x2, y2), (bx, by)))
        bx1, by1, bx2, by2 = rv.lrect(G.MODAL_BODY_ROI)
        self.assertTrue(bx1 < 200 < bx2 and by1 < 310 < by2, (bx1, by1, bx2, by2))   # "Score 100 / 100"

    def test_timer(self):
        for name, img, (state, _, timer) in self._each():
            if timer is None:
                continue
            frac = V.timer_fraction(img, vp_of(img))
            with self.subTest(name=name, frac=frac):
                self.assertIsNotNone(frac)
                self.assertGreaterEqual(frac, timer[0])
                self.assertLessEqual(frac, timer[1])


class GeometryTests(unittest.TestCase):
    def test_reference_window_unchanged(self):
        vp = G.Viewport((0, 0, 1918, 990))
        self.assertEqual(vp.s, 1.0)
        self.assertEqual(vp.pt(*G.OPTIONS_CENTER), (1345, 880))

    def test_wide_window_scales_by_height(self):
        vp = G.Viewport((0, 0, 2560, 990))           # ultrawide: UI keeps its size, centred
        self.assertEqual(vp.s, 1.0)
        self.assertEqual(vp.pt(*G.OPTIONS_CENTER)[0], 1280 + (1345 - 959))

    def test_narrow_window_scales_by_width(self):
        # Snapped Roblox (1104x750): the buttons sit at x 722-826 of a 1093 px wide screenshot.
        vp = G.Viewport((0, 0, 1093, 753))
        self.assertAlmostEqual(vp.s, 1093 / 1918, places=3)
        x1, _, x2, _ = vp.arect(G.OPTIONS_COL)
        self.assertTrue(700 <= x1 <= 730 and 815 <= x2 <= 840, (x1, x2))
        self.assertTrue(722 < vp.pt(*G.OPTIONS_CENTER)[0] < 826)


class TextTests(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(V.tier_of("I'd like to research. [Clover Training]"), "t1")
        self.assertEqual(V.tier_of("I need the harder books. [Clover Training T2]"), "t2")
        self.assertEqual(V.tier_of("I need more advanced books. [Clover Training T2]"), "t2")
        self.assertEqual(V.tier_of("I need more advanced books. [Clover Training TZ]"), "t2")
        self.assertEqual(V.tier_of("I need the harder books. [Clover Training]"), "t2")
        self.assertIsNone(V.tier_of("New opportunities. [Class Reset]"))
        self.assertIsNone(V.tier_of("Nevermind."))
        # misreads from a small (snapped) Roblox window
        self.assertEqual(V.tier_of("rescarch Trainingl"), "t1")
        self.assertEqual(V.tier_of("I'd like to rescarch. [Clovcr Trainlng]"), "t1")
        self.assertEqual(V.tier_of("I need the hardcr books. [Clovr Trainingl T2]"), "t2")
        self.assertIsNone(V.tier_of("ortumue Resct]"))
        self.assertIsNone(V.tier_of("New opportunitics. [Class Rcset]"))

    def test_prices(self):
        self.assertEqual(V.parse_price("[You don't know how, but it somehow told you it'll cost 250 gold] "
                                       "[The shelves hum with its owner's Spatial mastery: +11% clover XP]"), 250)
        self.assertEqual(V.parse_price("A thousand Gold gets you a seat and the reading room. "
                                       "Which spell are you after?"), 1000)
        self.assertEqual(V.parse_price("Fifteen thousand Gold for the restricted shelves. "
                                       "Which spell are you after?"), 15000)
        self.assertEqual(V.parse_price("[It drifts up to the highest shelf and back. Somehow you know it means "
                                       "15,000 Gold.]"), 15000)
        self.assertIsNone(V.parse_price("Hey! What'd you need?"))
        # A real read: the last 0 came out as the letter O.
        self.assertEqual(V.parse_price("[You don't know how, but it somehow told you it'll cost 25O gold] [The"), 250)
        self.assertEqual(V.parse_price("it'll cost 2OO goId"), 200)
        self.assertEqual(V.parse_price("means 15,OOO Gold."), 15000)
        self.assertEqual(V.fix_numbers("I don't know too 25O"), "I don't know too 250")

    def test_money(self):
        self.assertEqual(V.parse_money("2300 $"), 2300)
        self.assertEqual(V.parse_money("50000$"), 50000)
        self.assertEqual(V.parse_money("102,050 $"), 102050)
        self.assertEqual(V.parse_money("50000S"), 50000)
        self.assertEqual(V.parse_money("5OOOO$"), 50000)
        self.assertIsNone(V.parse_money("500005"))
        self.assertIsNone(V.parse_money(""))

    def test_move_rows_by_name_only(self):
        self.assertEqual(V.move_name("Spatial Rapture (Lv 8, 74%)"), "Spatial Rapture")
        self.assertEqual(V.move_name("Paint Magic: Stormwash (Lv 0, 6%)"), "Paint Magic: Stormwash")
        # whatever the brackets say - misread, cut off or missing - the name still counts
        self.assertEqual(V.move_name("Paint Magic: Triptych (Ly O. 6%"), "Paint Magic: Triptych")
        self.assertEqual(V.move_name("Ossuary Hymn (Lv"), "Ossuary Hymn")
        self.assertEqual(V.move_name("Mana Wisp"), "Mana Wisp")
        for other in ("Nevermind.", "Skip", "Leave", "I'd like to research. [Clover Training]",
                      "I need the harder books. [Clover Training T2]", "New opportunities. [Class Reset]", "", "(Lv",
                      "[Personal Ba", "[Leave]"):
            self.assertIsNone(V.move_name(other), other)

    def test_same_prefix_moves_stay_apart(self):
        saved = ["Star Magic: Quartile Flagllum", "Star Magic: Quartile Scutum", "Star Magic: Quartile Hasta",
                 "Star Magic: Grand Conjunction", "Mana Burst", "Mana Bullet"]
        self.assertEqual(V.best_move("Star Magic: Quartile Scutum", saved), "Star Magic: Quartile Scutum")
        self.assertEqual(V.best_move("Star Magic: Quartile Hasta", saved), "Star Magic: Quartile Hasta")
        self.assertEqual(V.best_move("Star Magice: Quartile Flagllum", saved), "Star Magic: Quartile Flagllum")  # OCR slip
        self.assertEqual(V.best_move("Mana Burst", saved), "Mana Burst")
        self.assertIsNone(V.best_move("Star Magic: Opposition Gemini", saved))     # a new move, not an old one
        self.assertIsNone(V.best_move("Star Magic: Quartile", saved))              # ambiguous: no guess

    def test_button_column_found_anywhere(self):
        def line(x, y, text, w=120, h=16):
            return ([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], text, 0.9)
        rect = (100, 50, 2020, 1130)                                               # a window at an offset
        lines = [line(150, 120, "Active Quest"), line(130, 700, "Party", 60),
                 line(900, 720, "Interact", 90),
                 line(400, 950, "[It doesn't seem to be able to talk, but you feel", 520),
                 line(400, 975, "like you have a few options to choose from...]", 500),
                 line(1500, 900, "New opportunities. [Class Reset]", 180),
                 line(1500, 960, "I'd like to research. [Clover Training]", 190),
                 line(1500, 1020, "Nevermind.", 90)]
        col = V.button_column(lines, rect)
        self.assertIsNotNone(col)
        inside = [t for b, t, _ in lines if V.in_column(b, col, t)]
        self.assertEqual(inside, ["New opportunities. [Class Reset]", "I'd like to research. [Clover Training]",
                                  "Nevermind."])
        self.assertIn("options to choose", V.dialogue_body_text(lines, col))
        self.assertNotIn("Party", V.dialogue_body_text(lines, col))
        self.assertIsNone(V.button_column([line(1500, 900, "Paint Magic: Stormwash")], rect))   # hotbar text only

    def test_list_open(self):
        self.assertTrue(V.list_open(["Mana Starfall (Lv 0, 2%)", "Nevermind."]))
        self.assertFalse(V.list_open(["New opportunities. [Class Reset]", "I'd like to research. [Clover Training]",
                                      "Nevermind."]))                     # the tier menu has a Nevermind too
        self.assertFalse(V.list_open(["Nevermind."]))
        self.assertFalse(V.list_open([]))

    def test_wrapped_rows(self):
        lines = [([[0, 0], [100, 0], [100, 16], [0, 16]], "Rift Snatch (Lv 0,", 0.9),
                 ([[30, 19], [60, 19], [60, 35], [30, 35]], "2%)", 0.9),
                 ([[0, 75], [120, 75], [120, 91], [0, 91]], "Spatial Rapture (Lv 8,", 0.9),
                 ([[30, 94], [60, 94], [60, 110], [30, 110]], "74%)", 0.9),
                 ([[0, 150], [90, 150], [90, 170], [0, 170]], "Nevermind.", 0.9)]
        rows = V.group_lines(lines)
        self.assertEqual([r[0] for r in rows], ["Rift Snatch (Lv 0, 2%)", "Spatial Rapture (Lv 8, 74%)", "Nevermind."])
        self.assertEqual(V.move_name(rows[1][0]), "Spatial Rapture")

    def test_results_button(self):
        self.assertEqual(V.parse_results_button("Study again (250 Gold)"), ("again", 250))
        self.assertEqual(V.parse_results_button("Study again (1,000 Gold)"), ("again", 1000))
        self.assertEqual(V.parse_results_button("Study again (25O Gold)"), ("again", 250))
        self.assertEqual(V.parse_results_button("Last clover level reached"), ("maxed", None))
        self.assertEqual(V.parse_results_button("Not enough Gold"), ("no_gold", None))
        self.assertEqual(V.parse_results_button("Studly a again (250 Gold)"), ("again", 250))
        self.assertEqual(V.parse_results_button("Study agaln (25O Gold)"), ("again", 250))
        self.assertIsNone(V.parse_results_button("Closing in 29s"))

    def test_results_body(self):
        info = V.parse_results_body("Score 80 / 100 Best streak 29 Taken 53 Missed 5 Clover XP +34 (3.9% of a level) "
                                    "Spatial Library bonus +11% Lv 8 to Lv 9 691 / 880")
        self.assertEqual(info["score"], 80)
        self.assertEqual(info["missed"], 5)
        self.assertEqual(info["xp"], 34)
        self.assertNotIn("level", info)                                       # levels are never read
        info = V.parse_results_body("Score 104 / 100 Best streak 42 Taken 49 Missed 1 Clover XP +13 (2.9% of a level) "
                                    "Spatial Library bonus +11% Tired eyes: past 10 sessions today, studying gives "
                                    "half. Lv 0 to Lv 1 70 / 450")
        self.assertEqual(info["score"], 104)
        self.assertTrue(info["tired"])
        info = V.parse_results_body("Score 100 / 100 Clover XP +12 Clover level up! Now Lv 9 Clover level Lv 9 (max)")
        self.assertEqual(set(info), {"score", "xp"})

    def test_same_move(self):
        self.assertTrue(V.same_move("Rapture", "Spatial Rapture"))
        self.assertTrue(V.same_move("Spatial Rapture", "Spatial Rapture"))
        self.assertFalse(V.same_move("Mana Burst", "Mana Bullet"))
        self.assertFalse(V.same_move("Mana Blast", "Mana Burst"))


class SettingsTests(unittest.TestCase):
    def test_migrate_2(self):
        from settings import _migrate_2
        s = {"move_names": ["Rapture", "Snatch", "", "Rapture", "Bullet (Lv 0, 2%)"],
             "train_moves": [True, False, False, True, True], "move_stats": [500, 0, 0, 0, 250],
             "train_in_order": True}
        _migrate_2(s)
        self.assertEqual([m["name"] for m in s["library_moves"]], ["Rapture", "Snatch", "Bullet"])
        self.assertEqual([m["enabled"] for m in s["library_moves"]], [True, False, True])
        self.assertEqual(s["library_stats"]["Rapture"]["gold"], 500)
        self.assertEqual(s["library_mode"], "rotate")
        self.assertIn("move_names", s)

    def test_save_while_changing(self):
        import json
        import settings as S
        name = "test_settings_tmp.json"
        st = S.SpatialSettings(name)
        try:
            stop = threading.Event()

            def churn(k):
                i = 0
                while not stop.is_set():
                    st.settings[f"k{k}_{i % 50}"] = i
                    st.settings.pop(f"k{k}_{(i + 25) % 50}", None)
                    i += 1
            threads = [threading.Thread(target=churn, args=(k,), daemon=True) for k in range(4)]
            for t in threads:
                t.start()
            for i in range(30):
                st.mutate(lambda d, i=i: d.__setitem__("counter", i))
                st.flush()
            stop.set()
            for t in threads:
                t.join(1)
            st.flush()
            with open(st.filename, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["counter"], 29)
        finally:
            for ext in ("", ".bak"):
                try:
                    os.remove(st.filename + ext)
                except OSError:
                    pass
            S._SHARED.pop(st.filename, None)


if __name__ == "__main__":
    unittest.main()
