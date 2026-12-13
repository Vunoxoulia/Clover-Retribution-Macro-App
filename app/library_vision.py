"""Screen reading for the Library macro: pure functions on a BGR picture of the Roblox client area.

Nothing here clicks, captures or sleeps, so it can be tested on saved screenshots.
"""
import difflib
import os
import re

import cv2
import numpy as np

import geom as G

# Pictures of text that never changes, cut from a 1920x991 Roblox screen.
ANCHOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library_anchors")
ANCHORS = {
    # name: (file, client height it was cut at, search rect (nx1, ny1, nx2, ny2), match needed)
    "close_book": ("close_book.png", 991, (0.40, 0.900, 0.60, 0.998), 0.70),
    "study_finished": ("study_finished.png", 985, (0.28, 0.280, 0.52, 0.420), 0.70),
}
_anchor_cache = {}

LOADING, RESULTS, STUDY, DIALOGUE, WORLD, TRANSITION = "LOADING", "RESULTS", "STUDY", "DIALOGUE", "WORLD", "TRANSITION"

PANEL_BG = (0x2F, 0x2B, 0x29)          # #292B2F in BGR (dialogue box and results modal)
HOVER_BG = (0x27, 0x3D, 0x20)          # #203D27 in BGR (hovered option button)
TIMER_FILL = (0x46, 0x77, 0x87)        # #877746 in BGR


# --- small pixel helpers ------------------------------------------------------------------------------------
def _patch(frame, x, y, r):
    h, w = frame.shape[:2]
    return frame[max(0, y - r):min(h, y + r + 1), max(0, x - r):min(w, x + r + 1), :3]


def _near(px, bgr, tol):
    return np.all(np.abs(px.astype(np.int16) - np.array(bgr, np.int16)) <= tol, axis=-1)


