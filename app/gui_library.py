import customtkinter as ctk
from ui_style import FONT, sound_picker, fast_scroll_frame, help_box, OptionGroup, CARD, Checklist, search_box, \
    save_while_typing
import os
import time
import threading

TIER_LABELS = {"t1": "T1 - Clover Training", "t2": "T2 - 15,000 Gold"}
MODE_LABELS = {"focus": "Focus (until max)", "rotate": "Rotate"}
POLICY_LABELS = {"list_order": "List order", "lowest_level": "Lowest level first"}
LOCATION_LABELS = {"spatial_library": "Spatial Library", "castle": "Clover Castle"}


def _key_of(labels, text):
    return next((k for k, v in labels.items() if v == text), None)


class LibraryPages:
    # ------------------------------------------------------------------------------------------------------
    # Setup page (V7): How to use, Route & Library, Training, Moves, Advanced (collapsed)
    # ------------------------------------------------------------------------------------------------------
    def setup_library_checklist(self):
        self._lib_holder = fast_scroll_frame(self.tabview.tab("Setup"))
        self._build_library_page()
        self.tabview.on_show("Setup", self._refresh_checklist)

    def _build_library_page(self):
        h = self._lib_holder
        self._problems_lbl = ctk.CTkLabel(h, text="", font=(FONT, 12, "bold"), text_color="#f08a7e", anchor="w",
                                          justify="left", wraplength=440)
        self._howto_card = self._how_to_use(h)
        self._route_section(h)
        self._training_card(h)
        self._moves_card(h)
        self._advanced_card(h)
        self.refresh_routes()
        self._refresh_checklist()

    def _card(self, holder, title):
        card = ctk.CTkFrame(holder, **CARD)
        card.pack(fill="x", padx=8, pady=5)
        head = ctk.CTkFrame(card, fg_color="transparent"); head.pack(fill="x", padx=10, pady=(8, 4))
        t = ctk.CTkLabel(head, text=title, font=(FONT, 14, "bold"))
        t.pack(side="left")
        return card, head, t

    def _picture(self, parent, path, width=420):
        from PIL import Image
        try:
            im = Image.open(path).convert("RGB")
            pic = ctk.CTkImage(light_image=im, dark_image=im, size=(width, width * im.height // im.width))
            ctk.CTkLabel(parent, text="", image=pic).pack(anchor="w", padx=10, pady=(0, 6))
        except Exception as e:
            print(f"Picture {os.path.basename(path)}: {e}")

    def _how_to_use(self, holder):
        from ui_style import make_collapsible
        card = ctk.CTkFrame(holder, **CARD)
        card.pack(fill="x", padx=8, pady=(4, 5))
        head = ctk.CTkFrame(card, fg_color="transparent"); head.pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(head, text="How to use", font=(FONT, 15, "bold"), text_color="#1c8f52").pack(side="left")
        body = ctk.CTkFrame(card, fg_color="transparent"); body.pack(fill="x")

        def step(parent, n, title, text=""):
            row = ctk.CTkFrame(parent, fg_color="transparent"); row.pack(fill="x", padx=10, pady=(4, 2))
            ctk.CTkLabel(row, text=n, width=24, height=24, corner_radius=12, fg_color="#1c8f52",
                         font=(FONT, 12, "bold"), text_color="#ffffff").pack(side="left", anchor="n", padx=(0, 8))
            box = ctk.CTkFrame(row, fg_color="transparent"); box.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(box, text=title, font=(FONT, 13, "bold"), anchor="w").pack(fill="x")
            if text:
                ctk.CTkLabel(box, text=text, font=(FONT, 12), text_color="#cfc6ab", anchor="w", justify="left",
                             wraplength=360).pack(fill="x")

        hk = self.settings.get("hotkeys", {}) or {}
        sync_key = (hk.get("test_find") or "f4").upper()
        start_key = (hk.get("start") or "f6").upper()

        def button(text, color, hover, command):
            # The real button, same look as everywhere else - so people can match it by sight.
            ctk.CTkButton(body, text=text, width=160, height=30, corner_radius=8, font=(FONT, 12, "bold"),
                          fg_color=color, hover_color=hover, command=command).pack(anchor="w", padx=42, pady=(2, 6))

        here = os.path.dirname(os.path.abspath(__file__))

        def caption(text):
            ctk.CTkLabel(body, text=text, font=(FONT, 12, "bold"), anchor="w").pack(fill="x", padx=42, pady=(2, 2))

        step(body, "1", "Click Snap workspace (optional)", "Roblox goes left, this window right - nothing covers "
                                                           "the game.")
        button("⇆ Snap workspace", "#34463d", "#2a3a33", self.snap_workspace)
        step(body, "2", f"Go to the wisp and press {sync_key}", "Stand next to the wisp. It opens it, reads your "
                                                                "moves and closes it. No gold is spent.")
        button(f"Sync from wisp ({sync_key})", "#1c8f52", "#16743f", self.test_find_moves)
        caption("Wait for this box, then press OK")
        self._picture(body, os.path.join(here, "tutorial", "library_sync_done.png"))
        ctk.CTkLabel(body, text="Your moves are now in Moves below. Untick the ones you don't want.",
                     font=(FONT, 12), text_color="#cfc6ab", anchor="w", justify="left",
                     wraplength=400).pack(fill="x", padx=42, pady=(0, 6))
        step(body, "3", "Stand here before you start", "The built-in route needs this exact spot, direction "
                                                       "and zoom (your own route: where you started recording).")
        builtin = self.logic._builtin_dir() or ""
        for label, path in (("Go here (the red circle)", os.path.join(builtin, "stand_1.png")),
                            ("Face this way", os.path.join(here, "tutorial", "library_start_spot.jpg")),
                            ("Zoom out like this", os.path.join(builtin, "stand_2.png"))):
            caption(label)
            self._picture(body, path)
        step(body, "4", f"Press Start ({start_key})", f"It walks to the wisp, studies and repeats. "
                                                      f"{start_key} again stops it.")
        button(f"▶  Start ({start_key})", "#1f9d55", "#187a43", self.toggle_macro)
        ctk.CTkFrame(body, fg_color="transparent", height=4).pack()
        make_collapsible(card, self.settings.get("library_howto_open", True),
                         lambda is_open: self.settings.set("library_howto_open", bool(is_open)))
        return card

    def _lib_step_text(self, n):
        if n == 1:
            menu = getattr(self, "route_menu", None)
            return f"Route: {menu.get()}" if menu is not None and menu.winfo_exists() else ""
        moves = self.logic.moves()
        if not moves:
            return "No moves yet - press Sync (F4) at the wisp."
        on = sum(1 for m in moves if m.get("enabled") and not m.get("maxed"))
        return f"{on} move{'s' if on != 1 else ''} to train, {TIER_LABELS[self._tier()]}, " \
               f"{MODE_LABELS[self._mode()].lower()}."

    def _tier(self):
        return "t2" if self.settings.get("library_tier") == "t2" else "t1"

    def _mode(self):
        return "rotate" if self.settings.get("library_mode") == "rotate" else "focus"

    def _route_section(self, holder):
        rc = self._route_card(holder, "Test screen (F1)", self.logic.test_detection,
                              "Test Path (F3)", self.logic.test_path,
                              f"Own route: stand by the chair, press {self.logic.rec_key()}, walk to the wisp, "
                              f"tap E, press {self.logic.rec_key()}. The walk stops when the dialogue opens.")
        rc.pack_configure(padx=8, pady=5)
        row = ctk.CTkFrame(rc, fg_color="transparent"); row.pack(fill="x", padx=6, pady=(2, 2))
        ctk.CTkLabel(row, text="Library", font=(FONT, 13, "bold")).pack(side="left", padx=(0, 8))
        loc = ctk.CTkSegmentedButton(row, values=list(LOCATION_LABELS.values()), font=(FONT, 12, "bold"),
                                     command=self._set_location)
        loc.set(LOCATION_LABELS.get(self.settings.get("library_location"), LOCATION_LABELS["spatial_library"]))
        loc.pack(side="left", fill="x", expand=True)
        self._loc_note = ctk.CTkLabel(rc, text="", font=(FONT, 12), text_color="#cfc6ab", anchor="w",
                                      justify="left", wraplength=420)
        self._loc_note.pack(fill="x", padx=8, pady=(2, 8))
        self._show_location_note()

    def _set_location(self, text):
        self.settings.set("library_location", _key_of(LOCATION_LABELS, text) or "spatial_library")
        self._show_location_note()

    def _show_location_note(self):
        lbl = getattr(self, "_loc_note", None)
        if lbl is None or not lbl.winfo_exists():
            return
        castle = self.settings.get("library_location") == "castle"
        lbl.configure(text="Castle: studies one move until it's maxed, then stops." if castle else
                      "Spatial Library: after each move it walks back to the wisp by itself.")

    def _training_card(self, holder):
        card, _, _ = self._card(holder, "Training")
        grid = ctk.CTkFrame(card, fg_color="transparent"); grid.pack(fill="x", padx=10, pady=(0, 8))
        grid.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(grid, text="Tier", font=(FONT, 12, "bold"), anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        self._tier_seg = ctk.CTkSegmentedButton(grid, values=list(TIER_LABELS.values()), font=(FONT, 12),
                                                command=self._set_tier)
        self._tier_seg.set(TIER_LABELS[self._tier()])
        self._tier_seg.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)

        ctk.CTkLabel(grid, text="Mode", font=(FONT, 12, "bold"), anchor="w").grid(row=1, column=0, sticky="w", pady=3)
        mode_row = ctk.CTkFrame(grid, fg_color="transparent"); mode_row.grid(row=1, column=1, sticky="ew", padx=(8, 0))
        seg = ctk.CTkSegmentedButton(mode_row, values=list(MODE_LABELS.values()), font=(FONT, 12),
                                     command=self._set_mode)
        seg.set(MODE_LABELS[self._mode()])
        seg.pack(side="left")
        self._every_box = ctk.CTkFrame(mode_row, fg_color="transparent")
        ctk.CTkLabel(self._every_box, text="sessions per move", font=(FONT, 12)).pack(side="right", padx=(4, 0))
        every = ctk.CTkOptionMenu(self._every_box, values=[str(i) for i in range(1, 11)], width=58, height=26,
                                  command=lambda v: self.settings.set("library_rotate_every", int(v)))
        every.set(str(max(1, int(self.settings.get("library_rotate_every", 1) or 1))))
        every.pack(side="right")
        self._show_every()

        ctk.CTkLabel(grid, text="Order", font=(FONT, 12, "bold"), anchor="w").grid(row=2, column=0, sticky="w", pady=3)
        pol = ctk.CTkOptionMenu(grid, values=list(POLICY_LABELS.values()), width=170, height=26,
                                command=lambda v: self.settings.set("library_policy",
                                                                    _key_of(POLICY_LABELS, v) or "list_order"))
        pol.set(POLICY_LABELS.get(self.settings.get("library_policy"), POLICY_LABELS["list_order"]))
        pol.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=3)

        ctk.CTkLabel(grid, text="Keep gold", font=(FONT, 12, "bold"), anchor="w").grid(row=3, column=0, sticky="w", pady=3)
        gold_row = ctk.CTkFrame(grid, fg_color="transparent"); gold_row.grid(row=3, column=1, sticky="ew", padx=(8, 0))
        reserve = ctk.CTkEntry(gold_row, width=110, font=(FONT, 12))
        reserve.insert(0, str(int(self.settings.get("library_gold_reserve", 0) or 0)))
        reserve.pack(side="left")

        def save_reserve(*_):
            txt = "".join(ch for ch in reserve.get() if ch.isdigit())
            self.settings.set("library_gold_reserve", int(txt) if txt else 0)
        reserve.bind("<FocusOut>", save_reserve)
        save_while_typing(reserve, save_reserve)
        ctk.CTkLabel(gold_row, text="stop before going below this", font=(FONT, 11),
                     text_color="#a39d86").pack(side="left", padx=6)

    def _moves_card(self, holder):
        moves, head, _ = self._card(holder, "Moves")
        self._moves_title = head.winfo_children()[0]
        hk = self.settings.get("hotkeys", {})
        ctk.CTkButton(head, text=f"Sync from wisp ({(hk.get('test_find') or 'f4').upper()})", width=150, height=26,
                      font=(FONT, 12, "bold"), fg_color="#1c8f52", hover_color="#16743f",
                      command=self.test_find_moves).pack(side="right")
        help_box(moves, "Ticked = trained. Untick to ignore a move (it stays ignored).\n"
                        "Arrows = training order. MAXED moves are skipped (click MAXED to undo).\n"
                        "Sync reads the wisp's list - no gold is spent.", self._moves_title)
        self._moves_box = ctk.CTkFrame(moves, fg_color="transparent")
        self._moves_box.pack(fill="x", padx=8, pady=(2, 8))
        self.refresh_library_moves()

    def _advanced_card(self, holder):
        from ui_style import make_collapsible
        card = ctk.CTkFrame(holder, **CARD)
        card.pack(fill="x", padx=8, pady=(5, 8))
        head = ctk.CTkFrame(card, fg_color="transparent"); head.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(head, text="Advanced", font=(FONT, 14, "bold")).pack(side="left")
        body = ctk.CTkFrame(card, fg_color="transparent"); body.pack(fill="x", padx=6, pady=(0, 8))
        row = ctk.CTkFrame(body, fg_color="transparent"); row.pack(fill="x", padx=4, pady=(2, 2))
        ctk.CTkLabel(row, text="Route back to the wisp", font=(FONT, 12)).pack(side="left")
        names = ["(same as the main route)"] + self.logic.list_routes()
        back = ctk.CTkOptionMenu(row, values=names, width=190, height=26,
                                 command=lambda v: self.settings.set("library_return_route",
                                                                     "" if v == names[0] else v))
        cur = self.settings.get("library_return_route") or ""
        back.set(cur if cur in names else names[0])
        back.pack(side="left", padx=6)
        sw = ctk.CTkSwitch(body, text="Press Ctrl+1 after Leave", font=(FONT, 12),
                           command=lambda: self.settings.set("library_ctrl1_after_leave", bool(sw.get())))
        if self.settings.get("library_ctrl1_after_leave", True):
            sw.select()
        sw.pack(anchor="w", padx=4, pady=4)
        self._num_row(body, "Most gold one study may cost", "library_max_session_gold",
                      ["250", "1000", "15000"], float(self.settings.get("library_max_session_gold", 1000) or 1000),
                      1000.0, minimum=0.0)
        self._sound_option(body)
        make_collapsible(card, self.settings.get("library_advanced_open", False),
                         lambda is_open: self.settings.set("library_advanced_open", bool(is_open)))

    def _set_tier(self, text):
        from tkinter import messagebox
        tier = _key_of(TIER_LABELS, text) or "t1"
        if tier == "t2":
            if not messagebox.askyesno("T2 costs 15,000 Gold",
                                       "T2 ('[Clover Training T2]') costs 15,000 Gold per study.\n\n"
                                       "Use T2 and allow up to 15,000 Gold per study?", parent=self.root):
                self._tier_seg.set(TIER_LABELS[self._tier()])
                return
            self.settings.set("library_max_session_gold", 15000)
        elif int(self.settings.get("library_max_session_gold", 1000) or 0) >= 15000:
            self.settings.set("library_max_session_gold", 1000)
        self.settings.set("library_tier", tier)
        self._refresh_checklist()

    def _set_mode(self, text):
        self.settings.set("library_mode", _key_of(MODE_LABELS, text) or "focus")
        self._show_every()
        self._refresh_checklist()

    def _show_every(self):
        box = getattr(self, "_every_box", None)
        if box is None or not box.winfo_exists():
            return
        if self._mode() == "rotate":
            box.pack(side="left", padx=(8, 0))
        else:
            box.pack_forget()

    def _refresh_checklist(self):
        """One warning line at the top of the Setup page with whatever still needs doing (none = hidden)."""
        lbl = getattr(self, "_problems_lbl", None)
        try:
            if lbl is None or not lbl.winfo_exists():
                return
            probs = self.logic.setup_problems()
        except Exception as e:
            print(f"Setup check failed: {e}")
            return
        if probs:
            lbl.configure(text="\n".join(("⛔ " if p.get("block") else "⚠ ") + p["text"] for p in probs))
            first = getattr(self, "_howto_card", None)
            lbl.pack(fill="x", padx=12, pady=(6, 2), **({"before": first} if first is not None else {}))
        else:
            lbl.pack_forget()

    def refresh_library_moves(self):
        box = getattr(self, "_moves_box", None)
        if box is None or not box.winfo_exists():
            return
        for w in box.winfo_children():
            w.destroy()
        moves = self.logic.moves()
        stats = self.settings.get("library_stats") or {}
        if getattr(self, "_moves_title", None) is not None and self._moves_title.winfo_exists():
            self._moves_title.configure(text=f"Moves ({len(moves)})")
        if not moves:
            ctk.CTkLabel(box, text="No moves yet - press Sync (F4) at the wisp.",
                         font=(FONT, 12), text_color="#cfc6ab").pack(pady=10)
            self._refresh_checklist()
            return
        for i, m in enumerate(moves):
            row = ctk.CTkFrame(box, fg_color="#1a2620" if i % 2 else "transparent", corner_radius=6)
            row.pack(fill="x", pady=1)
            var = ctk.BooleanVar(value=bool(m.get("enabled")))
            ctk.CTkCheckBox(row, text=m.get("name", "?"), variable=var, width=170, font=(FONT, 12, "bold"),
                            command=lambda i=i, v=var: self._edit_move(i, enabled=bool(v.get()))).pack(side="left", padx=4, pady=4)
            ctk.CTkButton(row, text="↓", width=26, height=24, fg_color="#34463d", hover_color="#2a3a33",
                          command=lambda i=i: self._move_order(i, 1)).pack(side="right", padx=(2, 4))
            ctk.CTkButton(row, text="↑", width=26, height=24, fg_color="#34463d", hover_color="#2a3a33",
                          command=lambda i=i: self._move_order(i, -1)).pack(side="right", padx=2)
            if not m.get("enabled"):
                ctk.CTkLabel(row, text="ignored", font=(FONT, 12, "bold"), text_color="#8f8a76",
                             width=80).pack(side="right", padx=4)
            elif m.get("maxed"):
                ctk.CTkButton(row, text="MAXED", width=64, height=22, font=(FONT, 11, "bold"), fg_color="#1c8f52",
                              hover_color="#b83a2f", command=lambda i=i: self._edit_move(i, maxed=False)).pack(side="right", padx=4)
            else:
                lv, pct = m.get("level"), m.get("pct")
                txt = f"Lv {lv} · {pct}%" if lv is not None else "Lv ?"
                ctk.CTkLabel(row, text=txt, font=(FONT, 12), text_color="#e6b84f", width=80).pack(side="right", padx=4)
            st = stats.get(m.get("name")) or {}
            if st.get("studies"):
                ctk.CTkLabel(row, text=f"{st['studies']} runs · {int(st.get('gold', 0)):,}g", font=(FONT, 11),
                             text_color="#a39d86").pack(side="right", padx=4)
        self._refresh_checklist()

    def _edit_move(self, i, **values):
        def fn(st):
            lst = st.setdefault("library_moves", [])
            if 0 <= i < len(lst):
                lst[i].update(values)
        self.settings.mutate(fn)
        self.refresh_library_moves()

    def _move_order(self, i, d):
        def fn(st):
            lst = st.setdefault("library_moves", [])
            j = i + d
            if 0 <= i < len(lst) and 0 <= j < len(lst):
                lst[i], lst[j] = lst[j], lst[i]
        self.settings.mutate(fn)
        self.refresh_library_moves()

    # ------------------------------------------------------------------------------------------------------
    # Options page
    # ------------------------------------------------------------------------------------------------------
    def _sound_option(self, b):
        sound_row = ctk.CTkFrame(b, fg_color="transparent")

        def flip_sound():
            self.settings.set("sound_when_done", bool(snd.get()))
            sound_row.pack(anchor="w", padx=4, pady=(0, 4), after=snd) if snd.get() else sound_row.pack_forget()
        snd = ctk.CTkCheckBox(b, text="Play a sound when the macro stops (all maxed / out of gold)",
                              font=(FONT, 12), command=flip_sound)
        if self.settings.get("sound_when_done", False):
            snd.select()
        snd.pack(anchor="w", padx=4, pady=2)
        sound_picker(sound_row, "done").pack(anchor="w")
        if snd.get():
            sound_row.pack(anchor="w", padx=4, pady=(0, 4), after=snd)

    def _options_page(self, page="Options"):
        holder = fast_scroll_frame(self.tabview.tab(page))
        groups = self._option_groups = []
        top = ctk.CTkFrame(holder, fg_color="transparent"); top.pack(fill="x", padx=15, pady=(8, 2))
        adv = ctk.BooleanVar(value=bool(self.settings.get("options_advanced", False)))
        note = ctk.CTkLabel(holder, text="", font=(FONT, 12), text_color="#a39d86", anchor="w", justify="left")

        def changed(shown):
            hidden = 0 if adv.get() else sum(1 for g in groups if g.advanced)
            words = search.get().strip()
            if words and not shown:
                text = f"No setting matches '{words}'." + (" Some are hidden - try Advanced." if hidden else "")
            elif hidden and not words:
                text = f"{hidden} more group{'s' if hidden != 1 else ''} under Advanced."
            else:
                text = ""
            note.configure(text=text)
            note.pack_forget()
            if text:
                note.pack(fill="x", padx=18, pady=(2, 8))
        search = search_box(top, groups, adv.get, on_change=changed)
        search.pack(side="left", fill="x", expand=True)

        def flip(v):
            adv.set(v == "Advanced")
            self.settings.set("options_advanced", adv.get())
            search.refresh()
        seg = ctk.CTkSegmentedButton(top, values=["Basic", "Advanced"], font=(FONT, 12, "bold"), command=flip)
        seg.set("Advanced" if adv.get() else "Basic")
        seg.pack(side="right", padx=(8, 0))
        self.root.after_idle(search.refresh)

        def group(title, advanced=False):
            g = OptionGroup(holder, title, advanced)
            g.place_me(fill="x", padx=15, pady=4)
            groups.append(g)
            return g.body
        return group

    def _num_row(self, parent, text, key, values, current, default, minimum=0.0, label_width=None, unit=""):
        row = ctk.CTkFrame(parent, fg_color="transparent"); row.pack(fill="x", padx=4, pady=2)
        kw = {"width": label_width, "anchor": "w"} if label_width else {}
        ctk.CTkLabel(row, text=text, font=(FONT, 12), **kw).pack(side="left")
        box = self._num_combo(row, key, values, current, minimum=minimum)
        box.pack(side="left", padx=6)
        if unit:
            ctk.CTkLabel(row, text=unit, font=(FONT, 12), text_color="#a39d86").pack(side="left")

        def reset():
            from tkinter import messagebox
            if messagebox.askyesno("Reset", f"Set '{text}' back to {default:g}?", parent=self.root):
                self.settings.set(key, default)
                box.set(f"{default:g}")
                self.log(f"{text}: back to {default:g}.")
        ctk.CTkButton(row, text=f"Reset ({default:g})", width=78, height=24, font=(FONT, 11), fg_color="#2a3a33",
                      hover_color="#34463d", command=reset).pack(side="right")
        return box

    def setup_library_options(self):
        # Route back, Ctrl+1, gold limit and the sound live in Setup -> Advanced now.
        group = self._options_page()
        self._minigame_extras(group("Minigame: chat"))

        b = group("Share setup")
        share = ctk.CTkFrame(b, fg_color="transparent"); share.pack(fill="x")
        share_t = ctk.CTkLabel(share, text="Your setup in one file", font=(FONT, 12))
        share_t.pack(side="left", padx=4)
        ctk.CTkButton(share, text="Import", width=80, height=26, fg_color="#34463d", hover_color="#2a3a33",
                      command=self.import_library_setup).pack(side="right", padx=(2, 4))
        ctk.CTkButton(share, text="Export", width=80, height=26, fg_color="#34463d", hover_color="#2a3a33",
                      command=self.export_library_setup).pack(side="right", padx=2)
        help_box(b, "Export saves your moves, training settings and route in one file to give someone; "
                    "Import loads one.", share_t)

    def _minigame_extras(self, tab):
        hc = ctk.CTkFrame(tab, fg_color="transparent")
        hc.pack(fill="x")
        row = ctk.CTkFrame(hc, fg_color="transparent"); row.pack(fill="x", padx=4, pady=(2, 2))
        sw = ctk.CTkSwitch(row, text="Hide chat during the minigame", font=(FONT, 13, "bold"),
                           command=lambda: self.settings.set("hide_chat_in_minigame", bool(sw.get())))
        if self.settings.get("hide_chat_in_minigame"):
            sw.select()
        sw.pack(side="left")
        help_box(hc, "Pick the chat button at the top of Roblox: it's clicked to close chat when a minigame starts "
                     "and again after you leave.", sw)
        row = ctk.CTkFrame(hc, fg_color="transparent"); row.pack(fill="x", padx=4, pady=(4, 6))
        ctk.CTkButton(row, text="Pick chat button", width=150, height=28, fg_color="#1c8f52", hover_color="#16743f",
                      command=lambda: self.pick_point("chat_button")).pack(side="left")
        pos = self.settings.get("regions", {}).get("chat_button", [0, 0])
        self.chat_btn_lbl = ctk.CTkLabel(row, text=f"({pos[0]}, {pos[1]})" if any(pos) else "not set",
                                         font=(FONT, 12), text_color="#7ee0a6" if any(pos) else "#f08a7e")
        self.chat_btn_lbl.pack(side="left", padx=8)

    def export_library_setup(self):
        from tkinter import filedialog, messagebox
        import setup_share
        path = filedialog.asksaveasfilename(parent=self.root, title="Export Library setup",
                                            defaultextension=".zip", initialfile="Library setup.zip",
                                            filetypes=[("Setup file", "*.zip")])
        if not path:
            return
        try:
            route = setup_share.export_library(self.logic, path)
        except Exception as e:
            messagebox.showerror("Export", f"Couldn't export: {e}", parent=self.root); return
        self.log(f"Library setup exported to {os.path.basename(path)}"
                 + (f" (with route '{route}')" if route else " (built-in route - not included, everyone has it)"))

    def import_library_setup(self):
        from tkinter import filedialog, messagebox
        import setup_share
        path = filedialog.askopenfilename(parent=self.root, title="Import Library setup",
                                          filetypes=[("Setup file", "*.zip")])
        if not path:
            return
        if not messagebox.askyesno("Import Library setup",
                                   "This REPLACES your Library setup (moves, training settings, route choice).\n"
                                   "Export yours first if you want to keep it.\n\nImport now?", parent=self.root):
            return
        try:
            route = setup_share.import_library(self.logic, path)
        except Exception as e:
            messagebox.showerror("Import", f"Couldn't import: {e}", parent=self.root); return
        self.reload_library_settings()
        messagebox.showinfo("Import", "Library setup imported" + (f", with route '{route}'" if route else "") + ".",
                            parent=self.root)

    def _out_of_the_way(self, fn):
        self.root.after(0, self.root.withdraw)
        time.sleep(0.35)
        try:
            return fn()
        finally:
            self.root.after(0, self.root.deiconify)

    def _ocr_ok(self):
        from utils import SpatialUtils
        if SpatialUtils.ocr_works():
            return True
        why = SpatialUtils.ocr_error or ""

        def show():
            from tkinter import messagebox
            if messagebox.askyesno(
                    "Text reading isn't working",
                    "The macro can't read any text on screen, so it can't read the wisp's buttons.\n\n"
                    + (why + "\n\n" if why else "") +
                    "Fix: install the Microsoft Visual C++ Redistributable (x64), then restart the macro.\n\n"
                    "Open the download page now?", parent=self.root):
                import webbrowser
                webbrowser.open("https://aka.ms/vs/17/release/vc_redist.x64.exe")
        self.root.after(0, show)
        return False

    def _ocr_check_on_open(self):
        from utils import SpatialUtils
        if getattr(SpatialUtils, "_screen_read_checked", False):
            return
        if not getattr(self, "_idle_watch", False):
            self._idle_watch, self._last_input = True, time.time()
            for seq in ("<ButtonPress>", "<KeyPress>", "<MouseWheel>"):
                self.root.bind_all(seq, lambda e: setattr(self, "_last_input", time.time()), add="+")
        try:
            if not self.root.winfo_exists():
                return
            if time.time() - self._last_input < 2.5:
                self.root.after(1000, self._ocr_check_on_open)
                return
        except Exception:
            return
        SpatialUtils._screen_read_checked = True

        def run():
            if self._ocr_ok():
                self.log("Text reading: OK.")
            else:
                self.log("Text reading doesn't work - see the popup (the Library macro needs it).")
        threading.Thread(target=run, daemon=True).start()

    def reload_library_settings(self):
        holder = getattr(self, "_lib_holder", None)
        if holder is None or not holder.winfo_exists():
            return
        for w in holder.winfo_children():
            w.destroy()
        self._build_library_page()

    def test_find_moves(self, walk=False):
        hk = self.settings.get("hotkeys", {})
        if walk:
            key = (hk.get("test_full") or "f5").upper()
            self.log(f"Sync (walk): switching to Roblox (or press {key} while in Roblox) - walks the route, opens the "
                     "wisp, reads the move list and closes it. No gold is spent.")
        else:
            key = (hk.get("test_find") or "f4").upper()
            self.log(f"Sync: stand next to the wisp - switching to Roblox (or press {key} while in Roblox). It opens "
                     "the wisp, reads the move list and closes it. No gold is spent.")
        name = "Sync moves"

        def run():
            res = self._out_of_the_way(lambda: self.logic.test_find_moves(walk=walk))
            self.root.after(0, self.refresh_library_moves)
            if res["lines"]:
                from tkinter import messagebox
                title = f"{name} - done" if res["ok"] else f"{name} - results"
                self.root.after(0, lambda: messagebox.showinfo(title, "\n\n".join(res["lines"]), parent=self.root))
        if self._test_busy():
            self.log("A test is already running - wait for it, or press Start/Stop to cancel it.")
            return
        # Registered as the running test, so Start/Stop (F6) cancels the sync instead of starting the macro on top.
        self._test_thread = threading.Thread(target=run, daemon=True)
        self._test_thread.start()

    # ------------------------------------------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------------------------------------------
    def setup_statistics_tab(self):
        tab = fast_scroll_frame(self.tabview.tab("Statistics"))
        ctk.CTkLabel(tab, text="Gold Statistics", font=(FONT, 18, "bold"), text_color="#1c8f52").pack(pady=(12, 8))

        card = ctk.CTkFrame(tab, **CARD); card.pack(fill="x", padx=20, pady=6)
        row = ctk.CTkFrame(card, fg_color="transparent"); row.pack(fill="x", padx=12, pady=(8, 2))
        self.gold_label = ctk.CTkLabel(row, text="", font=(FONT, 15, "bold"), text_color="#e6b84f", anchor="w")
        self.gold_label.pack(side="left")
        help_box(card, "Gold of every study ever (its real price: 250, 1,000 or 15,000). It never resets - not even "
                       "with Reset all.", self.gold_label)
        ctk.CTkLabel(card, text="Never resets", font=(FONT, 11), text_color="#a39d86").pack(anchor="w", padx=12,
                                                                                            pady=(0, 8))

        spells = ctk.CTkFrame(tab, **CARD); spells.pack(fill="x", padx=20, pady=6)
        head = ctk.CTkFrame(spells, fg_color="transparent"); head.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkButton(head, text="Reset all", width=80, height=24, font=(FONT, 11), fg_color="#34463d",
                      hover_color="#b83a2f", command=self.reset_gold).pack(side="right")
        self.spells_label = ctk.CTkLabel(head, text="", font=(FONT, 14, "bold"), anchor="w")
        self.spells_label.pack(side="left")
        help_box(spells, "Per move since you last reset it: studies, gold and clover XP. Reset one move or all of "
                         "them - the lifetime number keeps counting.", self.spells_label)
        self._stats_box = ctk.CTkFrame(spells, fg_color="transparent")
        self._stats_box.pack(fill="x", padx=12, pady=(0, 8))
        self.update_gold_display()

    def update_gold_display(self):
        lbl = getattr(self, "gold_label", None)
        if lbl is None or not lbl.winfo_exists():
            return
        lbl.configure(text=f"Lifetime used: {self.logic.lifetime_gold():,} gold")
        self.spells_label.configure(text=f"Current sum of moves: {self.logic.spells_gold():,} gold")
        box = getattr(self, "_stats_box", None)
        if box is None or not box.winfo_exists():
            return
        for w in box.winfo_children():
            w.destroy()
        stats = self.settings.get("library_stats") or {}
        if not stats:
            ctk.CTkLabel(box, text="No studies yet.", font=(FONT, 12), text_color="#a39d86").pack(anchor="w")
            return
        for name, st in stats.items():
            row = ctk.CTkFrame(box, fg_color="transparent"); row.pack(fill="x", pady=2)
            ctk.CTkButton(row, text="Reset", width=60, height=24, font=(FONT, 11), fg_color="#34463d",
                          hover_color="#b83a2f", command=lambda n=name: self.reset_stat(n)).pack(side="right")
            st = st or {}
            ctk.CTkLabel(row, text=f"{name}: {int(st.get('studies', 0)):,} studies · {int(st.get('gold', 0)):,} gold · "
                                   f"{int(st.get('xp', 0)):,} XP", font=(FONT, 13), anchor="w").pack(side="left", fill="x")

    def reset_stat(self, name):
        self.logic.reset_spells_gold(name)
        self.log(f"{name}: stats reset (lifetime keeps counting)")
        self.update_gold_display()

    def reset_gold(self):
        self.logic.reset_spells_gold()
        self.log("All moves' stats reset (lifetime keeps counting)")
        self.update_gold_display()
