"""Full Sight - SAFE ROOM: open sketchy sites in Windows Sandbox - a throwaway Windows inside your Windows.

Nothing in the sandbox can see your files, your browser logins, your clipboard, mic or camera, and the whole thing is
wiped the moment you close it. Full Sight writes a locked-down .wsb file and asks Windows to open it.

Windows Sandbox is a built-in feature of Windows 10/11 Pro: turning it on is one undoable fix (needs admin + a restart).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from xml.sax.saxutils import escape

from . import fixer as fxm
from .fixer import FixError, Fixer, op, run
from .winapi import HKLM, reg_get

SYSROOT = os.environ.get("SystemRoot", r"C:\Windows")
SANDBOX_EXE = os.path.join(SYSROOT, "System32", "WindowsSandbox.exe")
FEATURE = "Containers-DisposableClientVM"
URL_RE = re.compile(r"^https?://[^\s\"'<>`^{}|\\]{1,2000}$", re.I)


def clean_url(url: str) -> str:
    u = (url or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*:(?!\d)", u, re.I) and not re.match(r"^https?://", u, re.I):
        raise FixError("Only web addresses (http:// or https://) can open in the Safe Room.")
    if u and "://" not in u:
        u = "https://" + u
    if not URL_RE.match(u):
        raise FixError("That doesn't look like a web address (it must start with http:// or https://).")
    return u


def wsb(url: str, gpu: bool, mem_mb: int) -> str:
    """A locked-down sandbox: network on (to stream), everything that could touch your PC off. No shared folders."""
    return f"""<Configuration>
  <VGpu>{'Enable' if gpu else 'Disable'}</VGpu>
  <Networking>Enable</Networking>
  <ProtectedClient>Enable</ProtectedClient>
  <ClipboardRedirection>Disable</ClipboardRedirection>
  <PrinterRedirection>Disable</PrinterRedirection>
  <AudioInput>Disable</AudioInput>
  <VideoInput>Disable</VideoInput>
  <MemoryInMB>{int(mem_mb)}</MemoryInMB>
  <LogonCommand>
    <Command>{escape('explorer.exe "' + url + '"')}</Command>
  </LogonCommand>
</Configuration>
"""


class SafeRoom:
    def __init__(self, data_dir: str, admin: bool) -> None:
        self.path = os.path.join(data_dir, "saferoom.json")
        self.wsb_path = os.path.join(data_dir, "saferoom.wsb")
        self.admin = admin
        self.lock = threading.Lock()
        self.cfg = self._load()

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            pass
        return {"sites": [], "gpu": True, "mem": 4096, "last": ""}

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=1)
        os.replace(tmp, self.path)

    def status(self, probe: dict, running_names: set, ram_total: int) -> dict:
        ed = str(reg_get(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID", "") or "")
        build = int(str(reg_get(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuild", "0") or "0") or 0)
        pro = bool(re.search(r"Professional|Enterprise|Education|Workstation", ed, re.I))
        inst = probe.get("sandbox")                       # Win32_OptionalFeature InstallState: 1 on, 2 off, 3 absent
        exe = os.path.exists(SANDBOX_EXE)
        virt = bool(probe.get("hv") or probe.get("vtx"))
        checks = [
            {"id": "edition", "ok": pro, "label": f"Windows {ed or '?'} (build {build})",
             "detail": "Sandbox comes with Pro, Enterprise and Education." if pro else "Windows Sandbox needs Windows Pro or better - Home doesn't have it."},
            {"id": "virt", "ok": virt if probe else None, "label": "Hardware virtualization",
             "detail": "On - your CPU can run a sealed-off Windows." if virt else "Turn on Intel VT-x in the BIOS (often called 'Intel Virtualization Technology')."},
            {"id": "ram", "ok": ram_total >= 8 * 1073741824, "label": f"{ram_total / 1073741824:.0f} GB RAM",
             "detail": "Plenty - the room gets 4 GB and gives it back when you close it."},
            {"id": "feature", "ok": exe or inst == 1, "label": "Windows Sandbox feature",
             "detail": "Installed." if exe else "Switched on - restart Windows to finish." if inst == 1 else "Not switched on yet - one click below (needs admin and a restart)."},
        ]
        return {"ready": exe and pro, "exe": exe, "installed": inst, "checks": checks, "open": bool({"windowssandbox.exe", "windowssandboxclient.exe"} & running_names),
                "sites": self.cfg.get("sites", []), "gpu": self.cfg.get("gpu", True), "mem": self.cfg.get("mem", 4096), "last": self.cfg.get("last", ""),
                "admin": self.admin}

    def launch(self, url: str, gpu: bool | None = None) -> dict:
        if not os.path.exists(SANDBOX_EXE):
            return {"ok": False, "msg": "Windows Sandbox isn't switched on yet - use the button in SAFE ROOM (needs admin and a restart)."}
        u = clean_url(url)
        with self.lock:
            if gpu is not None:
                self.cfg["gpu"] = bool(gpu)
            self.cfg["last"] = u
            self._save()
            with open(self.wsb_path, "w", encoding="utf-8") as f:
                f.write(wsb(u, self.cfg.get("gpu", True), self.cfg.get("mem", 4096)))
        # explorer.exe opens the .wsb as YOU (never elevated), exactly like a double-click
        subprocess.Popen(["explorer.exe", self.wsb_path])
        return {"ok": True, "msg": "Opening the Safe Room - it takes ~20 seconds to boot. Close its window and everything inside is gone."}

    def sites(self, add: dict | None = None, remove: str | None = None) -> dict:
        with self.lock:
            s = [x for x in self.cfg.get("sites", []) if isinstance(x, dict)]
            if add:
                u = clean_url(str(add.get("url", "")))
                name = re.sub(r"[<>\"'`]", "", str(add.get("name") or "")).strip()[:40] or re.sub(r"^https?://(www\.)?", "", u).split("/")[0]
                s = [x for x in s if x.get("url") != u] + [{"name": name, "url": u}]
            if remove:
                s = [x for x in s if x.get("url") != remove]
            self.cfg["sites"] = s[-24:]
            self._save()
        return {"ok": True, "msg": "Saved." if add else "Removed.", "sites": self.cfg["sites"]}


# ======================================================================= the fix that switches Windows Sandbox on
@op("feature_on")
def op_feature_on(fx: Fixer, feature: str, label: str = "") -> dict:
    if feature != FEATURE:
        raise FixError("Full Sight only switches on Windows Sandbox.")
    rc, out = run(["dism.exe", "/online", "/enable-feature", f"/featurename:{FEATURE}", "/all", "/norestart"], timeout=900)
    if rc not in (0, 3010):
        raise FixError("Windows couldn't switch it on: " + out[-200:])
    e = fx.journal.add("feature_on", FEATURE, label or "Switched on Windows Sandbox", {"op": "feature_off", "feature": FEATURE}, restart=True,
                       note="Restart Windows to finish. Undo switches the feature off again (also after a restart).")
    return fx.done(e, "Windows Sandbox is switched on - restart Windows to finish, then the Safe Room is ready.")


def undo_feature_off(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = run(["dism.exe", "/online", "/disable-feature", f"/featurename:{u['feature']}", "/norestart"], timeout=900)
    if rc not in (0, 3010):
        raise FixError(out[-200:])
    return "Windows Sandbox switched off - restart Windows to finish."


fxm.UNDO["feature_off"] = undo_feature_off
