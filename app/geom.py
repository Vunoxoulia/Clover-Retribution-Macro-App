"""Client-area geometry for the Library macro.

Every anchor is written as (nx, ny) = (x / 1918, y / 990) of the Roblox CLIENT area as measured in the
reference recording. Roblox scales its centred UI with the window height, so x is mapped relative to the
centre with the height scale, and y is a plain fraction of the height.
"""

REF_W, REF_H = 1918, 990

# --- anchors (nx, ny) / rects (nx1, ny1, nx2, ny2) ------------------------------------------------------
# Near the LEFT end of each bar, so a nearly empty bar still counts as "HUD shown".
HP_PROBE = (0.392, 0.835)
MANA_PROBE = (0.410, 0.875)
MONEY_ROI = (0.365, 0.765, 0.445, 0.790)
DIALOG_BODY = (0.357, 0.794, 0.644, 0.985)
DIALOG_ROWS_Y = (0.930, 0.950)
OPTIONS_COL = (0.652, 0.780, 0.752, 0.998)
OPTIONS_CENTER = (0.701, 0.889)
LETTERBOX_TOP = (0.20, 0.02, 0.85, 0.150)
LETTERBOX_BOTTOM = ((0.05, 0.915, 0.40, 0.990), (0.62, 0.915, 0.95, 0.990))
CLOSE_BOOK_ROI = (0.445, 0.935, 0.575, 0.970)
CLOSE_BOOK = (0.501, 0.954)
STUDY_TITLE_ROI = (0.290, 0.195, 0.520, 0.235)
STUDY_SCORE_ROI = (0.640, 0.198, 0.716, 0.230)
TIMER_ROW_Y = 0.259
TIMER_X = (0.300, 0.599)
STUDY_PANEL = (0.280, 0.170, 0.730, 0.320)
CLOVER_SEARCH_Y = (0.168, 0.898)
MODAL_BOX = (0.286, 0.25, 0.715, 0.75)
MODAL_X_ROI = (0.670, 0.29, 0.702, 0.39)
MODAL_BG_ROWS = (0.545, 0.555, 0.565, 0.575, 0.585, 0.595, 0.605)
MODAL_BG_X = (0.36, 0.64)
MODAL_TITLE_ROI = (0.300, 0.290, 0.500, 0.400)
MODAL_BODY_ROI = (0.305, 0.385, 0.695, 0.590)
MODAL_BUTTON_BAND = (0.300, 0.560, 0.720, 0.665)
PARK = (0.500, 0.030)


class Viewport:
    """Maps reference (nx, ny) to pixels of one client rectangle (screen coordinates)."""

    def __init__(self, rect, dx=0.0, dy=0.0, scale=None, uniform=False):
        l, t, r, b = (int(v) for v in rect)
        self.left, self.top = l, t
        self.W, self.H = max(1, r - l), max(1, b - t)
        # Roblox grows its centred UI with the window height - until the window is narrower than the
        # reference shape: then the width limits it (a snapped 1104x750 window draws the dialogue at the width
        # scale, its buttons where nx * W puts them). So the UI scale is the smaller of the two.
        self.sy = self.H / REF_H
        self.s = min(self.sy, self.W / REF_W) if scale is None else scale
        self.dx, self.dy = dx, dy
        # uniform: y is centred and scaled like x (a pop-up window drawn at a fixed size, e.g. the results)
        self.uniform = uniform

    @classmethod
    def around(cls, vp, scale, found_xy, expected_nxy):
        """A view for a centred, fixed-size window (the results): scale from the matched title, placed where
        the title really is."""
        v = cls(vp.rect, scale=scale, uniform=True)
        ex, ey = v.lpt(*expected_nxy)
        return cls(vp.rect, found_xy[0] - ex, found_xy[1] - ey, scale=scale, uniform=True)

    @property
    def rect(self):
        return [self.left, self.top, self.left + self.W, self.top + self.H]

    # local (inside the client area) ---------------------------------------------------------------------
    def lx(self, nx, full=False):
        x = nx * self.W if full else self.W / 2 + (nx - 0.5) * REF_W * self.s
        return int(round(min(self.W - 1, max(0, x + self.dx))))

    def ly(self, ny):
        y = self.H / 2 + (ny - 0.5) * REF_H * self.s if self.uniform else ny * self.H
        return int(round(min(self.H - 1, max(0, y + self.dy))))

    def lpt(self, nx, ny, full=False):
        return self.lx(nx, full), self.ly(ny)

    def lrect(self, r, full=False):
        x1, y1 = self.lpt(r[0], r[1], full)
        x2, y2 = self.lpt(r[2], r[3], full)
        return x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)

    # absolute (screen) -----------------------------------------------------------------------------------
    def pt(self, nx, ny, full=False):
        x, y = self.lpt(nx, ny, full)
        return self.left + x, self.top + y

    def arect(self, r, full=False):
        x1, y1, x2, y2 = self.lrect(r, full)
        return [self.left + x1, self.top + y1, self.left + x2, self.top + y2]

    def to_abs(self, x, y):
        return self.left + int(x), self.top + int(y)

    def px(self, n):
        """A reference pixel length scaled to this window."""
        return max(1, int(round(n * self.s)))

    def calibrated(self, found_abs, expected_nxy):
        """A copy corrected by where an anchor was really found (ignored when it's far off)."""
        ex, ey = self.pt(*expected_nxy)
        ddx, ddy = found_abs[0] - ex, found_abs[1] - ey
        if abs(ddx) > 0.06 * self.W or abs(ddy) > 0.06 * self.H:
            return self
        if abs(ddx) < 0.02 * self.W and abs(ddy) < 0.02 * self.H:
            return self
        return Viewport(self.rect, self.dx + ddx, self.dy + ddy, scale=self.s, uniform=self.uniform)
