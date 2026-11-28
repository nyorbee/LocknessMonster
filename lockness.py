"""Lockness Monster – tray app that locks mouse & keyboard with a hotkey.

The monster that freezes your mouse and keyboard. Default hotkey Ctrl+Q.
Optional hard lock suspends winlogon so Ctrl+Alt+Del and Win+L stop working too.

Requires: pip install pystray pillow
"""
import ctypes
import json
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
import winreg
from ctypes import wintypes
from tkinter import messagebox

import pystray
from PIL import Image, ImageDraw

APP = "Lockness Monster"
SLUG = "LocknessMonster"
VERSION = "1.2.0"
CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), SLUG)
CFG_FILE = os.path.join(CFG_DIR, "config.json")
DEFAULT_HK = {"mods": ["ctrl"], "vk": 0x51, "name": "Q"}
DEFAULT_LANG = "en"

# ---------- i18n ----------

LANGS = {"en": "English", "pl": "Polski"}
TR = {
    "lock": {"en": "Lock", "pl": "Zablokuj"},
    "unlock": {"en": "Unlock", "pl": "Odblokuj"},
    "hotkey": {"en": "Hotkey: {hk}", "pl": "Skrót: {hk}"},
    "change_hotkey": {"en": "Change hotkey…", "pl": "Zmień skrót…"},
    "hard_lock": {"en": "Hard lock (Ctrl+Alt+Del, Win+L)",
                  "pl": "Twarda blokada (Ctrl+Alt+Del, Win+L)"},
    "autostart": {"en": "Run at startup", "pl": "Uruchamiaj z Windows"},
    "language": {"en": "Language", "pl": "Język"},
    "quit": {"en": "Quit", "pl": "Zakończ"},
    "st_locked": {"en": "LOCKED", "pl": "ZABLOKOWANE"},
    "st_unlocked": {"en": "unlocked", "pl": "odblokowane"},
    "dlg_title": {"en": "{app} – change hotkey", "pl": "{app} – zmiana skrótu"},
    "dlg_prompt": {"en": "Press a new key combination\n"
                         "(with Ctrl / Alt / Shift / Win). Esc = cancel.",
                   "pl": "Naciśnij nową kombinację klawiszy\n"
                         "(z Ctrl / Alt / Shift / Win). Esc = anuluj."},
    "need_mod": {"en": "Add at least one modifier.",
                 "pl": "Dodaj co najmniej jeden modyfikator."},
    "save": {"en": "Save", "pl": "Zapisz"},
    "cancel": {"en": "Cancel", "pl": "Anuluj"},
    "hard_admin": {"en": "Hard lock requires administrator rights.\n\n"
                         "Quit {app} and start it again as administrator "
                         "(right-click → Run as administrator), then enable it.",
                   "pl": "Twarda blokada wymaga uprawnień administratora.\n\n"
                         "Zamknij program {app} i uruchom go ponownie jako administrator "
                         "(prawy przycisk → Uruchom jako administrator), "
                         "a potem ją włącz."},
    "hard_title": {"en": "{app} – hard lock", "pl": "{app} – twarda blokada"},
    "about": {"en": "About", "pl": "O programie"},
    "about_title": {"en": "{app} – About", "pl": "{app} – O programie"},
    "tagline": {"en": "The monster that freezes your mouse and keyboard.",
                "pl": "Potwór, który zamraża mysz i klawiaturę."},
    "hard_confirm": {
        "en": "While locked, Ctrl+Alt+Del and Win+L will stop working "
              "(winlogon gets suspended).\n\n"
              "WARNING: if the app hangs while locked, the only way out is a "
              "restart (hold the power button).\n\nEnable?",
        "pl": "Podczas blokady Ctrl+Alt+Del i Win+L przestaną działać "
              "(winlogon zostaje zawieszony).\n\n"
              "UWAGA: jeśli program zawiśnie w trakcie blokady, jedynym wyjściem "
              "jest restart (przytrzymanie przycisku zasilania).\n\nWłączyć?"},
}


