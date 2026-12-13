"""Library macro: trains spells with the Clover Training study minigame.

Flow (the player's design): F6 -> walk the recorded route -> E -> "[Clover Training]" (T1) or
"[Clover Training T2]" (T2) -> pick the move -> play the minigame -> results screen:
  focus  : "Study again (N Gold)" until "Last clover level reached" -> Leave -> walk -> next move
  rotate : Leave after N sessions -> walk -> next move
  "Not enough Gold" -> Leave -> stop.
Every screen is recognised by things that never change (black bars, the dialogue box, the results
modal, fixed button texts) - see library_vision.py. Coordinates come from geom.py.
"""
import os
import time
import threading

import cv2

import geom as G
import library_vision as V
from route_nav import RouteNav
from utils import RobloxInputDriver, is_roblox_title
from settings import get_base_path

STUDY_SECONDS = 45.0
# Clover clicks: Roblox only sees the cursor over a clover a frame or two after it got there, so the cursor
# slides in, rests, then clicks with a hold Roblox can't miss. (A jump + instant click was often ignored.)
CLOVER_GLIDE = 0.04      # s to slide to the clover
CLOVER_HOVER_MAX = 0.25  # s of 1 px relative nudges at most, waiting for the cursor to turn into a hand
CLOVER_HOLD = 0.045      # s the button stays down
CLOVER_RECLICK = 0.4     # s before the same spot is clicked again
# Dialogue and results buttons: the same hover-then-click, slower (nothing is racing a timer there).
BUTTON_GLIDE = 0.12
BUTTON_HOVER_MAX = 0.6
BUTTON_HOLD = 0.06
CONFIRM_QUICK = 1.5      # s after picking a move with only the quick minigame check (no slow text reads)
TIERS = ("t1", "t2")
MODES = ("focus", "rotate")
LOCATIONS = ("spatial_library", "castle")


class StopLibrary(Exception):
    """A clean stop with a reason for the player (out of gold, all maxed, wrong NPC...)."""


class StepFailed(Exception):
    """A step didn't work; the loop retries from the start (3 times per step at most)."""


