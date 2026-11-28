"""Full Sight - the Service Advisor: which Windows services this PC can live without, based on how YOU use it.

Gentle by default: a suggestion stops the service and sets it to Manual, so it no longer starts with Windows but
Windows can still start it if something genuinely needs it. Disabled is only offered for a service that came back
after you switched it off. Every change goes through the Fixer (backup + undo) and nothing runs without a click.
"""
from __future__ import annotations

import json
import os
import threading
import time
import winreg

from . import kb
from .fixer import NEVER_DISABLE, NEVER_STOP, fix
from .winapi import HKLM, reg_get

SVC_KEY = r"SYSTEM\CurrentControlSet\Services"
START = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}

# id -> (question, why we ask). None = not answered yet.
QUESTIONS = [
    ("phone", "Do you link a phone to this PC (Phone Link: texts, calls, photos)?"),
    ("printer", "Do you print or scan from this PC (including Print to PDF)?"),
    ("iot", "Smart TVs, casting or media-server devices you use FROM this PC?"),
    ("share", "Do other PCs open shared folders or printers ON this PC?"),
    ("xbox", "Do you use the Xbox app or Game Bar (party chat, captures, cloud saves)?"),
    ("location", "Should apps be able to use your location or offline maps?"),
    ("bluetooth", "Do you use Bluetooth devices (headset, controller, mouse) with this PC?"),
    ("search", "Do you use Start-menu search to find FILES (not just apps)?"),
    ("telemetry", "Happy for Windows to send Microsoft diagnostic data?"),
    ("vpn_builtin", "Do you use Windows' own built-in VPN (Settings > Network > VPN, not a VPN app)?"),
]