def t(key, **fmt):
    s = TR[key].get(LANG, TR[key]["en"])
    return s.format(**fmt) if fmt else s


def CHECK(on):
    return "☑  " if on else "☐  "  # ☑ / ☐ – checkmark wprost w tekście


def RADIO(on):
    return "●  " if on else "○  "  # ● / ○


def res_path(name):
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


LANG = DEFAULT_LANG

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.GetKeyNameTextW.argtypes = [ctypes.c_long, ctypes.c_wchar_p, ctypes.c_int]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT = 0x100, 0x101, 0x104, 0x105, 0x12

MOD_VKS = {
    0x10: "shift", 0xA0: "shift", 0xA1: "shift",
    0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
    0x12: "alt", 0xA4: "alt", 0xA5: "alt",
    0x5B: "win", 0x5C: "win",
}
MOD_ORDER = ["ctrl", "alt", "shift", "win"]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


def key_name(kb):
    vk = kb.vkCode
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    lp = (kb.scanCode << 16) | ((1 if kb.flags & 1 else 0) << 24)
    buf = ctypes.create_unicode_buffer(64)
    if user32.GetKeyNameTextW(lp, buf, 64):
        return buf.value
    return f"VK{vk:02X}"


def hk_text(mods, name):
    return "+".join([m.capitalize() for m in MOD_ORDER if m in mods] + [name])


def load_cfg():
    global LANG
    cfg = dict(DEFAULT_HK)
    cfg["lang"] = DEFAULT_LANG
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            c = json.load(f)
        if isinstance(c.get("vk"), int) and isinstance(c.get("mods"), list):
            cfg = c
    except Exception:
        pass
    LANG = cfg.get("lang") if cfg.get("lang") in LANGS else DEFAULT_LANG
    cfg["lang"] = LANG
    return cfg


def save_cfg(c):
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ---------- autostart (HKCU\...\Run) ----------

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def app_command():
    if "__compiled__" in globals():  # exe z Nuitki
        exe = getattr(globals()["__compiled__"], "original_argv0", None) or sys.argv[0]
        return f'"{os.path.abspath(exe)}"'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.abspath(__file__)}"'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, SLUG)
        return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, SLUG, 0, winreg.REG_SZ, app_command())
        else:
            try:
                winreg.DeleteValue(k, SLUG)
            except OSError:
                pass


# ---------- twarda blokada: zawieszanie winlogon.exe (Ctrl+Alt+Del, Win+L) ----------

ntdll = ctypes.WinDLL("ntdll")
ntdll.RtlAdjustPrivilege.argtypes = [wintypes.ULONG, wintypes.BOOLEAN,
                                     wintypes.BOOLEAN, ctypes.POINTER(wintypes.BOOLEAN)]
ntdll.RtlAdjustPrivilege.restype = ctypes.c_long
ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
ntdll.NtSuspendProcess.restype = ctypes.c_long
ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
ntdll.NtResumeProcess.restype = ctypes.c_long
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]

SE_DEBUG = 20
PROCESS_ALL_ACCESS = 0x1F0FFF
TH32CS_SNAPPROCESS = 0x2


class PE32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _session_of(pid):
    sid = wintypes.DWORD()
    kernel32.ProcessIdToSessionId(pid, ctypes.byref(sid))
    return sid.value


def find_winlogon():
    """PID-y winlogon.exe w naszej sesji."""
    my = _session_of(kernel32.GetCurrentProcessId())
    pids = []
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    e = PE32()
    e.dwSize = ctypes.sizeof(PE32)
    if kernel32.Process32FirstW(snap, ctypes.byref(e)):
        while True:
            if e.szExeFile.lower() == "winlogon.exe" and _session_of(e.th32ProcessID) == my:
                pids.append(e.th32ProcessID)
            if not kernel32.Process32NextW(snap, ctypes.byref(e)):
                break
    kernel32.CloseHandle(snap)
    return pids


