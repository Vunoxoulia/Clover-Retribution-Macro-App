HOW TO RUN SPATIAL MACRO
========================

WHAT'S NEW IN V7.2.2
====================

Library
- Works on more window sizes - checked from 1024x768 up to 4K and ultrawide (21:9)
- No more pressing E into the open dialogue ("Close what you already have open first.")
- The mouse wheel only turns over the wisp's buttons - no more camera zooming into first person
- Fixed: a maxed move could stop the macro ("isn't in the wisp's list") instead of going on to the next move
- Fixed: in smaller windows the macro could keep closing and reopening the dialogue
- No more stray clicks on the results window when a study ends
- Skip is never pressed on "[Class Reset]"; if the wisp asks "Are you sure?" the macro answers Nah. and stops


WHAT'S NEW IN V7.2.1
====================

Library
- The dialogue's buttons are found on the whole Roblox window (by "Nevermind.", "Skip", "[Clover Training]"...)
  instead of fixed spots, so reading works on any screen layout - also when the Library is retried
- "Close the book" is looked for across the whole bottom of the window
- Moves with almost the same name ("Star Magic: Quartile Scutum / Hasta / Flagllum") are no longer mixed up or
  ignored
- The price is read from the wisp's own text, next to its buttons
- The minigame is noticed right away after picking a move or Study again (no more 1-2 s of missed clovers)
- Reading the price is faster
- Fixed: a Skip click could land on "[Class Reset]" when the wisp finished talking at the same moment. Skip is
  only pressed if nothing else showed up, and if the wisp ever asks "Are you sure?" the macro answers Nah. and stops


WHAT'S NEW IN V7.2
==================

Library
- The minigame no longer stops after a few seconds on some window sizes: it now keeps clicking until
  "Study finished" shows
- Pop ups you saved for "Study again" / "Leave" no longer click those buttons before the macro does (Focus and
  Rotate decide them) - you can delete those pop ups


WHAT'S NEW IN V7.1
==================

Library
- F6 always starts by walking to the wisp - no more "can't tell what's on screen" at the start
- The dialogue is found by reading its buttons, so it works at any window size (no health bar check)
- Moves are matched by name only - long names like "Paint Magic: Stormwash" are no longer marked maxed by mistake
- A move that disappears from the wisp's list (maxed) is taken out of Moves; if that was a misread, it comes back
  on the next read
- Removed: "Order: lowest level first" and the Lv / % shown in Moves (use the arrows in Moves for the order)


WHAT'S NEW IN V7
================

Library (rewritten for the new Clover Training)
- Stand by the chair and press F6: it walks to the wisp, picks Clover Training, reads the price, picks your move,
  clicks the clovers and uses "Study again" until the move is maxed - then the next move
- T1 / T2, Focus or Rotate and training order; it stops when the game says "Not enough gold"
- Works at any window size
- No more hotbar gold check, button pictures or Full Auto Setup
- New Setup page: How to use, Route, Training, Moves, Advanced

Every macro
- How to use card at the top of every macro (Library, Mining, Fishing, Skill): numbered steps, each with the
  button to click (or the key to press) right there - and pictures for the Library (Sync result, where to stand)
- Saved spots (pop ups, fishing, mining, Skill hotbar and areas) follow the Roblox window when you move it
  (after resizing Roblox, re-pick a spot if it's off)
- Snap Roblox: Roblox on the left, the macro on the right
- Less flicker on some PCs while the macros read the screen (cursor / game window flashing)
- Choosing your own sound works again (the file picker stays in front and tells you if something goes wrong)

PREREQUISITES & SYSTEM REQUIREMENTS
==================================

SOFTWARE REQUIREMENTS:
- Operating System: Windows 10 or Windows 11 (64-bit).
- Python: Version 3.11 to 3.14 (3.12 is recommended). The text reader (onnxruntime) isn't available for 3.10 or 3.15 - install 3.12 next to it (the launcher offers to).
- Microsoft Visual C++ Redistributable (x64): Required for OCR features.
  (the launcher will check for this and provide a download link if missing).

HARDWARE REQUIREMENTS:
- CPU: Intel Core i3 / AMD Ryzen 3 or better.
- RAM: 4GB Minimum (8GB+ recommended for OCR stability).
- GPU: Any modern GPU. (NVIDIA GPUs with CUDA support will make OCR significantly faster).

DISPLAY SETTINGS:
- Resolution: any - the macros follow the Roblox window's size and position (1920x1080 tested most).
- Windows Scaling: 100% is recommended.
- Game Mode: Windowed or Borderless Windowed mode is required for screen capture.
- Tip: Snap Roblox puts Roblox on the left and the macro on the right, so nothing covers the game.

INSTALLING PYTHON:
1. Download Python: Go to https://www.python.org/downloads/
2. Install Python: Run the installer. 
   *** IMPORTANT ***: Check the box that says "Add Python to PATH" during installation.
3. Verify Pip: Pip is usually installed with Python automatically.

FOLDERS
=======
- Windows_Launcher.bat - double-click this to start
- app\  - the program (replaced by updates)
- data\ - YOUR settings, routes, pictures and sounds (updates never touch it - back this up)
- docs\ - patch notes and guides

HOW TO RUN
==========

Windows_Launcher.bat (Windows 10 / 11 only - Mac and Linux aren't supported)
----------
Use this for daily use. It will automatically install required libraries, check for system dependencies, and start the macro.
Double-click this file to launch.

TROUBLESHOOTING: MALWARE WARNINGS
=================================
Some Antivirus software (including Windows Defender) may flag this project as "Malware", "Trojan", or "Keygen". These are **FALSE POSITIVES**.

Why is this happening?
1. Trojan/Keylogger: The macro uses libraries (keyboard, win32api) to simulate keystrokes and mouse clicks in Roblox. Since these libraries "hook" into your input, antivirus software flags them as potential keyloggers.
2. Keygen/Downloader: The `updater.py` script is designed to download the latest version from GitHub and replace local files. This behavior (downloading and modifying its own files) is a common trigger for "Keygen" or "Downloader" heuristics.

Is it safe?
Yes. The code is open-source. You can inspect `app/utils.py` to see exactly how keyboard/mouse inputs are handled, and `app/updater.py` to see how updates are processed.

USAGE
=====
- Pick a macro on the menu.
- Follow the "How to use" card at the top of its page - every step has the button to click right there.
- Press Start (F6) - in Roblox or on the bar at the bottom. F6 again stops it.