# service -> (group, question that keeps it, what it does, what you lose without it, risk)
CATALOG = {
    "CDPSvc": ("Phone Link & sharing", "phone", "Connected Devices Platform: Phone Link, nearby sharing and 'continue on PC'. Listens on TCP 5040 and UDP 5050.", "Phone Link and nearby sharing.", "safe"),
    "PhoneSvc": ("Phone Link & sharing", "phone", "Telephony state for Phone Link calls.", "Phone Link calls.", "safe"),
    "SEMgrSvc": ("Phone Link & sharing", "phone", "Payments and NFC manager. Desktop PCs have no NFC chip.", "Tap-to-pay on NFC hardware.", "safe"),
    "Spooler": ("Printing", "printer", "Print Spooler: queues print jobs. It had some of Windows' worst security holes (PrintNightmare).", "All printing, including 'Microsoft Print to PDF'.", "safe"),
    "PrintNotify": ("Printing", "printer", "Printer extensions and notifications.", "Printer pop-ups.", "safe"),
    "Fax": ("Printing", "printer", "Windows Fax.", "Faxing.", "safe"),
    "SSDPSRV": ("Device discovery", "iot", "SSDP Discovery: finds UPnP devices like smart TVs and media servers. Listens on UDP 1900.", "Finding UPnP devices (smart TVs, media servers).", "safe"),
    "upnphost": ("Device discovery", "iot", "UPnP Device Host: lets this PC act as a UPnP device (TCP 2869).", "Nothing for most people.", "safe"),
    "fdPHost": ("Device discovery", "iot", "Function Discovery Provider Host: finds devices on your network for Explorer's Network folder.", "Device discovery in Explorer's Network folder.", "safe"),
    "NcdAutoSetup": ("Device discovery", "iot", "Auto-installs network printers and TVs it finds on your network.", "Automatic setup of network devices.", "safe"),
    "AJRouter": ("Device discovery", "iot", "AllJoyn Router: an old smart-home device protocol.", "AllJoyn smart-home devices.", "safe"),
    "WMPNetworkSvc": ("Device discovery", "iot", "Windows Media Player network sharing.", "Streaming your media library to TVs.", "safe"),
    "QWAVE": ("Device discovery", "iot", "Quality Windows Audio Video Experience: tunes AV streaming on home networks (UDP 2177).", "Nothing noticeable.", "safe"),
    "FDResPub": ("File sharing", "share", "Announces this PC on your network (WS-Discovery 3702, TCP 5357) so other PCs see it.", "This PC stops appearing in other PCs' Network folder.", "safe"),
    "LanmanServer": ("File sharing", "share", "The Server service: shares this PC's folders and printers (SMB, TCP 445 and 139).", "Other PCs can't open shared folders on this PC. Docker Desktop's old file sharing used it.", "careful"),
    "XblAuthManager": ("Xbox", "xbox", "Xbox Live sign-in.", "Xbox app sign-in and some Game Pass games.", "safe"),
    "XblGameSave": ("Xbox", "xbox", "Xbox cloud saves.", "Cloud saves for Xbox games.", "safe"),
    "XboxNetApiSvc": ("Xbox", "xbox", "Xbox Live networking.", "Xbox Live multiplayer.", "safe"),
    "XboxGipSvc": ("Xbox", "xbox", "Xbox accessory management (controller updates).", "Xbox controller firmware updates.", "safe"),
    "lfsvc": ("Location", "location", "Geolocation: tells apps where you are.", "Apps can't get your location.", "safe"),
    "MapsBroker": ("Location", "location", "Downloaded Maps Manager.", "Offline map updates.", "safe"),
    "bthserv": ("Bluetooth", "bluetooth", "Bluetooth Support Service.", "All Bluetooth devices.", "careful"),
    "BTAGService": ("Bluetooth", "bluetooth", "Bluetooth audio gateway (headset calls).", "Bluetooth headset microphones.", "safe"),
    "WSearch": ("Search", "search", "Windows Search indexer: keeps a file index for instant search. Burns CPU and disk on an old PC.", "Start-menu FILE search gets slower (it still works).", "safe"),
    "DiagTrack": ("Diagnostics", "telemetry", "Connected User Experiences and Telemetry: sends diagnostic data to Microsoft. Uses CPU and network.", "Microsoft gets less diagnostic data. Windows keeps working.", "safe"),
    "dmwappushservice": ("Diagnostics", "telemetry", "Routes push messages for device management and telemetry.", "Nothing on a home PC.", "safe"),
    "IKEEXT": ("Built-in VPN", "vpn_builtin", "IKE and AuthIP IPsec keying for Windows' own VPNs (UDP 500/4500). VPN apps like WireGuard or OpenVPN don't use it.", "Windows' built-in IPsec VPN connections.", "safe"),
    "PcaSvc": ("Optional", None, "Program Compatibility Assistant: watches old programs for compatibility problems and spends CPU every time a program starts.", "Compatibility pop-ups for old programs.", "safe"),
    "TrkWks": ("Optional", None, "Distributed Link Tracking: repairs shortcuts to files that moved between NTFS drives on a network.", "Shortcut repair across network drives.", "safe"),
    "RetailDemo": ("Optional", None, "Retail Demo: only for PCs on display in a shop.", "Nothing.", "safe"),
    "wisvc": ("Optional", None, "Windows Insider service.", "Insider preview builds.", "safe"),
    "WpcMonSvc": ("Optional", None, "Parental Controls.", "Family Safety limits.", "safe"),
    "icssvc": ("Optional", None, "Mobile Hotspot: shares this PC's internet over Wi-Fi.", "The mobile hotspot.", "safe"),
    "WerSvc": ("Optional", None, "Windows Error Reporting: collects crash reports for Microsoft.", "Crash reports to Microsoft (crash dumps still land on disk).", "safe"),
}
KEEP = {
    "SharedAccess": "WSL, Hyper-V and Docker use it to give virtual machines a network.",
    "iphlpsvc": "IPv6 helper - some VPN apps rely on it.",
    "hns": "Host Network Service - WSL and Docker networking.",
    "nvagent": "Network Virtualization - Hyper-V and WSL networking.",
    "HvHost": "Hyper-V host - WSL 2 and Docker run on it.",
    "vmms": "Hyper-V Virtual Machine Management.",
    "TabletInputService": "Touch keyboard - also the emoji panel (Win + .) and text input in some apps.",
}


