"""Full Sight - the desktop side: the eye in the tray, and opening the dashboard window.

THE TRAY. While the engine runs, Full Sight's eye sits in the tray by the clock, so it never runs unseen.
  * Click the eye (or OPEN FULL SIGHT in its menu) and the dashboard opens.
  * STOP FULL SIGHT stops the engine, and every open dashboard window closes with it.
  * Close the dashboard and Full Sight carries on in the tray. Started from the Start menu, it can stop with the window
    instead: untick KEEP RUNNING WHEN THE WINDOW CLOSES.
  * With no dashboard open, a new HIGH alert shows as a Windows notification (at most one every two minutes).
Plain ctypes over the shell's own tray API (Shell_NotifyIconW), with its own message loop on one thread: no extra
packages, and it costs nothing until you click it.

THE WINDOW. The dashboard opens in your default browser: as an app window (no tabs, no address bar) when that browser is
Chromium-based (Edge, Chrome, Brave, Vivaldi), as an ordinary tab in any other. Never in a browser you don't use, and
never elevated: an admin engine starts it with the signed-in desktop's own rights, the way Explorer would.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import subprocess
import threading
import time
import traceback
import webbrowser
import winreg
from collections import deque

CHROMIUM = frozenset({"msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe", "chromium.exe"})
WINDOW_SIZE = "--window-size=1680,1000"

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_shell = ctypes.WinDLL("shell32", use_last_error=True)


def _proto(fn, restype, *argtypes):
    """Declare a Windows function's types once. Without argtypes, ctypes passes 64-bit handles as 32-bit ints."""
    fn.restype, fn.argtypes = restype, list(argtypes)
    return fn


# ======================================================================= which browser opens web links
_ASSOC = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https"


def _reg_str(root, path: str, name: str) -> str | None:
    try:
        with winreg.OpenKey(root, path) as k:
            v = winreg.QueryValueEx(k, name)[0]
        return v if isinstance(v, str) and v else None
    except OSError:
        return None


def browser_progid() -> str | None:
    """Which program Windows opens web links with (Settings > Apps > Default apps).

    Windows 11 now keeps the choice under UserChoiceLatest and can leave the older UserChoice key behind holding an
    earlier pick: on the laptop this was found on, UserChoiceLatest said Chrome and UserChoice still said Edge. So Latest
    wins, and the old key is only read where Latest is missing (Windows 10, older Windows 11)."""
    return (_reg_str(winreg.HKEY_CURRENT_USER, _ASSOC + r"\UserChoiceLatest\ProgId", "ProgId")
            or _reg_str(winreg.HKEY_CURRENT_USER, _ASSOC + r"\UserChoice", "ProgId"))


def default_browser() -> str | None:
    """The default browser's .exe, or None if Windows doesn't say or the file isn't there."""
    prog = browser_progid()
    cmd = prog and _reg_str(winreg.HKEY_CLASSES_ROOT, prog + r"\shell\open\command", "")
    m = cmd and (re.match(r'\s*"([^"]+)"', cmd) or re.match(r"\s*(\S+)", cmd))
    exe = os.path.expandvars(m.group(1)) if m else None
    return exe if exe and os.path.isfile(exe) else None


def app_window(url: str, exe: str | None) -> list[str] | None:
    """The command for an app window, when the browser can draw one (Chromium-based); None for any other."""
    if exe and os.path.basename(exe).lower() in CHROMIUM:
        return [exe, f"--app={url}", WINDOW_SIZE]
    return None


# ======================================================================= starting a program as the signed-in desktop
class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