def is_loading(frame):
    h, w = frame.shape[:2]
    step = max(8, min(h, w) // 25)
    grid = frame[step // 2::step, step // 2::step, :3].astype(np.int32).sum(axis=-1)
    return bool((grid < 20).mean() > 0.95)


def _dark_fraction(frame, vp, r, full=False):
    x1, y1, x2, y2 = vp.lrect(r, full)
    band = frame[y1:y2:3, x1:x2:4, :3]
    if band.size == 0:
        return 0.0
    return float((band.max(axis=-1) < 15).mean())


def _dark_rows(frame, vp, r, full=False):
    """Share of the rows in a band that are (almost) completely black."""
    x1, y1, x2, y2 = vp.lrect(r, full)
    band = frame[y1:y2:2, x1:x2:4, :3]
    if band.size == 0:
        return 0.0
    per_row = (band.max(axis=-1) < 15).mean(axis=1)
    return float((per_row >= 0.97).mean())


def letterbox(frame, vp):
    """Black bars above and below the picture = the study minigame (or its results).
    The top bar is judged row by row: the macro's own status badge (a ~30 px strip drawn over Roblox)
    can sit inside it, so only most rows - not all pixels - have to be black."""
    if _dark_rows(frame, vp, G.LETTERBOX_TOP, full=True) < 0.6:
        return False
    return all(_dark_fraction(frame, vp, r, full=True) >= 0.95 for r in G.LETTERBOX_BOTTOM)


def results_modal(frame, vp):
    x1, x2 = vp.lx(G.MODAL_BG_X[0]), vp.lx(G.MODAL_BG_X[1])
    best = 0.0
    for ny in G.MODAL_BG_ROWS:
        row = frame[vp.ly(ny), x1:x2:2, :3]
        if row.size:
            best = max(best, float(_near(row, PANEL_BG, 14).mean()))
    if best < 0.6:
        return False
    x1, y1, x2, y2 = vp.lrect(G.MODAL_X_ROI)
    roi = frame[y1:y2, x1:x2, :3]
    white = (roi.min(axis=-1) > 200).sum() if roi.size else 0
    return bool(white >= max(12, 0.012 * roi.shape[0] * roi.shape[1]))


def dialogue_box(frame, vp):
    x1, x2 = vp.lx(G.DIALOG_BODY[0] + 0.012), vp.lx(G.DIALOG_BODY[2] - 0.012)
    best = 0.0
    for ny in G.DIALOG_ROWS_Y:
        row = frame[vp.ly(ny), x1:x2:2, :3]
        if row.size:
            best = max(best, float(_near(row, PANEL_BG, 14).mean()))
    return best >= 0.7


def _anchor_template(name, height):
    file, src_h, _, _ = ANCHORS[name]
    key = (name, int(height))
    tpl = _anchor_cache.get(key)
    if tpl is None:
        base = _anchor_cache.get(name)
        if base is None:
            base = cv2.imread(os.path.join(ANCHOR_DIR, file), cv2.IMREAD_GRAYSCALE)
            _anchor_cache[name] = base
        if base is None:
            return None
        f = height / float(src_h)
        tpl = base if abs(f - 1.0) < 0.01 else cv2.resize(base, None, fx=f, fy=f,
                                                           interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
        _anchor_cache[key] = tpl
    return tpl


# The results window is drawn at a fixed size, centred - not shrunk with the game window - so its title is
# searched for over a wide area. Where the title's top-left sits in the reference layout (uniform, centred):
STUDY_FINISHED_REF = (0.3087, 0.3365)
_WIDE = {"study_finished": (0.0, 0.05, 1.0, 0.75),
         "close_book": (0.0, 0.78, 1.0, 1.0)}         # fixed size, centred at the bottom: searched across the width


def find_anchor(frame, vp, name):
    """(score, (x, y) top-left in client px, UI scale) of the best match of a fixed text, trying the sizes it
    can have: with the window height, with the UI scale (narrow windows), or not scaled at all ("Close the
    book" and the results window keep their full size in a snapped 1104x750 window)."""
    best = (0.0, None, 1.0)
    if frame is None:
        return best
    src_h = ANCHORS[name][1]
    heights = []
    for h in sorted({int(vp.H), int(round(G.REF_H * vp.s)), int(src_h)}):
        if not heights or h > heights[-1] * 1.03:            # sizes within 3% match the same anyway
            heights.append(h)
    for h in heights:
        score, loc = _anchor_score_at(frame, vp, name, h)
        if score > best[0]:
            best = (score, loc, h / G.REF_H)
    return best


def anchor_score(frame, vp, name):
    """How well a fixed text ('Close the book', 'Study finished') matches inside its search area (0..1)."""
    return find_anchor(frame, vp, name)[0]


def _anchor_score_at(frame, vp, name, height):
    tpl = _anchor_template(name, height)
    if tpl is None:
        return 0.0, None
    wide = _WIDE.get(name)
    x1, y1, x2, y2 = vp.lrect(wide, full=True) if wide else vp.lrect(ANCHORS[name][2])
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0 or crop.shape[0] < tpl.shape[0] or crop.shape[1] < tpl.shape[1]:
        return 0.0, None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    if not wide:
        _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED))
        return float(mx), (x1 + loc[0], y1 + loc[1])
    # A wide search is run on a half-size picture first (4x fewer pixels - the minigame checks the screen
    # many times a second), then confirmed at full size right around the spot it found.
    small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    tsmall = cv2.resize(tpl, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    if small.shape[0] < tsmall.shape[0] or small.shape[1] < tsmall.shape[1]:
        return 0.0, None
    _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(small, tsmall, cv2.TM_CCOEFF_NORMED))
    if mx < 0.45:
        return float(mx), None
    th, tw = tpl.shape[:2]
    cx, cy, pad = loc[0] * 2, loc[1] * 2, 6
    ax, ay = max(0, cx - pad), max(0, cy - pad)
    win = gray[ay:cy + th + pad, ax:cx + tw + pad]
    if win.shape[0] < th or win.shape[1] < tw:
        return float(mx), None
    _, mx, _, loc = cv2.minMaxLoc(cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED))
    return float(mx), (x1 + ax + loc[0], y1 + ay + loc[1])


def results_view(frame, vp):
    """A Viewport for the results window, placed from where its 'Study finished' title really is (the
    MODAL_* rects are read through it). Falls back to the normal one if the title isn't found."""
    score, loc, s = find_anchor(frame, vp, "study_finished")
    if loc is None or score < ANCHORS["study_finished"][3]:
        return vp
    return G.Viewport.around(vp, s, loc, STUDY_FINISHED_REF)


def anchor_seen(frame, vp, name):
    return anchor_score(frame, vp, name) >= ANCHORS[name][3]


def close_book(frame, vp):
    """The 'Close the book' button: shown during the minigame only."""
    return anchor_seen(frame, vp, "close_book")


def study_finished(frame, vp):
    """The 'Study finished' title of the results screen."""
    return anchor_seen(frame, vp, "study_finished")


