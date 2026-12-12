"""The Library loop, run against a fake game: Movement -> Dialog -> Clicks -> Minigame -> Repeat.
No screen, no Roblox. Run: python -m unittest discover tests   (or pytest)"""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import geom as G  # noqa: E402
import library_vision as V  # noqa: E402
import logic_library as L  # noqa: E402

VP = G.Viewport([0, 0, 1918, 990])
TIER_ROWS = ["New opportunities. [Class Reset]", "I'd like to research. [Clover Training]",
             "I need the harder books. [Clover Training T2]", "Nevermind."]


class FakeSettings:
    def __init__(self, data):
        self.settings = data

    def get(self, k, d=None):
        return self.settings.get(k, d)

    def set(self, k, v):
        self.settings[k] = v

    def mutate(self, fn):
        return fn(self.settings)

    def save(self):
        pass


class FakeGame:
    """world -> (walk) -> tier menu -> (T1) -> move list -> (move) -> minigame -> results -> Study again / Leave.
    `studies_left[name]` = studies until the move is maxed; then the results show no Study again and the move is
    gone from the list (the game's rule)."""

    def __init__(self, in_list, studies_left, row_text=None, hide_once=()):
        self.state = "world"
        self.in_list = list(in_list)
        self.studies_left = dict(studies_left)
        self.row_text = row_text or (lambda name: f"{name} (Lv 0, 6%)")
        self.hide_once = set(hide_once)          # missing from the first read only (a misread)
        self.events, self.studying = [], None
        self.screen_checks_before_first_walk = 0
        self.walked = False

    # what's on screen
    def rows(self):
        if self.state == "tier":
            return list(TIER_ROWS)
        if self.state == "list":
            names = [n for n in self.in_list if n not in self.hide_once]
            return [self.row_text(n) for n in names] + ["Nevermind."]
        return []

    def screen(self):
        if not self.walked:
            self.screen_checks_before_first_walk += 1
        return {"world": V.WORLD, "tier": V.DIALOGUE, "list": V.DIALOGUE, "study": V.STUDY,
                "results": V.RESULTS}[self.state]

    # player actions
    def walk(self, back=False):
        self.walked = True
        self.events.append("MOVE")
        self.state = "tier"                       # the route's E opens the dialogue on the way
        return True

    def tap(self, key):
        if key == "e" and self.state == "world":
            self.state = "tier"

    def click(self, x, y):
        if self.state == "results":
            if y == 900:
                self.events.append("STUDY AGAIN")
                self.state = "study"
            else:
                self.events.append("LEAVE")
                self.state = "world"
            return True
        rows = self.rows()
        text = rows[int(y)]
        if V.is_nevermind(text):
            self.state = "world"
        elif self.state == "tier" and V.tier_of(text) == "t1":
            self.events.append("TIER")
            self.state = "list"
        elif self.state == "list":
            name = V.move_name(text)
            self.events.append(f"PICK {name}")
            self.studying = name
            self.state = "study"
        return True

    def scroll_top(self):
        if self.state == "list" and self.hide_once and getattr(self, "_reads", 0) >= 1:
            self.hide_once = set()
        self._reads = getattr(self, "_reads", 0) + 1

    def minigame(self):
        self.events.append("MINIGAME")
        self.studies_left[self.studying] -= 1
        if self.studies_left[self.studying] <= 0 and self.studying in self.in_list:
            self.in_list.remove(self.studying)
        self.state = "results"

    def results_buttons(self):
        left = "Study again (250 Gold)" if self.studies_left.get(self.studying, 0) > 0 else "Last clover level reached"
        return left, (10, 900), (10, 901)


