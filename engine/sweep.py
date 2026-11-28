"""Full Sight - slow sweeps (seconds to minutes apart).

Security posture, SSH inventory, persistence (what starts with Windows),
scheduled tasks, accounts, disks and network adapters. A second-hand PC is
exactly where leftovers hide, so this digs into the usual hiding places.
Everything here only READS.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import os
import re
import socket
import subprocess

import psutil

from . import winapi
from .winapi import HKCU, HKLM, reg_get, reg_has_value, reg_subkeys, reg_values

SYSROOT = os.environ.get("SystemRoot", r"C:\Windows")
PROGRAMDATA = os.environ.get("ProgramData", r"C:\ProgramData")
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL = 0x00004000
START_TYPES = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}

# --------------------------------------------------------------------------- services that matter
# (service, label, group, what it does, advice)
WATCH = [
    ("sshd", "OpenSSH Server", "remote", "Lets other machines SSH into this PC.", "Only run it if you SSH in from elsewhere."),
    ("ssh-agent", "OpenSSH Agent", "remote", "Holds your unlocked SSH keys in memory.", "Fine either way; only needed if you use SSH keys."),
    ("TermService", "Remote Desktop", "remote", "Accepts Remote Desktop (RDP) sessions.", "Keep it off unless you actually use RDP."),
    ("WinRM", "Windows Remote Management", "remote", "PowerShell remoting.", "Should be stopped on a home PC."),
    ("RemoteRegistry", "Remote Registry", "remote", "Lets other PCs edit this registry over the network.", "Should be disabled."),
    ("LanmanServer", "File & printer sharing", "remote", "Shares folders/printers to your network (SMB).", "Disable it if you never share folders."),
    ("TlntSvr", "Telnet Server", "remote", "Unencrypted remote login.", "Should not exist."),
    ("SSDPSRV", "SSDP Discovery", "remote", "Finds UPnP devices on your network.", "Harmless at home."),
    ("upnphost", "UPnP Device Host", "remote", "Lets this PC act as a UPnP device.", "Can be disabled."),
    ("Spooler", "Print Spooler", "remote", "Printing. Had serious bugs (PrintNightmare).", "Disable it if you have no printer."),
    ("SysMain", "SysMain (Superfetch)", "perf", "Preloads your favourite apps into RAM.", "On an old PC with a hard drive it can cause 100% disk - try disabling it. On an SSD it's fine."),
    ("WSearch", "Windows Search", "perf", "Indexes files for fast search.", "If indexing eats your CPU, set it to Manual or index fewer folders."),
    ("DiagTrack", "Telemetry (Connected User Experiences)", "perf", "Sends diagnostic & usage data to Microsoft.", "Safe to disable for privacy and a little CPU."),
    ("wuauserv", "Windows Update", "perf", "Downloads and installs updates.", "Keep it on - you can pause updates while gaming."),
    ("BITS", "Background Transfer (BITS)", "perf", "Background downloads for updates & apps.", "Leave it alone."),
    ("DoSvc", "Delivery Optimization", "perf", "Shares Windows updates peer-to-peer (may upload to strangers).", "Settings > Update > Delivery Optimization: turn off downloads from other PCs."),
    ("WinDefend", "Microsoft Defender Antivirus", "sec", "Real-time antivirus.", "Keep it on."),
    ("mpssvc", "Windows Defender Firewall", "sec", "The firewall.", "Keep it on."),
    ("wscsvc", "Security Center", "sec", "Monitors your security health.", "Keep it on."),
    ("TeamViewer", "TeamViewer", "remote", "TeamViewer remote access service.", "Uninstall it if you don't use it."),
    ("AnyDesk", "AnyDesk", "remote", "AnyDesk remote access service.", "Uninstall it if you don't use it."),
]


def svc_start_type(name: str) -> str | None:
    base = "SYSTEM\\CurrentControlSet\\Services\\" + name
    st = reg_get(HKLM, base, "Start")
    if st is None:
        return None
    t = START_TYPES.get(st, str(st))
    if st == 2 and reg_get(HKLM, base, "DelayedAutostart") == 1:
        t = "auto (delayed)"
    return t


def watched_services(svc_by_name: dict) -> list[dict]:
    out = []
    for name, label, group, what, tip in WATCH:
        s = svc_by_name.get(name.lower())
        start = svc_start_type(name)
        if s is None and start is None:
            out.append({"name": name, "label": label, "group": group, "what": what, "tip": tip, "state": "absent", "start": None, "pid": 0})
            continue
        state = winapi.SERVICE_STATES.get(s["state"], "?") if s else "stopped"
        out.append({"name": name, "label": label, "group": group, "what": what, "tip": tip, "state": state,
                    "start": start, "pid": s["pid"] if s else 0})
    return out


# --------------------------------------------------------------------------- one service, in detail
ACCOUNTS = {"localsystem": "SYSTEM", "nt authority\\system": "SYSTEM", "nt authority\\localservice": "LocalService",
            "nt authority\\local service": "LocalService", "nt authority\\networkservice": "NetworkService",
            "nt authority\\network service": "NetworkService"}
_USER_SVC = re.compile(r"^(.+)_[0-9a-f]{4,8}$", re.I)


def first_sentence(s: str | None, limit: int = 220) -> str:
    if not s:
        return ""
    s = " ".join(str(s).split())
    m = re.search(r"(?<=[a-z0-9)\]])\.\s", s)
    if m and m.end() <= limit:
        return s[:m.start() + 1]
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def service_detail(name: str, display: str = "") -> dict:
    """What the registry says about one service - all readable without admin. Per-user services
    (CDPUserSvc_880b7 and friends) are copies of a template; their facts come from the template."""
    base = "SYSTEM\\CurrentControlSet\\Services\\"
    key = base + name
    tmpl = None
    m = _USER_SVC.match(name)
    if m and reg_get(HKLM, base + m.group(1), "Start") is not None:
        tmpl = m.group(1)
    tkey = base + tmpl if tmpl else key

    def get(value, sub=""):
        v = reg_get(HKLM, key + sub, value)
        return v if v is not None or not tmpl else reg_get(HKLM, tkey + sub, value)

    img = get("ImagePath")
    img = img if isinstance(img, str) else ""
    grp = re.search(r"\s-k\s+(\S+)", img, re.I)
    raw = get("ObjectName")
    acct = "you" if tmpl else ACCOUNTS.get(str(raw).lower(), str(raw)) if raw else "SYSTEM"
    dll = get("ServiceDll", "\\Parameters") or get("ServiceDll")
    dll = os.path.expandvars(dll) if isinstance(dll, str) else None
    disp = display or name
    if tmpl or disp == name or disp.startswith("@"):
        resolved = winapi.load_indirect(reg_get(HKLM, tkey, "DisplayName"))
        if resolved:
            disp = resolved + (" (for you)" if tmpl else "")
    st = get("Start")
    start = START_TYPES.get(st, "?") if isinstance(st, int) else "?"
    if st == 2 and get("DelayedAutostart") == 1:
        start = "auto (delayed)"
    elif st == 3 and reg_subkeys(HKLM, tkey + "\\TriggerInfo"):
        start = "manual (trigger)"
    deps = get("DependOnService")
    return {"display": disp, "acct": acct, "grp": grp.group(1) if grp else None, "dll": dll,
            "exe": exe_from_cmd(img) if img else "", "desc": first_sentence(winapi.load_indirect(get("Description"))),
            "start": start, "deps": list(deps) if isinstance(deps, list) else [], "tmpl": tmpl}


# --------------------------------------------------------------------------- helpers
def exe_from_cmd(cmd: str) -> str:
    c = os.path.expandvars((cmd or "").strip())
    if c.lower().startswith("\\systemroot\\"):
        c = SYSROOT + c[11:]
    if c.startswith("\\??\\"):
        c = c[4:]
    if c.startswith('"'):
        return c[1:].split('"', 1)[0]
    m = re.match(r"(.+?\.(exe|bat|cmd|com|vbs|vbe|js|jse|ps1|lnk|scr|msi|dll))(\s|$|,|\")", c, re.I)
    return (m.group(1) if m else c.split(" ")[0]).strip('"')


SUSPICIOUS_PARTS = ("\\temp\\", "\\$recycle.bin\\", "\\users\\public\\", "\\appdata\\local\\temp\\")


def path_flags(path: str, cmd: str = "") -> list[str]:
    low = (path or "").lower()
    c = (cmd or "").lower()
    flags = []
    if any(p in low for p in SUSPICIOUS_PARTS):
        flags.append("odd-folder")
    if path and ("\\" in path or ":" in path) and not os.path.exists(path) and not low.endswith(".lnk"):
        flags.append("missing")
    if "-enc" in c or "-encodedcommand" in c or "frombase64string" in c:
        flags.append("encoded")
    if "-w hidden" in c or "-windowstyle hidden" in c or "-window hidden" in c:
        flags.append("hidden")
    if any(x in c for x in ("mshta", "wscript", "cscript", "regsvr32 /s /n /u /i:", "rundll32 javascript")):
        flags.append("script-launcher")
    return flags


_vi_cache: dict[str, dict] = {}


def publisher(path: str) -> str:
    if not path or not path.lower().endswith((".exe", ".dll", ".scr", ".com")):
        return ""
    vi = _vi_cache.get(path)
    if vi is None:
        vi = _vi_cache[path] = winapi.file_version_info(path) if os.path.exists(path) else {}
    return vi.get("CompanyName", "")


# --------------------------------------------------------------------------- posture
IFEO = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
ACCESSIBILITY = ("sethc.exe", "utilman.exe", "osk.exe", "narrator.exe", "magnify.exe", "displayswitch.exe", "atbroker.exe")


def firewall_state() -> dict:
    base = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
    pol = r"SOFTWARE\Policies\Microsoft\WindowsFirewall"
    out = {}
    for prof, key in (("Domain", "DomainProfile"), ("Private", "StandardProfile"), ("Public", "PublicProfile")):
        gp = reg_get(HKLM, pol + "\\" + key, "EnableFirewall")
        v = gp if gp is not None else reg_get(HKLM, base + "\\" + key, "EnableFirewall")
        out[prof] = None if v is None else bool(v)
    return out


def hosts_entries() -> list[str]:
    path = os.path.join(SYSROOT, "System32", "drivers", "etc", "hosts")
    out = []
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                s = line.split("#", 1)[0].strip().lstrip("﻿")
                if s:
                    out.append(s[:200])
    except OSError:
        pass
    return out[:200]


def proxy_settings() -> dict:
    p = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    return {"enabled": bool(reg_get(HKCU, p, "ProxyEnable", 0)), "server": reg_get(HKCU, p, "ProxyServer", "") or "",
            "pac": reg_get(HKCU, p, "AutoConfigURL", "") or ""}


def dns_servers() -> list[str]:
    out: list[str] = []
    for base in (r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces",
                 r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters\Interfaces"):
        for g in reg_subkeys(HKLM, base):
            k = base + "\\" + g
            v4 = reg_get(HKLM, k, "DhcpIPAddress") or ""
            st = reg_get(HKLM, k, "IPAddress") or ""
            if "Tcpip6" not in base:
                st0 = st[0] if isinstance(st, list) and st else st
                if (not v4 or v4 == "0.0.0.0") and (not st0 or st0 == "0.0.0.0"):
                    continue
            for name in ("NameServer", "DhcpNameServer"):
                val = reg_get(HKLM, k, name, "") or ""
                for ip in re.split(r"[ ,]+", str(val).strip()):
                    if ip and ip not in out:
                        out.append(ip)
    return out[:12]


def posture(svc_by_name: dict, proc_names: set, listeners: list, accounts: list) -> list[dict]:
    """A checklist. state: good | warn | bad | info."""
    checks = []

    def add(cid, label, state, detail, fix=""):
        checks.append({"id": cid, "label": label, "state": state, "detail": detail, "fix": fix})

    fw = firewall_state()
    off = [p for p, v in fw.items() if v is False]
    if off:
        add("firewall", "Windows Firewall", "bad", f"OFF for: {', '.join(off)} network(s).", "Windows Security > Firewall & network protection > turn it on for every network type.")
    else:
        add("firewall", "Windows Firewall", "good", "On for Domain, Private and Public networks.")

    def running(n):
        s = svc_by_name.get(n.lower())
        return bool(s and s["state"] == 4)

    av3 = [n for n in ("bdservicehost.exe", "vsserv.exe", "bdagent.exe", "avp.exe", "avastsvc.exe", "avgsvc.exe", "ekrn.exe",
                       "mcshield.exe", "nortonsecurity.exe", "mbamservice.exe") if n in proc_names]
    rt_off = reg_get(HKLM, r"SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection", "DisableRealtimeMonitoring") == 1
    if "msmpeng.exe" in proc_names or running("WinDefend"):
        add("defender", "Antivirus", "bad" if rt_off else "good",
            "Microsoft Defender is running" + (" BUT a policy disables real-time protection." if rt_off else " with real-time protection."),
            "Remove the DisableRealtimeMonitoring policy (gpedit / registry)." if rt_off else "")
    elif av3:
        add("defender", "Antivirus", "good", f"Third-party antivirus running: {', '.join(av3)}.")
    else:
        add("defender", "Antivirus", "bad", "No running antivirus engine found.", "Turn on Microsoft Defender in Windows Security.")

    deny = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections", 1)
    nla = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp", "UserAuthentication", 1)
    if deny == 0:
        add("rdp", "Remote Desktop", "warn", "RDP is ENABLED" + ("" if nla else " and Network Level Authentication is OFF") + " - anyone who can reach port 3389 can try to log in.",
            "Settings > System > Remote Desktop > Off (unless you use it).")
    else:
        add("rdp", "Remote Desktop", "good", "RDP is turned off.")

    smb1 = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters", "SMB1")
    mrx = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Services\mrxsmb10", "Start")
    if smb1 == 1 or (mrx is not None and mrx != 4):
        add("smb1", "SMBv1 (WannaCry protocol)", "bad", "SMBv1 appears to be enabled.", "Control Panel > Programs > Turn Windows features off > untick 'SMB 1.0/CIFS'.")
    else:
        add("smb1", "SMBv1 (WannaCry protocol)", "good", "SMBv1 is disabled.")

    for svc, label, fix in (("RemoteRegistry", "Remote Registry", "services.msc > Remote Registry > Disabled."),
                            ("WinRM", "PowerShell remoting (WinRM)", "Run 'Disable-PSRemoting -Force' as admin, or stop the WinRM service."),
                            ("TlntSvr", "Telnet server", "Remove the Telnet Server feature.")):
        if running(svc):
            add(svc.lower(), label, "warn", f"{label} is RUNNING.", fix)
        else:
            add(svc.lower(), label, "good", f"{label} is not running.")

    sshd = svc_by_name.get("sshd")
    if sshd is None:
        add("sshd", "SSH server", "good", "No OpenSSH server installed - nobody can SSH in.")
    elif sshd["state"] == 4:
        add("sshd", "SSH server", "warn", "OpenSSH Server is RUNNING - this PC accepts SSH logins.", "Stop it in services.msc if you don't SSH into this PC.")
    else:
        add("sshd", "SSH server", "info", "OpenSSH Server is installed but stopped.")

    lua = reg_get(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "EnableLUA", 1)
    cpba = reg_get(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "ConsentPromptBehaviorAdmin", 5)
    if lua == 0:
        add("uac", "User Account Control", "bad", "UAC is DISABLED - every program runs with full admin power.", "Set EnableLUA=1 and reboot, or Control Panel > User Accounts > UAC settings.")
    elif cpba == 0:
        add("uac", "User Account Control", "warn", "UAC never prompts admins - apps can elevate silently.", "Control Panel > UAC settings > move the slider up.")
    else:
        add("uac", "User Account Control", "good", "UAC is on and prompts before admin changes.")

    wl = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
    if str(reg_get(HKLM, wl, "AutoAdminLogon", "0")) == "1":
        pw = reg_has_value(HKLM, wl, "DefaultPassword")
        add("autologon", "Automatic sign-in", "bad" if pw else "warn",
            "Windows signs in automatically" + (" and a PASSWORD is stored in plain text in the registry." if pw else "."),
            "netplwiz > tick 'Users must enter a user name and password'.")
    else:
        add("autologon", "Automatic sign-in", "good", "Off - a password is needed to sign in.")

    shell = str(reg_get(HKLM, wl, "Shell", "explorer.exe") or "").strip().lower()
    uinit = str(reg_get(HKLM, wl, "Userinit", "") or "").strip().lower().rstrip(",")
    shell_ok = shell in ("explorer.exe", "")
    uinit_ok = uinit in ("", "userinit.exe") or uinit.endswith("\\system32\\userinit.exe")
    if shell_ok and uinit_ok:
        add("winlogon", "Sign-in hijack check", "good", "Winlogon Shell & Userinit are stock.")
    else:
        add("winlogon", "Sign-in hijack check", "bad", f"Winlogon starts something extra: Shell='{shell}', Userinit='{uinit}'. Classic malware persistence.",
            "Reset them to 'explorer.exe' and 'C:\\Windows\\system32\\userinit.exe,'.")

    hijacked = [n for n in ACCESSIBILITY if reg_has_value(HKLM, IFEO + "\\" + n, "Debugger")]
    if hijacked:
        add("ifeo", "Sticky-keys backdoor check", "bad", f"Debugger hijack on: {', '.join(hijacked)} - lets anyone open an admin prompt at the login screen.",
            "Delete the 'Debugger' value under Image File Execution Options for those files.")
    else:
        add("ifeo", "Sticky-keys backdoor check", "good", "No accessibility-tool hijacks (sethc, utilman, osk...).")

    enabled_admins = [a["name"] for a in accounts if a.get("admin") and not a.get("disabled")]
    guest_on = any(a.get("guest") and not a.get("disabled") for a in accounts)
    if guest_on:
        add("guest", "Guest account", "warn", "The Guest account is ENABLED.", "Run 'net user Guest /active:no' as admin.")
    else:
        add("guest", "Guest account", "good", "Guest account is disabled.")
    if len(enabled_admins) > 1:
        add("admins", "Admin accounts", "warn", f"{len(enabled_admins)} enabled admin accounts: {', '.join(enabled_admins)}. On a second-hand PC, make sure you know every one.",
            "Remove or disable accounts you don't recognise (Settings > Accounts > Family & other users).")
    elif enabled_admins:
        add("admins", "Admin accounts", "good", f"One enabled admin account: {enabled_admins[0]}.")

    nopw = [a["name"] for a in accounts if a.get("no_pw_needed") and not a.get("disabled")]
    if nopw:
        add("nopw", "'Password not required' flag", "info",
            f"Set on: {', '.join(nopw)}. Windows often sets this for Microsoft-account and PIN sign-ins, so it's usually harmless - just make sure the account really has a password or PIN.",
            "Settings > Accounts > Sign-in options.")

    hosts = hosts_entries()
    if hosts:
        add("hosts", "Hosts file", "warn" if len(hosts) > 2 else "info",
            f"{len(hosts)} custom entr{'y' if len(hosts) == 1 else 'ies'} redirect domain names (first: {hosts[0]}).",
            "Open C:\\Windows\\System32\\drivers\\etc\\hosts and remove lines you didn't add.")
    else:
        add("hosts", "Hosts file", "good", "No domain redirects in the hosts file.")

    px = proxy_settings()
    if px["enabled"] or px["pac"]:
        add("proxy", "Web proxy", "warn", f"Traffic is routed through a proxy: {px['server'] or px['pac']}.", "Settings > Network > Proxy - turn it off if you didn't set it.")
    else:
        add("proxy", "Web proxy", "good", "No proxy configured.")

    dns = dns_servers()
    add("dns", "DNS servers", "info", "Your PC asks these servers to look up names: " + (", ".join(dns) if dns else "(automatic)") + ".")

    sb = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled")
    add("secureboot", "Secure Boot", "good" if sb == 1 else "info",
        "Secure Boot is on." if sb == 1 else "Secure Boot is off or unsupported (common on 2015-era boards in legacy/CSM mode).")

    ports = {(l[1], l[3]) for l in listeners if l[4] != "local"}
    if ("T", 16992) in ports or ("T", 16993) in ports:
        add("amt", "Intel AMT remote management", "warn", "Intel AMT ports 16992/16993 are listening.", "Disable AMT in the BIOS/MEBx if you don't manage this PC remotely.")

    wu = svc_start_type("wuauserv")
    if wu == "disabled":
        add("wu", "Windows Update", "warn", "The Windows Update service is DISABLED - no security patches.", "services.msc > Windows Update > Manual.")
    return checks


# --------------------------------------------------------------------------- persistence
_APPROVED = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
RUN_KEYS = [
    (HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "Registry Run (all users)", (HKLM, _APPROVED + r"\Run")),
    (HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce", "Registry RunOnce (all users)", None),
    (HKLM, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Registry Run 32-bit (all users)", (HKLM, _APPROVED + r"\Run32")),
    (HKLM, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce", "Registry RunOnce 32-bit", None),
    (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "Registry Run (you)", (HKCU, _APPROVED + r"\Run")),
    (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce", "Registry RunOnce (you)", None),
]


def _approved(spec) -> dict:
    if not spec:
        return {}
    m = {}
    for name, data, _typ in reg_values(*spec):
        if isinstance(data, (bytes, bytearray)) and data:
            m[name] = (data[0] & 1) == 0  # 02/06 enabled, 03/07 disabled
    return m


def autoruns() -> list[dict]:
    items = []
    for root, path, label, appr in RUN_KEYS:
        ok = _approved(appr)
        for name, data, _typ in reg_values(root, path):
            if not isinstance(data, str) or not data.strip():
                continue
            exe = exe_from_cmd(data)
            items.append({"name": name, "cmd": data[:400], "where": label, "enabled": ok.get(name, True), "exe": exe,
                          "pub": publisher(exe), "flags": path_flags(exe, data)})
    folders = [
        ("Startup folder (you)", os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"), (HKCU, _APPROVED + r"\StartupFolder")),
        ("Startup folder (all users)", os.path.join(PROGRAMDATA, r"Microsoft\Windows\Start Menu\Programs\StartUp"), (HKLM, _APPROVED + r"\StartupFolder")),
    ]
    for label, folder, appr in folders:
        ok = _approved(appr)
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            if n.lower() == "desktop.ini":
                continue
            p = os.path.join(folder, n)
            items.append({"name": n, "cmd": p, "where": label, "enabled": ok.get(n, True), "exe": p, "pub": publisher(p),
                          "flags": path_flags(p)})
    return items


def third_party_services(svc_by_name: dict) -> list[dict]:
    base = r"SYSTEM\CurrentControlSet\Services"
    win = SYSROOT.lower()
    out = []
    for name in reg_subkeys(HKLM, base):
        k = base + "\\" + name
        typ = reg_get(HKLM, k, "Type")
        start = reg_get(HKLM, k, "Start")
        if not isinstance(typ, int) or not (typ & 0x30) or start != 2:
            continue
        img = reg_get(HKLM, k, "ImagePath")
        if not isinstance(img, str) or not img:
            continue
        exe = exe_from_cmd(img)
        low = exe.lower()
        if low.startswith(win + "\\") or low.startswith("system32\\") or low.startswith("%systemroot%"):
            continue
        disp = reg_get(HKLM, k, "DisplayName") or name
        if not isinstance(disp, str) or disp.startswith("@"):
            disp = name
        s = svc_by_name.get(name.lower())
        pub = publisher(exe)
        out.append({"name": name, "display": disp[:90], "exe": exe[:300], "account": reg_get(HKLM, k, "ObjectName", "") or "",
                    "state": winapi.SERVICE_STATES.get(s["state"], "?") if s else "stopped", "pub": pub,
                    "ms": "microsoft" in pub.lower(), "delayed": reg_get(HKLM, k, "DelayedAutostart") == 1,
                    "flags": path_flags(exe, img)})
    out.sort(key=lambda x: (x["ms"], x["display"].lower()))
    return out


def scheduled_tasks() -> list[dict] | None:
    """Non-Microsoft scheduled tasks (a favourite hiding place for leftovers)."""
    try:
        r = subprocess.run(["schtasks", "/query", "/fo", "csv", "/v", "/nh"], capture_output=True, timeout=90,
                           creationflags=CREATE_NO_WINDOW | BELOW_NORMAL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = r.stdout.decode("oem", errors="replace")
    tasks: dict[str, dict] = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 15:
            continue
        name = row[1]
        if not name.startswith("\\") or name.lower().startswith("\\microsoft\\"):
            continue
        if name in tasks:
            continue
        run = row[8][:400]
        tasks[name] = {"name": name, "next": row[2], "status": row[3], "last": row[5], "result": row[6],
                       "author": row[7][:80], "run": run, "state": row[11], "as": row[14][:60],
                       "flags": path_flags(exe_from_cmd(run), run)}
    return sorted(tasks.values(), key=lambda t: t["name"].lower())


# --------------------------------------------------------------------------- SSH
def _fingerprint(b64: str) -> str | None:
    try:
        blob = base64.b64decode(b64)
    except (ValueError, TypeError):
        return None
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def parse_pubkey_line(line: str) -> dict | None:
    parts = line.strip().split()
    for i, tok in enumerate(parts):
        if tok.startswith(("ssh-", "ecdsa-", "sk-")) and i + 1 < len(parts):
            fp = _fingerprint(parts[i + 1])
            if not fp:
                return None
            return {"type": tok, "fp": fp, "comment": " ".join(parts[i + 2:])[:80], "opts": " ".join(parts[:i])[:120]}
    return None


def private_key_state(path: str) -> dict | None:
    """Is this a private key, and is it passphrase-protected? Reads the header only."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    txt = head.decode("ascii", errors="ignore")
    if "BEGIN OPENSSH PRIVATE KEY" in txt:
        body = "".join(l.strip() for l in txt.splitlines() if l and not l.startswith("-----"))
        try:
            raw = base64.b64decode(body[:64])
        except ValueError:
            return {"format": "openssh", "encrypted": None}
        if raw.startswith(b"openssh-key-v1\x00"):
            ln = int.from_bytes(raw[15:19], "big")
            cipher = raw[19:19 + ln].decode(errors="replace")
            return {"format": "openssh", "encrypted": cipher != "none", "cipher": cipher}
        return {"format": "openssh", "encrypted": None}
    if "BEGIN ENCRYPTED PRIVATE KEY" in txt:
        return {"format": "pkcs8", "encrypted": True}
    m = re.search(r"BEGIN (RSA|DSA|EC) PRIVATE KEY", txt)
    if m:
        return {"format": "pem-" + m.group(1).lower(), "encrypted": "ENCRYPTED" in txt}
    if "BEGIN PRIVATE KEY" in txt:
        return {"format": "pkcs8", "encrypted": False}
    if txt.startswith("PuTTY-User-Key-File"):
        enc = re.search(r"Encryption:\s*(\S+)", txt)
        return {"format": "ppk", "encrypted": bool(enc and enc.group(1) != "none")}
    return None