def classify(frame, vp):
    if frame is None or not frame.size:
        return TRANSITION
    if is_loading(frame):
        return LOADING
    # 1st: the fixed texts. 2nd (backup, e.g. if a game update changes the font): the black bars.
    if study_finished(frame, vp):
        return RESULTS
    if close_book(frame, vp):
        return STUDY
    if letterbox(frame, vp):
        return RESULTS if results_modal(frame, vp) else STUDY
    # No HUD / health-bar check: the dialogue is the only other screen on the path, and the macro confirms it
    # by reading the buttons (LibraryLogic.screen_state). This colour check is only a quick first guess.
    if dialogue_box(frame, vp):
        return DIALOGUE
    return WORLD


def timer_fraction(frame, vp):
    """How much of the 45 s study timer is left (1.0 = full, 0.0 = empty), None if not readable.
    The bar's height on screen moves with the black bars (taller in a narrow window), so the row is searched
    for around where it should be instead of read at one fixed height."""
    x1, x2 = vp.lx(G.TIMER_X[0]), vp.lx(G.TIMER_X[1])
    if x2 <= x1 + 10:
        return None
    y0 = vp.ly(G.TIMER_ROW_Y)
    span = max(4, int(0.08 * vp.H))
    band = frame[max(0, y0 - span):y0 + span, x1:x2, :3].astype(np.int16)
    if band.size == 0:
        return None
    b, g, r = band[..., 0], band[..., 1], band[..., 2]
    fill = (r > 100) & (r < 175) & (g > 85) & (g < 160) & (b > 30) & (b < 110) & (r - b > 25)
    track = (r < 70) & (g < 70) & (b < 70)
    head = max(6, fill.shape[1] // 25)       # the bar may start a few px right of TIMER_X
    # A bar row: filled from the left end, the rest is the dark empty track (gold text / trim isn't like that).
    bar_like = ((fill | track).mean(axis=1) >= 0.85) & fill[:, :head].any(axis=1)
    rows = np.where(bar_like)[0]
    if not len(rows):
        rows = np.where(fill[:, :head].any(axis=1) & (np.abs(np.arange(len(fill)) - (y0 - max(0, y0 - span))) <= 2))[0]
        if not len(rows):
            return 0.0
    best = rows[np.argmax(fill[rows].sum(axis=1))]
    idx = np.where(fill[best])[0]
    return float(min(1.0, (idx[-1] + 1) / fill.shape[1]))


# --- clovers ------------------------------------------------------------------------------------------------
def clover_masks(sub):
    s = sub.astype(np.int16)
    b, g, r = s[..., 0], s[..., 1], s[..., 2]
    red = (b >= 10) & (b <= 80) & (g >= 30) & (g <= 105) & (r >= 155) & (r <= 240) & (r - g > 85)
    gold = (b <= 110) & (g >= 105) & (g <= 215) & (r >= 190) & (r - b > 125)
    # Silver ~(160-176, 168-184, 168-184) RGB: a cool grey (green and blue a bit above red). The library's walls,
    # floor and pillars are warm (red above green), so they don't match.
    silver = (r >= 140) & (r <= 205) & (g - r >= 2) & (g - r <= 28) & (b - r >= -2) & (b - r <= 28) & \
        (np.abs(g - b) <= 14)
    return {"red": red, "gold": gold, "silver": silver}


def find_clovers(frame, vp, stride=2):
    """Clover targets as [(x, y, kind, area)] in client pixels. Ignores the study panel and the black bars."""
    y1, y2 = vp.ly(G.CLOVER_SEARCH_Y[0]), vp.ly(G.CLOVER_SEARCH_Y[1])
    sub = np.ascontiguousarray(frame[y1:y2:stride, ::stride, :3])
    if sub.size == 0:
        return []
    px1, py1, px2, py2 = vp.lrect(G.STUDY_PANEL)
    py1, py2 = max(0, (py1 - y1) // stride), max(0, (py2 - y1) // stride)
    px1, px2 = px1 // stride, px2 // stride
    # Clovers are drawn at a fixed size (about the same in a 1920 and a snapped 1104 window), so the upper size
    # limit doesn't shrink with the window (solid gold clovers would come out "too big").
    lo, hi = 60 * min(1.0, vp.s) ** 2, 1400
    kernel = np.ones((3, 3), np.uint8)
    out = []
    for kind, mask in clover_masks(sub).items():
        m = mask.astype(np.uint8) * 255
        m[py1:py2, px1:px2] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, kernel)
        n, _, stats, cents = cv2.connectedComponentsWithStats(m, connectivity=8)
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            if not (lo <= area <= hi) or not (0.5 <= w / max(1, h) <= 2.0):
                continue
            cx, cy = cents[i]
            out.append((int(cx * stride), int(cy * stride + y1), kind, int(area)))
    return out


# --- anchors matched against saved pictures -----------------------------------------------------------------
def match_anchor(frame_crop, template, height_ratio=1.0):
    """Best normalised correlation of a saved anchor picture inside a crop (grey). 0.0 when it can't fit."""
    if frame_crop is None or template is None or not frame_crop.size or not template.size:
        return 0.0, (0, 0)
    tpl = template
    if abs(height_ratio - 1.0) > 0.02:
        tpl = cv2.resize(template, None, fx=height_ratio, fy=height_ratio, interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(frame_crop, cv2.COLOR_BGR2GRAY) if frame_crop.ndim == 3 else frame_crop
    t = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY) if tpl.ndim == 3 else tpl
    if t.shape[0] > g.shape[0] or t.shape[1] > g.shape[1] or min(t.shape[:2]) < 4:
        return 0.0, (0, 0)
    res = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
    _, val, _, loc = cv2.minMaxLoc(res)
    return float(val), loc


def column_changed(before, after, hover_masked=True):
    """Whether the option list moved between two crops of the options column (hover colour ignored)."""
    if before is None or after is None or before.shape != after.shape:
        return True
    a, b = before.astype(np.int16), after.astype(np.int16)
    diff = np.abs(a - b).max(axis=-1)
    if hover_masked:
        green = lambda im: (im[..., 1] > im[..., 2] + 12) & (im[..., 1] > im[..., 0] + 12)
        diff[green(a) | green(b)] = 0
    return float(diff.mean()) >= 1.5


# --- text ---------------------------------------------------------------------------------------------------
def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower().replace("|", "l"))