class Advisor:
    def __init__(self, data_dir: str) -> None:
        self.path = os.path.join(data_dir, "profile.json")
        self.lock = threading.Lock()
        self.profile = self._load()
        self.deps: dict[str, list] = {}
        self.deps_t = 0.0

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
            return {k: d.get(k) for k, _ in QUESTIONS} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def answer(self, key: str, value) -> dict:
        if key not in dict(QUESTIONS):
            return {"ok": False, "msg": "Unknown question."}
        with self.lock:
            self.profile[key] = None if value is None else bool(value)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.profile, f, indent=1)
            os.replace(tmp, self.path)
        return {"ok": True, "msg": "Saved - the suggestions below are updated."}

    def _dependents(self) -> dict[str, list]:
        """Reverse DependOnService: which services stop working if this one is off. Cached for 10 minutes."""
        if time.time() - self.deps_t < 600:
            return self.deps
        out: dict[str, list] = {}
        try:
            with winreg.OpenKey(HKLM, SVC_KEY) as root:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, name) as k:
                            deps = winreg.QueryValueEx(k, "DependOnService")[0]
                    except OSError:
                        continue
                    for d in deps or ():
                        out.setdefault(d.lower(), []).append(name)
        except OSError:
            pass
        self.deps, self.deps_t = out, time.time()
        return out

    def report(self, svc_by_name: dict, rows: dict, listen: list, journal) -> dict:
        deps = self._dependents()
        prof = dict(self.profile)
        items = []
        for name, (group, need, what, lose, risk) in CATALOG.items():
            s = svc_by_name.get(name.lower())
            if s is None:
                continue  # not installed on this PC
            key = rf"{SVC_KEY}\{name}"
            start = START.get(reg_get(HKLM, key, "Start", 3), "manual")
            if start == "auto" and reg_get(HKLM, key, "DelayedAutostart") == 1:
                start = "delayed"
            trig = _has_subkey(key + r"\TriggerInfo")
            state = {1: "stopped", 4: "running"}.get(s["state"], "busy")
            pid = s.get("pid") or 0
            row = rows.get(pid)
            sharing = sum(1 for x in svc_by_name.values() if x.get("pid") == pid and x["state"] == 4) if pid else 0
            ports = sorted({(l[1], l[3], l[4]) for l in listen if pid and l[0] == pid}, key=lambda p: p[1])
            mine = journal.applied("svc_start", name)
            off = state != "running" and start in ("manual", "disabled")
            ans = prof.get(need) if need else None
            if off:
                verdict = "done"
            elif mine and state == "running" and time.time() - mine.get("t", 0) > 120:
                verdict = "back"                 # you switched it off and something started it again
            elif need and ans is True:
                verdict = "keep"
            elif need and ans is None:
                verdict = "ask"
            else:
                verdict = "off" if need else "optional"
            fixes = []
            if verdict in ("off", "optional") and name.lower() not in NEVER_STOP:
                fixes.append(fix("svc_start", "Switch off gently (stop + Manual)",
                                 f"Stops {s['display']} now and stops it starting with Windows. If something really needs it, Windows can still "
                                 f"start it. You lose: {lose}", risk, name=name, start="manual", label=f"Switched off {s['display']}"))
            elif verdict == "back" and name.lower() not in NEVER_DISABLE:
                fixes.append(fix("svc_start", "It came back - disable it",
                                 f"You switched it to Manual, but something started it again{' (Windows can wake it on demand)' if trig else ''}. "
                                 f"Disabled means nothing can start it. You lose: {lose}", risk, name=name, start="disabled",
                                 label=f"Disabled {s['display']} (it kept coming back)"))
            items.append({"name": name, "display": s["display"], "group": group, "need": need, "what": what, "lose": lose, "risk": risk,
                          "state": state, "start": start, "trigger": trig, "pid": pid, "ram": row[0][9] if row else 0, "shared": max(0, sharing - 1),
                          "ports": [[p, n, e] for p, n, e in ports], "dependents": deps.get(name.lower(), [])[:12],
                          "verdict": verdict, "fixes": fixes, "changed": mine["id"] if mine else None})
        keep = [{"name": n, "display": (svc_by_name.get(n.lower()) or {}).get("display", n), "why": w,
                 "state": {1: "stopped", 4: "running"}.get((svc_by_name.get(n.lower()) or {}).get("state"), "absent")}
                for n, w in KEEP.items() if n.lower() in svc_by_name]
        keep += [{"name": s.get("name", n), "display": s.get("display", n), "why": "A VPN app - Full Sight never touches VPN apps.",
                  "state": {1: "stopped", 4: "running"}.get(s.get("state"), "absent")}
                 for n, s in svc_by_name.items() if kb.vpn_app(n) or kb.vpn_app(s.get("display"))]
        running = sum(1 for s in svc_by_name.values() if s["state"] == 4)
        return {"questions": [{"id": k, "q": q, "a": prof.get(k)} for k, q in QUESTIONS], "items": items, "keep": keep,
                "running": running, "total": len(svc_by_name)}


def _has_subkey(path: str) -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(HKLM, path))
        return True
    except OSError:
        return False
