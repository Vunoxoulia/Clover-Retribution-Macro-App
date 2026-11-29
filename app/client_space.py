"""Keeps saved screen positions working when the Roblox window moves or changes size.

Every macro (except the new Library one, which works in Roblox's own coordinates - see geom.py) stores
plain screen pixels: a region [x1, y1, x2, y2] or a point [x, y]. Those values stay exactly as they are in
settings.json (older versions keep reading them). Next to each one this module keeps a small anchor:
where Roblox's game area (the client area, without the title bar) was when that value was saved:

    owner["minigame_bar"]          = [700, 500, 900, 520]          # unchanged
    owner["_minigame_bar_client"]  = {"client": [l, t, r, b], "value": [700, 500, 900, 520]}

When a position is read and Roblox's game area is somewhere else now, the position is moved along with it
(proportionally, so a resized window works too). Values saved before this existed are anchored the first time
they are read - at that moment Roblox is where the player set them up, which is what they rely on today.
A value the player re-picks gets a fresh anchor automatically (the stored "value" no longer matches).
"""
import ctypes
import os
import time

_CACHE = {"t": 0.0, "rects": []}
_WARNED = set()


# --- Roblox client rectangles --------------------------------------------------------------------------------------
def client_rect_of(hwnd):
    """Screen rectangle of a window's client area (GetClientRect + ClientToScreen), or None."""
    try:
        from ctypes import wintypes
        u = ctypes.windll.user32
        r, p = wintypes.RECT(), wintypes.POINT(0, 0)
        if not u.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(r)) or r.right < 50 or r.bottom < 50:
            return None
        if not u.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(p)):
            return None
        return [p.x, p.y, p.x + r.right, p.y + r.bottom]
    except Exception:
        return None


def roblox_clients(max_age=0.5):
    """[(hwnd, client rect)] of every visible, non-minimized Roblox window (cached briefly)."""
    now = time.time()
    if now - _CACHE["t"] <= max_age:
        return list(_CACHE["rects"])
    out = []
    try:
        from utils import roblox_windows
        u = ctypes.windll.user32
        for h, _ in roblox_windows():
            if u.IsIconic(h):
                continue
            rect = client_rect_of(h)
            if rect:
                out.append((h, rect))
    except Exception:
        pass
    _CACHE["t"], _CACHE["rects"] = now, out
    return list(out)


def target_client(near=None):
    """The Roblox client rect to use: the one overlapping `near` most (a saved anchor), else the
    foreground Roblox window, else the first one. None when Roblox isn't open."""
    wins = roblox_clients()
    if not wins:
        return None
    if near:
        best = max(wins, key=lambda w: _overlap(w[1], near))
        if _overlap(best[1], near) > 0:
            return best[1]
    try:
        fg = ctypes.windll.user32.GetForegroundWindow()
        for h, rect in wins:
            if h == fg:
                return rect
    except Exception:
        pass
    return wins[0][1]


def _overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


# --- mapping ---------------------------------------------------------------------------------------------------------
def map_point(p, old, new):
    ow, oh = max(1, old[2] - old[0]), max(1, old[3] - old[1])
    nw, nh = max(1, new[2] - new[0]), max(1, new[3] - new[1])
    return [int(round(new[0] + (p[0] - old[0]) * nw / ow)), int(round(new[1] + (p[1] - old[1]) * nh / oh))]


def map_value(v, old, new):
    if len(v) == 4:
        return map_point(v[:2], old, new) + map_point(v[2:], old, new)
    if len(v) == 2:
        return map_point(v, old, new)
    return list(v)


def is_set(v):
    return isinstance(v, (list, tuple)) and len(v) in (2, 4) and any(int(x or 0) != 0 for x in v) and \
        (len(v) == 2 or (v[2] > v[0] and v[3] > v[1]))


def _save():
    try:
        from settings import SpatialSettings
        SpatialSettings().save()
    except Exception:
        pass


def resolve(owner, key, default=None):
    """The saved position owner[key], moved to where the Roblox game area is now."""
    if not isinstance(owner, dict):
        return default
    v = owner.get(key, default)
    if not is_set(v):
        return v
    v = [int(x) for x in v]
    meta_key = f"_{key}_client"
    meta = owner.get(meta_key)
    if not isinstance(meta, dict) or [int(x) for x in meta.get("value") or []] != v:
        cur = target_client(v if len(v) == 4 else v + v)
        if cur:
            try:
                from settings import _DATA_LOCK
                with _DATA_LOCK:
                    owner[meta_key] = {"client": list(cur), "value": list(v)}
            except Exception:
                owner[meta_key] = {"client": list(cur), "value": list(v)}
            _save()
        return v
    old = [int(x) for x in meta.get("client") or []]
    if len(old) != 4:
        return v
    cur = target_client(old)
    if not cur or cur == old:
        return v
    moved = map_value(v, old, cur)
    tag = (id(owner), key)
    if tag not in _WARNED:
        _WARNED.add(tag)
        print(f"Saved position '{key}' follows the Roblox window: {v} -> {moved}")
    return moved


def resolve_value(value, anchor_owner, key):
    """Same as resolve() for a value that isn't stored under `key` directly (e.g. a computed box list):
    uses owner[key]'s anchor to move `value` the same way."""
    meta = (anchor_owner or {}).get(f"_{key}_client")
    if not isinstance(meta, dict) or not is_set(value):
        return value
    old = [int(x) for x in meta.get("client") or []]
    if len(old) != 4:
        return value
    cur = target_client(old)
    if not cur or cur == old:
        return list(value)
    return map_value([int(x) for x in value], old, cur)


# --- pictures -------------------------------------------------------------------------------------------------------
def template_scale(store, path):
    """How much a saved picture must be resized to match Roblox's current size (1.0 = as saved).
    The game area's height when the picture was saved is remembered per file (re-saved picture -> re-anchored)."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return 1.0
    cur = target_client()
    if not cur:
        return 1.0
    h = cur[3] - cur[1]
    key = os.path.basename(path)
    meta = store.get(key) if isinstance(store, dict) else None
    if not isinstance(meta, dict) or meta.get("mtime") != mtime:
        if isinstance(store, dict):
            store[key] = {"mtime": mtime, "h": h}
            _save()
        return 1.0
    old_h = int(meta.get("h") or h)
    f = h / float(old_h) if old_h > 0 else 1.0
    return 1.0 if abs(f - 1.0) < 0.02 else f


def scaled(tpl, f):
    if tpl is None or abs(f - 1.0) < 0.02:
        return tpl
    import cv2
    return cv2.resize(tpl, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