def is_nevermind(text):
    """The "Nevermind." button. Small windows misread it ("Nerermind" at 1104x750), so close spellings count."""
    n = norm(text)
    if "nevermind" in n or "nevermlnd" in n:
        return True
    return 7 <= len(n) <= 11 and difflib.SequenceMatcher(None, n, "nevermind").ratio() >= 0.8


def is_skip(text):
    """The "Skip" button. Small windows misread it ("Slip" at 1280x720, "Sklp", "5kip"), so a short single word
    that starts like Skip and is close to it counts too. Move names are never that short (one 4-letter word)."""
    n = norm(text)
    if n in ("skip", "skipp"):
        return True
    return 3 <= len(n) <= 5 and n[0] in "s5" and difflib.SequenceMatcher(None, n, "skip").ratio() >= 0.75


def _like(words, target, ratio):
    return any(difflib.SequenceMatcher(None, w, target).ratio() >= ratio for w in words)


def tier_of(text):
    """'t1' for '[Clover Training]', 't2' for '[Clover Training T2]', None otherwise.
    Small Roblox windows give misread text ('rescarch Trainingl'), so the words are matched loosely."""
    n = norm(text)
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    i = n.find("clovertraining")
    if i < 0:
        i = n.find("clovertrainlng")
    if i >= 0:
        rest = n[i + len("clovertraining"):]
        t2 = rest.startswith(("t2", "tz", "12", "t"))
    elif _like(words, "training", 0.8) or _like(words, "research", 0.85):
        t2 = any(re.fullmatch(r"t[2z]", w) for w in words)
    else:
        return None
    if t2 or any(w in n for w in ("harder", "advanced", "restricted")) or _like(words, "harder", 0.8) \
            or _like(words, "advanced", 0.8):
        return "t2"
    return "t1"


def is_personal_bank(text):
    return "personalbank" in norm(text)


_NUMBERISH = re.compile(r"(?<![A-Za-z])[\dOo][\dOo,\.]*(?![A-Za-z])")


def fix_numbers(text):
    """OCR often reads a 0 as the letter O: '25O gold' -> '250 gold'. Only touches number-like words that
    contain at least one real digit, so words like 'too' or 'of' are left alone."""
    return _NUMBERISH.sub(lambda m: m.group(0).translate(str.maketrans("Oo", "00"))
                          if any(ch.isdigit() for ch in m.group(0)) else m.group(0), text or "")


def parse_money(text):
    """HUD money label: '2300 $', '50000$', '102,050 $' (the $ may be read as S or s). None if unreadable.
    A number without a money sign is not trusted: a $ read as 5 or 8 would add a digit."""
    m = re.search(r"(\d[\d,\.\s]*?)\s*[\$Ss§]", fix_numbers(text))
    if not m:
        return None
    digits = re.sub(r"[^\d]", "", m.group(1))
    return int(digits) if digits else None


