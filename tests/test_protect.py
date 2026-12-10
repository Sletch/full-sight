"""VPN apps and antivirus are protected by kind (not by one brand), your keep list is local, and a program can't get
VPN treatment just by borrowing a VPN's file name. Nothing here changes Windows: every refusal happens before a fix runs."""
import json
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import balance, fixer, kb  # noqa: E402

PF = os.environ.get("ProgramFiles", r"C:\Program Files")
PD = os.environ.get("ProgramData", r"C:\ProgramData")

# 1. VPNs by name, anywhere in the text
for t in (PF + r"\Tailscale\tailscaled.exe", "ZeroTierOneService", "WireGuardTunnel$wg0", "OpenVPNServiceInteractive", "NordVPN",
          "Mullvad VPN", "Cloudflare WARP", "PanGPS"):
    assert kb.vpn_app(t), t
for t in ("Steam", "Spotify", "", None):
    assert not kb.vpn_app(t), t

# 2. antivirus by name - short names have to stand alone
for t in ("Bitdefender Agent", "ESET Security", "AVG", PD + r"\Norton", "Malwarebytes", "Trend Micro", "G DATA", "Kaspersky Lab"):
    assert kb.av_app(t), t
for t in ("ResetTool", "navgator", "Steam", "gdatabase", ""):
    assert not kb.av_app(t), t

# 3. hands-off: by name, but only from where VPNs install
assert kb.hands_off("tailscaled.exe", PF + r"\Tailscale\tailscaled.exe")
assert kb.hands_off("TAILSCALED.EXE")                                   # path unknown (no admin): by name, as before
assert kb.hands_off("zerotier-one_x64.exe", PD + r"\ZeroTier\One\zerotier-one_x64.exe")
assert not kb.hands_off("tailscaled.exe", os.environ.get("LOCALAPPDATA", r"C:\x") + r"\Temp\tailscaled.exe"), "impostor"
assert not kb.hands_off("wireguard.exe", PD + r"\Fake\wireguard.exe"), "ProgramData is user-writable - only ZeroTier's folder counts"
assert not kb.hands_off("steam.exe", PF + r"\Steam\steam.exe")
assert fixer.Fortress.target("U", 41641, "tailscaled.exe", PF + r"\Tailscale\tailscaled.exe", []) == ("ho",)
assert fixer.Fortress.target("U", 41641, "tailscaled.exe", r"C:\Users\x\AppData\Local\Temp\tailscaled.exe", [])[0] != "ho"
assert kb.VPN_PROCS <= balance.NEVER_TOUCH, "Foreground Boost never lowers a VPN"

tmp = tempfile.mkdtemp(prefix="fs-protect-")
try:
    # 4. any fix that names a VPN is refused before it runs. No admin and made-up targets, so even a broken
    #    guard couldn't touch a real VPN - the test would just fail.
    fx = fixer.Fixer(os.path.join(tmp, "data"), admin=False)
    for op, args in (("svc_start", {"name": "Tailscale", "start": "disabled"}),
                     ("svc_delete", {"name": "ZeroTierOneService"}),
                     ("quarantine", {"path": PF + r"\WireGuard-test-0000"}),
                     ("fw_block", {"kind": "program", "program": PF + r"\Mullvad VPN-test-0000\mullvad-daemon.exe"}),
                     ("uninstall", {"key": "NordVPN-test-0000"})):
        r = fx.apply(op, args)
        assert not r["ok"] and "VPN" in r["msg"], (op, r)

    # 5. quarantine: VPN, antivirus, Python and Full Sight's own folders are refused; a plain leftover is fine
    root = os.path.join(tmp, "appdata")
    fixer.SAFE_ROOTS.append(root)
    for name in ("Avast Software", "ESET", "ZeroTier", "Python312", "OldThing"):
        os.makedirs(os.path.join(root, name))
    for name in ("Avast Software", "ESET", "ZeroTier", "Python312"):
        try:
            fixer._quarantine_ok(os.path.join(root, name))
            raise AssertionError(name + " should be refused")
        except fixer.FixError as e:
            assert "Refused" in str(e), e
    assert fixer._quarantine_ok(os.path.join(root, "OldThing"))
    # ...and a Python further down: the per-user install puts it in %LOCALAPPDATA%\Programs\Python\Python3xx
    nested = os.path.join(root, "Programs", "Python", "Python312")
    os.makedirs(nested)
    try:
        fixer._quarantine_ok(nested)
        raise AssertionError("a Python install below the top folder should be refused")
    except fixer.FixError as e:
        assert "Refused" in str(e), e
    fixer.SAFE_ROOTS.remove(root)
    assert fixer.own_dir(fixer.ROOT) and fixer.own_dir(os.path.join(fixer.ROOT, "web")) and fixer.own_dir(os.path.dirname(fixer.ROOT))
    assert fixer.own_dir(sys.base_prefix) and not fixer.own_dir(tmp)

    # 6. the keep list: built in, plus your own keep.json (which stays on your PC)
    d = os.path.join(tmp, "data")
    for n in ("Python 3.12.4 Core Interpreter (64-bit)", "Python Launcher", "Git", "Mullvad VPN", "ESET Security",
              "Microsoft Visual C++ 2015-2022 Redistributable (x64)"):
        assert fixer.kept_app(n, "", d), n
    assert not fixer.kept_app("Example Tool 2.1 (64 bit)", r"D:\MyApps\Example Tool", d)
    with open(os.path.join(d, "keep.json"), "w", encoding="utf-8") as f:
        json.dump({"folders": [r"D:\MyApps"], "apps": ["blender"]}, f)
    assert fixer.kept_app("Example Tool 2.1 (64 bit)", "D:\\MyApps\\Example Tool\\", d)
    assert fixer.kept_app("Another Tool", "D:\\MyApps\\", d)
    assert fixer.kept_app("Blender 4.2 LTS", "", d)
    assert not fixer.kept_app("Some Game", r"D:\Games\Some Game", d)
    assert not fixer.kept_app("Example Tool", r"D:\MyAppsOld\Example Tool", d), "a keep folder means that folder, not a prefix"
    with open(os.path.join(d, "keep.json"), "w", encoding="utf-8") as f:     # hand-typed: single backslashes, \t in a path
        f.write('{"folders": ["E:\\tools", "E:\\\\Games\\\\Kept"]}')
    os.utime(os.path.join(d, "keep.json"), (1, 1))                            # new mtime, so the cache reloads it
    assert fixer.user_keep(d)[0] == (r"e:\tools", r"e:\games\kept"), fixer.user_keep(d)
    assert fixer.kept_app("Anything", r"E:\Tools\Anything", d) and fixer.kept_app("Kept", r"E:\Games\Kept", d)

    # 7. NetBIOS fixes skip VPN adapters; undo restores every adapter it changed (no skip list on restore)
    assert "$A.skip" in fixer.NETBIOS_SET
    for a in ("Tailscale Tunnel", "TAP-Windows Adapter V9", "WireGuard Tunnel", "ZeroTier Virtual Port"):
        assert re.search(kb.VPN_ADAPTERS, a, re.I), a
    assert not re.search(kb.VPN_ADAPTERS, "Realtek PCIe GbE Family Controller", re.I)

    # 8. what the dashboard says is about VPNs in general
    assert "Tailscale" not in fixer.HANDS_OFF_MSG
    assert all("tailnet" not in w["label"].lower() for w in fixer.LOCKED_WHITELIST)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PROTECTION TESTS PASSED")