_GetShellWindow = _proto(_u32.GetShellWindow, wt.HWND)
_GetWindowThreadProcessId = _proto(_u32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
_OpenProcess = _proto(_k32.OpenProcess, wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_CloseHandle = _proto(_k32.CloseHandle, wt.BOOL, wt.HANDLE)
_OpenProcessToken = _proto(_adv.OpenProcessToken, wt.BOOL, wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE))
_DuplicateTokenEx = _proto(_adv.DuplicateTokenEx, wt.BOOL, wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_int,
                           ctypes.c_int, ctypes.POINTER(wt.HANDLE))
_CreateProcessWithTokenW = _proto(_adv.CreateProcessWithTokenW, wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPCWSTR, wt.LPWSTR,
                                  wt.DWORD, ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(_STARTUPINFOW),
                                  ctypes.POINTER(_PROCESS_INFORMATION))

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TOKEN_ASSIGN_PRIMARY, _TOKEN_DUPLICATE, _TOKEN_QUERY = 0x0001, 0x0002, 0x0008
_TOKEN_ADJUST_DEFAULT, _TOKEN_ADJUST_SESSIONID = 0x0080, 0x0100
_SECURITY_IMPERSONATION, _TOKEN_PRIMARY = 2, 1


def run_as_desktop(cmd: list[str]) -> bool:
    """Start `cmd` with the rights of the signed-in desktop (a copy of Explorer's own token), never this admin engine's.

    This is how an elevated program starts an unelevated one: CreateProcessWithTokenW, which needs the impersonate
    privilege that an elevated admin has. False if any step is refused, and then nothing was started."""
    hwnd = _GetShellWindow()
    if not hwnd:
        return False
    pid = wt.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = _OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not proc:
        return False
    tok, dup = wt.HANDLE(), wt.HANDLE()
    try:
        if not _OpenProcessToken(proc, _TOKEN_DUPLICATE, ctypes.byref(tok)):
            return False
        rights = _TOKEN_QUERY | _TOKEN_ASSIGN_PRIMARY | _TOKEN_DUPLICATE | _TOKEN_ADJUST_DEFAULT | _TOKEN_ADJUST_SESSIONID
        if not _DuplicateTokenEx(tok, rights, None, _SECURITY_IMPERSONATION, _TOKEN_PRIMARY, ctypes.byref(dup)):
            return False
        si = _STARTUPINFOW(cb=ctypes.sizeof(_STARTUPINFOW))
        pi = _PROCESS_INFORMATION()
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
        if not _CreateProcessWithTokenW(dup, 0, cmd[0], line, 0, None, None, ctypes.byref(si), ctypes.byref(pi)):
            return False
        _CloseHandle(pi.hThread)
        _CloseHandle(pi.hProcess)
        return True
    finally:
        for h in (dup, tok):
            if h:
                _CloseHandle(h)
        _CloseHandle(proc)


def open_dashboard(url: str, admin: bool) -> str:
    """Open the dashboard window. Returns how it was opened, for the log."""
    cmd = app_window(url, default_browser())
    if admin:
        if cmd and run_as_desktop(cmd):
            return "app window, as the signed-in user"
        # Explorer opens a link with the desktop's rights too, as an ordinary tab in the default browser.
        subprocess.Popen(["explorer.exe", url])
        return "browser tab, through Explorer"
    if cmd:
        subprocess.Popen(cmd)
        return "app window"
    webbrowser.open(url)
    return "browser tab"


# ======================================================================= settings that outlive a restart
class Settings:
    """desktop.json in the data folder: keep running when the window closes (yes until you untick it), and whether
    Full Sight has already told you it carries on in the tray."""

    def __init__(self, data_dir: str) -> None:
        self.path = os.path.join(data_dir, "desktop.json")
        self.lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        self.d = d if isinstance(d, dict) else {}

    def get(self, key: str, default=None):
        with self.lock:
            return self.d.get(key, default)

    def set(self, key: str, value) -> None:
        with self.lock:
            self.d[key] = value
            try:
                with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(self.d, f, indent=1)
                os.replace(self.path + ".tmp", self.path)
            except OSError:
                pass  # a read-only data folder costs the choice its memory, never the engine


# ======================================================================= the tray icon
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
                ("hIconSm", wt.HICON)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT),  # a union with uTimeout, which Windows no longer reads
                ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD), ("guidItem", GUID),
                ("hBalloonIcon", wt.HICON)]


