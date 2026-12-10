"""Full Sight - the Fixer: every change Full Sight makes to Windows, with backups and one-click undo.

Rules this module lives by:
  * Nothing runs unless the user clicked it and confirmed it in the dashboard.
  * A backup comes first (registry export, task XML or the old values) and every change lands in an
    undo journal (data/changes.json) holding the exact steps to reverse it.
  * VPN apps are HANDS-OFF: Full Sight never blocks, stops, quarantines or reconfigures them, and every
    block rule leaves the mesh-VPN address range alone - whatever reaches this PC over your VPN today
    still can.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import winreg

import psutil

from . import kb, winapi
from .winapi import HKCU, HKLM, reg_get

CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL = 0x00004000   # Full Sight's own helpers never fight your apps for CPU
SYSROOT = os.environ.get("SystemRoot", r"C:\Windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Full Sight's own folder and the Python that runs it: never quarantined, cleaned up or uninstalled.
OWN_DIRS = tuple({os.path.normcase(os.path.normpath(p)).rstrip("\\") for p in (ROOT, sys.base_prefix, sys.prefix) if p})


def _under(path: str, dirs) -> bool:
    p = os.path.normcase(os.path.normpath(str(path))).rstrip("\\")
    return any(p == d or p.startswith(d + "\\") for d in dirs)


def own_dir(path: str) -> bool:
    """True if `path` is Full Sight's own folder or the Python that runs it - or sits inside, or holds, one of them."""
    if not path:
        return False
    p = os.path.normcase(os.path.normpath(str(path))).rstrip("\\")
    return _under(p, OWN_DIRS) or any(d.startswith(p + "\\") for d in OWN_DIRS)

NEED_ADMIN = "This fix needs admin rights. Stop Full Sight, open it again and click Yes on the Windows prompt."
HANDS_OFF_MSG = "That's a VPN app - Full Sight never touches VPN apps, so you can't lock yourself out of your own remote access."

# Everything except the mesh-VPN ranges - 100.64.0.0/10 (the shared range Tailscale, NetBird and Headscale hand out) and
# fd7a:115c:a1e0::/48 (Tailscale's IPv6 range): block rules use this as their remote-address scope, so devices on your
# VPN keep today's access.
NOT_VPN = ["0.0.0.0-100.63.255.255", "100.128.0.0-255.255.255.255",
               "::-fd7a:115c:a1df:ffff:ffff:ffff:ffff:ffff", "fd7a:115c:a1e1::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff"]

# Services Full Sight refuses to stop or disable: Windows needs them, or they're on the user's keep list.
NEVER_STOP = {"rpcss", "rpceptmapper", "dcomlaunch", "dnscache", "dhcp", "eventlog", "schedule", "bfe", "mpssvc",
              "winmgmt", "lsm", "samss", "keyiso", "power", "plugplay", "profsvc", "sens", "audiosrv",
              "audioendpointbuilder", "nsi", "netprofm", "nlasvc", "wlansvc", "lanmanworkstation", "cryptsvc",
              "wscsvc", "windefend", "sgrmbroker", "brokerinfrastructure", "systemeventsbroker", "usermanager",
              "coremessagingregistrar", "staterepository", "gpsvc", "trustedinstaller", "eventsystem", "themes",
              "fontcache", "vmms", "hvhost", "lxssmanager", "sharedaccess", "iphlpsvc", "netman"}
NEVER_DISABLE = {"wuauserv", "bits", "msiserver"}  # may be set to Manual, never Disabled