def make_logic(game, moves, mode="focus", last_list=None, unticked=()):
    lg = L.LibraryLogic.__new__(L.LibraryLogic)
    data = {"library_moves": [{"name": n, "enabled": n not in unticked, "maxed": False} for n in moves],
            "library_last_list": list(last_list or []),
            "library_mode": mode, "library_tier": "t1", "library_max_session_gold": 1000,
            "library_ctrl1_after_leave": False}
    lg.app = types.SimpleNamespace(settings=FakeSettings(data), log=lambda m: game.events.append("log: " + m)
                                   if "gone" in m or "Library" in m else None)
    lg.running = True
    lg._run_id = 0
    lg._arrow = 1
    lg._chat_hidden = False
    lg.studying = types.SimpleNamespace(set=lambda: None, clear=lambda: None)
    lg._reset_run()
    lg.wait_for_roblox_focus = lambda *a, **k: True
    lg.vp = lambda: VP
    lg.grab = lambda: (None, VP)
    lg.screen_state = lambda: (game.screen(), None, VP)
    lg._quick_state = game.screen
    lg._play_route = game.walk
    lg._tap = game.tap
    lg.option_rows = lambda vp=None: [{"text": t, "x": 10, "y": i} for i, t in enumerate(game.rows())]
    lg._click = lambda x, y: game.click(x, y)
    lg._scroll = lambda vp, n: None
    lg._settle = lambda vp, timeout=1.2: True
    lg._scroll_to_top = lambda vp, max_notches=25: game.scroll_top() or True
    lg._stable_text = lambda vp, rect, timeout, need=None: "A seat costs 250 gold. Which spell are you after?"
    lg._read_price = lambda vp, timeout=4.0: "A seat costs 250 gold. Which spell are you after?"
    lg._body_text = lambda vp: "Which spell are you after?"
    lg._text = lambda vp, rect, upscale=2: "Score 90 / 100 Taken 50 Missed 2 Clover XP +20"
    lg.play_minigame = lambda vp: game.minigame()
    lg._results_buttons = lambda rv: game.results_buttons()
    lg._results_gone = lambda vp, timeout=2.0: game.state != "results"
    lg.toggle_chat = lambda why: None
    lg.handle_ok_popup = lambda fast=False: None
    lg._park = lambda vp=None: None
    lg.save_debug_shot = lambda name: None
    lg.record_session = lambda name, price, xp=0: None
    lg._refresh_gui = lambda: None
    lg._sleep = lambda s: True
    lg._ctrl1 = lambda: None
    return lg


def picks(events):
    return [e for e in events if not e.startswith("log:")]


