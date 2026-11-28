<p align="center">
  <img src="screenshots/icon.png" width="96" alt="Lockness Monster">
</p>

<h1 align="center">Lockness Monster</h1>

<p align="center">The monster that freezes your mouse and keyboard.</p>

<p align="center">
  A tiny Windows tray app that locks your mouse and keyboard with a hotkey.
  Optional <b>hard lock</b> also blocks <code>Ctrl+Alt+Del</code> and <code>Win+L</code>.
</p>

---

## What it does

Press the hotkey (default **Ctrl+Q**) and your mouse and keyboard are locked.
Press it again to unlock. No pop-ups, no confirmations — the tray icon just
turns red when locked and green when unlocked.

Handy when you need to wipe the keyboard, keep a cat off it, or leave something
running on screen that nobody should touch.

<p align="center">
  <img src="screenshots/states.png" width="430" alt="Locked / unlocked icons">
</p>

## Features

- **One hotkey** to lock and unlock everything (default `Ctrl+Q`, changeable).
- **Tray only** — no window, just a padlock-monster icon showing the state.
- **Change the hotkey** from the menu; any combo with Ctrl / Alt / Shift / Win.
- **Hard lock** (optional) — also kills `Ctrl+Alt+Del` and `Win+L`.
- **Run at startup** toggle.
- **Bilingual** — English (default) and Polish, switchable in the menu.
- **About** dialog with links.
- Settings are remembered between runs.

<p align="center">
  <img src="screenshots/menu.png" width="330" alt="Tray menu">
  &nbsp;&nbsp;
  <img src="screenshots/dialog.png" width="360" alt="Change hotkey dialog">
</p>

## Hard lock

Normally `Ctrl+Alt+Del` and `Win+L` can't be blocked by a regular program —
Windows handles them below any user-level hook. Hard lock works around this by
**suspending `winlogon.exe`** (the process behind that screen) while the lock is
on, and resuming it on unlock. No driver, no permanent registry changes.

Good to know:

- Hard lock needs **administrator rights**. Run the app as administrator to use it.
- Ticking it in the menu does nothing on its own — it only kicks in when you
  **lock with the hotkey**, and lifts when you unlock.
- If the app ever **hangs** while locked, the only way out is a **restart**
  (hold the power button). On next start the app resumes `winlogon` automatically.
- After unlocking, the `Ctrl+Alt+Del` screen may flash once if someone pressed
  it during the lock — Windows queues it and replays it on resume. Harmless.

## Run from source

```
pip install pystray pillow
python lockness.py
```

(For hard lock, start it from an administrator terminal, or right-click →
*Run as administrator*.)

## Build a single .exe (Nuitka)

```
python -m nuitka --onefile --onefile-tempdir-spec="{CACHE_DIR}/{COMPANY}/{PRODUCT}/{VERSION}" --onefile-cache-mode=cached --windows-console-mode=disable --enable-plugin=tk-inter --include-data-files=created.png=created.png --windows-icon-from-ico=lockness.ico --company-name=nyorbee --product-name="Lockness Monster" --file-version=1.2.0 --product-version=1.2.0 --output-filename="Lockness Monster.exe" lockness.py
```

Add `--windows-uac-admin` if you want the exe to always start as administrator
(so hard lock is available without manually running it elevated).

## Config

Settings are stored in:

```
%APPDATA%\LocknessMonster\config.json
```

## Notes & limits

- Windows only (uses low-level keyboard/mouse hooks and the Win32 API).
- `Ctrl+Alt+Del` itself can't be fully suppressed without a kernel driver;
  hard lock suspends `winlogon` instead, which is enough to stop the screen
  from appearing while locked.
- When the app runs as administrator, even Task Manager's window becomes
  unclickable during a lock (same integrity level). Without admin, the plain
  lock leaves Task Manager reachable as an escape.

---

<p align="center">
  Created by <b>IT Guy</b> —
  <a href="https://facebook.com/ajtiguy">Facebook</a> ·
  <a href="https://github.com/nyorbee">GitHub</a>
</p>
