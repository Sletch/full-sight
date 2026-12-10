"""Full Sight - CLEANUP: find the years of buildup on an old PC and clear it, one confirmed click at a time.

  * Apps you never use (last-used dates from Windows' own records: UserAssist, plus Prefetch when admin),
    with dev tools flagged - uninstalling always runs the app's OWN uninstaller.
  * Leftover folders of apps that are long gone - moved to quarantine (undo puts them back) before anything is deleted.
  * Broken entries: startup items, services and scheduled tasks that point at files that no longer exist.
  * Caches and temp files that rebuild themselves (pip, npm, NuGet, Gradle, shader caches, crash dumps...).

A scan only runs when you ask for it, in the background, with time limits so an old hard drive isn't hammered.
"""
from __future__ import annotations

import codecs
import ctypes
import json
import os
import re
import shutil
import stat
import threading
import time

from . import kb
from .fixer import (NEED_ADMIN, NEVER_QUARANTINE, QROOT_NAME, STARTUP_WHERE, UNINSTALL_KEYS, FixError, Fixer, fix,
                    fix_sig, in_quarantine, kept_app, op, own_dir, qroots)
from .sweep import exe_from_cmd
from .winapi import HKCU, HKLM, reg_get, reg_subkeys, reg_values, step_back

E = os.environ.get
SYSROOT = E("SystemRoot", r"C:\Windows")
LOCAL, ROAM, HOME, TEMP = E("LOCALAPPDATA", ""), E("APPDATA", ""), E("USERPROFILE", ""), E("TEMP", "")
PDATA = E("ProgramData", r"C:\ProgramData")
PF, PF86 = E("ProgramW6432") or E("ProgramFiles", r"C:\Program Files"), E("ProgramFiles(x86)", r"C:\Program Files (x86)")
DAY = 86400
FT_EPOCH = 116444736000000000
REPARSE = 0x400

DEV = re.compile(r"node\.?js|python|\bjava\b|jdk|jre\b|visual studio|vs ?code|\bsdk\b|development kit|android|docker|mysql|postgres|mongo|\bredis\b|xampp|wamp|"
                 r"unity|unreal|postman|insomnia|golang|\bgo \d|rust|ruby|\bphp\b|composer|\.net (sdk|core)|cmake|llvm|mingw|cygwin|msys|"
                 r"virtualbox|vmware|vagrant|heroku|aws (cli|command)|azure|google cloud|ngrok|filezilla|putty|winscp|wireshark|npcap|fiddler|"
                 r"sql server|ssms|notepad\+\+|sublime|jetbrains|intellij|pycharm|webstorm|github desktop|sourcetree|tortoise|anaconda|conda|"
                 r"rstudio|matlab|arduino|\bnvm\b|yarn|\bbun\b|deno|terraform|kubectl|minikube|wsl|cuda|cudnn|nsight|playwright|ollama|lm studio", re.I)
DRIVER = re.compile(r"driver|chipset|management engine|realtek|\bamd\b|intel\(r\)|graphics|firmware|bios|bluetooth|nvidia (physx|hd audio|frameview)", re.I)
RUNTIME = re.compile(r"runtime|redistributable|\bredist\b|webview2|microsoft edge|\.net framework|directx|vcredist|update health", re.I)
# a leftover folder with one of these names may hold YOUR stuff (profiles, saves, passwords, notes) - look inside before you bin it
PERSONAL = re.compile(r"brave|chrome|firefox|mozilla|opera|vivaldi|thunderbird|discord|telegram|whatsapp|signal|slack|zoom|skype|"
                      r"steam|epic|riot|ubisoft|\bea\b|origin|battle\.?net|blizzard|rockstar|\bgog\b|minecraft|saves?\b|profile|"
                      r"wallet|exodus|electrum|keepass|bitwarden|1password|lastpass|obsidian|notion|joplin|evernote|onenote|spotify|"
                      r"obs-studio|audacity|davinci|blender|photoshop|adobe", re.I)