_GetModuleHandleW = _proto(_k32.GetModuleHandleW, wt.HMODULE, wt.LPCWSTR)
_RegisterClassExW = _proto(_u32.RegisterClassExW, wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
_UnregisterClassW = _proto(_u32.UnregisterClassW, wt.BOOL, wt.LPCWSTR, wt.HINSTANCE)
_CreateWindowExW = _proto(_u32.CreateWindowExW, wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p)
_DefWindowProcW = _proto(_u32.DefWindowProcW, LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_DestroyWindow = _proto(_u32.DestroyWindow, wt.BOOL, wt.HWND)
_PostMessageW = _proto(_u32.PostMessageW, wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_PostQuitMessage = _proto(_u32.PostQuitMessage, None, ctypes.c_int)
_GetMessageW = _proto(_u32.GetMessageW, wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
_TranslateMessage = _proto(_u32.TranslateMessage, wt.BOOL, ctypes.POINTER(wt.MSG))
_DispatchMessageW = _proto(_u32.DispatchMessageW, LRESULT, ctypes.POINTER(wt.MSG))
_RegisterWindowMessageW = _proto(_u32.RegisterWindowMessageW, wt.UINT, wt.LPCWSTR)
_ChangeWindowMessageFilterEx = _proto(_u32.ChangeWindowMessageFilterEx, wt.BOOL, wt.HWND, wt.UINT, wt.DWORD,
                                      ctypes.c_void_p)
_SetTimer = _proto(_u32.SetTimer, ctypes.c_size_t, wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p)
_KillTimer = _proto(_u32.KillTimer, wt.BOOL, wt.HWND, ctypes.c_size_t)
_LoadImageW = _proto(_u32.LoadImageW, wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT)
_LoadIconW = _proto(_u32.LoadIconW, wt.HICON, wt.HINSTANCE, ctypes.c_void_p)
_DestroyIcon = _proto(_u32.DestroyIcon, wt.BOOL, wt.HICON)
_CreatePopupMenu = _proto(_u32.CreatePopupMenu, wt.HMENU)
_AppendMenuW = _proto(_u32.AppendMenuW, wt.BOOL, wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR)
_SetMenuDefaultItem = _proto(_u32.SetMenuDefaultItem, wt.BOOL, wt.HMENU, wt.UINT, wt.UINT)
_TrackPopupMenuEx = _proto(_u32.TrackPopupMenuEx, wt.UINT, wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, wt.HWND,
                           ctypes.c_void_p)
_DestroyMenu = _proto(_u32.DestroyMenu, wt.BOOL, wt.HMENU)
_SetForegroundWindow = _proto(_u32.SetForegroundWindow, wt.BOOL, wt.HWND)
_GetCursorPos = _proto(_u32.GetCursorPos, wt.BOOL, ctypes.POINTER(wt.POINT))
_Shell_NotifyIconW = _proto(_shell.Shell_NotifyIconW, wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))

WM_NULL, WM_DESTROY, WM_CLOSE, WM_CONTEXTMENU, WM_TIMER, WM_LBUTTONDBLCLK = 0x0000, 0x0002, 0x0010, 0x007B, 0x0113, 0x0203
WM_TRAY, WM_WAKE = 0x8001, 0x8002  # WM_APP + 1: the eye was clicked; WM_APP + 2: a notification is waiting
NIN_SELECT, NIN_KEYSELECT, NIN_BALLOONUSERCLICK = 0x0400, 0x0401, 0x0405
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 0x01, 0x02, 0x04, 0x10, 0x80
NIIF_INFO, NIIF_WARNING = 0x01, 0x02
NOTIFYICON_VERSION_4 = 4
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0000, 0x0001, 0x0008, 0x0800
TPM_RIGHTBUTTON, TPM_BOTTOMALIGN, TPM_NONOTIFY, TPM_RETURNCMD = 0x0002, 0x0020, 0x0080, 0x0100
IMAGE_ICON, LR_LOADFROMFILE, IDI_APPLICATION, MSGFLT_ALLOW = 1, 0x0010, 32512, 1
ID_OPEN, ID_KEEP, ID_STOP = 1, 2, 3
RETRY_TIMER = 1


def tray_icon_size() -> int:
    """The tray's icon size in pixels: 16 at 100 % display scaling, 24 at 150 %, 32 at 200 %. Read from the scaling
    Windows applies, so the eye stays sharp on a high-DPI screen whatever this process was told about DPI."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop\WindowMetrics") as k:
            dpi = int(winreg.QueryValueEx(k, "AppliedDPI")[0])
    except (OSError, ValueError, TypeError):
        dpi = 96
    return max(16, min(64, round(16 * dpi / 96)))


class Tray:
    """The eye in the tray. Its menu's actions run on a thread of their own, never on the tray's: a slow one must not
    freeze the menu, and STOP closes the tray itself, which would wait forever for its own thread."""

    def __init__(self, tip: str, icon_path: str, on_open, on_stop, status=lambda: "", keep: Settings | None = None) -> None:
        self.tip = tip[:127]
        self.icon_path = icon_path
        self.on_open, self.on_stop, self.status = on_open, on_stop, status
        self.keep = keep           # None: this copy has no keep-running choice to offer (it never stops on its own)
        self.hwnd = None
        self.hicon = None
        self.shown = False         # the eye is in the tray right now
        self.ready = threading.Event()
        self._own_icon = False
        self._notes: deque = deque(maxlen=4)
        self._thread: threading.Thread | None = None
        self._last_open = 0.0
        self._taskbar_created = 0
        self._cls = f"FullSightTray{os.getpid()}"
        self._proc = WNDPROC(self._wndproc)  # held here: Windows calls it for as long as the window lives

    # ---------------------------------------------------------------- from any thread
    def start(self, wait: float = 5.0) -> bool:
        self._thread = threading.Thread(target=self._run, daemon=True, name="fs-tray")
        self._thread.start()
        self.ready.wait(wait)
        return self.hwnd is not None

    def keep_running(self) -> bool:
        """Whether closing the dashboard leaves Full Sight running: only while the eye really is in the tray."""
        return self.shown and (self.keep is None or bool(self.keep.get("keep", True)))

    def notify(self, title: str, text: str, warn: bool = False) -> None:
        """A Windows notification from the eye. Handed to the tray's own thread, which owns the icon."""
        if self.hwnd:
            self._notes.append((title[:63], text[:255], warn))
            _PostMessageW(self.hwnd, WM_WAKE, 0, 0)

    def close(self, wait: float = 2.0) -> None:
        """Take the eye out of the tray and end its thread."""
        t = self._thread
        if self.hwnd and t and t.is_alive():
            _PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            if threading.current_thread() is not t:
                t.join(wait)

    # ---------------------------------------------------------------- the tray's own thread
    def _run(self) -> None:
        hinst = _GetModuleHandleW(None)
        try:
            wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=self._proc, hInstance=hinst,
                             lpszClassName=self._cls)
            if not _RegisterClassExW(ctypes.byref(wc)):
                print(f"  tray: could not register its window class (error {ctypes.get_last_error()})")
                return
            # A hidden top-level window, never shown: it receives the eye's clicks and Explorer's TaskbarCreated
            # broadcast (a message-only window would miss that one).
            self.hwnd = _CreateWindowExW(0, self._cls, "Full Sight", 0, 0, 0, 0, 0, None, None, hinst, None)
            if not self.hwnd:
                print(f"  tray: could not create its window (error {ctypes.get_last_error()})")
                return
            self._taskbar_created = _RegisterWindowMessageW("TaskbarCreated")
            # An admin engine sits above Explorer, and Windows drops messages sent up that gap unless they are let
            # through: the eye's clicks and the broadcast that says the taskbar came back.
            for m in (WM_TRAY, self._taskbar_created):
                _ChangeWindowMessageFilterEx(self.hwnd, m, MSGFLT_ALLOW, None)
            self.hicon = self._load_icon()
            self._add()
        finally:
            self.ready.set()
        msg = wt.MSG()
        while _GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _TranslateMessage(ctypes.byref(msg))
            _DispatchMessageW(ctypes.byref(msg))
        if self._own_icon and self.hicon:
            _DestroyIcon(self.hicon)
        self.hwnd = None
        _UnregisterClassW(self._cls, hinst)

    def _load_icon(self):
        size = tray_icon_size()
        h = None
        if self.icon_path and os.path.isfile(self.icon_path):
            h = _LoadImageW(None, self.icon_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
        self._own_icon = bool(h)
        return h or _LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        n = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1, uFlags=flags,
                            uCallbackMessage=WM_TRAY, hIcon=self.hicon)
        n.szTip = self.tip
        return n

    def _add(self) -> None:
        n = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        if _Shell_NotifyIconW(NIM_ADD, ctypes.byref(n)) or _Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(n)):
            n.uVersion = NOTIFYICON_VERSION_4
            _Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(n))
            self.shown = True
            _KillTimer(self.hwnd, RETRY_TIMER)
        else:
            # Started at sign-in before the taskbar is up: try again every two seconds until it is.
            self.shown = False
            _SetTimer(self.hwnd, RETRY_TIMER, 2000, None)

    def _remove(self) -> None:
        if self.shown:
            _Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
            self.shown = False

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_TRAY:
                ev = lp & 0xFFFF
                if ev in (NIN_SELECT, NIN_KEYSELECT, NIN_BALLOONUSERCLICK, WM_LBUTTONDBLCLK):
                    self._open()
                elif ev == WM_CONTEXTMENU:
                    self._menu(ctypes.c_short(wp & 0xFFFF).value, ctypes.c_short((wp >> 16) & 0xFFFF).value)
                return 0
            if msg == WM_WAKE:
                while self._notes:
                    title, text, warn = self._notes.popleft()
                    n = self._nid(NIF_INFO)
                    n.szInfoTitle, n.szInfo = title, text
                    n.dwInfoFlags = NIIF_WARNING if warn else NIIF_INFO
                    _Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(n))
                return 0
            if msg == WM_TIMER and wp == RETRY_TIMER:
                self._add()
                return 0
            if self._taskbar_created and msg == self._taskbar_created:
                self.shown = False  # Explorer restarted and the old eye went with it
                self._add()
                return 0
            if msg == WM_CLOSE:
                self._remove()
                _DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                _PostQuitMessage(0)
                return 0
        except Exception:  # a broken click must never take the engine down
            traceback.print_exc()
        return _DefWindowProcW(hwnd, msg, wp, lp)

    def _menu(self, x: int, y: int) -> None:
        m = _CreatePopupMenu()
        cmd = 0
        try:
            _AppendMenuW(m, MF_STRING, ID_OPEN, "Open Full Sight")
            _SetMenuDefaultItem(m, ID_OPEN, 0)
            _AppendMenuW(m, MF_SEPARATOR, 0, None)
            st = self.status()
            if st:
                _AppendMenuW(m, MF_STRING | MF_GRAYED, 0, st)
            if self.keep is not None:
                _AppendMenuW(m, MF_STRING | (MF_CHECKED if self.keep.get("keep", True) else 0), ID_KEEP,
                             "Keep running when the window closes")
            _AppendMenuW(m, MF_SEPARATOR, 0, None)
            _AppendMenuW(m, MF_STRING, ID_STOP, "Stop Full Sight")
            if not (x or y):
                pt = wt.POINT()
                _GetCursorPos(ctypes.byref(pt))
                x, y = pt.x, pt.y
            _SetForegroundWindow(self.hwnd)  # without this the menu stays open when you click somewhere else
            cmd = _TrackPopupMenuEx(m, TPM_RIGHTBUTTON | TPM_BOTTOMALIGN | TPM_NONOTIFY | TPM_RETURNCMD, x, y,
                                    self.hwnd, None)
            _PostMessageW(self.hwnd, WM_NULL, 0, 0)
        finally:
            _DestroyMenu(m)
        if cmd == ID_OPEN:
            self._open()
        elif cmd == ID_KEEP and self.keep is not None:
            self.keep.set("keep", not self.keep.get("keep", True))
        elif cmd == ID_STOP:
            self._spawn(self.on_stop)

    def _open(self) -> None:
        now = time.monotonic()
        if now - self._last_open < 1.5:  # a double-click arrives as a click too: one window, not two
            return
        self._last_open = now
        self._spawn(self.on_open)

    @staticmethod
    def _spawn(fn) -> None:
        def go():
            try:
                fn()
            except Exception:
                traceback.print_exc()
        threading.Thread(target=go, daemon=True, name="fs-tray-action").start()