_WORD_PRICES = (("fifteenthousand", 15000), ("tenthousand", 10000), ("fivethousand", 5000),
                ("athousand", 1000), ("onethousand", 1000))


def parse_price(text):
    """Gold price in an NPC reply: '...cost 250 gold...', 'A thousand Gold...', '15,000 Gold'."""
    low = fix_numbers(text).lower()
    m = re.search(r"(\d[\d,\.]*)\s*(?:g\s*[o0]\s*[l1i|]\s*d)", low)
    if m:
        digits = re.sub(r"[^\d]", "", m.group(1))
        if digits:
            return int(digits)
    n = norm(text)
    for word, value in _WORD_PRICES:
        if word in n and "gold" in n:
            return value
    return None


# Buttons that aren't moves: the tier / class menu, Skip, Nevermind, Leave, the banker.
_CONTROL_WORDS = ("nevermind", "skip", "leave", "classreset", "newopportunities", "personal")


def move_name(text):
    """The move a dialogue button names, or None for any other button.
    'Paint Magic: Stormwash (Lv 0, 6%)' -> 'Paint Magic: Stormwash'. Only the name is used: whatever is in the
    brackets (level, %) is never read - a maxed move simply isn't in the list any more."""
    t = re.sub(r"\s+", " ", text or "").strip()
    n = norm(t)
    if not n or is_skip(t) or is_nevermind(t) or tier_of(t) or any(k in n for k in _CONTROL_WORDS):
        return None
    name = t.split("(")[0].strip(" .,:;-|[]")
    return name if len(re.sub(r"[^A-Za-z]", "", name)) >= 3 else None


def list_open(texts):
    """The move list is showing: some button names a move and no tier button is left (the tier menu can show
    "Nevermind." too, so that alone doesn't count)."""
    texts = list(texts or [])
    return any(move_name(t) for t in texts) and not any(tier_of(t) for t in texts)


def best_move(read, names, min_score=0.86, margin=0.06):
    """Which of `names` the read name is, or None. An exact match always wins. Otherwise the closest name must be
    close (OCR slips) AND clearly closer than the next one - so moves that share most of their name
    ("Star Magic: Quartile Scutum" / "... Hasta" / "... Flagllum") are never mixed up."""
    nr = norm(read)
    if not nr:
        return None
    scored = []
    for n in names or []:
        nn = norm(n)
        if not nn:
            continue
        if nn == nr:
            return n
        scored.append((difflib.SequenceMatcher(None, nr, nn).ratio(), n))
    if not scored:
        return None
    scored.sort(key=lambda s: -s[0])
    best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    return best[1] if best[0] >= min_score and best[0] - second >= margin else None


# --- the dialogue's buttons, found by their fixed words anywhere on the window ----------------------------------
def is_button_anchor(text):
    """A dialogue button whose words never change: Nevermind, Skip, Leave, the tier / class buttons."""
    n = norm(text)
    return bool(n) and (is_nevermind(text) or is_skip(text) or n in ("leave", "[leave]") or tier_of(text) is not None
                        or any(k in n for k in ("classreset", "newopportunities", "personalbank")))


def _box_x(box):
    xs = [p[0] for p in box]
    return min(xs), max(xs)


def _box_y(box):
    ys = [p[1] for p in box]
    return min(ys), max(ys)


def button_column(lines, rect):
    """Where the dialogue's buttons are: (x1, y1, x2, y2) in the same coordinates as `lines` / `rect` (the game
    area), from the fixed-word buttons found anywhere in it. None when no such button is on screen."""
    l, t, r, b = rect
    W, H = r - l, b - t
    anchors = [(box, txt) for box, txt, *_ in lines if is_button_anchor(txt) and _box_y(box)[0] > t + 0.45 * H]
    if not anchors:
        return None
    x1 = min(_box_x(box)[0] for box, _ in anchors)
    x2 = max(_box_x(box)[1] for box, _ in anchors)
    text_h = max(8.0, min(_box_y(box)[1] - _box_y(box)[0] for box, _ in anchors))
    pad = max(0.6 * (x2 - x1), 0.03 * W)
    # The buttons stack upwards from the fixed ones; at most ~5 rows show at a time (a row is ~3.5 text heights).
    y1 = max(t + 0.50 * H, min(_box_y(box)[0] for box, _ in anchors) - 5 * 3.5 * text_h)
    return (int(max(l, x1 - pad)), int(y1), int(min(r, x2 + pad)), int(b))