# Caches that rebuild themselves: id -> (label, folders, needs admin, keep files younger than N days, note)
CACHES = {
    "temp": ("Your temp folder", [TEMP], False, 2, "Files programs left behind. Anything from the last 2 days is kept."),
    "wintemp": ("Windows temp folder", [os.path.join(SYSROOT, "Temp")], True, 2, "Installer and update leftovers. Anything from the last 2 days is kept."),
    "crash": ("Crash dumps", [os.path.join(LOCAL, "CrashDumps")], False, 0, "Memory snapshots from programs that crashed."),
    "minidump": ("Windows crash dumps", [os.path.join(SYSROOT, "Minidump")], True, 0, "Blue-screen dumps. Only useful to debug an old crash."),
    "wer": ("Error reports", [os.path.join(PDATA, r"Microsoft\Windows\WER\ReportArchive"), os.path.join(PDATA, r"Microsoft\Windows\WER\ReportQueue"),
                              os.path.join(LOCAL, r"Microsoft\Windows\WER\ReportArchive")], True, 0, "Crash reports already sent (or never sent) to Microsoft."),
    "shader": ("Graphics shader caches", [os.path.join(LOCAL, "D3DSCache"), os.path.join(LOCAL, r"NVIDIA\DXCache"), os.path.join(LOCAL, r"NVIDIA\GLCache"),
                                           os.path.join(LOCAL, r"AMD\DxCache")], False, 0, "Games rebuild these - the first launch may stutter once."),
    "pip": ("Python pip cache", [os.path.join(LOCAL, r"pip\Cache")], False, 0, "Downloaded Python packages. pip fetches them again if needed."),
    "npm": ("npm cache", [os.path.join(LOCAL, "npm-cache"), os.path.join(ROAM, "npm-cache")], False, 0, "Downloaded Node packages."),
    "yarn": ("Yarn cache", [os.path.join(LOCAL, r"Yarn\Cache")], False, 0, "Downloaded Node packages."),
    "nuget": ("NuGet caches", [os.path.join(LOCAL, r"NuGet\v3-cache"), os.path.join(LOCAL, r"NuGet\Cache"), os.path.join(HOME, r".nuget\packages")], False, 0,
              "Downloaded .NET packages."),
    "gradle": ("Gradle cache", [os.path.join(HOME, r".gradle\caches")], False, 0, "Java/Android build downloads."),
    "maven": ("Maven repository", [os.path.join(HOME, r".m2\repository")], False, 0,
              "Java library downloads - plus anything you mvn-installed yourself (rebuild those if you still need them)."),
    "cargo": ("Rust cargo registry", [os.path.join(HOME, r".cargo\registry")], False, 0, "Rust crate downloads."),
    "gobuild": ("Go build cache", [os.path.join(LOCAL, "go-build")], False, 0, "Go compiler cache."),
    "composer": ("PHP Composer cache", [os.path.join(LOCAL, "Composer")], False, 0, "PHP package downloads."),
    "electron": ("Electron downloads", [os.path.join(LOCAL, r"electron\Cache")], False, 0, "Electron app build downloads."),
    "vscode": ("VS Code caches", [os.path.join(ROAM, r"Code\Cache"), os.path.join(ROAM, r"Code\CachedData"), os.path.join(ROAM, r"Code\CachedExtensionVSIXs"),
                                  os.path.join(ROAM, r"Code\Code Cache")], False, 0, "VS Code rebuilds these (close VS Code first)."),
    "wudl": ("Old Windows Update downloads", [os.path.join(SYSROOT, r"SoftwareDistribution\Download")], True, 3, "Windows downloads again anything it still needs."),
    "dodl": ("Delivery Optimization cache", [os.path.join(SYSROOT, r"ServiceProfiles\NetworkService\AppData\Local\Microsoft\Windows\DeliveryOptimization\Cache")],
             True, 0, "Update pieces Windows shares with other PCs."),
}

CAREFUL_CACHES = {"maven", "wudl"}

# leftover-folder roots and first-level names never offered (Windows, kept apps, shared plumbing)
SKIP = set(NEVER_QUARANTINE) | {
    "windows defender", "windows mail", "windows media player", "windows nt", "windows photo viewer", "windows portable devices", "windows security",
    "windowspowershell", "windows sidebar", "internet explorer", "microsoft update health tools", "modifiablewindowsapps", "reference assemblies",
    "msbuild", "uninstall information", "dotnet", "microsoft.net", "windows kits", "package cache", "usoshared", "usoprivate", "softwaredistribution",
    "desktop", "documents", "start menu", "templates", "application data", "fullsight", "comms", "temp", "programs", "connecteddevicesplatform",
    "d3dscache", "crashdumps", "publishers", "virtualstore", "history", "placeholdertilelogofolder", "google", "mozilla", "npm", "npm-cache", "pip",
    "nuget", "yarn", "go-build", "composer", "electron", "code", "fullsight.quarantine", "regid.1991-06.com.microsoft", "ssh", "openssh", "dell", "lenovo",
    "hp", "asus", "msi", "realtek", "amd", "nvidia corporation", "windowsapps", "default", "public", "all users", "systemprofile",
}