def _winlogon(func):
    enabled = wintypes.BOOLEAN()
    ntdll.RtlAdjustPrivilege(SE_DEBUG, True, False, ctypes.byref(enabled))
    ok = False
    for pid in find_winlogon():
        h = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, pid)
        if h:
            func(h)
            kernel32.CloseHandle(h)
            ok = True
    return ok


def suspend_winlogon():
    return _winlogon(ntdll.NtSuspendProcess)


def resume_winlogon():
    return _winlogon(ntdll.NtResumeProcess)


class InputHook(threading.Thread):
    """Niskopoziomowe hooki klawiatury i myszy w osobnym wątku z pętlą komunikatów."""

    def __init__(self, events, mods, vk):
        super().__init__(daemon=True)
        self.events = events
        self.hk_mods = frozenset(mods)
        self.hk_vk = vk
        self.locked = False
        self.capture = False
        self.keys_down = set()
        self.swallow_up = set()
        self.allow_up = set()
        self.tid = None

    def toggle(self):
        self.locked = not self.locked
        if self.locked:
            # klawisze trzymane w chwili blokady mogą się normalnie "puścić"
            self.allow_up = set(self.keys_down)
        self.events.put(("state",))

    def _current_mods(self, cur_vk):
        if not self.locked:
            # sprzątanie "zawieszonych" klawiszy (np. po Ctrl+Alt+Del)
            for v in list(self.keys_down):
                if v != cur_vk and not (user32.GetAsyncKeyState(v) & 0x8000):
                    self.keys_down.discard(v)
        return frozenset(MOD_VKS[v] for v in self.keys_down if v in MOD_VKS)

    def _kb_proc(self, nCode, wParam, lParam):
        try:
            if nCode == 0:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = kb.vkCode
                down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if down:
                    mods = self._current_mods(vk)
                    is_new = vk not in self.keys_down
                    self.keys_down.add(vk)
                    if vk not in MOD_VKS:
                        if self.capture:
                            if is_new:
                                self.events.put(("captured", mods, vk, key_name(kb)))
                            self.swallow_up.add(vk)
                            return 1
                        if vk == self.hk_vk and mods == self.hk_mods:
                            self.swallow_up.add(vk)
                            if is_new:
                                self.toggle()
                            return 1
                else:
                    self.keys_down.discard(vk)
                    if vk in self.swallow_up:
                        self.swallow_up.discard(vk)
                        return 1
                    if self.locked and vk in self.allow_up:
                        self.allow_up.discard(vk)
                        return user32.CallNextHookEx(None, nCode, wParam, lParam)
                if self.locked:
                    return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def _ms_proc(self, nCode, wParam, lParam):
        if nCode == 0 and self.locked:
            return 1
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    def run(self):
        self.tid = kernel32.GetCurrentThreadId()
        self._kb_cb = HOOKPROC(self._kb_proc)
        self._ms_cb = HOOKPROC(self._ms_proc)
        hmod = kernel32.GetModuleHandleW(None)
        kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_cb, hmod, 0)
        ms_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_cb, hmod, 0)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if kb_hook:
            user32.UnhookWindowsHookEx(kb_hook)
        if ms_hook:
            user32.UnhookWindowsHookEx(ms_hook)

    def stop(self):
        self.locked = False
        if self.tid:
            user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)


