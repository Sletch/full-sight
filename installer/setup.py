"""Full Sight's copy-paste setup, second half. setup.ps1 downloads FullSight.zip, unpacks it and runs this with the
Python that comes in the zip:

    python\\python.exe -B installer\\setup.py              Start-menu shortcut + Settings > Apps entry, then open Full Sight
    python\\python.exe -B installer\\setup.py --uninstall  take it all away again (Settings > Apps > Uninstall runs this)

It is plain Python and Windows' own APIs on purpose. Where Smart App Control or App Control is on, PowerShell can be
held in Constrained Language mode, which can't make shortcuts (no COM objects there). Python's own files are signed
by the Python Software Foundation, so they run.

Other options: --no-open (don't start Full Sight), --name NAME (shortcut and Apps entry name, for tests),
--keep-data / --delete-data (skip the question), --no-elevate (skip the admin step of an uninstall).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import winreg

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = os.path.join(APP, "python", "python.exe")
ICON = os.path.join(APP, "web", "img", "fullsight.ico")
LAUNCH = os.path.join(APP, "launch.ps1")
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
PROGRAMS = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
CREATE_NO_WINDOW, DETACHED = 0x08000000, 0x00000008


def version() -> str:
    m = re.search(r'^VERSION = "([^"]+)"', open(os.path.join(APP, "engine", "collector.py"), encoding="utf8").read(), re.M)
    return m.group(1) if m else ""


def reg_name(name: str) -> str:
    return "FullSight" if name == "Full Sight" else "FullSight-" + re.sub(r"[^A-Za-z0-9]+", "", name)


# ------------------------------------------------------------------ a shortcut, through Windows' own IShellLink
class GUID(ctypes.Structure):
    _fields_ = [("a", wt.DWORD), ("b", wt.WORD), ("c", wt.WORD), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, s: str):
        u = uuid.UUID(s)
        super().__init__(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def _method(obj, index: int, *argtypes):
    """Method `index` of a COM object's table, called with the object first."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])
    return lambda *a: fn(obj, *a)


def make_shortcut(path: str, target: str, args: str, workdir: str, icon: str, desc: str) -> None:
    ole32 = ctypes.OleDLL("ole32")
    ole32.CoInitialize(None)
    link = ctypes.c_void_p()
    ole32.CoCreateInstance(ctypes.byref(GUID("00021401-0000-0000-C000-000000000046")), None, 1,  # CLSID_ShellLink, in-process
                           ctypes.byref(GUID("000214F9-0000-0000-C000-000000000046")), ctypes.byref(link))  # IShellLinkW
    w = ctypes.c_wchar_p
    try:
        _method(link, 20, w)(target)             # SetPath
        _method(link, 11, w)(args)               # SetArguments
        _method(link, 9, w)(workdir)             # SetWorkingDirectory
        _method(link, 7, w)(desc)                # SetDescription
        _method(link, 17, w, ctypes.c_int)(icon, 0)  # SetIconLocation
        _method(link, 15, ctypes.c_int)(7)       # SetShowCmd: minimised, so PowerShell's window never flashes
        pf = ctypes.c_void_p()
        _method(link, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
            ctypes.byref(GUID("0000010b-0000-0000-C000-000000000046")), ctypes.byref(pf))  # IPersistFile
        try:
            _method(pf, 6, w, wt.BOOL)(path, True)  # Save
        finally:
            _method(pf, 2)()  # Release
    finally:
        _method(link, 2)()