class CycleTests(unittest.TestCase):
    def run_loop(self, game, moves, mode="focus", **kw):
        from unittest import mock
        lg = make_logic(game, moves, mode, **kw)
        with mock.patch.object(L.time, "sleep", lambda s: None):       # the fake game never needs waiting for
            L.LibraryLogic._library_loop(lg)
        return lg

    def test_movement_dialog_clicks_minigame_repeat(self):
        game = FakeGame(["Rift Snatch", "Mana Wisp"], {"Rift Snatch": 2, "Mana Wisp": 1})
        lg = self.run_loop(game, ["Rift Snatch", "Mana Wisp"])
        self.assertEqual(picks(game.events), [
            "MOVE", "TIER", "PICK Rift Snatch", "MINIGAME",        # walk -> dialog -> clicks -> minigame
            "STUDY AGAIN", "MINIGAME",                               # focus: study again until the move is done
            "LEAVE",                                                 # no Study again button -> leave
            "MOVE", "TIER", "PICK Mana Wisp", "MINIGAME",           # repeat: Rift Snatch is gone from the list
            "LEAVE",
            "MOVE", "TIER",                                          # repeat: nothing left in the list -> done
        ])
        self.assertEqual(lg.moves(), [])                          # both gone from the list -> removed

    def test_start_never_checks_the_screen_before_walking(self):
        game = FakeGame(["Rift Snatch"], {"Rift Snatch": 1})
        self.run_loop(game, ["Rift Snatch"])
        self.assertEqual(game.screen_checks_before_first_walk, 0)
        self.assertEqual(picks(game.events)[0], "MOVE")

    def test_missing_move_never_seen_in_the_list_is_kept(self):
        # Rift Snatch isn't in the list and the last list didn't have it either: nothing says it maxed (lag / a
        # slow list), so it's read again (and finally stops) - it is NOT removed.
        game = FakeGame(["Mana Wisp"], {"Mana Wisp": 1})
        lg = self.run_loop(game, ["Rift Snatch", "Mana Wisp"])
        self.assertNotIn("PICK Mana Wisp", picks(game.events))
        self.assertIn("Rift Snatch", [m["name"] for m in lg.moves()])
        self.assertTrue(any("isn't in the wisp's list" in e for e in game.events))   # a clear stop reason

    def test_gone_since_the_last_list_is_removed(self):
        game = FakeGame(["Rift Snatch", "Mana Wisp"], {"Rift Snatch": 1, "Mana Wisp": 1})
        lg = self.run_loop(game, ["Rift Snatch", "Mana Wisp"])
        ev = picks(game.events)
        # Rift Snatch was in the list (picked from it), then it's gone -> removed from Moves -> Mana Wisp next
        self.assertEqual(ev[:9], ["MOVE", "TIER", "PICK Rift Snatch", "MINIGAME", "LEAVE",
                                  "MOVE", "TIER", "PICK Mana Wisp", "MINIGAME"])
        self.assertTrue(any("Rift Snatch is gone from the wisp's list" in e for e in game.events))

    def test_remembered_list_from_before_counts(self):
        # The last list (an earlier run / Sync) had Rift Snatch; now it's gone -> removed right away.
        game = FakeGame(["Mana Wisp"], {"Mana Wisp": 1})
        lg = self.run_loop(game, ["Rift Snatch", "Mana Wisp"], last_list=["Rift Snatch", "Mana Wisp"])
        self.assertEqual(picks(game.events)[:4], ["MOVE", "TIER", "PICK Mana Wisp", "MINIGAME"])
        self.assertNotIn("Rift Snatch", [m["name"] for m in lg.moves()])

    def test_unticked_move_is_never_touched(self):
        game = FakeGame(["Mana Wisp"], {"Mana Wisp": 1})
        lg = self.run_loop(game, ["Rift Snatch", "Mana Wisp"], last_list=["Rift Snatch", "Mana Wisp"],
                           unticked=("Rift Snatch",))
        rift = next(m for m in lg.moves() if m["name"] == "Rift Snatch")
        self.assertFalse(rift["enabled"])

    def test_a_wrongly_removed_move_comes_back(self):
        lg = make_logic(FakeGame([], {}), ["Rift Snatch"], last_list=["Rift Snatch"])
        lg._compare_with_last_list(["Mana Wisp"], complete=True)      # a bad read: Rift Snatch "gone"
        self.assertNotIn("Rift Snatch", [m["name"] for m in lg.moves()])
        lg.upsert_rows(["Rift Snatch", "Mana Wisp"])                 # next full read sees it again
        lg._compare_with_last_list(["Rift Snatch", "Mana Wisp"], complete=True)
        self.assertIn("Rift Snatch", [m["name"] for m in lg.moves() if m["enabled"]])

    def test_misread_level_text_doesnt_retire_a_move(self):
        # The brackets come out as garbage ("Ly O. 6%" / cut off): the name alone still finds the move.
        game = FakeGame(["Paint Magic: Stormwash"], {"Paint Magic: Stormwash": 1},
                        row_text=lambda n: f"{n} (Ly O. 6%")
        lg = self.run_loop(game, ["Paint Magic: Stormwash"])
        self.assertIn("PICK Paint Magic: Stormwash", picks(game.events))
        self.assertNotIn("log: Paint Magic: Stormwash isn't in the list any more - it's maxed.",
                         game.events[:game.events.index("PICK Paint Magic: Stormwash")])

    def test_one_bad_read_of_the_list_doesnt_retire_a_move(self):
        game = FakeGame(["Paint Magic: Triptych"], {"Paint Magic: Triptych": 1}, hide_once={"Paint Magic: Triptych"})
        self.run_loop(game, ["Paint Magic: Triptych"])
        self.assertEqual(picks(game.events)[:4], ["MOVE", "TIER", "PICK Paint Magic: Triptych", "MINIGAME"])

    def test_rotate_leaves_after_each_study(self):
        game = FakeGame(["Rift Snatch", "Mana Wisp"], {"Rift Snatch": 1, "Mana Wisp": 1})
        self.run_loop(game, ["Rift Snatch", "Mana Wisp"], mode="rotate")
        ev = picks(game.events)
        self.assertNotIn("STUDY AGAIN", ev)
        self.assertEqual(ev[:5], ["MOVE", "TIER", "PICK Rift Snatch", "MINIGAME", "LEAVE"])