# Registry values the fixes may write - nothing else in the registry is writable through the Fixer.
# key -> (root, path, value name, type)
REG = {
    "rdp_deny": (HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections", winreg.REG_DWORD),
    "remote_assist": (HKLM, r"SYSTEM\CurrentControlSet\Control\Remote Assistance", "fAllowToGetHelp", winreg.REG_DWORD),
    "uac_lua": (HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "EnableLUA", winreg.REG_DWORD),
    "uac_prompt": (HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "ConsentPromptBehaviorAdmin", winreg.REG_DWORD),
    "autologon": (HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "AutoAdminLogon", winreg.REG_SZ),
    "proxy": (HKCU, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", "ProxyEnable", winreg.REG_DWORD),
    "llmnr": (HKLM, r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "EnableMulticast", winreg.REG_DWORD),
    "mdns": (HKLM, r"SYSTEM\CurrentControlSet\Services\Dnscache\Parameters", "EnableMDNS", winreg.REG_DWORD),
    "svchost_split": (HKLM, r"SYSTEM\CurrentControlSet\Control", "SvcHostSplitThresholdInKB", winreg.REG_DWORD),
    "smb1": (HKLM, r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters", "SMB1", winreg.REG_DWORD),
    "winlogon_shell": (HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "Shell", winreg.REG_SZ),
    "winlogon_userinit": (HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "Userinit", winreg.REG_SZ),
    "hiberboot": (HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled", winreg.REG_DWORD),
}

OPEN = {  # "open" fixes only show you the right Windows page - they change nothing
    "services": ["mmc.exe", "services.msc"], "firewall": ["mmc.exe", "wf.msc"], "taskschd": ["mmc.exe", "taskschd.msc"],
    "apps": ["explorer.exe", "ms-settings:appsfeatures"], "startup": ["explorer.exe", "ms-settings:startupapps"],
    "network": ["explorer.exe", "ms-settings:network-status"], "security": ["explorer.exe", "windowsdefender:"],
    "accounts": ["explorer.exe", "ms-settings:otherusers"], "signin": ["explorer.exe", "ms-settings:signinoptions"],
    "display": ["explorer.exe", "ms-settings:display"], "graphics": ["explorer.exe", "ms-settings:display-advancedgraphics"],
    "power": ["control.exe", "powercfg.cpl"], "programs": ["control.exe", "appwiz.cpl"],
    "hosts": ["notepad.exe", os.path.join(SYSROOT, "System32", "drivers", "etc", "hosts")],
    "cleanmgr": ["cleanmgr.exe"], "features": ["explorer.exe", "ms-settings:optionalfeatures"],
    "storage": ["explorer.exe", "ms-settings:storagesense"], "defaultapps": ["explorer.exe", "ms-settings:defaultapps"],
}


class FixError(Exception):
    pass


# ======================================================================= small helpers
def run(cmd: list[str], timeout: int = 90) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW | BELOW_NORMAL)
        return r.returncode, (r.stdout + r.stderr).decode("oem", errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


# Every script ps() runs starts with this. Where App Control or Smart App Control holds PowerShell in Constrained
# Language mode, setting the output encoding is refused: the try keeps the script going (non-English text in its
# output may then come back garbled). tests/test_clm.py runs it in that mode.
PS_HEAD = ("$ErrorActionPreference = 'Stop'\ntry { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }\n"
           "$A = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8 | ConvertFrom-Json\n")


def ps(script: str, args: dict | None = None, timeout: int = 180) -> tuple[int, str]:
    """Run a PowerShell script from a temp .ps1 file. Arguments travel in a JSON file, never in the
    script text, so nothing a fix is given can be interpreted as code."""
    d = tempfile.mkdtemp(prefix="fullsight-")
    try:
        sp, ap = os.path.join(d, "fix.ps1"), os.path.join(d, "args.json")
        with open(ap, "w", encoding="utf-8") as f:
            json.dump(args or {}, f)
        with open(sp, "w", encoding="utf-8-sig") as f:
            f.write(PS_HEAD + script)
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", sp, ap],
                           capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW | BELOW_NORMAL)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _mentions_vpn(v) -> bool:
    if isinstance(v, str):
        return kb.vpn_app(v)
    if isinstance(v, dict):
        return any(_mentions_vpn(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_mentions_vpn(x) for x in v)
    return False


def _svc_name(name) -> str:
    if not isinstance(name, str) or not re.fullmatch(r"[\w.\-]{1,80}", name):
        raise FixError("That doesn't look like a service name.")
    return name


def svc_info(name: str) -> dict:
    try:
        d = psutil.win_service_get(name).as_dict()
        return {"state": d.get("status"), "start": d.get("start_type"), "display": d.get("display_name"), "exe": d.get("binpath")}
    except Exception:
        return {}


def fix(op: str, text: str, why: str = "", risk: str = "safe", undo: bool = True, restart: bool = False, **args) -> dict:
    """A fix offer the dashboard can show as a button. Applying it sends {op, args} back to the engine - which only
    accepts it because it was offered here (see offered())."""
    now = time.time()
    with _OFFERED_LOCK:
        _OFFERED[fix_sig(op, args)] = now
        if len(_OFFERED) > 20000 and now - _PRUNE[0] > 60:     # forget offers nobody clicked for 6 hours
            _PRUNE[0] = now
            for k in [k for k, t in _OFFERED.items() if now - t > 6 * 3600]:
                del _OFFERED[k]
    return {"op": op, "label": text, "why": why, "risk": risk, "undo": undo, "restart": restart, "args": args}


# Offered fixes only. Full Sight runs as admin, and ANY program on this PC can reach 127.0.0.1 - so a fix request is only
# applied if the engine itself offered that exact fix (same op, same arguments). Nothing can point an admin action at
# something Full Sight didn't find itself (a 'confused deputy'). The few ops the dashboard builds on its own are harmless
# or checked inside the op (ending a process, opening a Windows tool, a Defender scan, emptying Full Sight's own quarantine).
CLIENT_OPS = frozenset({"kill", "kill_name", "kill_many", "priority", "open", "scan_file", "vt_lookup", "quarantine_empty", "ui", "fortress_on"})
_OFFERED: dict[str, float] = {}
_OFFERED_LOCK = threading.Lock()
_PRUNE = [0.0]


def _canon(v):
    """The same arguments after a trip through the browser's JSON: 2.0 comes back as 2, tuples as lists."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    return v


def fix_sig(op: str, args) -> str:
    return str(op) + "|" + json.dumps(_canon(args or {}), sort_keys=True, default=str)


def offered(op: str, args) -> bool:
    if op in CLIENT_OPS:
        return True
    with _OFFERED_LOCK:
        return fix_sig(op, args) in _OFFERED


# ======================================================================= the undo journal
def _mtime(path: str) -> float:
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0.0


class Journal:
    def __init__(self, path: str) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.mtime = 0.0
        self.items: list[dict] = self._load()

    def _load(self) -> list[dict]:
        self.mtime = _mtime(self.path)
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
            return d if isinstance(d, list) else [d] if isinstance(d, dict) else []
        except (OSError, ValueError):
            return []

    def _fresh(self) -> None:
        """Under the lock: another copy of Full Sight may have written the journal since we read it."""
        if _mtime(self.path) != self.mtime:
            self.items = self._load()

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, indent=1)
        os.replace(tmp, self.path)
        self.mtime = _mtime(self.path)

    def add(self, op: str, target: str, label: str, undo: dict | None, before=None, after=None, backup: str | None = None,
            restart: bool = False, note: str = "") -> dict:
        e = {"id": time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4], "t": int(time.time()), "op": op,
             "target": target, "label": label, "before": before, "after": after, "backup": backup, "undo": undo,
             "restart": restart, "note": note, "status": "applied"}
        with self.lock:
            self._fresh()
            self.items.append(e)
            self._save()
        return e

    def get(self, eid: str) -> dict | None:
        with self.lock:
            self._fresh()
            return next((e for e in self.items if e.get("id") == eid), None)

    def mark(self, eid: str, status: str, **kw) -> None:
        with self.lock:
            self._fresh()
            for e in self.items:
                if e.get("id") == eid:
                    e["status"] = status
                    e.update(kw)
            self._save()

    def recent(self, n: int = 300) -> list[dict]:
        with self.lock:
            self._fresh()
            return list(reversed(self.items[-n:]))

    def applied(self, op: str, target: str) -> dict | None:
        """The newest still-applied change of this kind to this target (e.g. a service we switched off)."""
        with self.lock:
            self._fresh()
            return next((e for e in reversed(self.items) if e.get("op") == op and e.get("target") == target
                         and e.get("status") == "applied"), None)


# ======================================================================= the Fixer
OPS: dict[str, tuple] = {}


def op(name: str, admin: bool = True):
    def deco(fn):
        OPS[name] = (fn, admin)
        return fn
    return deco


class Fixer:
    def __init__(self, data_dir: str, admin: bool, on_event=None) -> None:
        self.data = data_dir
        self.admin = admin
        self.backups = os.path.join(data_dir, "backups")
        self.quarantine_dir = os.path.join(data_dir, "quarantine")
        os.makedirs(self.backups, exist_ok=True)
        self.journal = Journal(os.path.join(data_dir, "changes.json"))
        self.fort = Fortress(self, os.path.join(data_dir, "fortress.json"))
        self.lock = threading.RLock()
        self.on_event = on_event or (lambda *a, **k: None)

    # ---------------------------------------------------------------- entry points
    def apply(self, name: str, args: dict | None) -> dict:
        spec = OPS.get(name)
        if not spec:
            return {"ok": False, "msg": f"Unknown fix {name!r}."}
        fn, needs_admin = spec
        args = args if isinstance(args, dict) else {}
        if _mentions_vpn(args):
            return {"ok": False, "msg": HANDS_OFF_MSG}
        if needs_admin and not self.admin:
            return {"ok": False, "msg": NEED_ADMIN}
        with self.lock:
            try:
                res = fn(self, **args)
            except FixError as e:
                return {"ok": False, "msg": str(e)}
            except TypeError as e:
                return {"ok": False, "msg": f"Bad fix arguments: {e}"}
            except Exception as e:  # a failed fix must never take the engine down
                return {"ok": False, "msg": f"Failed: {e}"}
        return res

    def undo(self, eid: str) -> dict:
        e = self.journal.get(str(eid))
        if not e:
            return {"ok": False, "msg": "No such change in the journal."}
        if e.get("status") == "emptied":
            return {"ok": False, "msg": "It was deleted for good from the quarantine - there's nothing left to put back."}
        if e.get("status") != "applied":
            return {"ok": False, "msg": "That change was already undone."}
        u = e.get("undo")
        if not u:
            return {"ok": False, "msg": "This change can't be undone automatically" + (f": {e['note']}" if e.get("note") else ".")}
        if not self.admin and u.get("op") not in UNDO_NO_ADMIN:
            return {"ok": False, "msg": NEED_ADMIN}
        fn = UNDO.get(u.get("op"))
        if not fn:
            return {"ok": False, "msg": f"Don't know how to undo {u.get('op')!r}."}
        with self.lock:
            try:
                msg = fn(self, u, e)
            except FixError as ex:
                return {"ok": False, "msg": str(ex)}
            except Exception as ex:
                return {"ok": False, "msg": f"Undo failed: {ex}"}
        self.journal.mark(e["id"], "undone", undone_t=int(time.time()))
        self.on_event("undo", "info", f"Undone: {e['label']}")
        return {"ok": True, "msg": msg or f"Undone: {e['label']}"}

    # ---------------------------------------------------------------- shared pieces
    def stamp(self) -> str:
        return time.strftime("%Y%m%d-%H%M%S")

    def reg_export(self, key: str, tag: str) -> str | None:
        path = os.path.join(self.backups, f"{re.sub(r'[^A-Za-z0-9._-]+', '_', tag)}-{self.stamp()}.reg")
        rc, _ = run(["reg", "export", key, path, "/y"])
        return os.path.relpath(path, ROOT).replace("\\", "/") if rc == 0 and os.path.exists(path) else None

    def abs_backup(self, rel: str | None) -> str | None:
        if not rel:
            return None
        p = os.path.normpath(os.path.join(ROOT, rel))
        return p if p.startswith(os.path.normpath(self.data)) and os.path.exists(p) else None

    def done(self, entry: dict, msg: str) -> dict:
        self.on_event("fix", "info", f"Fixed: {entry['label']}")
        return {"ok": True, "msg": msg, "entry": entry, "restart": entry.get("restart", False)}


# ======================================================================= services
_SC_START = {"disabled": "disabled", "manual": "demand", "auto": "auto", "delayed": "delayed-auto", "automatic": "auto"}


def _sc_set(name: str, start: str) -> None:
    rc, out = run(["sc.exe", "config", name, "start=", _SC_START[start]])
    if rc != 0:
        raise FixError(f"Windows refused to change {name}: {out[-200:]}")


@op("svc_start")
def op_svc_start(fx: Fixer, name: str, start: str, stop: bool = True, label: str = "") -> dict:
    name = _svc_name(name)
    start = str(start).lower()
    if start not in _SC_START:
        raise FixError("Unknown start type.")
    low = name.lower()
    if kb.vpn_app(low):
        raise FixError(HANDS_OFF_MSG)
    if start in ("disabled", "manual") and low in NEVER_STOP:
        raise FixError(f"{name} is core Windows plumbing - Full Sight won't switch it off. Block its port instead.")
    if start == "disabled" and low in NEVER_DISABLE:
        raise FixError(f"{name} may be set to Manual, but never Disabled.")
    before = svc_info(name)
    if not before:
        raise FixError(f"No service called {name}.")
    backup = fx.reg_export(rf"HKLM\SYSTEM\CurrentControlSet\Services\{name}", f"svc-{name}")
    if not backup:
        raise FixError(f"Couldn't back up {name}'s settings, so nothing was changed.")
    _sc_set(name, start)
    note = ""
    if stop and start in ("disabled", "manual") and before.get("state") == "running":
        rc, out = run(["sc.exe", "stop", name], timeout=60)
        if rc != 0 and "1062" not in out:  # 1062 = not started
            note = "It will stop at the next restart (Windows didn't let it stop right now)."
    after = svc_info(name)
    prev = {"automatic": "auto", "manual": "manual", "disabled": "disabled"}.get(before.get("start") or "", "manual")
    e = fx.journal.add("svc_start", name, label or f"Set {before.get('display') or name} to {start}",
                       {"op": "svc_restore", "name": name, "start": prev, "start_now": before.get("state") == "running"},
                       before={"start": prev, "state": before.get("state")},
                       after={"start": start, "state": after.get("state")}, backup=backup, note=note)
    return fx.done(e, f"{before.get('display') or name}: {start}" + (". " + note if note else "."))


def undo_svc(fx: Fixer, u: dict, e: dict) -> str:
    name = _svc_name(u["name"])
    start = str(u.get("start", "manual")).lower()
    _sc_set(name, start if start in _SC_START else "manual")
    if u.get("start_now"):
        run(["sc.exe", "start", name], timeout=60)
    return f"{name} is back to {start}" + (" and running." if u.get("start_now") else ".")


@op("svc_delete")
def op_svc_delete(fx: Fixer, name: str, label: str = "") -> dict:
    """Only for broken leftovers: services whose program file no longer exists."""
    name = _svc_name(name)
    if name.lower() in NEVER_STOP or kb.vpn_app(name):
        raise FixError("Core service or a VPN - refused.")
    img = reg_get(HKLM, rf"SYSTEM\CurrentControlSet\Services\{name}", "ImagePath")
    if not isinstance(img, str):
        raise FixError(f"No service called {name}.")
    from .sweep import exe_from_cmd
    exe = exe_from_cmd(img)
    if exe and os.path.exists(exe):
        raise FixError(f"{name}'s program still exists ({exe}). Uninstall the program instead of deleting its service.")
    backup = fx.reg_export(rf"HKLM\SYSTEM\CurrentControlSet\Services\{name}", f"svc-{name}")
    if not backup:
        raise FixError("Couldn't back up the service, so nothing was changed.")
    run(["sc.exe", "stop", name])
    rc, out = run(["sc.exe", "delete", name])
    if rc != 0:
        raise FixError(f"Windows refused: {out[-200:]}")
    e = fx.journal.add("svc_delete", name, label or f"Removed broken service {name}",
                       {"op": "reg_import", "file": backup}, before={"image": img}, backup=backup, restart=True,
                       note="Undo restores the service entry; it reappears after a restart.")
    return fx.done(e, f"Removed the broken service {name}.")


def undo_reg_import(fx: Fixer, u: dict, e: dict) -> str:
    p = fx.abs_backup(u.get("file"))
    if not p:
        raise FixError("The backup file is missing.")
    rc, out = run(["reg", "import", p])
    if rc != 0:
        raise FixError(f"Import failed: {out[-200:]}")
    return "Restored from the backup. Restart Windows to finish."


# ======================================================================= firewall
FW_CREATE = r"""
$n = 0
foreach ($r in $A.rules) {
  Remove-NetFirewallRule -Name $r.name -ErrorAction SilentlyContinue
  $p = @{ Name = $r.name; DisplayName = $r.display; Group = $r.group; Direction = 'Inbound'; Action = 'Block'
          Profile = 'Any'; RemoteAddress = [string[]]$A.remote; Description = $r.desc }
  if ($r.proto) { $p.Protocol = $r.proto }
  if ($r.ports) { $p.LocalPort = [string[]]$r.ports }
  if ($r.service) { $p.Service = $r.service; $p.Program = "$env:SystemRoot\System32\svchost.exe" }
  elseif ($r.program) { $p.Program = $r.program }
  New-NetFirewallRule @p | Out-Null
  $n++
}
"created $n"
"""
FW_REMOVE = r"""
$n = 0
foreach ($x in $A.names) { if ($x -like 'FullSight-*') { Remove-NetFirewallRule -Name $x -ErrorAction SilentlyContinue; $n++ } }
"removed $n"
"""


def fw_rule(target: tuple, label: str, group: str = "Full Sight") -> dict:
    """target: ("port", "T"|"U", port) | ("program", path) | ("service", name)"""
    kind = target[0]
    desc = "Added by Full Sight: blocks connections from your network and the internet. Your VPN range is not affected. Undo it in Full Sight."
    if kind == "port":
        proto = "TCP" if target[1] == "T" else "UDP"
        return {"name": f"FullSight-{proto}-{target[2]}", "display": f"Full Sight - block {proto} {target[2]} ({label})"[:250],
                "group": group, "proto": proto, "ports": [str(target[2])], "desc": desc}
    if kind == "program":
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(target[1]))
        return {"name": f"FullSight-prog-{base}", "display": f"Full Sight - block {os.path.basename(target[1])} ({label})"[:250],
                "group": group, "program": target[1], "desc": desc}
    if kind == "service":
        return {"name": f"FullSight-svc-{target[1]}", "display": f"Full Sight - block service {target[1]} ({label})"[:250],
                "group": group, "service": target[1], "desc": desc}
    raise FixError("Unknown block target.")


def fw_create(rules: list[dict]) -> None:
    if not rules:
        return
    rc, out = ps(FW_CREATE, {"rules": rules, "remote": NOT_VPN})
    if rc != 0:
        raise FixError("Windows Firewall refused: " + out[-300:])


def fw_remove(names: list[str]) -> None:
    if not names:
        return
    rc, out = ps(FW_REMOVE, {"names": [n for n in names if str(n).startswith("FullSight-")]})
    if rc != 0:
        raise FixError("Couldn't remove the rule(s): " + out[-300:])


@op("fw_block")
def op_fw_block(fx: Fixer, kind: str, proto: str = "", port: int = 0, program: str = "", service: str = "", label: str = "") -> dict:
    if kind == "port":
        proto = "T" if str(proto).upper() in ("T", "TCP") else "U" if str(proto).upper() in ("U", "UDP") else ""
        port = int(port)
        if not proto or not 0 < port < 65536:
            raise FixError("Bad port.")
        if (proto, port) in CORE_PORTS:
            raise FixError("That port is core networking (IP addresses, DNS for WSL) - blocking it would break your connection.")
        target = ("port", proto, port)
        what = f"{'TCP' if proto == 'T' else 'UDP'} port {port}"
    elif kind == "program":
        program = os.path.normpath(str(program))
        low = os.path.basename(program).lower()
        if not os.path.isfile(program):
            raise FixError("That program file doesn't exist.")
        if low in ("svchost.exe", "system", "ntoskrnl.exe", "lsass.exe", "csrss.exe") or kb.hands_off(low, program):
            raise FixError("Refused: blocking that program would break Windows or a whitelisted app.")
        target = ("program", program)
        what = os.path.basename(program)
    elif kind == "service":
        service = _svc_name(service)
        if service.lower() in ("dhcp", "dnscache") or kb.vpn_app(service):
            raise FixError("Refused: core networking or whitelisted.")
        target = ("service", service)
        what = f"service {service}"
    else:
        raise FixError("Unknown block kind.")
    rule = fw_rule(target, label or what)
    fw_create([rule])
    fx.fort.register(rule["name"], target, label or what, source="fix")
    e = fx.journal.add("fw_block", what, f"Blocked {what} from your network (VPN range unaffected)",
                       {"op": "fw_remove", "names": [rule["name"]]}, after={"rule": rule["name"]})
    return fx.done(e, f"Blocked {what}. Your network and the internet can't reach it; devices on your VPN still can.")


def undo_fw_remove(fx: Fixer, u: dict, e: dict) -> str:
    names = [n for n in u.get("names", []) if str(n).startswith("FullSight-")]
    fw_remove(names)
    for n in names:
        fx.fort.unregister(n)
    return "Block rule removed."


@op("firewall_on")
def op_firewall_on(fx: Fixer, label: str = "") -> dict:
    from .sweep import firewall_state
    before = firewall_state()
    off = [p for p, v in before.items() if v is False]
    rc, out = run(["netsh", "advfirewall", "set", "allprofiles", "state", "on"])
    if rc != 0:
        raise FixError("Windows refused: " + out[-200:])
    e = fx.journal.add("firewall_on", "Windows Firewall", "Turned Windows Firewall on for every network",
                       {"op": "firewall_profiles_off", "profiles": off} if off else None, before=before,
                       note="" if off else "It was already on everywhere.")
    return fx.done(e, "Windows Firewall is on for Domain, Private and Public networks.")


def undo_firewall_off(fx: Fixer, u: dict, e: dict) -> str:
    names = {"Domain": "domainprofile", "Private": "privateprofile", "Public": "publicprofile"}
    for p in u.get("profiles", []):
        if p in names:
            run(["netsh", "advfirewall", "set", names[p], "state", "off"])
    return "Firewall restored to how it was (OFF for: " + ", ".join(u.get("profiles", [])) + ")."


# ======================================================================= registry values
def _reg_read(root, path: str, name: str):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            v, t = winreg.QueryValueEx(k, name)
            return v, t
    except OSError:
        return None, None


def _reg_write(root, path: str, name: str, typ: int, value) -> None:
    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, name, 0, typ, value)


def _reg_delete(root, path: str, name: str) -> None:
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


@op("reg_set")
def op_reg_set(fx: Fixer, key: str, value, label: str = "", restart: bool = False) -> dict:
    if key not in REG:
        raise FixError("That registry setting isn't one Full Sight manages.")
    root, path, name, typ = REG[key]
    if root == HKLM and not fx.admin:
        raise FixError(NEED_ADMIN)
    value = str(value) if typ == winreg.REG_SZ else int(value)
    old, old_t = _reg_read(root, path, name)
    _reg_write(root, path, name, typ, value)
    e = fx.journal.add("reg_set", f"{path}\\{name}", label or f"Set {name} = {value}",
                       {"op": "reg_restore", "key": key, "value": old, "existed": old is not None},
                       before={"value": old}, after={"value": value}, restart=bool(restart))
    return fx.done(e, (label or f"{name} set to {value}") + (" - restart Windows to finish." if restart else "."))


def undo_reg_restore(fx: Fixer, u: dict, e: dict) -> str:
    root, path, name, typ = REG[u["key"]]
    if u.get("existed"):
        _reg_write(root, path, name, typ, u.get("value"))
    else:
        _reg_delete(root, path, name)
    return f"{name} restored."


# ======================================================================= network hardening
NETBIOS_SET = r"""
$out = @()
$cfgs = Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True'
foreach ($c in $cfgs) {
  if ($A.skip -and $c.Description -match $A.skip) { continue }
  $want = $null
  if ($A.restore) { $m = $A.restore | Where-Object { $_.index -eq $c.Index }; if ($m) { $want = [uint32]$m.option } }
  else { $want = [uint32]2 }
  if ($null -eq $want -or $c.TcpipNetbiosOptions -eq $want) { continue }
  $r = Invoke-CimMethod -InputObject $c -MethodName SetTcpipNetbios -Arguments @{ TcpipNetbiosOptions = $want }
  $out += [pscustomobject]@{ index = $c.Index; name = $c.Description; option = $c.TcpipNetbiosOptions; rc = $r.ReturnValue }
}
ConvertTo-Json -InputObject @($out) -Compress
"""


@op("netbios_off")
def op_netbios_off(fx: Fixer, label: str = "") -> dict:
    rc, out = ps(NETBIOS_SET, {"restore": None, "skip": kb.VPN_ADAPTERS})
    if rc != 0:
        raise FixError("Couldn't change NetBIOS: " + out[-200:])
    try:
        changed = json.loads(out.splitlines()[-1]) if out else []
    except ValueError:
        changed = []
    if not changed:
        return {"ok": True, "msg": "NetBIOS was already off on every adapter (VPN adapters are left alone)."}
    e = fx.journal.add("netbios_off", ", ".join(c["name"] for c in changed), "Turned NetBIOS off (ports 137-139) on your network adapters",
                       {"op": "netbios_restore", "adapters": [{"index": c["index"], "option": c["option"]} for c in changed]},
                       before=changed, note="VPN adapters were not touched.")
    return fx.done(e, f"NetBIOS is off on {len(changed)} adapter(s). VPN adapters were not touched.")


def undo_netbios(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = ps(NETBIOS_SET, {"restore": u.get("adapters", [])})
    if rc != 0:
        raise FixError(out[-200:])
    return "NetBIOS restored on your adapters."


NETCAT = r"""
$p = Get-NetConnectionProfile -InterfaceAlias $A.alias
$old = [string]$p.NetworkCategory
Set-NetConnectionProfile -InterfaceAlias $A.alias -NetworkCategory $A.category
$old
"""


@op("net_category")
def op_net_category(fx: Fixer, alias: str, category: str = "Public", label: str = "") -> dict:
    if category not in ("Public", "Private"):
        raise FixError("Category must be Public or Private.")
    if not isinstance(alias, str) or not alias or len(alias) > 120:
        raise FixError("Bad adapter name.")
    rc, out = ps(NETCAT, {"alias": alias, "category": category})
    if rc != 0:
        raise FixError("Windows refused: " + out[-200:])
    old = out.splitlines()[-1].strip() if out else "Private"
    e = fx.journal.add("net_category", alias, f"Set network '{alias}' to {category}",
                       {"op": "net_category_restore", "alias": alias, "category": old}, before={"category": old},
                       after={"category": category})
    return fx.done(e, f"'{alias}' is now a {category} network" + (" - discovery and sharing are off on it." if category == "Public" else "."))


def undo_net_category(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = ps(NETCAT, {"alias": u["alias"], "category": u.get("category", "Private")})
    if rc != 0:
        raise FixError(out[-200:])
    return f"'{u['alias']}' is {u.get('category')} again."


# ======================================================================= startup entries & tasks
_APPROVED = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
STARTUP_WHERE = {  # sweep.autoruns() 'where' label -> (root, approved key)
    "Registry Run (all users)": (HKLM, _APPROVED + r"\Run"),
    "Registry Run 32-bit (all users)": (HKLM, _APPROVED + r"\Run32"),
    "Registry Run (you)": (HKCU, _APPROVED + r"\Run"),
    "Startup folder (you)": (HKCU, _APPROVED + r"\StartupFolder"),
    "Startup folder (all users)": (HKLM, _APPROVED + r"\StartupFolder"),
}


def _filetime_now() -> bytes:
    ft = int(time.time() * 1e7) + winapi.FILETIME_EPOCH
    return ft.to_bytes(8, "little")


@op("startup_toggle", admin=False)
def op_startup_toggle(fx: Fixer, where: str, name: str, enable: bool = False, label: str = "") -> dict:
    if where not in STARTUP_WHERE:
        raise FixError("Full Sight can only switch Run-key and Startup-folder entries on/off.")
    root, key = STARTUP_WHERE[where]
    if root == HKLM and not fx.admin:
        raise FixError(NEED_ADMIN)
    if not isinstance(name, str) or not name or len(name) > 260:
        raise FixError("Bad entry name.")
    old, _t = _reg_read(root, key, name)
    data = bytes([2] + [0] * 11) if enable else bytes([3, 0, 0, 0]) + _filetime_now()
    _reg_write(root, key, name, winreg.REG_BINARY, data)
    e = fx.journal.add("startup_toggle", f"{where}: {name}", f"{'Enabled' if enable else 'Disabled'} startup entry {name}",
                       {"op": "startup_restore", "where": where, "name": name, "data": old.hex() if isinstance(old, (bytes, bytearray)) else None},
                       before={"approved": old.hex() if isinstance(old, (bytes, bytearray)) else None})
    return fx.done(e, f"{name} {'will start' if enable else 'won’t start'} with Windows any more." if not enable else f"{name} will start with Windows again.")


def undo_startup(fx: Fixer, u: dict, e: dict) -> str:
    root, key = STARTUP_WHERE[u["where"]]
    if u.get("data"):
        _reg_write(root, key, u["name"], winreg.REG_BINARY, bytes.fromhex(u["data"]))
    else:
        _reg_delete(root, key, u["name"])
    return f"{u['name']} is back to how it was."


def _task_name(name) -> str:
    if not isinstance(name, str) or not name.startswith("\\") or len(name) > 400 or '"' in name:
        raise FixError("Bad task name.")
    if name.lower().startswith("\\microsoft\\"):
        raise FixError("Full Sight leaves Microsoft's own tasks alone.")
    return name


@op("task_toggle")
def op_task_toggle(fx: Fixer, name: str, enable: bool = False, label: str = "") -> dict:
    name = _task_name(name)
    backup = os.path.join(fx.backups, f"task-{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-80:]}-{fx.stamp()}.xml")
    rc, xml = run(["schtasks", "/query", "/tn", name, "/xml"])
    if rc != 0:
        raise FixError("No such task: " + xml[-150:])
    with open(backup, "w", encoding="utf-16") as f:
        f.write(xml)
    rc, out = run(["schtasks", "/change", "/tn", name, "/enable" if enable else "/disable"])
    if rc != 0:
        raise FixError("Windows refused: " + out[-200:])
    rel = os.path.relpath(backup, ROOT).replace("\\", "/")
    e = fx.journal.add("task_toggle", name, f"{'Enabled' if enable else 'Disabled'} scheduled task {name}",
                       {"op": "task_toggle_back", "name": name, "enable": not enable}, backup=rel)
    return fx.done(e, f"Task {name} {'enabled' if enable else 'disabled'}.")


def undo_task_toggle(fx: Fixer, u: dict, e: dict) -> str:
    name = _task_name(u["name"])
    rc, out = run(["schtasks", "/change", "/tn", name, "/enable" if u.get("enable") else "/disable"])
    if rc != 0:
        raise FixError(out[-200:])
    return f"Task {name} {'enabled' if u.get('enable') else 'disabled'} again."


@op("task_delete")
def op_task_delete(fx: Fixer, name: str, label: str = "") -> dict:
    name = _task_name(name)
    rc, xml = run(["schtasks", "/query", "/tn", name, "/xml"])
    if rc != 0:
        raise FixError("No such task.")
    backup = os.path.join(fx.backups, f"task-{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-80:]}-{fx.stamp()}.xml")
    with open(backup, "w", encoding="utf-16") as f:
        f.write(xml)
    rc, out = run(["schtasks", "/delete", "/tn", name, "/f"])
    if rc != 0:
        raise FixError("Windows refused: " + out[-200:])
    rel = os.path.relpath(backup, ROOT).replace("\\", "/")
    e = fx.journal.add("task_delete", name, f"Deleted scheduled task {name}", {"op": "task_restore", "name": name, "file": rel}, backup=rel)
    return fx.done(e, f"Deleted task {name} (a backup is kept, so Undo can bring it back).")


def undo_task_restore(fx: Fixer, u: dict, e: dict) -> str:
    p = fx.abs_backup(u.get("file"))
    if not p:
        raise FixError("The task backup is missing.")
    rc, out = run(["schtasks", "/create", "/tn", _task_name(u["name"]), "/xml", p, "/f"])
    if rc != 0:
        raise FixError(out[-200:])
    return f"Task {u['name']} restored."


# ======================================================================= files: quarantine, temp, uninstall
SAFE_ROOTS = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "LOCALAPPDATA", "APPDATA")]
NEVER_QUARANTINE = ("microsoft", "windows", "windowsapps", "packages", "nvidia", "intel", "git", "common files", "package cache",
                    "ssh", "regid.1991-06.com.microsoft")


def _quarantine_ok(path: str) -> str:
    p = os.path.normpath(str(path))
    low = p.lower()
    if not os.path.exists(p):
        raise FixError("That path doesn't exist any more.")
    for root in SAFE_ROOTS:
        if root and low.startswith(os.path.normpath(root).lower() + "\\"):
            rel = low[len(os.path.normpath(root)) + 1:]
            parts = rel.split("\\")
            first = parts[0]
            # A Python install at any depth, not only at the top: Python's own installer puts a per-user Python in
            # %LOCALAPPDATA%\Programs\Python\Python3xx, where the first part is "programs" and slipped past.
            if (first in NEVER_QUARANTINE or any(x.startswith("python") for x in parts)
                    or any(x in low for x in ("\\microsoft\\", "\\windows\\"))
                    or kb.vpn_app(low) or kb.av_app(low) or own_dir(p)):
                raise FixError("Refused: that folder belongs to Windows or a kept app.")
            return p
    raise FixError("Full Sight only quarantines leftovers inside Program Files, ProgramData or AppData.")


QROOT_NAME = "FullSight.Quarantine"
USER_ROOTS = [os.environ.get(v, "") for v in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")]


def _user_owned(path: str) -> bool:
    low = os.path.normpath(path).lower()
    return any(r and low.startswith(os.path.normpath(r).lower() + "\\") for r in USER_ROOTS)


def qroot(fx: "Fixer", src: str) -> str:
    """Quarantine on the SAME drive as the folder: moving it is an instant rename, not a slow copy across drives."""
    drv = os.path.splitdrive(os.path.abspath(src))[0].upper()
    if os.path.splitdrive(os.path.abspath(fx.quarantine_dir))[0].upper() == drv:
        return fx.quarantine_dir
    pdata = os.environ.get("ProgramData", r"C:\ProgramData")
    if os.path.splitdrive(pdata)[0].upper() == drv:
        return os.path.join(pdata, "FullSight", "Quarantine")
    return drv + "\\" + QROOT_NAME


def qroots(fx: "Fixer") -> list[str]:
    pdata = os.environ.get("ProgramData", r"C:\ProgramData")
    roots = [fx.quarantine_dir, os.path.join(pdata, "FullSight", "Quarantine")] + [d + ":\\" + QROOT_NAME for d in "CDEFGHIJKL"]
    return [os.path.normpath(r) for r in roots]


def in_quarantine(fx: "Fixer", path: str) -> bool:
    p = os.path.normpath(str(path)).lower()
    return any(p.startswith(r.lower() + "\\") for r in qroots(fx))


@op("quarantine", admin=False)
def op_quarantine(fx: Fixer, path: str, label: str = "") -> dict:
    p = _quarantine_ok(path)
    if not fx.admin and not _user_owned(p):
        raise FixError(NEED_ADMIN)
    qid = fx.stamp() + "-" + uuid.uuid4().hex[:4]
    dest_dir = os.path.join(qroot(fx, p), qid)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(p))
    try:
        shutil.move(p, dest)
    except OSError as ex:
        if os.path.exists(p) and not os.listdir(dest_dir):
            os.rmdir(dest_dir)
        raise FixError(f"Couldn't move it - something is using a file inside ({ex.strerror or ex}). Close it and try again.")
    e = fx.journal.add("quarantine", p, label or f"Quarantined {p}", {"op": "unquarantine", "src": dest, "dst": p},
                       note="Moved, not deleted: it waits in quarantine until you empty it (CLEANUP tab).")
    return fx.done(e, f"Moved {os.path.basename(p)} into quarantine. UNDO in CHANGES puts it back.")


def undo_unquarantine(fx: Fixer, u: dict, e: dict) -> str:
    src = os.path.normpath(u["src"])
    if not in_quarantine(fx, src) or not os.path.exists(src):
        raise FixError("The quarantined copy is missing (was the quarantine emptied?).")
    if not fx.admin and not _user_owned(u["dst"]):
        raise FixError(NEED_ADMIN)
    if os.path.exists(u["dst"]):
        raise FixError("Something already exists at the original location.")
    os.makedirs(os.path.dirname(u["dst"]), exist_ok=True)
    shutil.move(src, u["dst"])
    try:
        os.rmdir(os.path.dirname(src))  # the now-empty quarantine slot
    except OSError:
        pass
    return f"Restored {u['dst']}."


@op("temp_clean", admin=False)
def op_temp_clean(fx: Fixer, days: int = 2, label: str = "") -> dict:
    root = os.environ.get("TEMP") or tempfile.gettempdir()
    cutoff = time.time() - max(1, int(days)) * 86400
    freed = files = skipped = 0
    for dp, dns, fns in os.walk(root, topdown=False):
        for fn in fns:
            fp = os.path.join(dp, fn)
            try:
                st = os.stat(fp)
                if st.st_mtime > cutoff:
                    continue
                os.remove(fp)
                freed += st.st_size
                files += 1
            except OSError:
                skipped += 1
        if dp != root:
            try:
                os.rmdir(dp)  # only removes folders that ended up empty
            except OSError:
                pass
    mb = freed / 1048576
    e = fx.journal.add("temp_clean", root, f"Cleaned temp files older than {days} days ({mb:,.0f} MB)", None,
                       after={"files": files, "mb": round(mb), "in_use_skipped": skipped},
                       note="Temp files are disposable - this can't be undone, and nothing needs it.")
    return fx.done(e, f"Freed {mb:,.0f} MB ({files:,} files). {skipped:,} were in use and left alone.")


UNINSTALL_KEYS = [(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                  (HKLM, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                  (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
KEEP_APPS = ("nvidia graphics driver", "microsoft visual c++", "full sight")
_KEEP_CACHE: dict = {}


def user_keep(data_dir: str) -> tuple:
    """Your own keep list, keep.json in Full Sight's data folder (it never leaves this PC):
         {"folders": ["D:\\MyApps"], "apps": ["a word in an app's name"]}
    Apps installed in those folders, or whose name holds one of those words, are never offered for removal."""
    path = os.path.join(data_dir or "", "keep.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return (), ()
    hit = _KEEP_CACHE.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
        # Windows paths get typed with single backslashes ("D:\Tools"), which JSON doesn't allow - accept them anyway.
        d = json.loads(re.sub(r"\\\\|\\", lambda m: "\\\\", text))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    folders = tuple(os.path.normcase(os.path.normpath(x)).rstrip("\\") for x in d.get("folders") or () if isinstance(x, str) and x.strip())
    apps = tuple(x.strip().lower() for x in d.get("apps") or () if isinstance(x, str) and x.strip())
    _KEEP_CACHE[path] = (mt, (folders, apps))
    return folders, apps


def kept_app(name, loc: str = "", data_dir: str = "") -> bool:
    """Apps Full Sight never offers to remove: VPN apps, antivirus, Python and Git (other tools lean on them), a few shared
    runtimes, Full Sight itself - and anything on your own keep list (keep.json)."""
    low = str(name or "").strip().lower()
    if low.startswith("python") or low == "git" or low.startswith("git version") or any(k in low for k in KEEP_APPS):
        return True
    if kb.vpn_app(low) or kb.av_app(low):
        return True
    folders, apps = user_keep(data_dir) if data_dir else ((), ())
    if any(a in low for a in apps):
        return True
    return bool(loc) and (own_dir(loc) or _under(loc, folders))


@op("uninstall")
def op_uninstall(fx: Fixer, key: str, label: str = "") -> dict:
    if not isinstance(key, str) or not re.fullmatch(r"[^\\/]{1,200}", key):
        raise FixError("Bad program id.")
    for root, base in UNINSTALL_KEYS:
        name = reg_get(root, base + "\\" + key, "DisplayName")
        if not name:
            continue
        loc = (reg_get(root, base + "\\" + key, "InstallLocation") or "").lower()
        if kept_app(name, loc, fx.data):
            raise FixError(f"{name} is on the keep list.")
        cmd = reg_get(root, base + "\\" + key, "UninstallString")
        if not isinstance(cmd, str) or not cmd.strip():
            raise FixError(f"{name} has no uninstaller registered - remove it from Settings > Apps.")
        cmd = re.sub(r"(?i)msiexec(\.exe)?\s+/i", "MsiExec.exe /X", cmd)  # /I opens 'modify', /X removes
        subprocess.Popen(cmd, shell=False, creationflags=0)
        e = fx.journal.add("uninstall", str(name), f"Started the uninstaller for {name}", None,
                           note="Uninstalling can't be undone from here - reinstall the program if you change your mind.")
        return fx.done(e, f"{name}'s own uninstaller is open - follow its window. Full Sight refreshes the list when it's done.")
    raise FixError("That program isn't installed any more.")


# ======================================================================= accounts, sign-in, backdoors
@op("guest_off")
def op_guest_off(fx: Fixer, name: str = "Guest", label: str = "") -> dict:
    if not isinstance(name, str) or not re.fullmatch(r"[\w .\-]{1,40}", name):
        raise FixError("Bad account name.")
    rc, out = run(["net", "user", name, "/active:no"])
    if rc != 0:
        raise FixError(out[-200:])
    e = fx.journal.add("guest_off", name, f"Disabled the {name} account", {"op": "guest_on", "name": name})
    return fx.done(e, f"The {name} account is disabled.")


def undo_guest(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = run(["net", "user", u["name"], "/active:yes"])
    if rc != 0:
        raise FixError(out[-200:])
    return f"{u['name']} is enabled again."


@op("autologon_off")
def op_autologon_off(fx: Fixer, label: str = "") -> dict:
    wl = REG["autologon"][1]
    old, _ = _reg_read(HKLM, wl, "AutoAdminLogon")
    had_pw = _reg_read(HKLM, wl, "DefaultPassword")[0] is not None
    _reg_write(HKLM, wl, "AutoAdminLogon", winreg.REG_SZ, "0")
    _reg_delete(HKLM, wl, "DefaultPassword")  # never backed up: a plain-text password must not be copied anywhere
    e = fx.journal.add("autologon_off", "Automatic sign-in", "Turned automatic sign-in off",
                       {"op": "reg_restore", "key": "autologon", "value": old, "existed": old is not None},
                       note="The stored plain-text password was deleted, not backed up - re-enter it in netplwiz if you ever want auto sign-in back." if had_pw else "")
    return fx.done(e, "Windows will ask for your password or PIN at sign-in.")


@op("winlogon_reset")
def op_winlogon_reset(fx: Fixer, label: str = "") -> dict:
    wl = REG["winlogon_shell"][1]
    shell, _ = _reg_read(HKLM, wl, "Shell")
    uinit, _ = _reg_read(HKLM, wl, "Userinit")
    _reg_write(HKLM, wl, "Shell", winreg.REG_SZ, "explorer.exe")
    _reg_write(HKLM, wl, "Userinit", winreg.REG_SZ, os.path.join(SYSROOT, "system32", "userinit.exe") + ",")
    e = fx.journal.add("winlogon_reset", "Winlogon", "Reset sign-in Shell/Userinit to the Windows defaults",
                       {"op": "winlogon_restore", "shell": shell, "userinit": uinit}, before={"shell": shell, "userinit": uinit})
    return fx.done(e, "Sign-in Shell and Userinit are back to the Windows defaults.")


def undo_winlogon(fx: Fixer, u: dict, e: dict) -> str:
    wl = REG["winlogon_shell"][1]
    for name in ("shell", "userinit"):
        v = u.get(name)
        if v is not None:
            _reg_write(HKLM, wl, name.capitalize() if name == "shell" else "Userinit", winreg.REG_SZ, v)
    return "Winlogon values restored."


IFEO = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"


@op("ifeo_clear")
def op_ifeo_clear(fx: Fixer, exes: list, label: str = "") -> dict:
    from .sweep import ACCESSIBILITY
    old = {}
    for x in exes or []:
        if x not in ACCESSIBILITY:
            continue
        v, _ = _reg_read(HKLM, IFEO + "\\" + x, "Debugger")
        if v is not None:
            old[x] = v
            _reg_delete(HKLM, IFEO + "\\" + x, "Debugger")
    if not old:
        return {"ok": True, "msg": "No hooks found - nothing to remove."}
    e = fx.journal.add("ifeo_clear", ", ".join(old), "Removed accessibility-tool debugger hooks (sticky-keys backdoor)",
                       {"op": "ifeo_restore", "values": old}, before=old)
    return fx.done(e, f"Removed the hook on {', '.join(old)}.")


def undo_ifeo(fx: Fixer, u: dict, e: dict) -> str:
    for x, v in (u.get("values") or {}).items():
        _reg_write(HKLM, IFEO + "\\" + x, "Debugger", winreg.REG_SZ, v)
    return "Hooks restored (you probably don't want that!)."


# ======================================================================= repairs & tuning
@op("smb1_off")
def op_smb1_off(fx: Fixer, label: str = "") -> dict:
    rc, out = ps("Disable-WindowsOptionalFeature -Online -FeatureName SMB1Protocol -NoRestart | Out-Null\n'ok'", timeout=600)
    if rc != 0:
        raise FixError(out[-200:])
    e = fx.journal.add("smb1_off", "SMBv1", "Removed SMBv1 (the WannaCry protocol)", {"op": "smb1_on"}, restart=True)
    return fx.done(e, "SMBv1 is being removed - restart Windows to finish.")


def undo_smb1(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = ps("Enable-WindowsOptionalFeature -Online -FeatureName SMB1Protocol -NoRestart | Out-Null\n'ok'", timeout=600)
    if rc != 0:
        raise FixError(out[-200:])
    return "SMBv1 restored - restart Windows to finish."


@op("perf_rebuild")
def op_perf_rebuild(fx: Fixer, label: str = "") -> dict:
    rc, out = run([os.path.join(SYSROOT, "System32", "lodctr.exe"), "/R"], timeout=300)
    if rc != 0:
        raise FixError("lodctr failed: " + out[-200:])
    run([os.path.join(SYSROOT, "System32", "wbem", "winmgmt.exe"), "/resyncperf"], timeout=300)
    e = fx.journal.add("perf_rebuild", "Performance counters", "Rebuilt Windows' performance counters", None,
                       note="A repair: rebuilds counters from Windows' own backup. Nothing to undo.")
    return fx.done(e, "Performance counters rebuilt from Windows' backup.")


MMA = r"""
$cur = Get-MMAgent
$was = [bool]$cur.($A.prop)
if ($A.on) { if ($A.feature -eq 'mc') { Enable-MMAgent -MemoryCompression } else { Enable-MMAgent -PageCombining } }
else { if ($A.feature -eq 'mc') { Disable-MMAgent -MemoryCompression } else { Disable-MMAgent -PageCombining } }
if ($was) { 'was-on' } else { 'was-off' }
"""


@op("mmagent")
def op_mmagent(fx: Fixer, feature: str, on: bool, label: str = "") -> dict:
    if feature not in ("mc", "pc"):
        raise FixError("Unknown memory feature.")
    prop = "MemoryCompression" if feature == "mc" else "PageCombining"
    rc, out = ps(MMA, {"feature": feature, "on": bool(on), "prop": prop})
    if rc != 0:
        raise FixError(out[-200:])
    was = out.strip().endswith("was-on")
    nice = "Memory compression" if feature == "mc" else "Page combining"
    e = fx.journal.add("mmagent", nice, f"{nice} {'on' if on else 'off'}", {"op": "mmagent_back", "feature": feature, "on": was},
                       before={"on": was}, after={"on": bool(on)}, restart=True)
    return fx.done(e, f"{nice} {'on' if on else 'off'} - takes effect after a restart.")


def undo_mmagent(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = ps(MMA, {"feature": u["feature"], "on": bool(u.get("on")), "prop": "MemoryCompression" if u["feature"] == "mc" else "PageCombining"})
    if rc != 0:
        raise FixError(out[-200:])
    return "Memory setting restored - restart to finish."


def _file_ok(path) -> str:
    p = os.path.normpath(str(path or ""))
    if not os.path.isfile(p):
        raise FixError("That file doesn't exist (any more).")
    return p


def _defender_on() -> bool:
    return any((p.info.get("name") or "").lower() == "msmpeng.exe" for p in psutil.process_iter(["name"]))


@op("scan_file", admin=False)
def op_scan_file(fx: Fixer, path: str, label: str = "") -> dict:
    """Scan one file with Microsoft Defender if it is the active antivirus; otherwise hand the file to the user's
    own antivirus via Explorer (right-click > Scan). Read-only either way."""
    p = _file_ok(path)
    mp = os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "Windows Defender", "MpCmdRun.exe")
    if _defender_on() and os.path.isfile(mp):
        rc, out = run([mp, "-Scan", "-ScanType", "3", "-File", p], timeout=600)
        if "found no threats" in out.lower() or rc == 0:
            return {"ok": True, "msg": f"Defender scanned {os.path.basename(p)}: no threats found."}
        if rc == 2 or "threat" in out.lower():
            fx.on_event("scan", "high", f"Defender found a threat in {p}")
            return {"ok": True, "msg": f"Defender FOUND A THREAT in {os.path.basename(p)} - it is handling it. Check Windows Security > Protection history."}
        return {"ok": False, "msg": f"Defender couldn't scan it: {out[-160:]}"}
    subprocess.Popen(["explorer.exe", "/select,", p])
    return {"ok": True, "msg": f"Your antivirus isn't Defender, so Explorer is showing {os.path.basename(p)} - right-click it > Scan with your antivirus."}


@op("vt_lookup", admin=False)
def op_vt_lookup(fx: Fixer, path: str, label: str = "") -> dict:
    """Open VirusTotal's report for this file by its SHA-256 fingerprint. The file itself never leaves the PC."""
    import hashlib
    p = _file_ok(path)
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    subprocess.Popen(["explorer.exe", f"https://www.virustotal.com/gui/file/{digest}"])  # explorer = your normal browser, never elevated
    return {"ok": True, "msg": f"Opened VirusTotal for {os.path.basename(p)} (SHA-256 {digest[:12]}...). Only the fingerprint was looked up."}


@op("open", admin=False)
def op_open(fx: Fixer, target: str, label: str = "") -> dict:
    cmd = OPEN.get(target)
    if not cmd:
        raise FixError("Unknown page.")
    subprocess.Popen(cmd, creationflags=0)
    return {"ok": True, "msg": "Opened."}


# ======================================================================= Fortress: no open doors except the whitelist
CORE_PORTS = {("U", 53), ("U", 67), ("U", 68), ("U", 546), ("U", 547)}  # IP addresses + WSL/Hyper-V DNS
RPC_EXES = {"lsass.exe", "wininit.exe", "services.exe", "spoolsv.exe"}
LOCKED_WHITELIST = [
    {"id": "vpn", "kind": "app", "label": "VPN apps (WireGuard, Tailscale, ZeroTier, OpenVPN and the rest) - hands-off, never blocked or changed", "lock": True},
    {"id": "vpnrange", "kind": "source", "label": "Your VPN's address range (100.64.0.0/10) - Fortress rules never apply to it", "lock": True},
    {"id": "core", "kind": "core", "label": "Core networking: DHCP (your IP address) and WSL/Hyper-V DNS", "lock": True},
]


class Fortress:
    def __init__(self, fx: Fixer, path: str) -> None:
        self.fx = fx
        self.path = path
        self.lock = threading.RLock()
        self.busy: set[str] = set()
        self.mtime = 0.0
        self.checked = 0.0
        self.s = self._load()

    def _load(self) -> dict:
        self.mtime = _mtime(self.path)
        s = {"on": False, "auto": True, "since": 0, "rules": {}, "whitelist": []}
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
            if isinstance(d, dict):
                s.update({k: d[k] for k in s if k in d})
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=1)
            os.replace(tmp, self.path)
            self.mtime = _mtime(self.path)

    def refresh(self, every: float = 2.0) -> None:
        """Pick up changes another copy of Full Sight saved (cheap: one stat, at most every `every` s)."""
        now = time.monotonic()
        if now - self.checked < every:
            return
        self.checked = now
        with self.lock:
            if _mtime(self.path) != self.mtime:
                self.s = self._load()

    def set_auto(self, on: bool) -> dict:
        with self.lock:
            self.refresh(0)
            self.s["auto"] = bool(on)
            self.save()
        return {"ok": True, "msg": "Fortress closes new doors automatically." if on else "Fortress will only report new doors (auto-block off)."}

    # ---------------------------------------------------------------- what a listening socket maps to
    @staticmethod
    def target(proto: str, port: int, name: str, exe: str | None, svcs: list[str]) -> tuple:
        lname = (name or "").lower()
        if kb.hands_off(lname, exe):
            return ("ho",)
        if (proto, port) in CORE_PORTS:
            return ("core",)
        if port >= 49152 and lname in RPC_EXES and exe:
            return ("program", exe)
        if port >= 49152 and lname == "svchost.exe" and svcs:
            return ("service", svcs[0])
        return ("port", proto, port)

    def rule_name(self, t: tuple) -> str | None:
        return fw_rule(t, "")["name"] if t[0] in ("port", "program", "service") else None

    def whitelisted(self, t: tuple, name: str) -> bool:
        lname = (name or "").lower()
        for w in self.s["whitelist"]:
            if w.get("kind") == "app" and w.get("app") == lname:
                return True
            if w.get("kind") == "port" and t[0] == "port" and w.get("proto") == t[1] and int(w.get("port", -1)) == t[2]:
                return True
        return False

    def state(self, proto: str, port: int, name: str, exe: str | None, svcs: list[str], exp: str) -> str:
        """ho = whitelisted forever, core, local = this PC only, eph = a client socket (not a door),
        wl = whitelisted, blk = blocked, open"""
        if exp == "local":
            return "local"
        if proto == "U" and port >= 49152:
            return "eph"
        t = self.target(proto, port, name, exe, svcs)
        if t[0] in ("ho", "core"):
            return t[0]
        if self.whitelisted(t, name):
            return "wl"
        rn = self.rule_name(t)
        return "blk" if rn in self.s["rules"] else "open"

    # ---------------------------------------------------------------- bookkeeping for rules made by single fixes
    def register(self, rule: str, target: tuple, label: str, source: str) -> None:
        with self.lock:
            self.refresh(0)
            self.s["rules"][rule] = {"target": list(target), "label": label, "source": source, "t": int(time.time())}
            self.save()

    def unregister(self, rule: str) -> None:
        with self.lock:
            self.refresh(0)
            self.s["rules"].pop(rule, None)
            self.save()

    # ---------------------------------------------------------------- switch
    def plan(self, exposures: list[dict]) -> list[tuple]:
        out, seen = [], set()
        for e in exposures:
            if e.get("exp") == "local" or (e["proto"] == "U" and e["port"] >= 49152):
                continue
            t = self.target(e["proto"], e["port"], e["name"], e.get("exe"), e.get("svcs") or [])
            if t[0] in ("ho", "core") or self.whitelisted(t, e["name"]):
                continue
            rn = self.rule_name(t)
            if rn in seen or rn in self.s["rules"]:
                continue
            seen.add(rn)
            out.append((t, e.get("label") or e["name"]))
        return out

    def turn_on(self, exposures: list[dict]) -> dict:
        if not self.fx.admin:
            return {"ok": False, "msg": NEED_ADMIN}
        with self.fx.lock:
            todo = self.plan(exposures)
            rules = [fw_rule(t, lbl, group="Full Sight Fortress") for t, lbl in todo]
            try:
                fw_create(rules)
            except FixError as e:
                return {"ok": False, "msg": str(e)}
            with self.lock:
                for (t, lbl), r in zip(todo, rules):
                    self.s["rules"][r["name"]] = {"target": list(t), "label": lbl, "source": "fortress", "t": int(time.time())}
                self.s["on"] = True
                self.s["since"] = int(time.time())
                self.save()
            self.fx.journal.add("fortress", "Fortress", f"Fortress ON - closed {len(rules)} open door(s)", None,
                                after={"rules": [r["name"] for r in rules]}, note="Switch Fortress off to remove its rules.")
            self.fx.on_event("fortress", "info", f"FORTRESS ON - {len(rules)} doors closed to your network and the internet (VPN range unaffected)")
        return {"ok": True, "msg": f"Fortress is ON: closed {len(rules)} door(s). New ports get blocked the moment they open, unless you allow them."}

    def turn_off(self) -> dict:
        if not self.fx.admin:
            return {"ok": False, "msg": NEED_ADMIN}
        with self.fx.lock:
            names = [n for n, r in self.s["rules"].items() if r.get("source") == "fortress"]
            try:
                fw_remove(names)
            except FixError as e:
                return {"ok": False, "msg": str(e)}
            with self.lock:
                for n in names:
                    self.s["rules"].pop(n, None)
                self.s["on"] = False
                self.save()
            self.fx.journal.add("fortress", "Fortress", f"Fortress OFF - removed {len(names)} rule(s)", None)
            self.fx.on_event("fortress", "low", f"Fortress OFF - {len(names)} block rules removed")
        return {"ok": True, "msg": f"Fortress is OFF ({len(names)} rules removed). Single fixes you applied stay in place."}

    def auto_block(self, exp: dict) -> None:
        """Fortress is on and a new door just opened: close it in the background (the tick must never wait)."""
        if not (self.s["on"] and self.s["auto"] and self.fx.admin):
            return
        todo = self.plan([exp])
        if not todo:
            return
        t, lbl = todo[0]
        rn = self.rule_name(t)
        if rn in self.busy:
            return
        self.busy.add(rn)

        def work():
            winapi.step_back()
            try:
                with self.fx.lock:
                    fw_create([fw_rule(t, lbl, group="Full Sight Fortress")])
                    with self.lock:
                        self.s["rules"][rn] = {"target": list(t), "label": lbl, "source": "fortress", "t": int(time.time())}
                        self.save()
                what = f"{'TCP' if t[1] == 'T' else 'UDP'} {t[2]}" if t[0] == "port" else os.path.basename(str(t[1]))
                self.fx.on_event("fortress", "low", f"Fortress blocked a new door: {what} ({lbl}). Allow it in PORTS if you trust it.")
            except Exception as e:
                self.fx.on_event("fortress", "low", f"Fortress couldn't block {lbl}: {e}")
            finally:
                self.busy.discard(rn)

        threading.Thread(target=work, daemon=True, name="fs-fortress").start()

    def sweep(self, exposures: list[dict]) -> None:
        """Fortress is on: close every door that opened while Full Sight wasn't watching (e.g. after a reboot),
        in ONE firewall call, in the background. Skipped while another Fortress job is running."""
        if not (self.s["on"] and self.s["auto"] and self.fx.admin) or self.busy:
            return
        todo = self.plan(exposures)
        if not todo:
            return
        names = [self.rule_name(t) for t, _ in todo]
        self.busy.update(names)

        def work():
            winapi.step_back()
            try:
                with self.fx.lock:
                    fw_create([fw_rule(t, lbl, group="Full Sight Fortress") for t, lbl in todo])
                    with self.lock:
                        for (t, lbl), rn in zip(todo, names):
                            self.s["rules"][rn] = {"target": list(t), "label": lbl, "source": "fortress", "t": int(time.time())}
                        self.save()
                what = ", ".join(lbl for _, lbl in todo[:4]) + (f" +{len(todo) - 4} more" if len(todo) > 4 else "")
                self.fx.on_event("fortress", "low", f"Fortress closed {len(todo)} door(s) that opened while it wasn't watching: {what}")
            except Exception as e:
                self.fx.on_event("fortress", "low", f"Fortress couldn't close {len(todo)} door(s): {e}")
            finally:
                self.busy.difference_update(names)

        threading.Thread(target=work, daemon=True, name="fs-fortress-sweep").start()

    # ---------------------------------------------------------------- whitelist
    def allow(self, kind: str, proto: str = "", port: int = 0, app: str = "", label: str = "") -> dict:
        if kind == "port":
            proto = "T" if str(proto).upper() in ("T", "TCP") else "U"
            port = int(port)
            entry = {"id": uuid.uuid4().hex[:8], "kind": "port", "proto": proto, "port": port, "label": label or f"Port {port}", "t": int(time.time())}
            target = ("port", proto, port)
        elif kind == "app":
            app = os.path.basename(str(app)).lower()
            if not app.endswith(".exe"):
                raise FixError("Bad app name.")
            entry = {"id": uuid.uuid4().hex[:8], "kind": "app", "app": app, "label": label or app, "t": int(time.time())}
            target = None
        else:
            raise FixError("Unknown whitelist kind.")
        removed = []
        with self.lock:
            self.refresh(0)
            self.s["whitelist"].append(entry)
            for rn, r in list(self.s["rules"].items()):
                rt = tuple(r.get("target") or ())
                hit = (target is not None and rt == target) or (kind == "app" and rt[:1] == ("program",) and os.path.basename(str(rt[1])).lower() == app)
                if hit and r.get("source") == "fortress":
                    removed.append(rn)
            self.save()
        if removed:
            if not self.fx.admin:
                return {"ok": True, "msg": "Whitelisted. Its Fortress rule is removed next time Full Sight runs as admin."}
            fw_remove(removed)
            with self.lock:
                for rn in removed:
                    self.s["rules"].pop(rn, None)
                self.save()
        self.fx.on_event("fortress", "info", f"Whitelisted {entry['label']}")
        return {"ok": True, "msg": f"Allowed: {entry['label']}." + (" Its block rule was removed." if removed else "")}

    def disallow(self, wid: str) -> dict:
        with self.lock:
            self.refresh(0)
            before = len(self.s["whitelist"])
            self.s["whitelist"] = [w for w in self.s["whitelist"] if w.get("id") != wid]
            gone = before != len(self.s["whitelist"])
            self.save()
        return {"ok": gone, "msg": "Removed from the whitelist - Fortress will close it the next time it opens." if gone else "Not found (locked entries can't be removed)."}

    def brief(self) -> dict:
        with self.lock:
            return {"on": self.s["on"], "auto": self.s["auto"], "n": len(self.s["rules"]), "wl": len(self.s["whitelist"])}

    def status(self) -> dict:
        with self.lock:
            rules = self.s["rules"]
            return {"on": self.s["on"], "auto": self.s["auto"], "since": self.s["since"],
                    "fortress_rules": sum(1 for r in rules.values() if r.get("source") == "fortress"),
                    "fix_rules": sum(1 for r in rules.values() if r.get("source") == "fix"),
                    "whitelist": LOCKED_WHITELIST + self.s["whitelist"],
                    "blocked": [{"rule": n, "label": r.get("label"), "target": r.get("target"), "source": r.get("source")} for n, r in rules.items()]}


# ======================================================================= catalogs: which fixes to offer where
# (protocol, port) -> (service, what it is, what you lose, risk)
PORT_SERVICE = {
    ("T", 445): ("LanmanServer", "File & printer sharing (SMB server)", "This PC stops sharing folders and printers with other devices.", "careful"),
    ("T", 139): ("LanmanServer", "File & printer sharing over NetBIOS", "This PC stops sharing folders and printers with other devices.", "careful"),
    ("T", 2869): ("upnphost", "UPnP Device Host", "Nothing for most people.", "safe"),
    ("U", 1900): ("SSDPSRV", "SSDP discovery", "Some 'cast to device' and media-server discovery stops.", "safe"),
    ("T", 5357): ("FDResPub", "Network discovery (this PC announcing itself)", "This PC stops appearing in other PCs' Network folder.", "safe"),
    ("U", 3702): ("FDResPub", "Network discovery (WS-Discovery)", "This PC stops appearing in other PCs' Network folder.", "safe"),
    ("T", 623): ("LMS", "Intel AMT local manageability", "Nothing - AMT needs a vPro chip.", "safe"),
    ("T", 664): ("LMS", "Intel AMT local manageability", "Nothing - AMT needs a vPro chip.", "safe"),
    ("T", 16992): ("LMS", "Intel AMT web console", "Nothing - AMT needs a vPro chip.", "safe"),
    ("T", 16993): ("LMS", "Intel AMT web console (TLS)", "Nothing - AMT needs a vPro chip.", "safe"),
    ("T", 22): ("sshd", "OpenSSH server", "Nobody can SSH into this PC.", "safe"),
    ("T", 3389): ("TermService", "Remote Desktop", "Remote Desktop into this PC stops.", "safe"),
    ("T", 5985): ("WinRM", "PowerShell remoting", "Remote PowerShell into this PC stops.", "safe"),
    ("T", 5986): ("WinRM", "PowerShell remoting (TLS)", "Remote PowerShell into this PC stops.", "safe"),
    ("U", 2177): ("QWAVE", "Quality Windows Audio Video Experience", "Nothing noticeable.", "safe"),
}
FIREWALL_ONLY = {
    ("T", 135): "Windows' RPC endpoint mapper is core plumbing - it can't be switched off, but it can be blocked.",
    ("T", 2179): "Hyper-V's VM console - WSL and Docker need the service, so block the port instead.",
    ("T", 5040): "Connected Devices Platform (phone link, nearby sharing) - block the port instead of breaking those.",
    ("U", 5050): "Connected Devices Platform - block the port instead.",
    ("U", 500): "IPsec key exchange - only VPNs built into Windows use it.",
    ("U", 4500): "IPsec NAT traversal - only VPNs built into Windows use it.",
}


def port_fixes(proto: str, port: int, name: str, exe: str | None, svcs: list[str], state: str) -> list[dict]:
    lname = (name or "").lower()
    if state in ("ho", "core", "local"):
        return []
    out: list[dict] = []
    ps_ = PORT_SERVICE.get((proto, port))
    if ps_ and (not svcs or ps_[0] in svcs or lname in ("system", "lms.exe", "sshd.exe")):
        svc, what, lose, risk = ps_
        out.append(fix("svc_start", f"Close at the source: switch off {what}", f"Stops the {svc} service and keeps it off. You lose: {lose}",
                       risk, name=svc, start="disabled"))
    if (proto, port) in (("U", 137), ("U", 138), ("T", 139)):
        out.append(fix("netbios_off", "Turn NetBIOS off on your network adapters", "Closes 137-139. Old-school Windows name sharing nobody needs any more. VPN adapters are left alone."))
    if (proto, port) == ("U", 5355):
        out.append(fix("reg_set", "Turn LLMNR off (name-spoofing risk)", "Stops this PC answering 'who is X?' shouts that attackers on Wi-Fi can fake.", key="llmnr", value=0, restart=True))
    if (proto, port) == ("U", 5353):
        out.append(fix("reg_set", "Turn mDNS off", "Stops .local name announcements. Some casting/printer discovery may stop.", "careful", key="mdns", value=0, restart=True))
    if state != "blk":
        t = Fortress.target(proto, port, name, exe, svcs)
        why = FIREWALL_ONLY.get((proto, port), "The app keeps working on this PC; other devices just can't reach it. Devices on your VPN still can.")
        if t[0] == "program":
            out.append(fix("fw_block", f"Block {name} from your network", why, kind="program", program=t[1], label=name))
        elif t[0] == "service":
            out.append(fix("fw_block", f"Block service {t[1]} from your network", why, kind="service", service=t[1], label=t[1]))
        else:
            out.append(fix("fw_block", f"Block {'TCP' if proto == 'T' else 'UDP'} {port} from your network", why, kind="port", proto=proto, port=port, label=name))
        out.append(fix("allow", f"Allow it (whitelist {name or 'this port'})", "Tells Fortress you trust it, so it never gets blocked.", "safe", False,
                       kind="port", proto=proto, port=port, label=f"{name} on {port}"))
    return out


def posture_fixes(check: dict, accounts: list | None = None, listeners: list | None = None) -> list[dict]:
    cid, st = check.get("id"), check.get("state")
    if st not in ("bad", "warn"):
        return []
    if cid == "firewall":
        return [fix("firewall_on", "Turn Windows Firewall on for every network")]
    if cid == "rdp":
        return [fix("reg_set", "Turn Remote Desktop off", "Nobody can RDP into this PC.", key="rdp_deny", value=1)]
    if cid == "smb1":
        return [fix("smb1_off", "Remove SMBv1", "The protocol WannaCry used. Nothing modern needs it.", restart=True)]
    if cid in ("remoteregistry", "tlntsvr"):
        svc = {"remoteregistry": "RemoteRegistry", "tlntsvr": "TlntSvr"}[cid]
        return [fix("svc_start", f"Disable {check.get('label')}", "", name=svc, start="disabled")]
    if cid == "winrm":
        return [fix("svc_start", "Stop PowerShell remoting (WinRM)", "", name="WinRM", start="disabled")]
    if cid == "sshd":
        return [fix("svc_start", "Stop the SSH server", "It stays installed; start it again any time.", name="sshd", start="manual")]
    if cid == "uac":
        if "DISABLED" in check.get("detail", ""):
            return [fix("reg_set", "Turn UAC back on", "Programs must ask before getting admin power.", key="uac_lua", value=1, restart=True)]
        return [fix("reg_set", "Make UAC prompt again", "", key="uac_prompt", value=5)]
    if cid == "autologon":
        return [fix("autologon_off", "Require a password at sign-in", "Also deletes any password stored in plain text.")]
    if cid == "winlogon":
        return [fix("winlogon_reset", "Reset sign-in to the Windows defaults", "Removes whatever was added to Shell/Userinit.")]
    if cid == "ifeo":
        from .sweep import ACCESSIBILITY
        return [fix("ifeo_clear", "Remove the backdoor hooks", "", exes=list(ACCESSIBILITY))]
    if cid == "guest":
        g = next((a["name"] for a in accounts or [] if a.get("guest")), "Guest")
        return [fix("guest_off", f"Disable the {g} account", "", name=g)]
    if cid == "proxy":
        return [fix("reg_set", "Turn the proxy off", "Only do this if you didn't set the proxy up yourself.", "careful", key="proxy", value=0)]
    if cid == "hosts":
        return [fix("open", "Open the hosts file to review it", "", undo=False, target="hosts")]
    if cid == "amt":
        return [fix("svc_start", "Switch off Intel LMS", "Closes the AMT ports. Your CPU can't run AMT anyway.", name="LMS", start="disabled")]
    if cid == "wu":
        return [fix("svc_start", "Set Windows Update back to Manual", "Security patches can install again.", name="wuauserv", start="manual")]
    if cid == "admins":
        return [fix("open", "Review the accounts on this PC", "", undo=False, target="accounts")]
    if cid == "defender":
        return [fix("open", "Open Windows Security", "", undo=False, target="security")]
    return []


# ======================================================================= undo dispatch
UNDO = {
    "svc_restore": undo_svc, "reg_import": undo_reg_import, "fw_remove": undo_fw_remove, "firewall_profiles_off": undo_firewall_off,
    "reg_restore": undo_reg_restore, "netbios_restore": undo_netbios, "net_category_restore": undo_net_category,
    "startup_restore": undo_startup, "task_toggle_back": undo_task_toggle, "task_restore": undo_task_restore,
    "unquarantine": undo_unquarantine, "guest_on": undo_guest, "winlogon_restore": undo_winlogon, "ifeo_restore": undo_ifeo,
    "smb1_on": undo_smb1, "mmagent_back": undo_mmagent,
}
UNDO_NO_ADMIN = {"startup_restore", "unquarantine"}  # user-owned targets; the undo itself refuses the rest without admin