def human(b: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if b < 1024 or unit == "GB":
            return f"{b:,.0f} {unit}" if unit in ("bytes", "KB") or b >= 100 else f"{b:,.1f} {unit}"
        b /= 1024
    return f"{b:,.1f} GB"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _ft(v: int) -> float:
    return (v - FT_EPOCH) / 1e7 if v and v > FT_EPOCH else 0.0


def _cache_dir_ok(d: str) -> bool:
    """A cache folder we may empty: absolute, at least two folders deep, and really there."""
    return bool(d) and os.path.isabs(d) and len(os.path.normpath(d).split(os.sep)) >= 3 and os.path.isdir(d)


def _force(func, path, _exc) -> None:
    """rmtree helper: clear read-only and retry once (Python 3.11's rmtree never follows junctions)."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def dir_size(path: str, budget: float = 3.0, cap: int = 200000) -> tuple[int, int, bool]:
    """(bytes, files, complete) - never follows junctions or symlinks, and gives up politely after `budget` seconds."""
    end = time.monotonic() + budget
    total = files = 0
    stack = [path]
    while stack:
        if time.monotonic() > end or files > cap:
            return total, files, False
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if getattr(st, "st_file_attributes", 0) & REPARSE:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(e.path)
                    else:
                        total += st.st_size
                        files += 1
        except OSError:
            continue
    return total, files, True


def newest(path: str) -> float:
    """Last change of a folder and its first two levels (cheap: no full walk)."""
    best = 0.0
    try:
        best = os.stat(path).st_mtime
        with os.scandir(path) as it:
            for i, e in enumerate(it):
                if i > 400:
                    break
                try:
                    st = e.stat(follow_symlinks=False)
                    best = max(best, st.st_mtime)
                    if e.is_dir(follow_symlinks=False) and not (getattr(st, "st_file_attributes", 0) & REPARSE):
                        with os.scandir(e.path) as it2:
                            for j, e2 in enumerate(it2):
                                if j > 200:
                                    break
                                try:
                                    best = max(best, e2.stat(follow_symlinks=False).st_mtime)
                                except OSError:
                                    pass
                except OSError:
                    pass
    except OSError:
        pass
    return best


def wipe(path: str, min_age_days: int = 0) -> tuple[int, int, int]:
    """Delete the CONTENTS of a cache folder (the folder itself stays). Skips files in use, junctions and anything newer
    than min_age_days. Returns (bytes freed, files removed, files skipped)."""
    cutoff = time.time() - min_age_days * DAY
    freed = removed = skipped = 0

    def walk(d: str, top: bool) -> None:
        nonlocal freed, removed, skipped
        try:
            with os.scandir(d) as it:
                ents = list(it)
        except OSError:
            skipped += 1
            return
        for e in ents:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                skipped += 1
                continue
            if getattr(st, "st_file_attributes", 0) & REPARSE:
                continue                                    # never follow (or delete through) a junction / symlink
            if stat.S_ISDIR(st.st_mode):
                walk(e.path, False)
                try:
                    os.rmdir(e.path)                         # only succeeds once it's empty
                except OSError:
                    pass
            else:
                if min_age_days and st.st_mtime > cutoff:
                    continue
                try:
                    if st.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
                        os.chmod(e.path, stat.S_IWRITE)
                    os.remove(e.path)
                    freed += st.st_size
                    removed += 1
                except OSError:
                    skipped += 1
    if os.path.isdir(path):
        walk(path, True)
    return freed, removed, skipped


# ----------------------------------------------------------------------------- last-used evidence
_KF = {  # known-folder GUIDs that UserAssist uses in its paths
    "{6D809377-6AF0-444B-8957-A3773F02200E}": PF, "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": PF86, "{905E63B6-C1BF-494E-B29C-65B732D3D21A}": PF,
    "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": SYSROOT, "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}": os.path.join(SYSROOT, "System32"),
    "{D65231B0-B2F1-4857-A4CE-A8E7C6EA7D27}": os.path.join(SYSROOT, "SysWOW64"), "{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}": LOCAL,
    "{3EB685DB-65F9-4CF6-A03A-E3EF65729F3D}": ROAM, "{62AB5D82-FDC1-4DC3-A9DD-070D1D495D97}": PDATA,
}


def userassist() -> tuple[dict, dict]:
    """(exe path -> last run, shortcut name -> last run) from Explorer's UserAssist (no admin needed)."""
    paths: dict[str, float] = {}
    links: dict[str, float] = {}
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
    for g in reg_subkeys(HKCU, base):
        for name, data, _t in reg_values(HKCU, base + "\\" + g + r"\Count"):
            if not isinstance(data, bytes) or len(data) < 68:
                continue
            t = _ft(int.from_bytes(data[60:68], "little"))
            if not t:
                continue
            n = codecs.decode(name, "rot13")
            for k, v in _KF.items():
                if n.upper().startswith(k):
                    n = v + n[len(k):]
                    break
            low = n.lower()
            if low.endswith(".lnk"):
                k2 = _norm(os.path.basename(low)[:-4])
                links[k2] = max(links.get(k2, 0), t)
            elif ":" in low:
                paths[low] = max(paths.get(low, 0), t)
    return paths, links


def prefetch() -> dict[str, float]:
    """exe name -> last run, from C:\\Windows\\Prefetch (admin only)."""
    out: dict[str, float] = {}
    try:
        with os.scandir(os.path.join(SYSROOT, "Prefetch")) as it:
            for e in it:
                if e.name.lower().endswith(".pf") and "-" in e.name:
                    exe = e.name.rsplit("-", 1)[0].lower()
                    try:
                        out[exe] = max(out.get(exe, 0), e.stat().st_mtime)
                    except OSError:
                        pass
    except OSError:
        pass
    return out


def steam_played() -> dict[str, float]:
    """Game folder -> last played (0 = never), from Steam's own app manifests. UserAssist never sees Steam launches."""
    out: dict[str, float] = {}
    sp = reg_get(HKCU, r"Software\Valve\Steam", "SteamPath")
    if not isinstance(sp, str) or not sp:
        return out
    libs = {os.path.normpath(sp)}
    try:
        with open(os.path.join(sp, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                libs.add(os.path.normpath(m.group(1).replace("\\\\", "\\")))
    except OSError:
        pass
    for lib in libs:
        sa = os.path.join(lib, "steamapps")
        try:
            names = [n for n in os.listdir(sa) if n.startswith("appmanifest_") and n.endswith(".acf")]
        except OSError:
            continue
        for n in names:
            try:
                with open(os.path.join(sa, n), encoding="utf-8", errors="replace") as f:
                    txt = f.read(20000)
            except OSError:
                continue
            d = re.search(r'"installdir"\s+"([^"]+)"', txt)
            lp = re.search(r'"LastPlayed"\s+"(\d+)"', txt)
            if d:
                out[os.path.normpath(os.path.join(sa, "common", d.group(1))).lower()] = float(lp.group(1)) if lp else 0.0
    return out


def path_dirs() -> list[str]:
    """Every folder on the system and user PATH (command-line tools live there)."""
    raw = [os.environ.get("PATH", ""),
           str(reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "Path", "") or ""),
           str(reg_get(HKCU, "Environment", "Path", "") or "")]
    out = set()
    for r in raw:
        for d in r.split(";"):
            d = os.path.expandvars(d.strip().strip('"')).rstrip("\\")
            if d and ":" in d:
                out.add(os.path.normpath(d).lower())
    return sorted(out)


def _exes(loc: str, limit: int = 300) -> list[str]:
    out, n = [], 0
    for root, dirs, files in os.walk(loc):
        depth = root[len(loc):].count(os.sep)
        if depth >= 2:
            dirs[:] = []
        for f in files:
            n += 1
            if f.lower().endswith(".exe"):
                out.append(f.lower())
        if n > limit:
            break
    return out


# ----------------------------------------------------------------------------- the scan
class Cleanup:
    """Runs the scan in the background; the last result is kept on disk so a restart doesn't need a rescan."""

    def __init__(self, fx: Fixer) -> None:
        self.fx = fx
        self.lock = threading.Lock()
        self.path = os.path.join(fx.data, "cleanup.json")
        self.r: dict = {"state": "idle", "phase": "", "pct": 0}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get("state") == "done":
                self.r = d
        except (OSError, ValueError):
            pass

    def view(self) -> dict:
        with self.lock:
            out = dict(self.r)
        out["admin"] = self.fx.admin
        out["quarantine"] = quarantine_list(self.fx)
        return out

    def start(self, ctx: dict) -> dict:
        with self.lock:
            if self.r.get("state") == "running":
                return {"ok": True, "msg": "A scan is already running."}
            self.r = dict(self.r, state="running", phase="starting", pct=0)
        threading.Thread(target=self._run, args=(ctx,), daemon=True, name="fs-cleanup").start()
        return {"ok": True, "msg": "Scanning - this takes a minute on an old drive. You can keep using Full Sight."}

    def _phase(self, name: str, pct: int) -> None:
        with self.lock:
            self.r.update(phase=name, pct=pct)

    def _run(self, ctx: dict) -> None:
        step_back()  # a junk scan reads the whole disk: it waits for whatever you're doing
        try:
            t0 = time.time()
            ctx = dict(ctx)
            refs = set(service_images())
            refs |= {(a.get("exe") or exe_from_cmd(a.get("cmd", ""))).lower() for a in ctx.get("autoruns") or []}
            refs |= {exe_from_cmd(t.get("run", "")).lower() for t in ctx.get("tasks") or []}
            ctx["referenced"] = {r for r in refs if r and ":" in r}
            ctx["data"] = self.fx.data
            self._phase("installed apps", 5)
            apps = scan_apps(ctx, self.fx.admin)
            self._phase("leftover folders", 35)
            orphans = scan_orphans(ctx, apps)
            self._phase("broken entries", 70)
            broken = scan_broken(ctx)
            self._phase("caches", 80)
            caches = scan_caches(self.fx.admin)
            rb = recycle_bin()
            r = {"state": "done", "phase": "", "pct": 100, "t": int(time.time()), "took": round(time.time() - t0, 1), "admin_scan": self.fx.admin,
                 "apps": apps, "orphans": orphans, "broken": broken, "caches": caches, "recycle": rb}
            with self.lock:
                self.r = r
            self._save()
        except Exception as e:  # a failed scan must never take the engine down
            with self.lock:
                self.r = dict(self.r, state="error", phase="", pct=0, err=f"{type(e).__name__}: {e}")

    def _save(self) -> None:
        try:
            with self.lock:
                data = json.dumps(self.r, separators=(",", ":"), default=str)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def has_fix(self, op_: str, args) -> bool:
        """A fix from the saved scan (offered by an earlier run of the engine) still counts as offered."""
        sig = fix_sig(op_, args)
        with self.lock:
            for k in ("caches", "orphans", "apps", "broken"):
                for item in self.r.get(k) or []:
                    for f in item.get("fixes") or []:
                        if f.get("op") == op_ and fix_sig(op_, f.get("args")) == sig:
                            return True
        return False

    def note_fix(self, op_: str, args: dict, res: dict) -> None:
        """A fix from this tab worked: mark its card as handled, so it doesn't come back until the next scan."""
        if self.r.get("state") != "done":
            return
        hit = False
        with self.lock:
            if op_ == "quarantine":
                for o in self.r.get("orphans", []):
                    if os.path.normcase(o["path"]) == os.path.normcase(str(args.get("path", ""))):
                        o["done"] = "quarantined"
                        hit = True
            elif op_ == "cache_clean":
                for c in self.r.get("caches", []):
                    if c["id"] == args.get("id"):
                        c["done"] = res.get("msg", "cleared")
                        hit = True
            elif op_ == "uninstall":
                for a in self.r.get("apps", []):
                    if a["key"] == args.get("key"):
                        a["done"] = "uninstaller started"
                        hit = True
            elif op_ in ("startup_toggle", "task_delete", "svc_delete"):
                for b in self.r.get("broken", []):
                    fx0 = (b.get("fixes") or [{}])[0]
                    if fx0.get("op") == op_ and fx0.get("args", {}).get("name") == args.get("name"):
                        b["done"] = "removed"
                        hit = True
        if hit:
            self._save()


def service_images() -> list[str]:
    """Every program a Windows service points at (a folder some service still uses is never a 'leftover')."""
    out = []
    base = r"SYSTEM\CurrentControlSet\Services"
    for name in reg_subkeys(HKLM, base):
        img = reg_get(HKLM, base + "\\" + name, "ImagePath")
        if isinstance(img, str) and img:
            exe = exe_from_cmd(os.path.expandvars(img))
            if exe:
                out.append(exe.lower())
    return out


def scan_apps(ctx: dict, admin: bool) -> list[dict]:
    ua_paths, ua_links = userassist()
    pf = prefetch() if admin else {}
    steam = steam_played()
    running = ctx.get("running_exes", set())
    listen = ctx.get("listen_exes", {})
    now = time.time()
    out, seen = [], set()
    budget_end = time.monotonic() + 25
    for root, base in UNINSTALL_KEYS:
        for key in reg_subkeys(root, base):
            k = base + "\\" + key
            name = reg_get(root, k, "DisplayName")
            if not isinstance(name, str) or not name.strip():
                continue
            if reg_get(root, k, "SystemComponent") == 1 or reg_get(root, k, "ParentKeyName") or \
                    str(reg_get(root, k, "ReleaseType", "")).lower() in ("update", "hotfix", "security update"):
                continue
            ident = (name.lower(), str(reg_get(root, k, "DisplayVersion", "")))
            if ident in seen:
                continue
            seen.add(ident)
            pub = str(reg_get(root, k, "Publisher", "") or "")
            loc = str(reg_get(root, k, "InstallLocation", "") or "").strip().strip('"').rstrip("\\")
            icon = str(reg_get(root, k, "DisplayIcon", "") or "").split(",")[0].strip().strip('"')
            if not loc and icon.lower().endswith(".exe") and os.path.isfile(icon):
                loc = os.path.dirname(icon)
            if loc and not os.path.isdir(loc):
                loc = ""
            kb_ = reg_get(root, k, "EstimatedSize") or 0
            date = str(reg_get(root, k, "InstallDate", "") or "")
            lloc = loc.lower()
            last, how = 0.0, None
            if lloc:
                for p, t in ua_paths.items():
                    if p.startswith(lloc + "\\") and t > last:
                        last, how = t, "Start menu / Explorer"
                if pf and time.monotonic() < budget_end:
                    for exe in _exes(loc):
                        t = pf.get(exe, 0)
                        if t > last:
                            last, how = t, "Windows Prefetch"
            sp = steam.get(os.path.normpath(lloc)) if lloc else None
            if sp is not None and sp > last:
                last, how = sp, "Steam (last played)"
            nk = _norm(name)
            for ln, t in ua_links.items():
                if len(ln) >= 4 and (ln in nk or nk.startswith(ln)) and t > last:
                    last, how = t, "Start menu shortcut"
            if lloc and any(r.startswith(lloc + "\\") for r in running):
                last, how = now, "running now"
            ports = sorted({p for exe, ps in listen.items() if lloc and exe.startswith(lloc + "\\") for p in ps})
            lname = name.lower()
            keep = kept_app(name, lloc, ctx.get("data", ""))
            kind = "keep" if keep else "driver" if DRIVER.search(name) and not DEV.search(name) else "runtime" if RUNTIME.search(name) else ""
            dev = bool(DEV.search(name)) and not keep
            if not kb_ and loc and time.monotonic() < budget_end:
                b, _f, _c = dir_size(loc, 1.5)
                kb_ = b // 1024
            if kind:
                verdict = "keep"
            elif last >= now - 60 * DAY:
                verdict = "used"
            elif last >= now - 180 * DAY:
                verdict = "rare"
            elif last or admin or sp == 0:
                verdict = "unused"                           # admin: not in Windows' recent-run memory either
                if sp == 0 and not last:
                    how = "Steam: never played"
            else:
                verdict = "unknown"
            changed = 0.0
            if verdict in ("unused", "unknown") and loc and time.monotonic() < budget_end:
                changed = newest(loc)                        # weak evidence, shown as "files last changed"
            un = reg_get(root, k, "UninstallString")
            fixes = []
            if verdict in ("unused", "rare", "unknown") and isinstance(un, str) and un.strip():
                fixes.append(fix("uninstall", "Uninstall (its own uninstaller)",
                                 f"Opens {name}'s own uninstaller - follow its window. Windows' Settings > Apps does the same thing.", "careful", False,
                                 key=key, label=f"Uninstalled {name}"))
            out.append({"key": key, "name": name, "pub": pub, "ver": str(reg_get(root, k, "DisplayVersion", "") or ""),
                        "date": f"{date[:4]}-{date[4:6]}-{date[6:8]}" if re.fullmatch(r"\d{8}", date) else "",
                        "kb": int(kb_ or 0), "loc": loc, "last": round(last), "how": how, "changed": round(changed), "dev": dev, "kind": kind, "ports": ports,
                        "verdict": verdict, "fixes": fixes})
    out.sort(key=lambda a: ({"unused": 0, "unknown": 1, "rare": 2, "used": 3, "keep": 4}[a["verdict"]], -a["kb"]))
    return out


def scan_orphans(ctx: dict, apps: list[dict]) -> list[dict]:
    names = [_norm(a["name"]) + " " + _norm(a["pub"]) for a in apps]
    words = {w for a in apps for w in [_norm(a["name"].split(" ")[0])] if len(w) >= 4}
    locs = [a["loc"].lower() for a in apps if a["loc"]]
    refs = {p.lower() for p in ctx.get("running_exes", set())} | {p.lower() for p in ctx.get("referenced", set())}
    on_path = path_dirs()
    roots = [(PF, "Program Files"), (PF86, "Program Files (x86)"), (PDATA, "ProgramData"), (LOCAL, "AppData\\Local"), (ROAM, "AppData\\Roaming")]
    out = []
    end = time.monotonic() + 40
    now = time.time()
    for root, label in roots:
        if not root or not os.path.isdir(root):
            continue
        try:
            ents = [e for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
        except OSError:
            continue
        for e in ents:
            low, path = e.name.lower(), e.path.lower()
            if (low in SKIP or low.startswith((".", "{", "microsoft", "windows", "python")) or "fullsight" in low or "full sight" in low
                    or kb.vpn_app(low) or kb.av_app(low) or own_dir(e.path)):
                continue
            n = _norm(e.name)
            if len(n) < 3:
                continue
            if any(l == path or l.startswith(path + "\\") or path.startswith(l + "\\") for l in locs):
                continue                                     # an installed app lives here
            if any(n in x for x in names) or any(w in n for w in words):
                continue                                     # the name matches an installed app or publisher
            if any(r.startswith(path + "\\") for r in refs):
                continue                                     # something running/starting uses it
            age = now - newest(e.path)
            if age < 180 * DAY:
                continue                                     # touched in the last 6 months: not "old buildup"
            if time.monotonic() > end:
                break
            b, f, complete = dir_size(e.path, 2.5)
            if b < 1024 * 1024 and f < 5:
                continue                                     # empty shells aren't worth a click
            pathy = [d for d in on_path if d == path or d.startswith(path + "\\")]
            mine = bool(PERSONAL.search(e.name))
            why = ("Moved, not deleted: it waits in Full Sight's quarantine on the same drive. UNDO in CHANGES puts it back; "
                   "empty the quarantine later to free the space.")
            if mine:
                why += " The name suggests it may hold your own data (a profile, saves or settings) - have a look inside first."
            if pathy:
                why += " It is on your PATH, so command-line tools inside it stop working while it's quarantined."
            out.append({"path": e.path, "where": label, "name": e.name, "bytes": b, "files": f, "complete": complete, "age_days": int(age // DAY),
                        "mine": mine, "onpath": bool(pathy),
                        "fixes": [fix("quarantine", "Move to quarantine", why, "careful" if (mine or pathy) else "safe", True,
                                      path=e.path, label=f"Quarantined {label}\\{e.name}")]})
    out.sort(key=lambda o: -o["bytes"])
    return out[:120]


def scan_broken(ctx: dict) -> list[dict]:
    out = []
    for a in ctx.get("autoruns") or []:
        exe = a.get("exe") or exe_from_cmd(a.get("cmd", ""))
        if a.get("enabled") and exe and ":" in exe and not os.path.exists(exe) and a.get("where") in STARTUP_WHERE:
            out.append({"kind": "startup", "name": a["name"], "detail": f"{a['where']}: {a.get('cmd', '')[:200]}", "missing": exe,
                        "fixes": [fix("startup_toggle", "Stop it trying to start", "Its program is gone, so it fails at every boot.", "safe",
                                      where=a["where"], name=a["name"], enable=False)]})
    for t in ctx.get("tasks") or []:
        exe = exe_from_cmd(t.get("run", ""))
        if exe and ":" in exe and not os.path.exists(exe) and "disabled" not in str(t.get("state", "")).lower():
            out.append({"kind": "task", "name": t["name"], "detail": t.get("run", "")[:200], "missing": exe,
                        "fixes": [fix("task_delete", "Remove the task", "Its program is gone. A copy of the task is saved first.", "safe", name=t["name"])]})
    base = r"SYSTEM\CurrentControlSet\Services"
    for name in reg_subkeys(HKLM, base):
        k = base + "\\" + name
        typ = reg_get(HKLM, k, "Type", 0) or 0
        if not (typ & 0x30):                                 # own-process / shared-process services only (no drivers)
            continue
        img = reg_get(HKLM, k, "ImagePath")
        if not isinstance(img, str) or "svchost" in img.lower():
            continue
        exe = exe_from_cmd(img)
        if exe and ":" in exe and not os.path.exists(exe) and not (kb.vpn_app(exe) or kb.vpn_app(name)):
            disp = reg_get(HKLM, k, "DisplayName", name) or name
            disp = disp if isinstance(disp, str) and not disp.startswith("@") else name
            out.append({"kind": "service", "name": disp, "detail": f"service {name}: {img[:200]}", "missing": exe,
                        "fixes": [fix("svc_delete", "Remove the dead service", "Its program was uninstalled long ago. The registry entry is backed up first.",
                                      "safe", name=name)]})
    return out


def scan_caches(admin: bool) -> list[dict]:
    out = []
    end = time.monotonic() + 30
    for cid, (label, dirs, need_admin, age, note) in CACHES.items():
        there = [d for d in dirs if _cache_dir_ok(d)]
        if not there:
            continue
        b = f = 0
        complete = True
        for d in there:
            if time.monotonic() > end:
                complete = False
                break
            bb, ff, cc = dir_size(d, 4.0)
            b, f, complete = b + bb, f + ff, complete and cc
        if b < 512 * 1024:
            continue
        out.append({"id": cid, "label": label, "dirs": there, "bytes": b, "files": f, "complete": complete, "admin": need_admin, "note": note,
                    "fixes": [fix("cache_clean", f"Clear it ({'files older than ' + str(age) + ' days' if age else 'all of it'})", note,
                                  "careful" if cid in CAREFUL_CACHES else "safe", False, id=cid)]})
    out.sort(key=lambda c: -c["bytes"])
    return out


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_bin() -> list:
    try:
        info = _SHQUERYRBINFO(ctypes.sizeof(_SHQUERYRBINFO), 0, 0)
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
            return [info.i64Size, info.i64NumItems]
    except Exception:
        pass
    return [0, 0]


# ----------------------------------------------------------------------------- the quarantine
_QSIZE: dict[str, tuple] = {}


def quarantine_list(fx: Fixer) -> list[dict]:
    by_src = {}
    for e in fx.journal.recent(1000):
        u = e.get("undo") or {}
        if u.get("op") == "unquarantine":
            by_src[os.path.normpath(u.get("src", "")).lower()] = e
    out = []
    for r in dict.fromkeys(qroots(fx)):
        if not os.path.isdir(r):
            continue
        try:
            for q in os.scandir(r):
                if not q.is_dir(follow_symlinks=False):
                    continue
                items = os.listdir(q.path)
                if not items:
                    try:
                        os.rmdir(q.path)
                    except OSError:
                        pass
                    continue
                inner = os.path.join(q.path, items[0])
                e = by_src.get(os.path.normpath(inner).lower())
                if q.path not in _QSIZE:
                    _QSIZE[q.path] = dir_size(q.path, 2.0)
                b, f, c = _QSIZE[q.path]
                out.append({"qid": q.name, "root": r, "path": inner, "bytes": b, "files": f, "complete": c,
                            "t": e["t"] if e else int(q.stat().st_mtime), "from": e["target"] if e else "", "eid": e["id"] if e else None,
                            "undone": bool(e and e.get("status") != "applied")})
        except OSError:
            continue
    out.sort(key=lambda x: -x["t"])
    return out


# ----------------------------------------------------------------------------- fixes this module adds
@op("cache_clean", admin=False)
def op_cache_clean(fx: Fixer, id: str, label: str = "") -> dict:
    c = CACHES.get(str(id))
    if not c:
        raise FixError("Unknown cache.")
    name, dirs, need_admin, age, _note = c
    if need_admin and not fx.admin:
        raise FixError(NEED_ADMIN)
    freed = files = skipped = 0
    for d in dirs:
        if _cache_dir_ok(d):
            a, b, s = wipe(d, age)
            freed, files, skipped = freed + a, files + b, skipped + s
    e = fx.journal.add("cache_clean", "; ".join(d for d in dirs if d), label or f"Cleared {name} ({human(freed)})", None,
                       after={"mb": round(freed / 1048576), "files": files, "skipped": skipped}, note="Caches rebuild themselves - nothing to undo.")
    return fx.done(e, f"{name}: freed {human(freed)} ({files:,} files)" + (f", {skipped:,} in use were skipped." if skipped else "."))


@op("quarantine_empty", admin=False)
def op_quarantine_empty(fx: Fixer, path: str, label: str = "") -> dict:
    p = os.path.normpath(str(path))
    if not in_quarantine(fx, p) or not os.path.exists(p):
        raise FixError("That isn't in Full Sight's quarantine.")
    qdir = p
    for r in qroots(fx):
        if p.lower().startswith(r.lower() + "\\"):
            qdir = os.path.join(r, p[len(r) + 1:].split("\\")[0])   # the whole quarantine slot
    b, f, _c = dir_size(qdir, 5.0)
    shutil.rmtree(qdir, onerror=_force)
    if os.path.exists(qdir):
        _QSIZE.pop(qdir, None)
        raise FixError("Some files couldn't be deleted (in use, or they need admin) - close whatever uses them and try again.")
    _QSIZE.pop(qdir, None)
    for e in fx.journal.recent(1000):
        u = e.get("undo") or {}
        if u.get("op") == "unquarantine" and os.path.normpath(u.get("src", "")).lower().startswith(qdir.lower()) and e.get("status") == "applied":
            fx.journal.mark(e["id"], "emptied", emptied_t=int(time.time()))
    e = fx.journal.add("quarantine_empty", qdir, label or f"Deleted from quarantine for good ({human(b)})", None,
                       after={"mb": round(b / 1048576), "files": f}, note="Deleted for good - this one can't be undone.")
    return fx.done(e, f"Deleted for good: {human(b)} freed.")
