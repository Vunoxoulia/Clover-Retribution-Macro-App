HOW TO RUN SPATIAL MACRO
========================

WHAT'S NEW IN V7.1
==================

Library (rewritten for the new Clover Training)
- Stand by the chair and press F6: it walks to the wisp, opens Clover Training (T1 or T2), picks your move and
  clicks the clovers - Focus uses "Study again" until the move is done, Rotate moves on to the next move
- Moves are read from the wisp's list by name (Sync, F4); a move that disappears from the list (maxed) is taken
  out of Moves by itself
- T1 / T2, Focus or Rotate, training order (arrows in Moves); it stops when the game says "Not enough gold"
- Works at any window size, a snapped Roblox window included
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