def make_icon(locked, S=64):
    """Potwór z Loch Ness: zielony = odblokowane, czerwony = zablokowane."""
    sc = 4
    img = Image.new("RGBA", (S * sc, S * sc), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = S / 256.0 * sc

    def R(*c):
        return [v * k for v in c]

    body = (215, 50, 50, 255) if locked else (55, 175, 85, 255)
    dark = (150, 25, 28, 255) if locked else (33, 120, 60, 255)
    water = (70, 150, 215, 255)

    for cx in (120, 165, 205):  # humpy ciała wystające z wody
        d.arc(R(cx - 26, 150, cx + 26, 200), 180, 360, fill=body, width=int(16 * k))
    d.line(R(96, 185, 100, 150, 108, 110, 120, 80, 140, 62),
           fill=body, width=int(30 * k), joint="curve")  # szyja
    d.ellipse(R(126, 40, 182, 92), fill=body)   # głowa
    d.ellipse(R(150, 60, 190, 90), fill=body)   # pyszczek
    d.polygon(R(138, 44, 150, 16, 158, 46), fill=dark)  # róg
    d.ellipse(R(150, 54, 166, 70), fill=(255, 255, 255, 255))  # oko
    d.ellipse(R(156, 58, 164, 66), fill=(40, 40, 40, 255))
    if locked:
        d.line(R(146, 50, 168, 58), fill=dark, width=int(7 * k))  # zła brew
    else:
        d.arc(R(160, 72, 182, 86), 20, 150, fill=dark, width=int(5 * k))  # uśmiech
    for yy, col in ((196, water), (214, (120, 185, 235, 255))):  # woda
        pts = []
        x = 6
        while x <= 250:
            pts.append((x, yy + (7 if (int(x) // 16) % 2 else -7)))
            x += 8
        d.line(R(*[v for p in pts for v in p]), fill=col, width=int(9 * k), joint="curve")
    return img.resize((S, S), Image.LANCZOS)


class HotkeyDialog:
    def __init__(self, app):
        self.app = app
        self.new = None
        w = self.win = tk.Toplevel(app.root)
        w.title(t("dlg_title", app=APP))
        w.resizable(False, False)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.cancel)

        tk.Label(w, text=t("dlg_prompt"), justify="center").pack(padx=20, pady=(16, 8))
        self.var = tk.StringVar(value=hk_text(app.cfg["mods"], app.cfg["name"]))
        tk.Label(w, textvariable=self.var, font=("Segoe UI", 16, "bold")).pack(pady=6)
        self.info = tk.StringVar()
        tk.Label(w, textvariable=self.info, fg="#b03030").pack()
        bf = tk.Frame(w)
        bf.pack(pady=(8, 14))
        self.save_btn = tk.Button(bf, text=t("save"), width=10, state="disabled", command=self.save)
        self.save_btn.pack(side="left", padx=6)
        tk.Button(bf, text=t("cancel"), width=10, command=self.cancel).pack(side="left", padx=6)

        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_width()) // 2
        y = (w.winfo_screenheight() - w.winfo_height()) // 2
        w.geometry(f"+{x}+{y}")
        app.hook.capture = True

    def on_captured(self, mods, vk, name):
        if vk == 0x1B and not mods:
            self.cancel()
            return
        if not mods:
            self.info.set(t("need_mod"))
            return
        self.info.set("")
        self.new = {"mods": [m for m in MOD_ORDER if m in mods], "vk": vk, "name": name}
        self.var.set(hk_text(mods, name))
        self.save_btn.config(state="normal")

    def save(self):
        if self.new:
            self.app.set_hotkey(self.new)
        self.close()

    def cancel(self):
        self.close()

    def close(self):
        self.app.hook.capture = False
        self.app.dialog = None
        self.win.destroy()


class AboutDialog:
    FB = "https://facebook.com/ajtiguy"
    GH = "https://github.com/nyorbee"
    WWW = "https://itguy.com.pl"

    def __init__(self, app):
        self.app = app
        self._imgs = []
        w = self.win = tk.Toplevel(app.root)
        w.title(t("about_title", app=APP))
        w.resizable(False, False)
        w.attributes("-topmost", True)
        w.configure(bg="white")
        w.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(w, text=APP, font=("Segoe UI", 18, "bold"), bg="white").pack(padx=36, pady=(20, 0))
        tk.Label(w, text=f"v{VERSION}", fg="#888", bg="white").pack()
        tk.Label(w, text=t("tagline"), wraplength=380, justify="center",
                 bg="white").pack(padx=24, pady=(10, 16))
        self._banner(w)
        link = tk.Label(w, text="itguy.com.pl", fg="#1a6fd6", cursor="hand2", bg="white",
                        font=("Segoe UI", 11, "underline"))
        link.pack(pady=(12, 18))
        link.bind("<Button-1>", lambda e: webbrowser.open(self.WWW))

        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_width()) // 2
        y = (w.winfo_screenheight() - w.winfo_height()) // 2
        w.geometry(f"+{x}+{y}")

    def _banner(self, parent):
        try:
            from PIL import ImageTk, ImageEnhance
            im = Image.open(res_path("created.png")).convert("RGBA")
            W = 360
            H = max(1, round(im.height * W / im.width))
            im = im.resize((W, H), Image.LANCZOS)
            half = W // 2
            frame = tk.Frame(parent, bg="white")
            frame.pack(pady=2)
            for x0, x1, url in ((0, half, self.FB), (half, W, self.GH)):
                part = im.crop((x0, 0, x1, H))
                norm = ImageTk.PhotoImage(part)
                hot = ImageTk.PhotoImage(ImageEnhance.Brightness(part).enhance(1.18))
                self._imgs += [norm, hot]
                lbl = tk.Label(frame, image=norm, bd=0, bg="white", cursor="hand2")
                lbl.pack(side="left")
                lbl.bind("<Enter>", lambda e, l=lbl, h=hot: l.config(image=h))
                lbl.bind("<Leave>", lambda e, l=lbl, n=norm: l.config(image=n))
                lbl.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))
        except Exception:
            # fallback bez PIL/ImageTk: cały baner, lewa połowa FB, prawa GitHub
            try:
                ph = tk.PhotoImage(file=res_path("created.png"))
                if ph.width() > 440:
                    ph = ph.subsample(2)
                self._imgs.append(ph)
                cv = tk.Canvas(parent, width=ph.width(), height=ph.height(),
                               highlightthickness=0, bg="white", cursor="hand2")
                cv.create_image(0, 0, anchor="nw", image=ph)
                cv.pack(pady=2)
                hw = ph.width() // 2
                cv.bind("<Button-1>", lambda e: webbrowser.open(
                    self.FB if e.x < hw else self.GH))
            except Exception:
                pass

    def close(self):
        self.app.about = None
        self.win.destroy()