# Text that can sit over the buttons but isn't one: Roblox's own "E Interact" prompt.
_NOT_BUTTONS = ("interact",)


def in_column(box, col, text=None):
    cx = sum(_box_x(box)) / 2
    cy = sum(_box_y(box)) / 2
    if text is not None and norm(text) in _NOT_BUTTONS + ("e" + _NOT_BUTTONS[0],):
        return False
    return col[0] <= cx <= col[2] and col[1] <= cy <= col[3]


def dialogue_body_text(lines, col):
    """The NPC's own text: the lines just left of the button column, at the same height (the price is in there).
    The HUD, quest panels and the interact prompt elsewhere on screen are not read."""
    if not col:
        return ""
    width = col[2] - col[0]
    # The NPC's text box starts level with the top button: nothing above that (HUD labels, quest panel) is read.
    buttons = [box for box, t, *_ in lines if in_column(box, col, t)]
    top = (min(_box_y(b)[0] for b in buttons) - 0.5 * (_box_y(buttons[0])[1] - _box_y(buttons[0])[0])) if buttons \
        else col[1]
    pick = [(box, t) for box, t, *_ in lines
            if not in_column(box, col) and norm(t) not in _NOT_BUTTONS + ("einteract",)
            and col[0] - 4 * width <= _box_x(box)[0] and sum(_box_x(box)) / 2 < col[0] and _box_y(box)[0] >= top]
    pick.sort(key=lambda bt: (_box_y(bt[0])[0], _box_x(bt[0])[0]))
    return " ".join(t for _, t in pick)


def same_move(a, b):
    """Whether a saved move name and a name read from the NPC are the same move."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 4 and (na in nb or nb in na):
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.85


def parse_results_button(text):
    """Left button of the results modal: ('again', price) | ('maxed', None) | ('no_gold', None) | None."""
    n = norm(text)
    if "lastclover" in n or "levelreached" in n:
        return "maxed", None
    if "notenough" in n:
        return "no_gold", None
    # Text-reader slips like 'Studly a again (250 Gold)': "again" alone (or stud... + gold) is enough.
    if "again" in n or ("stud" in n and "gold" in n):
        inside = re.search(r"\(([^)]*)", text or "")
        digits = ""
        if inside:
            amount = re.sub(r"g\s*[o0]\s*[l1i|]\s*d.*$", "", inside.group(1), flags=re.IGNORECASE)
            digits = re.sub(r"[^\d]", "", re.sub(r"[oO]", "0", amount))
        return "again", (int(digits) if digits else None)
    return None


def parse_results_body(text):
    t = re.sub(r"\s+", " ", text or "")
    out = {}
    """Score / clicks / XP of a finished study - for the log and the stats only. Levels are never read."""
    for key, pat in (("score", r"score\s*(\d+)\s*/\s*100"), ("streak", r"best\s*streak\s*(\d+)"),
                     ("taken", r"taken\s*(\d+)"), ("missed", r"missed\s*(\d+)"),
                     ("xp", r"clover\s*xp\s*\+\s*(\d+)")):
        m = re.search(pat, t, re.IGNORECASE)
        if m:
            out[key] = int(m.group(1))
    # "Tired eyes: past 10 sessions today, studying gives half."
    if "tiredeyes" in norm(t) or "giveshalf" in norm(t):
        out["tired"] = True
    return out


def group_lines(lines, gap_factor=0.6):
    """OCR lines [(bbox, text, conf)] -> rows [(text, x1, y1, x2, y2)]: wrapped lines of one button join."""
    items = []
    for box, text, conf in lines or []:
        if not text or float(conf) < 0.3:
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        items.append([min(ys), max(ys), min(xs), max(xs), text.strip()])
    items.sort(key=lambda it: (it[0], it[2]))
    rows = []
    for y1, y2, x1, x2, text in items:
        h = max(1.0, y2 - y1)
        if rows and (y1 - rows[-1][4]) < gap_factor * h:
            r = rows[-1]
            same_line = abs(y1 - r[2]) < 0.5 * h
            r[0] = (r[0] + " " + text) if not same_line or x1 >= r[3] else (text + " " + r[0])
            r[1], r[2], r[3], r[4] = min(r[1], x1), min(r[2], y1), max(r[3], x2), max(r[4], y2)
        else:
            rows.append([text, x1, y1, x2, y2])
    return [(r[0], r[1], r[2], r[3], r[4]) for r in rows]