# ------------------------------------------------------------------ install
def install(name: str, open_app: bool) -> None:
    lnk = os.path.join(PROGRAMS, name + ".lnk")
    make_shortcut(lnk, POWERSHELL, f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{LAUNCH}"', APP, ICON,
                  "Open the Full Sight dashboard")
    print(f"  Start menu: {name}")
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(APP) for f in fs if "data" not in d.split(os.sep))
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL + "\\" + reg_name(name), 0, winreg.KEY_WRITE) as k:
        for n, v in {"DisplayName": name, "DisplayVersion": version(), "Publisher": "Sletcher Systems", "DisplayIcon": ICON,
                     "InstallLocation": APP, "URLInfoAbout": "https://github.com/Sletch/full-sight",
                     "HelpLink": "https://github.com/Sletch/full-sight/issues",
                     "UninstallString": f'"{PYTHON}" -B "{os.path.abspath(__file__)}" --uninstall'
                                        + ("" if name == "Full Sight" else f' --name "{name}"')}.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
        for n, v in {"NoModify": 1, "NoRepair": 1, "EstimatedSize": size // 1024}.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, v)
    print("  Settings > Apps: Full Sight (uninstall it there)")
    if open_app:
        print("  Opening Full Sight. Windows asks if Python may make changes: Yes = full sight, No = LIMITED mode.")
        subprocess.Popen([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", LAUNCH],
                         cwd=APP, creationflags=CREATE_NO_WINDOW)


# ------------------------------------------------------------------ uninstall
def stop_engine() -> None:
    """Ask this copy's engine to stop (it may run as admin, which this process can't end), then end any leftovers."""
    url_txt = os.path.join(APP, "data", "url.txt")
    if os.path.exists(url_txt):
        try:
            url = open(url_txt, encoding="utf8").read().strip().rstrip("/")
            page = urllib.request.urlopen(url + "/", timeout=3).read().decode("utf8", "replace")
            token = re.search(r'FS_TOKEN = "([^"]+)"', page).group(1)
            req = urllib.request.Request(url + "/api/action", data=json.dumps({"action": "shutdown"}).encode(),
                                         headers={"Content-Type": "application/json", "X-FS-Token": token})
            urllib.request.urlopen(req, timeout=5).read()
            for _ in range(30):
                time.sleep(0.5)
                urllib.request.urlopen(url + "/api/health", timeout=1).read()
        except Exception:
            pass  # not running, or it stopped: /api/health stops answering
    try:
        import psutil
    except Exception:
        return
    me = os.getpid()
    for p in psutil.process_iter(["pid", "exe"]):
        try:
            exe = p.info.get("exe") or ""
            if p.info["pid"] != me and os.path.normcase(exe).startswith(os.path.normcase(APP) + os.sep):
                p.terminate()
        except Exception:
            pass  # gone already, or an admin engine that ignored the shutdown request


def elevated_cleanup() -> bool:
    """One admin prompt: remove Full Sight's own firewall rules (Fortress and blocked doors). Nothing else."""
    cmd = ("Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'FullSight-*' } | "
           "Remove-NetFirewallRule -ErrorAction SilentlyContinue")

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR), ("lpFile", wt.LPCWSTR),
                    ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                    ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]
    sei = SEI(cbSize=ctypes.sizeof(SEI), fMask=0x40, lpVerb="runas", lpFile=POWERSHELL,  # SEE_MASK_NOCLOSEPROCESS
              lpParameters=f'-NoProfile -ExecutionPolicy Bypass -Command "{cmd}"', nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
        return False  # "No" on the prompt
    ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 60000)
    ctypes.windll.kernel32.CloseHandle(sei.hProcess)
    return True


def uninstall(name: str, keep: bool | None, elevate: bool) -> None:
    os.chdir(os.environ.get("TEMP") or os.environ.get("SystemRoot") or "C:\\")  # so this folder isn't held open
    print(f"Removing {name} from this PC.")
    print("Undo any fixes you want back first, in Full Sight's CHANGES tab: once it is gone, its undo journal can't be used.")
    if keep is None:
        a = input("Also delete your data (undo journal, backups, settings)? Type y to delete, or press Enter to keep it: ")
        keep = a.strip().lower() not in ("y", "yes")
    stop_engine()
    if elevate:
        print("Windows asks once more: Yes removes Full Sight's own firewall rules (Fortress, blocked doors), if you used them.")
        if not elevated_cleanup():
            print("  Skipped. If you used Fortress, delete the 'Full Sight - ...' rules in Windows Defender Firewall > Advanced settings.")
    lnk = os.path.join(PROGRAMS, name + ".lnk")
    if os.path.exists(lnk):
        os.remove(lnk)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL + "\\" + reg_name(name))
    except OSError:
        pass
    for entry in os.listdir(APP):  # everything but the Python this runs on (in use) and, if kept, your data
        if entry == "python" or (keep and entry == "data"):
            continue
        p = os.path.join(APP, entry)
        try:
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass  # still in use: it goes with the folder below, or stays for you to delete
    print(f"{name} is uninstalled." + (f" Your data stays in {os.path.join(APP, 'data')}." if keep and os.path.isdir(os.path.join(APP, "data")) else ""))


def remove_python() -> None:
    """python\\ goes a moment after this process exits, and the folder too when nothing (no kept data) is left in it."""
    subprocess.Popen(f'cmd.exe /d /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{os.path.join(APP, "python")}" & rmdir "{APP}"',
                     cwd=os.environ.get("SystemRoot") or "C:\\", creationflags=DETACHED | CREATE_NO_WINDOW, close_fds=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Full Sight per-user setup")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--name", default="Full Sight")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--keep-data", dest="keep", action="store_const", const=True)
    g.add_argument("--delete-data", dest="keep", action="store_const", const=False)
    ap.add_argument("--no-elevate", action="store_true")
    a = ap.parse_args()
    if a.uninstall:
        uninstall(a.name, a.keep, not a.no_elevate)
        if a.keep is None:  # opened from Settings > Apps: the window stays until it has been read
            input("Press Enter to close this window.")
        remove_python()  # last: python.exe must be about to exit when it runs
    else:
        install(a.name, not a.no_open)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # a clear message instead of a traceback for someone who just pasted one line
        print(f"Full Sight setup failed: {e}", file=sys.stderr)
        sys.exit(1)