def _read_lines(path: str, limit: int = 5000) -> list[str]:
    out: list[str] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                out.append(line)
                if len(out) >= limit:
                    break
    except OSError:
        pass
    return out


def ssh_inventory() -> dict:
    home = os.path.expanduser("~")
    sshdir = os.path.join(home, ".ssh")
    inv: dict = {"dir": sshdir, "exists": os.path.isdir(sshdir), "files": [], "keys": [], "known_hosts": 0,
                 "known_hashed": 0, "known_sample": [], "authorized": [], "config_hosts": [], "server": {}, "clients": []}
    if inv["exists"]:
        try:
            names = sorted(os.listdir(sshdir))
        except OSError:
            names = []
        for name in names:
            p = os.path.join(sshdir, name)
            if not os.path.isfile(p):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            kind = "file"
            low = name.lower()
            if low.startswith("known_hosts"):
                kind = "known_hosts"
                if not low.endswith(".old"):
                    for line in _read_lines(p):
                        s = line.strip()
                        if not s or s.startswith("#"):
                            continue
                        inv["known_hosts"] += 1
                        h = s.split()[0]
                        if h.startswith("|1|"):
                            inv["known_hashed"] += 1
                        elif len(inv["known_sample"]) < 40:
                            inv["known_sample"].append(h[:80])
            elif low == "authorized_keys":
                kind = "authorized_keys"
                for line in _read_lines(p):
                    k = parse_pubkey_line(line)
                    if k:
                        inv["authorized"].append(k)
            elif low == "config":
                kind = "config"
                cur = None
                for line in _read_lines(p):
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    kv = re.split(r"\s+|=", s, maxsplit=1)
                    key = kv[0].lower()
                    val = kv[1].strip() if len(kv) > 1 else ""
                    if key == "host":
                        cur = {"host": val[:60], "hostname": "", "port": "", "user": ""}
                        inv["config_hosts"].append(cur)
                    elif cur is not None and key in ("hostname", "port", "user"):
                        cur[key] = val[:60]
                inv["config_hosts"] = inv["config_hosts"][:50]
            elif low.endswith(".pub"):
                kind = "public_key"
                lines = _read_lines(p, 3)
                k = parse_pubkey_line(lines[0]) if lines else None
                if k:
                    k["file"] = name
                    k["kind"] = "public"
                    priv = os.path.join(sshdir, name[:-4])
                    ps = private_key_state(priv) if os.path.isfile(priv) else None
                    k["private"] = ps
                    inv["keys"].append(k)
            else:
                ps = private_key_state(p) if st.st_size < 65536 else None
                if ps:
                    kind = "private_key"
                    if not os.path.isfile(p + ".pub"):
                        inv["keys"].append({"file": name, "kind": "private-only", "type": ps.get("format"), "fp": "",
                                            "comment": "", "private": ps})
            inv["files"].append({"name": name, "size": st.st_size, "mtime": st.st_mtime, "kind": kind})

    srv_dir = os.path.join(PROGRAMDATA, "ssh")
    cfg = os.path.join(srv_dir, "sshd_config")
    server = {"config_exists": os.path.isfile(cfg), "settings": {}, "admin_keys": [],
              "binary": next((p for p in (os.path.join(SYSROOT, "System32", "OpenSSH", "sshd.exe"),
                                          r"C:\Program Files\OpenSSH\sshd.exe") if os.path.isfile(p)), None)}
    if server["config_exists"]:
        wanted = {"port", "listenaddress", "passwordauthentication", "pubkeyauthentication", "permitrootlogin",
                  "permitemptypasswords", "allowusers", "allowgroups", "denyusers", "denygroups", "authorizedkeysfile"}
        for line in _read_lines(cfg):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.lower().startswith("match"):
                break
            kv = s.split(None, 1)
            if kv[0].lower() in wanted and kv[0].lower() not in server["settings"]:
                server["settings"][kv[0].lower()] = kv[1][:120] if len(kv) > 1 else ""
    ak = os.path.join(srv_dir, "administrators_authorized_keys")
    if os.path.isfile(ak):
        for line in _read_lines(ak):
            k = parse_pubkey_line(line)
            if k:
                server["admin_keys"].append(k)
    inv["server"] = server
    candidates = [
        ("Windows OpenSSH client", os.path.join(SYSROOT, "System32", "OpenSSH", "ssh.exe")),
        ("Git for Windows ssh", r"C:\Program Files\Git\usr\bin\ssh.exe"),
        ("PuTTY", r"C:\Program Files\PuTTY\putty.exe"),
        ("PuTTY (32-bit)", r"C:\Program Files (x86)\PuTTY\putty.exe"),
        ("WinSCP", r"C:\Program Files (x86)\WinSCP\WinSCP.exe"),
        ("WinSCP", r"C:\Program Files\WinSCP\WinSCP.exe"),
    ]
    inv["clients"] = [{"label": l, "path": p} for l, p in candidates if os.path.isfile(p)]
    return inv


# --------------------------------------------------------------------------- disks & adapters
def disks() -> list[dict]:
    out = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        out.append({"mount": p.mountpoint, "fs": p.fstype, "total": u.total, "used": u.used, "pct": u.percent})
    return out


def nics() -> list[dict]:
    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    out = []
    for name, st in stats.items():
        a = addrs.get(name, [])
        v4 = [x.address for x in a if x.family == socket.AF_INET]
        v6 = [x.address for x in a if x.family == socket.AF_INET6]
        mac = next((x.address for x in a if x.family == psutil.AF_LINK), "")
        out.append({"name": name, "up": st.isup, "speed": st.speed, "mtu": st.mtu, "v4": v4, "v6": len(v6), "mac": mac})
    out.sort(key=lambda n: (not n["up"], "loopback" in n["name"].lower(), n["name"].lower()))
    return out