class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.events = queue.Queue()
        self.root = tk.Tk()
        self.root.withdraw()
        self.dialog = None
        self.about = None
        self.autostart = autostart_enabled()
        self.admin = is_admin()
        self.hard_suspended = False
        if self.cfg.get("hard_suspended"):
            # poprzednia instancja padła z zawieszonym winlogonem – wznów
            resume_winlogon()
            self.cfg["hard_suspended"] = False
            save_cfg(self.cfg)
        self.hook = InputHook(self.events, self.cfg["mods"], self.cfg["vk"])
        self.hook.start()

        lang_menu = pystray.Menu(*[
            pystray.MenuItem((lambda code, name: lambda i: RADIO(LANG == code) + name)(code, name),
                             (lambda code: lambda: self.events.put(("lang", code)))(code))
            for code, name in LANGS.items()
        ])
        menu = pystray.Menu(
            pystray.MenuItem(lambda i: t("unlock") if self.hook.locked else t("lock"),
                             lambda: self.events.put(("toggle",)), default=True),
            pystray.MenuItem(lambda i: t("hotkey", hk=hk_text(self.cfg["mods"], self.cfg["name"])),
                             None, enabled=False),
            pystray.MenuItem(lambda i: t("change_hotkey"), lambda: self.events.put(("hotkey",))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda i: CHECK(bool(self.cfg.get("hard"))) + t("hard_lock"),
                             lambda: self.events.put(("hard",))),
            pystray.MenuItem(lambda i: CHECK(self.autostart) + t("autostart"),
                             lambda: self.events.put(("autostart",))),
            pystray.MenuItem(lambda i: t("language"), lang_menu),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda i: t("about"), lambda: self.events.put(("about",))),
            pystray.MenuItem(lambda i: t("quit"), lambda: self.events.put(("quit",))),
        )
        self.icon = pystray.Icon(SLUG, make_icon(False), self._title(), menu)
        self.icon.run_detached()
        self.root.after(50, self.poll)

    def _title(self):
        state = t("st_locked") if self.hook.locked else t("st_unlocked")
        return f"{APP} – {state} ({hk_text(self.cfg['mods'], self.cfg['name'])})"

    def set_hotkey(self, c):
        c["lang"] = LANG
        if "hard" in self.cfg:
            c["hard"] = self.cfg["hard"]
        self.cfg = c
        save_cfg(c)
        self.hook.hk_mods = frozenset(c["mods"])
        self.hook.hk_vk = c["vk"]
        self.refresh()

    def set_lang(self, code):
        global LANG
        if code in LANGS:
            LANG = code
            self.cfg["lang"] = code
            save_cfg(self.cfg)
            self.refresh()

    def toggle_autostart(self):
        try:
            set_autostart(not self.autostart)
        except OSError:
            pass
        self.autostart = autostart_enabled()
        self.icon.update_menu()

    def toggle_hard(self):
        if self.cfg.get("hard"):
            self.cfg["hard"] = False
        else:
            if not self.admin:
                self.root.attributes("-topmost", True)
                messagebox.showwarning(APP, t("hard_admin", app=APP), parent=self.root)
                return
            self.root.attributes("-topmost", True)
            ok = messagebox.askyesno(t("hard_title", app=APP), t("hard_confirm"), parent=self.root)
            if not ok:
                return
            self.cfg["hard"] = True
        save_cfg(self.cfg)
        # samo zaznaczenie nic nie robi – zadziała dopiero przy blokadzie skrótem
        self.icon.update_menu()

    def sync_hard(self):
        want = self.hook.locked and bool(self.cfg.get("hard")) and self.admin
        if want and not self.hard_suspended:
            if suspend_winlogon():
                self.hard_suspended = True
        elif not want and self.hard_suspended:
            resume_winlogon()
            self.hard_suspended = False
        # flaga na dysku: ratunek, gdyby program padł z zawieszonym winlogonem
        if bool(self.cfg.get("hard_suspended")) != self.hard_suspended:
            self.cfg["hard_suspended"] = self.hard_suspended
            save_cfg(self.cfg)

    def refresh(self):
        self.sync_hard()
        self.icon.icon = make_icon(self.hook.locked)
        self.icon.title = self._title()
        self.icon.update_menu()

    def poll(self):
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "state":
                    self.refresh()
                elif kind == "toggle":
                    self.hook.toggle()
                elif kind == "hotkey":
                    if self.dialog:
                        self.dialog.win.lift()
                    else:
                        self.dialog = HotkeyDialog(self)
                elif kind == "captured":
                    if self.dialog:
                        self.dialog.on_captured(*ev[1:])
                elif kind == "autostart":
                    self.toggle_autostart()
                elif kind == "hard":
                    self.toggle_hard()
                elif kind == "lang":
                    self.set_lang(ev[1])
                elif kind == "about":
                    if self.about:
                        self.about.win.lift()
                    else:
                        self.about = AboutDialog(self)
                elif kind == "quit":
                    self.hook.stop()
                    if self.hard_suspended:
                        resume_winlogon()
                        self.hard_suspended = False
                        self.cfg["hard_suspended"] = False
                        save_cfg(self.cfg)
                    try:
                        self.icon.stop()
                    except Exception:
                        pass
                    try:
                        self.root.quit()
                        self.root.destroy()
                    except Exception:
                        pass
                    os._exit(0)  # pewne zamknięcie – ubija też wiszące wątki traya/hooka
        except queue.Empty:
            pass
        self.root.after(50, self.poll)

    def run(self):
        self.root.mainloop()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    kernel32.CreateMutexW(None, False, "Local\\LocknessMonster_nyorbee")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        sys.exit(0)
    App().run()


if __name__ == "__main__":
    main()