class MinigameEndTests(unittest.TestCase):
    """The minigame ends on "Study finished" (or the minigame screen gone), never on the timer bar - on a tester's
    1902x1070 window the timer read 0 every frame and studies ended after 3 s."""

    def run_minigame(self, frames_for):
        import cv2
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frames")
        study = cv2.imread(os.path.join(here, "study_tester_live.png"))
        results = cv2.imread(os.path.join(here, "results_village_0141.jpg"))
        if study is None or results is None:
            self.skipTest("frames missing")
        import time as _t
        lg = make_logic(FakeGame([], {}), [])
        vp = G.Viewport([0, 0, study.shape[1], study.shape[0]])
        t0 = _t.perf_counter()
        rvp = G.Viewport([0, 0, results.shape[1], results.shape[0]])
        lg.utils = types.SimpleNamespace(capture_screen_bgr=lambda r: study if _t.perf_counter() - t0 < frames_for
                                         else cv2.resize(results, (study.shape[1], study.shape[0])))
        lg._learn_arrow = lambda vp: None
        lg._click_clover = lambda x, y: (True, True)
        lg._alive_fn = lambda: _t.perf_counter() - t0 < 20
        L.LibraryLogic.play_minigame(lg, vp)
        return _t.perf_counter() - t0

    def test_timer_reading_zero_doesnt_end_the_minigame(self):
        took = self.run_minigame(5.0)
        self.assertGreaterEqual(took, 5.0)                       # kept going while the study was on screen
        self.assertLess(took, 8.0)                               # and stopped once the results showed


class DialogueSafetyTests(unittest.TestCase):
    """A tester's video: Skip was read, the wisp finished typing while the mouse slid over, and the click landed on
    "[Class Reset]" (it takes Skip's spot). Then the wisp asked "Are you sure?" ([Nod] / Nah.)."""

    COL = (800, 500, 980, 720)

    def make(self):
        import numpy as np
        lg = make_logic(FakeGame([], {}), [])
        lg.app.settings.set("library_button_col", {"size": [VP.W, VP.H], "rel": list(self.COL)})
        h, w = self.COL[3] - self.COL[1], self.COL[2] - self.COL[0]
        self.screen = np.full((h, w, 3), 90, np.uint8)                     # the world behind the column
        self.screen[10:40, 10:170] = (40, 35, 30)                          # the Skip button
        lg.utils = types.SimpleNamespace(capture_screen_bgr=lambda r: self.screen.copy())
        lg._rows_shot = (self.COL, self.screen.copy())                      # taken at the read
        self.pressed = []
        lg._click = lambda x, y, before_press=None: (self.pressed.append((x, y)) or True) \
            if before_press is None or before_press() else False
        return lg, {"text": "Skip", "x": 890, "y": 525, "y1": 518, "y2": 532}

    def test_skip_pressed_when_nothing_changed(self):
        lg, skip = self.make()
        self.screen[10:40, 10:170] = (40, 120, 40)                         # Skip lit up green under the mouse
        self.assertTrue(L.LibraryLogic._click_skip(lg, VP, skip))
        self.assertEqual(len(self.pressed), 1)

    def test_skip_not_pressed_when_the_options_appeared(self):
        lg, skip = self.make()
        self.screen[55:85, 10:170] = (40, 35, 30)                          # new buttons below Skip
        self.screen[100:130, 10:170] = (40, 35, 30)
        self.assertFalse(L.LibraryLogic._click_skip(lg, VP, skip))
        self.assertEqual(self.pressed, [])

    def test_are_you_sure_answers_nah_and_stops(self):
        lg, _ = self.make()
        rows = [{"text": "[Nod]", "x": 890, "y": 560}, {"text": "Nah.", "x": 890, "y": 600}]
        with self.assertRaises(L.StopLibrary):
            L.LibraryLogic._refuse_confirm(lg, rows)
        self.assertEqual(self.pressed, [(890, 600)])                        # Nah., never [Nod]

    def test_normal_rows_untouched(self):
        lg, _ = self.make()
        L.LibraryLogic._refuse_confirm(lg, [{"text": t, "x": 1, "y": i} for i, t in enumerate(TIER_ROWS)])
        self.assertEqual(self.pressed, [])


if __name__ == "__main__":
    unittest.main()