class LibraryLogic(RouteNav):

    ROUTES_DIRNAME = "routes_library"
    BUILTIN_ROUTE = "VunVun's route"
    BUILTIN_DIR = os.path.join("builtin_routes", "library")
    ACTIVE_ROUTE_KEY = "library_active_route"
    USE_ALIGNMENT = False
    ROUTE_TARGET = "wisp"
    E_MARKS_TARGET = False

    DEFAULT_CLOVER_COLORS = {"gold": (255, 180, 51), "silver": (164, 178, 178), "bronze": (198, 62, 37)}
    DEFAULT_CLOVER_TOLERANCES = {"gold": 5, "silver": 5, "bronze": 5}

    def __init__(self, app):
        super().__init__(app)
        self.studying = threading.Event()
        self._alive_fn = lambda: self.running
        self._run_id = 0
        self._chat_hidden = False
        self._arrow = 0
        self._reset_run()

    def _reset_run(self):
        self.target = None
        self.price = None
        self.sessions_on_move = 0
        self._after_leave = False
        self._rotating = False
        self._open_retried = False
        self._study_name = None
        self._results_unread = 0
        self._skip_note = 0.0
        self._picked = None
        self._arrow_tried = False
        self._missing = {}

    # ------------------------------------------------------------------------------------------------------
    # small helpers
    # ------------------------------------------------------------------------------------------------------
    def alive(self):
        return bool(self._alive_fn())

    def _sleep(self, seconds):
        end = time.perf_counter() + seconds
        while self.alive() and time.perf_counter() < end:
            time.sleep(min(0.05, max(0.0, end - time.perf_counter())))
        return self.alive()

    def cfg(self, key, default=None):
        v = self.app.settings.get(key, default)
        return default if v is None else v

    def _int_cfg(self, key, default):
        try:
            return int(float(self.cfg(key, default)))
        except (TypeError, ValueError):
            return default

    def roblox_client_region(self):
        now = time.time()
        cache = getattr(self, "_client_cache", None)
        if cache and now - cache[0] < 1.0:
            return list(cache[1])
        region = None
        try:
            import pywinctl
            windows = [w for w in pywinctl.getAllWindows() if is_roblox_title(w.title)]
            if windows:
                active = pywinctl.getActiveWindow()
                w = active if active and is_roblox_title(active.title) else windows[0]
                f = w.getClientFrame()
                if f.right - f.left > 50 and f.bottom - f.top > 50:
                    region = [int(f.left), int(f.top), int(f.right), int(f.bottom)]
        except Exception:
            pass
        region = region or list(self.get_roblox_window_region())
        self._client_cache = (now, region)
        return list(region)

    def vp(self):
        return G.Viewport(self.roblox_client_region())

    def grab(self):
        vp = self.vp()
        return self.utils.capture_screen_bgr(vp.rect), vp

    def screen_state(self):
        """The minigame and its results are known by their fixed texts ('Close the book', 'Study finished').
        Anything else is the world or the dialogue - and the dialogue is told by reading its buttons (no health
        bar / colour guess: when the HUD goes away on the path, the dialogue is what comes first)."""
        img, vp = self.grab()
        st = V.classify(img, vp)
        if st in (V.WORLD, V.DIALOGUE, V.TRANSITION):
            st = V.DIALOGUE if self._dialogue_texts(vp) else V.WORLD
        return st, img, vp

    def _quick_state(self):
        """Minigame / results / anything else, by the fixed texts only (~15 ms, no text reading)."""
        img, vp = self.grab()
        return V.classify(img, vp)

    def _dialogue_texts(self, vp):
        """The words on the dialogue's buttons (empty = no dialogue), mouse untouched. Once the column is known for
        this window size only the column is read (quick - this runs all the time while walking)."""
        return [t for t, *_ in V.group_lines(self._column_lines(vp, refind=False)) if len(V.norm(t)) >= 3]

    # --- where the dialogue's buttons are: FOUND on the whole window, never assumed --------------------------------
    def _read_window(self, vp):
        """Every line of text on the whole Roblox window (screen coordinates). The top strip is skipped: the macro's
        own status badge sits there and repeats the log."""
        r = vp.rect
        try:
            lines = self.utils.get_text_from_region(r, upscale=1)
        except Exception:
            return []
        top = r[1] + 0.12 * vp.H
        out = []
        for box, text, conf in lines:
            box = [[p[0] + r[0], p[1] + r[1]] for p in box]
            if float(conf) >= 0.3 and text.strip() and sum(p[1] for p in box) / len(box) > top:
                out.append((box, text, conf))
        return out

    def _saved_column(self, vp):
        """The button column remembered for this window size (it only moves when the window size changes)."""
        c = self.cfg("library_button_col") or {}
        if c.get("size") == [vp.W, vp.H] and len(c.get("rel") or []) == 4:
            x1, y1, x2, y2 = c["rel"]
            return (vp.left + x1, vp.top + y1, vp.left + x2, vp.top + y2)
        return None

    def _find_column(self, vp, lines=None):
        """Read the whole window and find the button column by the buttons that never change (Nevermind, Skip,
        [Clover Training], [Class Reset]...). Remembered per window size. None if no such button is showing."""
        lines = self._read_window(vp) if lines is None else lines
        col = V.button_column(lines, vp.rect)
        if col:
            self.app.settings.set("library_button_col", {
                "size": [vp.W, vp.H], "rel": [col[0] - vp.left, col[1] - vp.top, col[2] - vp.left, col[3] - vp.top]})
        return col, lines

    def _column_lines(self, vp, refind=True):
        """OCR lines of the dialogue's buttons. Reads the remembered column (quick); if that's unknown - or empty while
        buttons are expected (refind) - reads the whole window and finds the column again. [] = no dialogue."""
        col = self._saved_column(vp)
        if col:
            lines = [ln for ln in self._ocr_abs(vp, col) if V.in_column(ln[0], col, ln[1])]
            if lines or not refind:
                return lines
        col, lines = self._find_column(vp)
        if not col:
            if not refind:
                return []
            # No fixed button in sight (e.g. a move list scrolled away from "Nevermind." and the column never seen
            # on this window size): read where the buttons sit in the reference layout.
            r = tuple(vp.arect(G.OPTIONS_COL))
            return [ln for ln in self._ocr_abs(vp, r) if V.in_column(ln[0], r, ln[1])]
        return [ln for ln in lines if V.in_column(ln[0], col, ln[1])]

    def _ocr_abs(self, vp, rect, upscale=2):
        """OCR of a screen rectangle (bigger enlargement for small windows, like _ocr)."""
        upscale = min(4, max(upscale, round(upscale / max(vp.s, 0.25))))
        r = [int(v) for v in rect]
        try:
            return [([[p[0] + r[0], p[1] + r[1]] for p in box], text, conf)
                    for box, text, conf in self.utils.get_text_from_region(r, upscale=upscale)]
        except Exception:
            return []

    def _col_rect(self, vp):
        """The button column (found), or where it sits in the reference layout if it was never found yet."""
        return self._saved_column(vp) or tuple(vp.arect(G.OPTIONS_COL))

    def _body_text(self, vp):
        """The NPC's text next to the buttons (where the price is). With the column known for this window size only
        the part around it is read (the NPC's text sits just left of the buttons) - a lot quicker than the whole
        window. If no button shows in that part, the whole window is read and the column found again."""
        col = self._saved_column(vp)
        if col:
            width = col[2] - col[0]
            r = [int(max(vp.left, col[0] - 4 * width - 0.02 * vp.W)), int(max(vp.top + 0.12 * vp.H, col[1] - 0.05 * vp.H)),
                 int(col[2]), int(vp.top + vp.H)]
            try:
                # Smaller window than the reference = smaller text: enlarge x2 (cheap on this small part) so the
                # top button and the NPC's first line are still read.
                raw = self.utils.get_text_from_region(r, upscale=2 if vp.s < 0.99 else 1)
            except Exception:
                raw = []
            lines = [([[p[0] + r[0], p[1] + r[1]] for p in box], text, conf) for box, text, conf in raw
                     if float(conf) >= 0.3 and text.strip()
                     and (r[0] <= vp.left or min(p[0] for p in box) > 3)]     # cut at the left edge = not the NPC's
            if any(V.in_column(box, col, t) for box, t, *_ in lines):
                return V.dialogue_body_text(lines, col)
        col, lines = self._find_column(vp)
        if not col:
            col = self._saved_column(vp)
        return V.dialogue_body_text(lines, col)

    def _read_price(self, vp, timeout=4.0):
        """The price in the NPC's reply (it types the reply out, so read until it's there)."""
        end = time.perf_counter() + timeout
        text = ""
        while self.alive():
            text = self._body_text(vp)
            if V.parse_price(text) is not None or time.perf_counter() >= end:
                return text
            time.sleep(0.25)
        return text

    def _wait_state(self, ok, timeout, poll=0.1):
        end = time.perf_counter() + timeout
        st = None
        while self.alive():
            st = self.screen_state()[0]
            if ok(st) or time.perf_counter() >= end:
                return st
            time.sleep(poll)
        return st

    def _tap(self, key, hold=0.05):
        from utils import press_key
        with RobloxInputDriver._lock:
            press_key(key, True)
            time.sleep(hold)
            press_key(key, False)

    def _park(self, vp=None):
        vp = vp or self.vp()
        RobloxInputDriver.move_to(*vp.pt(*G.PARK))

    def _click(self, x, y, before_press=None):
        """A dialogue / results button: the same click as the clovers (slide in, nudge until Roblox shows the
        hand, press in place) - just slower, since a missed button costs more than a missed clover.
        before_press: checked right before the press; False = don't press (returns False)."""
        if not self.alive():
            raise StepFailed("stopped")                  # F6 wins: never click after Stop
        if not self._arrow and not self._arrow_tried:
            self._arrow_tried = True          # once per run: on a PC where the cursor can't be read, don't keep trying
            self._learn_arrow(self.vp())
        ok, _ = self._hover_click(x, y, glide=BUTTON_GLIDE, hover_max=BUTTON_HOVER_MAX, hold=BUTTON_HOLD,
                                  before_press=before_press)
        if ok == "guard":
            return False
        if ok is None:
            raise StepFailed("stopped")
        if not ok:
            raise StepFailed("click skipped - Roblox wasn't the window in front")
        return True

    def _ocr(self, vp, nrect, upscale=2):
        # A smaller Roblox window means smaller text: enlarge more so the reader sees it at full-size quality
        # (snapped, 750 px tall -> x3). Capped at 4 to keep it quick.
        upscale = min(4, max(upscale, round(upscale / max(vp.s, 0.25))))
        r = vp.arect(nrect)
        out = []
        for box, text, conf in self.utils.get_text_from_region(r, upscale=upscale):
            out.append(([[p[0] + r[0], p[1] + r[1]] for p in box], text, conf))
        return out

    def _text(self, vp, nrect, upscale=2):
        lines = self._ocr(vp, nrect, upscale)
        return " ".join(row[0] for row in V.group_lines(lines))

    def _stable_text(self, vp, nrect, timeout, need=None):
        end = time.perf_counter() + timeout
        last = None
        text = ""
        while self.alive():
            text = self._text(vp, nrect)
            if text and text == last and (need is None or need(text)):
                return text
            if time.perf_counter() >= end:
                return text
            last = text
            time.sleep(0.25)
        return text

    # ------------------------------------------------------------------------------------------------------
    # dialogue buttons
    # ------------------------------------------------------------------------------------------------------
    def option_rows(self, vp=None):
        """The dialogue's buttons: [{"text", "x", "y", "y1", "y2"}], x = the middle of the button column.
        A picture of the column is kept from the moment of the read (`_rows_shot`) - the Skip guard compares
        against it. If the wisp is asking "Are you sure?" ([Nod] / Nah. - the Class Reset question) the macro
        answers Nah. and stops."""
        vp = vp or self.vp()
        self._park(vp)
        time.sleep(0.05)
        rect = tuple(int(v) for v in self._col_rect(vp))
        self._rows_shot = (rect, self.utils.capture_screen_bgr(list(rect)))
        lines = self._column_lines(vp)
        if not lines:
            return []
        col = self._col_rect(vp)
        cx = (col[0] + col[2]) // 2
        rows = [{"text": t, "x": cx, "y": int((y1 + y2) / 2), "y1": int(y1), "y2": int(y2)}
                for t, x1, y1, x2, y2 in V.group_lines(lines)]
        if rows:
            self._rows_seen = (tuple(vp.rect), rows)
        self._refuse_confirm(rows)
        return rows

    def _refuse_confirm(self, rows):
        """The wisp's "Are you sure?" ([Nod] / Nah.) only comes after "[Class Reset]" - never part of the run.
        Answer Nah. and stop, whatever led here."""
        nah = next((r for r in rows if V.norm(r["text"]) == "nah"), None)
        if not nah or not any(V.norm(r["text"]) in ("nod", "inod") for r in rows):
            return
        self.app.log("The wisp is asking 'Are you sure?' ([Nod] / Nah.) - that's the Class Reset question. "
                     "Clicking Nah.")
        try:
            self._click(nah["x"], nah["y"])
        except StepFailed:
            pass
        raise StopLibrary("the wisp asked 'Are you sure?' (Class Reset) - the macro answered Nah. and stopped. "
                          "Check your class, then start again.")

    def _click_skip(self, vp, skip):
        """Click Skip - but only if no other button appeared since the read. When the wisp finishes typing, the
        Skip button turns into the first option in the same spot (at the wisp's menu that's "[Class Reset]";
        after the tier, the first move). Right before pressing, the column is compared with the picture taken
        at the read, leaving out Skip's own button (it lights up under the mouse): anything new there = no press.
        Returns True if Skip was pressed."""
        shot = getattr(self, "_rows_shot", None)
        if not shot or shot[1] is None:
            return False
        rect, before = shot
        h = max(4, skip["y2"] - skip["y1"])
        pad = max(vp.px(14), h)
        top, bottom = int(skip["y1"] - pad - rect[1]), int(skip["y2"] + pad - rect[1])

        def unchanged():
            if tuple(int(v) for v in self._col_rect(vp)) != rect:
                return False
            now = self.utils.capture_screen_bgr(list(rect))
            if now is None or now.shape != before.shape:
                return False
            parts = [(before[:max(0, top)], now[:max(0, top)]), (before[max(0, bottom):], now[max(0, bottom):])]
            return not any(a.size and V.column_changed(a, b) for a, b in parts)
        return self._click(skip["x"], skip["y"], before_press=unchanged)

    def stable_rows(self, timeout=4.0, vp=None):
        vp = vp or self.vp()
        end = time.perf_counter() + timeout
        last_key, rows = None, []
        while self.alive():
            rows = self.option_rows(vp)
            skip = next((r for r in rows if V.is_skip(r["text"])), None)
            if skip:
                if self._click_skip(vp, skip):
                    time.sleep(0.3)
                elif time.perf_counter() >= end:      # Skip held back (guard) for the whole wait: give up
                    return []
                continue
            key = tuple(V.norm(r["text"]) for r in rows)
            if rows and key == last_key:
                return rows
            if time.perf_counter() >= end:
                return rows
            last_key = key
            time.sleep(0.15)
        return rows

    def _skip_reply(self, vp, timeout=4.0):
        """Right after a click in the dialogue the NPC types its reply with a "Skip" button: click Skip
        until the next buttons (the move list) are showing. Only a move row counts as "the list is here" - a
        "Nevermind." can still be the old tier menu's (it shows once the menu was scrolled down to T2)."""
        end = time.perf_counter() + timeout
        clicked = 0
        while self.alive() and time.perf_counter() < end:
            rows = self.option_rows(vp)
            skip = next((r for r in rows if V.is_skip(r["text"])), None)
            if skip:
                if self._click_skip(vp, skip):
                    clicked += 1
                    time.sleep(0.3)
                continue
            if V.list_open(r["text"] for r in rows):
                break
            time.sleep(0.15)
        if clicked:
            self.app.log("Clicked Skip.")
        return clicked

    def _col_crop(self, vp):
        return self.utils.capture_screen_bgr(list(self._col_rect(vp)))

    def _settle(self, vp, timeout=1.2):
        """Wait until the option list stops moving (Roblox scrolls smoothly, a bit after the wheel)."""
        end = time.perf_counter() + timeout
        prev = self._col_crop(vp)
        while self.alive() and time.perf_counter() < end:
            time.sleep(0.08)
            cur = self._col_crop(vp)
            if not V.column_changed(prev, cur):
                return True
            prev = cur
        return False

    def _scroll_point(self, vp):
        """Where the wheel turns: on a button the macro just read (the middle one) - so it always scrolls the list.
        The middle of the column's area isn't safe: that area reaches above the buttons, and the wheel over the
        world zooms the camera (into first person, then the mouse turns it). None = no button read yet."""
        seen = getattr(self, "_rows_seen", None)
        if not seen or seen[0] != tuple(vp.rect) or not seen[1]:
            return None
        rows = seen[1]
        r = rows[len(rows) // 2]
        return r["x"], r["y"]

    def _scroll(self, vp, notches):
        """Wheel `notches` (> 0 = up) one at a time over the option list, letting it settle after each."""
        pt = self._scroll_point(vp)
        if pt is None:
            self.option_rows(vp)
            pt = self._scroll_point(vp)
            if pt is None:
                self.app.log("   no dialogue button read - not turning the wheel (it would zoom the camera).")
                return
        x, y = pt
        step = 1 if notches > 0 else -1
        for _ in range(abs(int(notches))):
            if not self.alive():
                return
            with RobloxInputDriver._lock:
                RobloxInputDriver.glide_to(x, y, 0.08)
                time.sleep(0.03)
                RobloxInputDriver.wheel(step)
            time.sleep(0.12)
            self._settle(vp)

    def _scroll_to_top(self, vp, max_notches=25):
        for _ in range(max_notches):
            if not self.alive():
                return False
            before = self._col_crop(vp)
            self._scroll(vp, +1)
            if not V.column_changed(before, self._col_crop(vp)):
                return True
        return False

    def _rows_back(self, vp, tries=12):
        """The list can be scrolled past its last row (empty space). Wheel up until buttons show again."""
        rows = self.option_rows(vp)
        for _ in range(tries):
            if rows or not self.alive():
                break
            self._scroll(vp, +1)
            rows = self.option_rows(vp)
        return rows

    def scan_list(self, vp, want=None):
        """Scroll to the top, then one wheel notch at a time down to "Nevermind.".
        Returns (row of the wanted move or None, [names seen], whether the list was read down to Nevermind).
        Only names are read - never levels."""
        self._scroll_to_top(vp)
        seen, last_key, complete = [], None, False
        for _ in range(40):
            if not self.alive():
                break
            rows = self.option_rows(vp)
            if not rows:
                self._rows_back(vp)
                break
            for r in rows:
                name = V.move_name(r["text"])
                if not name:
                    continue
                if V.best_move(name, seen) is None:
                    seen.append(name)
                if want and want(name):
                    r["name"] = name
                    return r, seen, False
            if any(V.is_nevermind(r["text"]) for r in rows):
                complete = True
                break
            key = tuple(V.norm(r["text"]) for r in rows)
            if key == last_key:
                complete = True          # the bottom: scrolling no longer changes anything
                break
            last_key = key
            self._scroll(vp, -1)
        return None, seen, complete

    def _compare_with_last_list(self, seen, complete):
        """The game removes a maxed move from the wisp's list. So: a move that was in the last list read but
        isn't in this one is done - it's taken out of Moves. If that was a misread, the next full read sees it
        again and upsert_rows() puts it back (a ticked move only - an unticked one is never touched, so a misread
        can't switch it back on). Only a complete read (down to Nevermind) can show that something is gone; any
        read updates the last list with what it saw. Returns the names taken out."""
        last = [n for n in (self.cfg("library_last_list") or []) if n]
        gone = []
        if complete:
            for n in last:
                if V.best_move(n, seen) is not None:
                    continue
                m = self._find_move(self.moves(), n)
                if m is not None and not m.get("enabled"):
                    continue                              # unticked: left as it is
                # The last list holds names as they were READ (a misread like "lanaBullet" is possible), so
                # remove the saved move it matches, not the read text - else the real move stays in Moves.
                name = m.get("name", n) if m is not None else n
                gone.append(name)
                self.app.log(f"{name} is gone from the wisp's list (maxed) - removed from Moves.")
                self.app.settings.mutate(lambda st, k=V.norm(name): st.__setitem__(
                    "library_moves", [x for x in st.get("library_moves", []) if V.norm(x.get("name", "")) != k]))
            if gone:
                self._refresh_gui()
            keep = list(seen)
        else:
            # A partial read (stopped at the wanted move): what it saw is still there, the rest stays as it was.
            keep = list(seen) + [n for n in last if V.best_move(n, seen) is None]
        if seen:
            self.app.settings.set("library_last_list", keep)
        return gone

    def _leave_dialogue(self, vp=None):
        """Click "Nevermind." (scrolling down to it) and wait until the dialogue is gone."""
        vp = vp or self.vp()
        for _ in range(24):
            if not self.alive():
                return False
            # Buttons first: at the bottom of a scrolled move list the remembered column can read empty while the
            # dialogue is still up (1104x750) - "closed" only when no button shows AND the screen says so.
            rows = self.option_rows(vp)
            if not rows and self.screen_state()[0] != V.DIALOGUE:
                return True
            never = next((r for r in rows if V.is_nevermind(r["text"])), None)
            if never:
                self._click(never["x"], never["y"])
                st = self._wait_state(lambda s: s != V.DIALOGUE, 3.0)
                return st != V.DIALOGUE
            leave = next((r for r in rows if V.norm(r["text"]) == "leave"), None)
            if leave:
                self._click(leave["x"], leave["y"])
                return self._wait_state(lambda s: s != V.DIALOGUE, 3.0) != V.DIALOGUE
            if rows:
                self._scroll(vp, -1)
            elif not self._rows_back(vp, tries=6):
                time.sleep(0.4)
        return False

    # ------------------------------------------------------------------------------------------------------
    # moves list, stats
    # ------------------------------------------------------------------------------------------------------
    def moves(self):
        lst = self.app.settings.get("library_moves")
        if not isinstance(lst, list):
            lst = []
            self.app.settings.set("library_moves", lst)
        return lst

    def _find_move(self, lst, name):
        n = V.norm(name)
        hit = V.best_move(name, [m.get("name", "") for m in lst])
        return next((m for m in lst if m.get("name", "") == hit), None) if hit else None

    def candidates(self):
        return [m for m in self.moves() if m.get("enabled") and not m.get("maxed")]

    def pick_target(self, after=None):
        cands = self.candidates()
        if not cands:
            return None
        if after is not None:
            order = self.moves()
            try:
                i = next(k for k, m in enumerate(order) if m is after or V.same_move(m.get("name", ""), after.get("name", "")))
            except StopIteration:
                i = -1
            later = [m for m in order[i + 1:] if m in cands]
            if later:
                return later[0]
        return cands[0]

    def upsert_rows(self, rows):
        """Save what the wisp listed. A move seen for the first time is trained (ticked); a move the player
        unticked stays ignored on every later read."""
        now = time.strftime("%Y-%m-%d %H:%M")

        def fn(st):
            lst = st.setdefault("library_moves", [])
            for name in rows:
                e = self._find_move(lst, name)
                if e is None:
                    lst.append({"name": name, "enabled": True,
                                "maxed": False, "last_seen": now})
                else:
                    # Keep the saved name: a later misread ('Mana Shcath') must not replace a good one.
                    e.update(maxed=False, last_seen=now)
        self.app.settings.mutate(fn)
        self._refresh_gui()

    def set_move(self, name, **values):
        def fn(st):
            e = self._find_move(st.setdefault("library_moves", []), name)
            if e is not None:
                e.update(values)
        self.app.settings.mutate(fn)
        self._refresh_gui()

    def _refresh_gui(self):
        fn = getattr(self.app, "refresh_library_moves", None)
        try:
            if fn:
                self.app.root.after(0, fn)
            self.app.root.after(0, self.app.update_gold_display)
        except Exception:
            pass

    def lifetime_gold(self):
        st = self.app.settings
        life = st.get("lifetime_gold")
        if life is None:
            stats = st.get("library_stats") or {}
            life = max(int(st.get("total_gold", 0) or 0),
                       sum(int((v or {}).get("gold", 0) or 0) for v in stats.values()))
        return int(life)

    def spells_gold(self):
        return sum(int((v or {}).get("gold", 0) or 0) for v in (self.app.settings.get("library_stats") or {}).values())

    def record_session(self, name, price, xp=0):
        life = self.lifetime_gold()

        def fn(st):
            st["lifetime_gold"] = life + int(price or 0)
            st["total_gold"] = int(st.get("total_gold", 0) or 0) + int(price or 0)
            stats = st.setdefault("library_stats", {})
            e = stats.setdefault(name or "?", {"gold": 0, "studies": 0, "xp": 0})
            e["gold"] = int(e.get("gold", 0) or 0) + int(price or 0)
            e["studies"] = int(e.get("studies", 0) or 0) + 1
            e["xp"] = int(e.get("xp", 0) or 0) + int(xp or 0)
        self.app.settings.mutate(fn)
        self._refresh_gui()

    def reset_spells_gold(self, name=None):
        life = self.lifetime_gold()

        def fn(st):
            st.setdefault("lifetime_gold", life)
            stats = st.setdefault("library_stats", {})
            for k in ([name] if name else list(stats)):
                if k in stats:
                    stats[k] = {"gold": 0, "studies": 0, "xp": 0}
        self.app.settings.mutate(fn)

    # ------------------------------------------------------------------------------------------------------
    # pop-ups and chat
    # ------------------------------------------------------------------------------------------------------
    def handle_ok_popup(self, fast=False):
        # Never let the pop-up scanner take the mouse while clovers are being clicked.
        if self.studying.is_set():
            return False
        return super().handle_ok_popup(fast)

    def toggle_chat(self, why):
        pos = self._region("chat_button", [0, 0])
        if not self.app.settings.get("hide_chat_in_minigame") or not pos or not any(pos):
            return
        if why == "hide":
            if self._chat_hidden:
                return
            self._chat_hidden = True
        elif not self._chat_hidden:
            return
        else:
            self._chat_hidden = False
        with RobloxInputDriver._lock:
            self.human_click(*pos, duration=0.12)
            self._park()
            time.sleep(0.6)
        self.app.log("Chat hidden for the minigame." if why == "hide" else "Chat shown again.")

    def _ctrl1(self):
        from utils import scan_key, press_key
        with RobloxInputDriver._lock:
            scan_key(0x1D, True)
            time.sleep(0.05)
            press_key("1", True)
            time.sleep(0.05)
            press_key("1", False)
            time.sleep(0.05)
            scan_key(0x1D, False)
        self.app.log("Pressed Ctrl+1 (after Leave).")
        self._sleep(0.5)

    # ------------------------------------------------------------------------------------------------------
    # the run
    # ------------------------------------------------------------------------------------------------------
    def main_loop(self):
        from logic_events import WATCHER
        WATCHER.hold("Library")
        try:
            self._library_loop()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.app.log(f"Library error: {e} - macro stopped.")
        finally:
            self.studying.clear()
            WATCHER.release("Library")
            try:
                self.toggle_chat("show")
            except Exception:
                pass
            self.running = False

    def _library_loop(self):
        self._run_id += 1
        me = self._run_id
        self._alive_fn = lambda: self.running and self._run_id == me
        self._reset_run()
        state, fails = "BEGIN", {}
        while self.alive():
            step = getattr(self, "_st_" + state.lower())
            try:
                nxt = step()
            except StopLibrary as e:
                self.app.log(f"Library stopped: {e}")
                break
            except StepFailed as e:
                if not self.alive():
                    break
                n = fails[state] = fails.get(state, 0) + 1
                self.app.log(f"{state.replace('_', ' ').title()}: {e} (try {n} of 3)")
                path = self.save_debug_shot(f"library_{state.lower()}")
                if path:
                    self.app.log(f"   what the macro saw: {path}")
                if n >= 3:
                    self.app.log(f"Library stopped: '{state.lower()}' failed 3 times in a row.")
                    break
                self._sleep(2 ** (n - 1))
                self.app.log("Backup: looking at the screen to see where we are...")
                state = "START"
                continue
            if nxt == "DONE":
                self.app.log("All selected moves are maxed (or nothing is ticked) - Library done.")
                if self.cfg("sound_when_done", False):
                    from utils import play_sound
                    play_sound("done")
                break
            if nxt == "STUDY":
                fails.clear()
            state = nxt

    # --- BEGIN: the path, no screen check -----------------------------------------------------------------------
    def _st_begin(self):
        """F6 always starts the path: walk to the wisp. Nothing on screen is checked here - working out where
        we are is only the backup (_st_start) after a step failed."""
        if not self.wait_for_roblox_focus():
            raise StopLibrary("Roblox isn't the window in front.")
        return self._prepare_target() or "MOVE"

    def _prepare_target(self):
        """Pick the move to train and log it. Returns "DONE" when nothing is left, else None."""
        if self.moves():
            self.target = self.target if (self.target and not self.target.get("maxed")) else self.pick_target()
            if self.target is None:
                return "DONE"
            self.app.log(f"Next move: {self.target['name']}")
            ignored = [m["name"] for m in self.moves() if not m.get("enabled")]
            if ignored:
                self.app.log("Ignored moves (not trained): " + ", ".join(ignored))
        else:
            self.app.log("No moves saved yet - they'll be read from the wisp's list.")
        return None

    # --- START = the BACKUP: only after a step failed ----------------------------------------------------------
    def _st_start(self):
        """Where are we? Only used after a step failed: a running study / its results (their fixed texts),
        an open dialogue (buttons read), otherwise follow the path again - walk to the wisp."""
        if not self.wait_for_roblox_focus():
            raise StopLibrary("Roblox isn't the window in front.")
        st = self.screen_state()[0]
        if st == V.LOADING:
            st = self._wait_state(lambda s: s != V.LOADING, 4.0)
        if st == V.STUDY:
            self.app.log("A study is already running - clicking clovers.")
            return "STUDY"
        if st == V.RESULTS:
            return "RESULTS"
        if st == V.DIALOGUE:
            return "RESET_DIALOGUE"
        return self._prepare_target() or "MOVE"

    # --- MOVE -------------------------------------------------------------------------------------------------
    def _play_route(self, back=False):
        name = (self.cfg("library_return_route", "") or "") if back else ""
        route = self.load_route(name) if name else None
        label = name
        if not route:
            route, label = self.load_route(), self.active_route()
        if not route:
            for b in self._builtins():
                route = self.load_route(b)
                if route:
                    label = b
                    break
        if not route:
            self.app.log("No route - assuming you're standing next to the wisp / librarian.")
            return False
        seg = route["segments"][0] if route["segments"] else route["return"]
        self.handle_ok_popup()
        self.app.log(f"Walking to the wisp (route '{label}')...")
        # The route is played as recorded, E presses included: when it was recorded, the dialogue opened on one
        # of those E presses and froze the character, so the rest of the walk did nothing. The same happens
        # here - the walk stops the moment the dialogue shows (otherwise it would walk on, past the wisp).
        opened = threading.Event()
        done = threading.Event()

        def watch():
            # Quick look first (~15 ms: the dialogue box's colour where the box sits), the slower button read only
            # to confirm it - the walk stops the moment the dialogue is really there.
            while not done.is_set() and self.alive():
                try:
                    img, vp = self.grab()
                    if V.classify(img, vp) == V.DIALOGUE and self._dialogue_texts(vp):
                        opened.set()
                        return
                except Exception:
                    pass
                time.sleep(0.1)

        def key_ok(key):
            # The route presses E several times (one of them opens the dialogue). Confirming the dialogue takes a
            # text read (~0.7 s) - longer than the gap to the route's next E, which then hits the open dialogue
            # ("Close what you already have open first."). So right before each E: if the dialogue box is on screen
            # (quick look), that E is left out and the walk ends here.
            if key != "e":
                return True
            try:
                img, vp = self.grab()
                if V.classify(img, vp) == V.DIALOGUE:
                    opened.set()
                    return False
            except Exception:
                pass
            return True
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            self.play_segment(seg, label="wisp", alive=lambda: self.alive() and not opened.is_set(), key_ok=key_ok)
        finally:
            done.set()
        if opened.is_set():
            self.app.log("The dialogue opened on the way - stopped walking.")
            return True
        self._wait_still(alive=self.alive)
        return False

    def _st_move(self):
        if self._play_route(back=self._after_leave):
            self._open_retried = False
            return "TIER"
        return "OPEN"

    # --- TALK TO THE WISP ----------------------------------------------------------------------------------------
    # The main path is a fixed order: walk -> E -> tier button -> move. Each step does its thing and then makes ONE
    # check for what should come next (with time to show up). Only when that check fails twice does the macro
    # look at the whole screen to work out where it is (START = the backup).
    def _check(self, what, ok, timeout, poll=0.15):
        """Wait up to `timeout` for ok() - the one check after a step."""
        end = time.perf_counter() + timeout
        while self.alive():
            try:
                if ok():
                    return True
            except (StepFailed, StopLibrary):
                raise
            except Exception:
                pass
            if time.perf_counter() >= end:
                break
            time.sleep(poll)
        self.app.log(f"   check: {what} - not yet")
        return False

    def _dialogue_up(self):
        return self.screen_state()[0] == V.DIALOGUE

    def _st_open(self):
        if self._dialogue_up():               # it opened right at the end of the walk
            self._open_retried = False
            return "TIER"
        for attempt in range(3):
            self._tap("e")
            if self._check("the dialogue opened", self._dialogue_up, 2.0):
                self._open_retried = False
                return "TIER"
        if not self._open_retried:
            self._open_retried = True
            self.app.log("The dialogue didn't open - walking the route again.")
            return "MOVE"
        self._open_retried = False
        raise StepFailed("couldn't talk to the wisp / librarian - check that the route ends right next to it")

    def _st_reset_dialogue(self):
        rows = self.stable_rows(2.5) or self._rows_back(self.vp(), tries=6)
        if not rows:
            st = self._wait_state(lambda s: s != V.DIALOGUE, 5.0)
            if st in (V.STUDY, V.RESULTS):
                return st
            if st == V.WORLD:
                return "OPEN"
            raise StepFailed("the dialogue shows no buttons")
        if any(V.tier_of(r["text"]) for r in rows) and not V.list_open(r["text"] for r in rows):
            return "TIER"
        self.app.log("A dialogue was already open - closing it to start clean. (read: "
                     + " | ".join(r["text"][:30] for r in rows) + ")")
        if self._leave_dialogue():
            return "OPEN"
        raise StepFailed("couldn't close the open dialogue")

    # --- SELECT_TIER ------------------------------------------------------------------------------------------
    def _want_tier(self):
        """The tier chosen in Setup -> Training (Start and Sync both use it)."""
        return "t2" if self.cfg("library_tier", "t1") == "t2" else "t1"

    def _find_tier_row(self, rows, want, vp):
        """The [Clover Training] / [Clover Training T2] button -> (row or None, rows last read).
        In a small window the last button (T2) can be cut off at the bottom: scroll a notch and look again."""
        row = next((r for r in rows if V.tier_of(r["text"]) == want), None)
        for _ in range(3):
            if row is not None or not any(V.tier_of(r["text"]) for r in rows):
                break
            self._scroll(vp, -1)
            rows = self.option_rows(vp) or rows
            row = next((r for r in rows if V.tier_of(r["text"]) == want), None)
        return row, rows

    def _st_tier(self):
        rows = self.stable_rows(5.0) or self._rows_back(self.vp(), tries=6)
        if not rows:
            raise StepFailed("no dialogue buttons showed up")
        if any(V.is_personal_bank(r["text"]) for r in rows):
            self._leave_dialogue()
            raise StopLibrary("that's the Personal Banker, not the wisp / librarian - check the route.")
        if V.list_open(r["text"] for r in rows):
            return "RESET_DIALOGUE"
        want = self._want_tier()
        row, rows = self._find_tier_row(rows, want, self.vp())
        if row is None:
            if not any(V.tier_of(r["text"]) for r in rows):
                self._leave_dialogue()
                raise StopLibrary("this NPC has no Clover Training option ("
                                  + " | ".join(r["text"][:30] for r in rows) + ")")
            raise StepFailed(f"couldn't find the {want.upper()} button")
        vp = self.vp()

        def moved_on():
            # The wisp answers (Skip), or the price / move list shows: the tier buttons are gone.
            now = self.option_rows(vp)
            return bool(now) and not any(V.tier_of(r["text"]) for r in now)
        for attempt in range(2):
            self.app.log(f"Clicking: {row['text']}" + (" (again)" if attempt else ""))
            self._click(row["x"], row["y"])
            if self._check("the tier button worked", moved_on, 2.5):
                return "PRICE"
        raise StepFailed(f"clicked {want.upper()} twice but the dialogue didn't move on")

    # --- PRICE + SPELL ----------------------------------------------------------------------------------------
    def _st_price(self):
        vp = self.vp()
        self._skip_reply(vp)
        text = self._read_price(vp, 4.0)
        price = V.parse_price(text)
        if price is None:
            path = self.save_debug_shot("library_price_text")
            if path:
                self.app.log(f"   the price text on screen: {path}")
            self._leave_dialogue(vp)
            raise StepFailed(f"couldn't read the price (read: '{(text or '')[:70]}')")
        limit = self._int_cfg("library_max_session_gold", 1000)
        if price > limit:
            self._leave_dialogue(vp)
            raise StopLibrary(f"this costs {price:,} gold per study - above your limit of {limit:,}.")
        self.price = price
        self.app.log(f"Price: {price:,} gold per study.")
        if not self.moves() or self.target is None:
            _, seen, complete = self.scan_list(vp)
            if not seen:
                self._leave_dialogue(vp)
                raise StepFailed("couldn't read the move list")
            first = not self.moves()
            self.upsert_rows(seen)
            self._compare_with_last_list(seen, complete)
            if first:
                self.app.log(f"Read {len(seen)} moves from the wisp: " + ", ".join(seen)
                             + " - untick any you don't want in Setup -> Moves.")
            self.target = self.pick_target()
            if self.target is None:
                self._leave_dialogue(vp)
                return "DONE"
        while self.alive():
            name = self.target["name"]
            names = [m.get("name", "") for m in self.moves()]
            want = lambda n, name=name, names=names: V.best_move(n, names) == name
            row, seen, complete = self.scan_list(vp, want=want)
            if not row and complete:
                # Not found in a full read of the list: read it once more before calling the move maxed -
                # a misread row must never retire a move that's still there.
                row, seen2, complete = self.scan_list(vp, want=want)
                seen = seen + [s for s in seen2 if V.best_move(s, seen) is None]
            if seen:
                self.upsert_rows(seen)
            gone = self._compare_with_last_list(seen, complete)
            if row:
                self.app.log(f"Picking {row['text']}")
                self._study_name = row.get("name") or name
                self._click(row["x"], row["y"])
                self._picked = row
                return "CONFIRM"
            if not complete:
                self._leave_dialogue(vp)
                raise StepFailed(f"couldn't read the whole move list to find {name}")
            if V.best_move(name, gone) is None:
                # Missing, but it wasn't in the last list either (never seen there): nothing says it maxed - the list
                # is late (lag) or the move isn't the wisp's. Read again; never mark it maxed.
                self._leave_dialogue(vp)
                self._missing[name] = self._missing.get(name, 0) + 1
                if self._missing[name] >= 3:
                    raise StopLibrary(f"{name} isn't in the wisp's list. If it's maxed, untick it in Setup -> Moves "
                                      "(or press Sync, F4) and start again.")
                raise StepFailed(f"{name} isn't showing in the list yet - reading it again (lag?)")
            # In the last list, gone from this one (read twice) = maxed - _compare_with_last_list marked it.
            self.target = self.pick_target()
            if self.target is None:
                self._leave_dialogue(vp)
                return "DONE"
            self.sessions_on_move = 0
        return "START"

    # --- CONFIRM ----------------------------------------------------------------------------------------------
    def _st_confirm(self):
        """Check after picking the move: the minigame starts. If the move's button is still there after a
        moment, the click didn't land - click it once more."""
        picked, self._picked = getattr(self, "_picked", None), None
        reclicked = False
        start = time.perf_counter()
        while self.alive() and time.perf_counter() - start < 7.0:
            # First moments after the click: only the quick minigame / results check (~15 ms), so the study is seen
            # the moment it starts. The slow text reads (dialogue, "Not enough gold") only if it hasn't by then.
            st = self._quick_state()
            if st in (V.STUDY, V.RESULTS):
                return st
            if time.perf_counter() - start < CONFIRM_QUICK:
                time.sleep(0.04)
                continue
            st, img, vp = self.screen_state()
            if st in (V.STUDY, V.RESULTS):
                return st
            if st == V.DIALOGUE:
                body = self._body_text(vp)
                if "enoughgold" in V.norm(body):          # the game's own "Not enough gold"
                    self._leave_dialogue(vp)
                    if self.cfg("sound_when_done", False):
                        from utils import play_sound
                        play_sound("done")
                    raise StopLibrary("the game says not enough gold.")
                if picked and not reclicked and time.perf_counter() - start > 2.0:
                    want = picked.get("name") or ""
                    still = next((r for r in self.option_rows(vp)
                                  if V.move_name(r["text"]) and V.best_move(V.move_name(r["text"]), [want])), None)
                    if still:
                        reclicked = True
                        self.app.log("   check: the minigame didn't start - clicking the move again")
                        self._click(still["x"], still["y"])
            self._sleep(0.3)
        raise StepFailed("the minigame didn't start after picking the move")

    # --- STUDY ------------------------------------------------------------------------------------------------
    def _st_study(self):
        img, vp = self.grab()
        st = V.classify(img, vp)
        if st != V.STUDY:
            # Right after Study again / picking the move the screen may be between the two for a moment.
            # Quick check only (no dialogue text read): the minigame is seen the moment it shows.
            end = time.perf_counter() + 2.5
            while self.alive():
                st = self._quick_state()
                if st in (V.STUDY, V.RESULTS) or time.perf_counter() >= end:
                    break
                time.sleep(0.04)
            if st == V.RESULTS:
                return "RESULTS"
            if st != V.STUDY:
                raise StepFailed("not in the minigame")
            img, vp = self.grab()
        title = self._text(vp, G.STUDY_TITLE_ROI)
        if title and len(V.norm(title)) >= 3:
            if self._study_name and not V.same_move(self._study_name, title):
                self.app.log(f"   The study shows '{title}' (picked '{self._study_name}').")
            self._study_name = title.strip()
        elif not self._study_name and self.target:
            self._study_name = self.target["name"]
        self.toggle_chat("hide")
        self.play_minigame(vp)
        return "RESULTS"

    def _learn_arrow(self, vp):
        """The cursor's look over plain game picture (the arrow), to tell when it turns into the hand."""
        from utils import cursor_shape
        RobloxInputDriver.move_to(*vp.pt(*G.PARK))
        for dx in (1, -1, 1, -1):
            RobloxInputDriver.nudge(dx, 0)
            time.sleep(0.02)
        self._arrow = cursor_shape()

    def _click_clover(self, x, y, vp=None):
        # The clovers were found in a frame taken BEFORE the slide + hover (~0.3 s): the study can finish in
        # between, and the press would land on the results window. One quick "Study finished" look (~15 ms)
        # right before the press stops that.
        guard = None
        if vp is not None:
            def guard():
                img = self.utils.capture_screen_bgr(vp.rect)
                return img is None or not img.size or not V.study_finished(img, vp)
        return self._hover_click(x, y, glide=CLOVER_GLIDE, hover_max=CLOVER_HOVER_MAX, hold=CLOVER_HOLD,
                                 before_press=guard)

    def _hover_click(self, x, y, glide, hover_max, hold, before_press=None):
        """Slide to (x, y), then nudge the mouse 1 px back and forth with RELATIVE moves until Roblox shows the
        pointing hand (it registered the hover), then click right there without moving again.
        before_press: a last check right before the press; False = no press, returns ("guard", hand).
        Returns (clicked, hand_seen)."""
        from utils import cursor_shape
        x, y = int(x), int(y)
        with RobloxInputDriver._lock:
            try:
                sx, sy = RobloxInputDriver._mouse.position
            except Exception:
                sx, sy = x, y
            steps = 3 if glide < 0.08 else 6
            for k in range(1, steps + 1):
                RobloxInputDriver.move_to(int(sx + (x - sx) * k / steps), int(sy + (y - sy) * k / steps))
                time.sleep(glide / steps)
            arrow = getattr(self, "_arrow", 0)
            hand = False
            end = time.perf_counter() + hover_max
            n = 0
            while time.perf_counter() < end:
                RobloxInputDriver.nudge(1 if n % 2 == 0 else -1, 0)
                n += 1
                time.sleep(0.016)
                shape = cursor_shape()
                if arrow and shape and shape != arrow:
                    hand = True
                    break
                if not arrow and n >= 4:      # can't read the cursor: a few nudges, then click anyway
                    break
            if n % 2:                         # end on the target's own spot
                RobloxInputDriver.nudge(-1, 0)
            time.sleep(0.012)
            if not self.alive():              # Stop (F6) pressed while moving there: don't press
                return None, hand
            if before_press is not None and not before_press():
                return "guard", hand
            return RobloxInputDriver.press_here(duration=hold, guard=True), hand

    def play_minigame(self, vp):
        cell, near = max(8, vp.px(16)), vp.px(30)
        counts = {"red": 0, "gold": 0, "silver": 0}
        seen_at, recent = {}, []
        last_xy = vp.lpt(0.5, 0.5)
        gone_since, skipped = None, 0
        start = time.perf_counter()
        last_log = start
        self.studying.set()
        self.app.log(f"Minigame: {self._study_name or '?'} - clicking clovers.")
        hands = 0
        self._learn_arrow(vp)
        if not self._arrow:
            self.app.log("   (can't read the cursor's look - clicking after a few nudges instead of waiting for the hand)")
        try:
            while self.alive():
                t0 = time.perf_counter()
                el = t0 - start
                img = self.utils.capture_screen_bgr(vp.rect)
                if img is None or not img.size:
                    time.sleep(0.02)
                    continue
                # The minigame ends ONLY on what's always true: "Study finished" is showing, or the minigame screen
                # ("Close the book" / the black bars) has been gone for over a second. The timer bar is NOT used:
                # where it sits depends on the window, and reading it wrong ended studies after 3 s.
                st = V.classify(img, vp)
                if st == V.RESULTS:
                    break
                if st != V.STUDY:
                    gone_since = gone_since or t0
                    if t0 - gone_since >= 1.0:
                        break
                else:
                    gone_since = None
                if el > STUDY_SECONDS + 3.0:
                    self.app.log("Minigame ran past 48 s - pressing Close the book.")
                    x, y = vp.pt(*G.CLOSE_BOOK)
                    RobloxInputDriver.click_at(x, y, duration=0.03, guard=True)
                    break
                fresh = []
                for x, y, kind, _ in V.find_clovers(img, vp):
                    key = (x // cell, y // cell)
                    first = seen_at.get(key)
                    if first is None or t0 - first[1] > 0.4:
                        seen_at[key] = [t0, t0]
                    else:
                        first[1] = t0
                    if t0 - seen_at[key][0] > 2.5:
                        continue
                    # Just clicked here: give the game time to take it away (fade) before clicking it again.
                    if any(abs(x - px) < near and abs(y - py) < near and t0 - pt < CLOVER_RECLICK
                           for px, py, pt in recent):
                        continue
                    fresh.append((x, y, kind))
                if len(seen_at) > 400:
                    seen_at = {k: v for k, v in seen_at.items() if t0 - v[1] < 1.0}
                fresh.sort(key=lambda c: (c[0] - last_xy[0]) ** 2 + (c[1] - last_xy[1]) ** 2)
                finished = False
                for x, y, kind in fresh[:2]:
                    ax, ay = vp.to_abs(x, y)
                    clicked, hand = self._click_clover(ax, ay, vp)
                    if clicked == "guard":        # "Study finished" showed up while moving there: no press
                        finished = True
                        break
                    hands += hand
                    if self._arrow and not hands and sum(counts.values()) >= 6:
                        # The cursor's look never changes on this PC: stop waiting for the hand (saves 0.25 s/click).
                        self._arrow = 0
                        self.app.log("   The hand cursor isn't readable here - clicking after a few nudges instead.")
                    if clicked:
                        counts[kind] += 1
                        recent.append((x, y, time.perf_counter()))
                        last_xy = (x, y)
                    elif clicked is None:         # stopped (F6)
                        break
                    else:
                        skipped += 1
                if finished:
                    break
                recent = [r for r in recent if time.perf_counter() - r[2] < 0.6]
                if t0 - last_log >= 5.0:
                    last_log = t0
                    self.app.log(f"   clicked {sum(counts.values())} clovers, {el:.0f} s in")
                time.sleep(max(0.002, 0.05 - (time.perf_counter() - t0)))
        finally:
            self.studying.clear()
        note = f" ({skipped} clicks skipped: Roblox wasn't in front)" if skipped else ""
        total = sum(counts.values())
        hover = f" Hand cursor on {hands} of {total} clicks." if self._arrow and total else ""
        self.app.log(f"Minigame over: clicked {counts['red']} red, {counts['gold']} gold, "
                     f"{counts['silver']} silver{note}.{hover}")

    # --- RESULTS ----------------------------------------------------------------------------------------------
    def _results_buttons(self, vp):
        lines = self._ocr(vp, G.MODAL_BUTTON_BAND)
        cx = lambda b: sum(p[0] for p in b[0]) / len(b[0])
        cy = lambda b: sum(p[1] for p in b[0]) / len(b[0])
        leave = next((b for b in lines if V.norm(b[1]).startswith("leave")), None)
        skip = ("closing", "lvl", "lv")
        left = []
        for b in lines:
            n = V.norm(b[1])
            if b is leave or not n or any(n.startswith(s) for s in skip) or "/" in b[1]:
                continue
            if leave is not None and (cx(b) >= cx(leave) - vp.px(60) or abs(cy(b) - cy(leave)) > vp.px(25)):
                continue
            left.append(b)
        left_text = " ".join(b[1] for b in sorted(left, key=cx))
        left_xy = None
        if left:
            xs = [p[0] for b in left for p in b[0]]
            ys = [p[1] for b in left for p in b[0]]
            left_xy = (int((min(xs) + max(xs)) / 2), int((min(ys) + max(ys)) / 2))
        leave_xy = (int(cx(leave)), int(cy(leave))) if leave is not None else None
        return left_text, left_xy, leave_xy

    def _st_results(self):
        st = self._wait_state(lambda s: s in (V.RESULTS, V.WORLD), 6.0)
        if st == V.WORLD:
            self.app.log("The results closed by themselves.")
            return "AFTER_LEAVE"
        if st != V.RESULTS:
            raise StepFailed("the results screen didn't show")
        vp = self.vp()
        try:
            from logic_events import WATCHER
            WATCHER.checkpoint("Library")
        except Exception:
            pass
        # No pop-up handling here: the results screen is the macro's own job (Study again / Leave). A saved pop-up
        # of those buttons would click them first and fight Focus / Rotate.
        self._park(vp)
        time.sleep(0.15)
        # The results window keeps its size and sits centred: read it relative to its own title (rv). The game
        # view (vp) stays as it is - it's what the minigame check after Study again needs.
        img, _ = self.grab()
        rv = V.results_view(img, vp)
        left_text, left_xy, leave_xy = self._results_buttons(rv)
        kind = V.parse_results_button(left_text)
        if kind is None or leave_xy is None:
            self._results_unread += 1
            if self._results_unread < 2:
                self._sleep(0.5)
                return "RESULTS"
            self._results_unread = 0
            if leave_xy:
                self._click(*leave_xy)
                return "AFTER_LEAVE"
            raise StepFailed(f"couldn't read the results buttons (read: '{left_text[:60]}')")
        self._results_unread = 0
        info = V.parse_results_body(self._text(rv, G.MODAL_BODY_ROI))
        name = self._study_name or (self.target or {}).get("name") or "?"
        price = self.price if self.price is not None else (kind[1] or 0)
        self.record_session(name, price, info.get("xp", 0))
        self.sessions_on_move += 1
        parts = []
        if "score" in info:
            parts.append(f"score {info['score']}/100")
        if "taken" in info:
            parts.append(f"taken {info['taken']}, missed {info.get('missed', '?')}")
        if "xp" in info:
            parts.append(f"+{info['xp']} clover XP")
        self.app.log(f"Study finished: {name}" + (" - " + ", ".join(parts) if parts else ""))
        if info.get("tired") and not getattr(self, "_tired_noted", False):
            self._tired_noted = True
            self.app.log("   Tired eyes: after 10 studies today the game gives only half the clover XP.")
        if kind[0] == "no_gold":
            self._click(*leave_xy)
            self._wait_state(lambda s: s == V.WORLD, 4.0)
            if self.cfg("sound_when_done", False):
                from utils import play_sound
                play_sound("done")
            raise StopLibrary("the game says not enough gold.")
        if kind[0] == "maxed":
            # No Study again button: leave. Whether the move is done is decided by the list next time
            # (a maxed move isn't in it any more) - never by reading a level.
            self.app.log("No Study again button - leaving.")
            self._click(*leave_xy)
            return "AFTER_LEAVE"
        again_price = kind[1] if kind[1] is not None else self.price
        limit = self._int_cfg("library_max_session_gold", 1000)
        rotate = self.cfg("library_mode", "focus") == "rotate" and \
            self.sessions_on_move >= max(1, self._int_cfg("library_rotate_every", 1))
        if again_price is None:
            self.app.log("Couldn't read the Study again price - leaving to be safe.")
            self._click(*leave_xy)
            return "AFTER_LEAVE"
        if again_price > limit:
            self._click(*leave_xy)
            raise StopLibrary(f"Study again costs {again_price:,} gold - above your limit of {limit:,}.")
        if rotate and len(self.candidates()) > 1:
            self.app.log("Rotating to the next move.")
            self._rotating = True
            self._click(*leave_xy)
            return "AFTER_LEAVE"
        if left_xy is None:
            raise StepFailed("couldn't find the Study again button")
        self.price = again_price
        # On the path: Study again -> the minigame. The only check: did the results window go away? If it's still
        # up after a moment the click didn't land - click once more. No full-screen detective work here, so no
        # clovers are lost at the start of the next study.
        for attempt in range(2):
            self._click(*left_xy)
            if self._results_gone(vp):
                return "STUDY"
            self.app.log("   check: the results are still showing - clicking Study again once more")
        raise StepFailed("Study again didn't start a new study")

    def _results_gone(self, vp, timeout=2.0):
        end = time.perf_counter() + timeout
        while self.alive() and time.perf_counter() < end:
            img = self.utils.capture_screen_bgr(vp.rect)
            if img is not None and not V.study_finished(img, vp):
                return True
            time.sleep(0.08)
        return False

    # --- AFTER LEAVE ------------------------------------------------------------------------------------------
    def _st_after_leave(self):
        self._wait_state(lambda s: s == V.WORLD, 4.0)
        self.toggle_chat("show")
        if self.cfg("library_ctrl1_after_leave", True):
            self._ctrl1()
        prev = self.target
        rotating, self._rotating = self._rotating, False
        if self.cfg("library_location", "spatial_library") == "castle":
            raise StopLibrary("at Clover Castle the seat changes after Leave, so the macro can't walk back by "
                              "itself - start it again from your spot.")
        self.target = self.pick_target(after=prev if rotating else None)
        self.sessions_on_move = 0
        self._study_name = None
        if self.moves() and self.target is None:
            return "DONE"
        if self.target:
            self.app.log(f"Next move: {self.target['name']}")
        self._after_leave = True
        return "MOVE"

    # ------------------------------------------------------------------------------------------------------
    # setup checks and tests
    # ------------------------------------------------------------------------------------------------------
    def setup_problems(self):
        from utils import SpatialUtils
        out = []
        if SpatialUtils._ocr_tested is False:
            out.append({"id": "lib_ocr", "block": True, "short": "Text reading doesn't work",
                        "go": ("Setup", "route_menu"),
                        "text": "Text reading (OCR) doesn't work, and the Library macro needs it to read the "
                                "wisp's buttons. Install the Microsoft Visual C++ Redistributable (x64) and "
                                "restart the macro."})
        if not self.load_route() and not any(self.load_route(b) for b in self._builtins()):
            out.append({"id": "lib_route", "block": False, "short": "No route recorded",
                        "go": ("Setup", "route_menu"),
                        "text": f"No route - start the macro standing next to the wisp, or record one with "
                                f"{self.rec_key()}."})
        lst = self.moves()
        if lst and not self.candidates():
            out.append({"id": "lib_moves", "block": False, "short": "No move to train",
                        "go": ("Setup", "route_menu"),
                        "text": "Every move is maxed or unticked - tick one in Setup -> Moves, or Sync moves."})
        if self.cfg("library_tier", "t1") == "t2" and self._int_cfg("library_max_session_gold", 1000) < 15000:
            out.append({"id": "lib_moves_t2", "block": False, "short": "T2 needs a 15,000 limit",
                        "go": ("Setup", "route_menu"),
                        "text": "T2 is picked but the gold limit per study is below 15,000, so the macro will stop "
                                "at the price check."})
        return out

    def save_debug_shot(self, name):
        try:
            img, vp = self.grab()
            if img is None or not img.size:
                return None
            img = img.copy()
            st = V.classify(img, vp)
            cv2.putText(img, f"state: {st}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
            for r in (G.DIALOG_BODY, G.OPTIONS_COL, G.MODAL_BUTTON_BAND, G.STUDY_TITLE_ROI):
                x1, y1, x2, y2 = vp.lrect(r)
                cv2.rectangle(img, (x1, y1), (x2, y2), (255, 160, 0), 1)
            folder = os.path.join(get_base_path(), "debug")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"{name}.png")
            cv2.imwrite(path, img)
            return path
        except Exception:
            return None

    def _test_begin(self):
        if self.running:
            self.app.log("Stop the macro first.")
            return False
        if getattr(self, "_test_active", False):
            self.app.log("A test is already running - wait for it, or press Start/Stop to cancel it.")
            return False
        if not self.wait_focus_for_test():
            return False
        self._test_active = True
        self.test_running = True
        self._alive_fn = lambda: self.test_running and not self.running
        return True

    def _test_end(self):
        self._test_active = False
        self.test_running = False
        self._alive_fn = lambda: self.running

    def test_detection(self):
        img, vp = self.grab()
        if img is None or not img.size:
            self.app.log("Test: couldn't take a picture of Roblox.")
            return
        st = V.classify(img, vp)
        self.app.log(f"Screen: {st} | window {vp.W}x{vp.H} (UI scale {vp.s:.2f}) | dialogue buttons read: "
                     f"{len(self._dialogue_texts(vp))} | 'Close the book' "
                     f"{V.anchor_score(img, vp, 'close_book'):.2f} | 'Study finished' "
                     f"{V.anchor_score(img, vp, 'study_finished'):.2f} (match needed 0.70) | black bars "
                     f"{'yes' if V.letterbox(img, vp) else 'no'}")
        if st == V.STUDY:
            frac = V.timer_fraction(img, vp)
            self.app.log(f"Minigame: {len(V.find_clovers(img, vp))} clover(s) on screen"
                         + (f", {frac * STUDY_SECONDS:.0f} s left" if frac is not None else ""))
        elif st == V.RESULTS:
            left, _, leave = self._results_buttons(vp)
            self.app.log(f"Results: left button '{left}' -> {V.parse_results_button(left)}; "
                         f"Leave {'found' if leave else 'NOT found'}")
        elif st == V.DIALOGUE:
            for r in self.option_rows(vp):
                name = V.move_name(r["text"])
                what = (f"move {name}" if name else
                        f"tier {V.tier_of(r['text']).upper()}" if V.tier_of(r["text"]) else
                        "Nevermind" if V.is_nevermind(r["text"]) else "other")
                self.app.log(f"   button: '{r['text']}' -> {what}")

    def test_open_dialogue(self):
        if not self._test_begin():
            return
        try:
            self.app.log("--- Test talking: pressing E (up to 3 times) ---")
            ok = False
            for _ in range(3):
                if self.screen_state()[0] == V.DIALOGUE:
                    ok = True
                    break
                self._tap("e")
                if self._wait_state(lambda s: s == V.DIALOGUE, 0.9) == V.DIALOGUE:
                    ok = True
                    break
            if ok:
                rows = self.stable_rows(3.0)
                self.app.log("--- Dialogue open: " + (" | ".join(r["text"] for r in rows) or "(no buttons yet)"))
            else:
                self.app.log("--- No dialogue opened - stand right next to the wisp / librarian.")
        finally:
            self._test_end()

    def test_path(self):
        if not self._test_begin():
            return
        try:
            self.app.log(f"--- Test Path: walking to the wisp (route '{self.active_route() or 'none'}') ---")
            if self._play_route():
                self.app.log("--- Test Path: the dialogue opened - the route reaches the wisp.")
            else:
                self.app.log("--- Test Path: arrived at the end of the recorded path (no dialogue opened on the way).")
        except Exception as e:
            self.app.log(f"Test Path error: {e}")
        finally:
            self._test_end()

    def test_find_moves(self, walk=False):
        """Sync moves from the NPC: talk, pick the tier, read the whole list, then Nevermind. Spends no gold."""
        result = {"lines": [], "ok": False}
        say = lambda m: (result["lines"].append(m), self.app.log(m))
        from logic_events import WATCHER
        if not self._test_begin():
            return result
        WATCHER.hold("Library sync")
        try:
            if walk:
                self._play_route()
            if self.screen_state()[0] != V.DIALOGUE:
                self._tap("e")
                if self._wait_state(lambda s: s == V.DIALOGUE, 1.5) != V.DIALOGUE:
                    say("The dialogue didn't open - stand next to the wisp / librarian (or use the Full test).")
                    return result
            rows = self.stable_rows(5.0) or self._rows_back(self.vp(), tries=12)
            if V.list_open(r["text"] for r in rows):
                vp = self.vp()
            else:
                want = self._want_tier()
                button = "[Clover Training T2]" if want == "t2" else "[Clover Training]"
                row, rows = self._find_tier_row(rows, want, self.vp())
                if row is None:
                    say(f"No '{button}' button in this dialogue: " + " | ".join(r["text"] for r in rows))
                    self._leave_dialogue()
                    return result
                self.app.log(f"Sync: opening {want.upper()} (Setup -> Training -> Tier).")
                self._click(row["x"], row["y"])
                vp = self.vp()
                self._skip_reply(vp)
                text = self._read_price(vp, 4.0)
                price = V.parse_price(text)
                if price is not None:
                    say(f"{want.upper()} price here: {price:,} gold per study.")
            _, seen, complete = self.scan_list(vp)
            self._leave_dialogue(vp)
            if not seen:
                say("Couldn't read any move from the list.")
                return result
            self.upsert_rows(seen)
            gone = self._compare_with_last_list(seen, complete)
            say(f"Read {len(seen)} move(s): " + ", ".join(seen))
            if gone:
                say("Gone from the list since last time (maxed), removed: " + ", ".join(gone))
            ignored = [m["name"] for m in self.moves() if not m.get("enabled")]
            say("Untick a move in Setup -> Moves to ignore it." if not ignored else
                "Ignored (not trained): " + ", ".join(ignored))
            result["ok"] = True
        except (StepFailed, StopLibrary) as e:
            say(f"Sync stopped: {e}")
        finally:
            WATCHER.release("Library sync")
            self._test_end()
        return result

    def test_scroll(self):
        if not self._test_begin():
            return
        try:
            vp = self.vp()
            before = [r["text"] for r in self.option_rows(vp)]
            if not before:
                self.app.log("Test scroll: no dialogue buttons on screen - open the wisp's move list first.")
                return
            self._scroll(vp, -3)
            after = [r["text"] for r in self.option_rows(vp)]
            self.app.log(f"Test scroll: before: {' | '.join(before)}  ->  after: {' | '.join(after)}  "
                         + ("(the list scrolled)" if before != after else "(nothing changed - at the bottom?)"))
        finally:
            self._test_end()
