"""Full Sight - Windows API layer (ctypes, zero extra dependencies).

Thin wrappers so Full Sight can read the machine with almost no CPU cost.
Everything in this module only READS the system - except step_back(), which lowers Full Sight's own thread.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import socket
import struct
import winreg

_ntdll = ctypes.WinDLL("ntdll")
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_iphlp = ctypes.WinDLL("iphlpapi", use_last_error=True)
_ver = ctypes.WinDLL("version", use_last_error=True)
_net = ctypes.WinDLL("netapi32")
_dns = ctypes.WinDLL("dnsapi")
_shell = ctypes.WinDLL("shell32")

FILETIME_EPOCH = 116444736000000000  # 1601-01-01 -> 1970-01-01 in 100 ns ticks
HKLM = winreg.HKEY_LOCAL_MACHINE
HKCU = winreg.HKEY_CURRENT_USER


def is_admin() -> bool:
    try:
        return bool(_shell.IsUserAnAdmin())
    except OSError:
        return False


_k32t = ctypes.WinDLL("kernel32")  # its own copy, so these prototypes touch nothing else in this module
_k32t.GetCurrentThread.restype = wt.HANDLE
_k32t.SetThreadPriority.argtypes = [wt.HANDLE, ctypes.c_int]
_k32t.GetThreadPriority.argtypes = [wt.HANDLE]
THREAD_PRIORITY_BELOW_NORMAL = -1


def step_back() -> None:
    """Run the calling thread one notch below normal priority, so Full Sight's own work never wins the CPU from the
    program you are using: a game, or the encoder streaming it. Called first thing in each of the engine's worker
    threads (2026-12-11, after a League player's frame rate fell with Full Sight running).

    The PROCESS stays at normal priority, on purpose. Windows hands a process's priority class to every program it
    starts (the dashboard window, Explorer, Windows Sandbox, a fix's helper), and a thread's priority it does not."""
    try:
        _k32t.SetThreadPriority(_k32t.GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL)
    except OSError:
        pass


def thread_priority() -> int:
    """The calling thread's priority: 0 normal, -1 below normal. For the tests."""
    return int(_k32t.GetThreadPriority(_k32t.GetCurrentThread()))


def set_console_title(title: str) -> None:
    try:
        _k32.SetConsoleTitleW(title)
    except OSError:
        pass


# ======================================================================= processes
# One syscall returns every process with CPU times, memory, I/O, threads and
# handles - exactly how Task Manager does it, and far cheaper than opening
# each process one by one.
_NtQSI = _ntdll.NtQuerySystemInformation
_NtQSI.argtypes = [wt.ULONG, ctypes.c_void_p, wt.ULONG, ctypes.POINTER(wt.ULONG)]
_NtQSI.restype = ctypes.c_long
_STATUS_INFO_LENGTH_MISMATCH = ctypes.c_long(0xC0000004).value
# SYSTEM_PROCESS_INFORMATION (x64), 0x100 bytes, explicit padding.
_SPI = struct.Struct("<IIqIIQqqqHHIQiIQQIIQQQIIQQQQQQQQQqqqqqq")
assert _SPI.size == 0x100

# Indices into a snapshot row tuple
P_PID, P_PPID, P_NAME, P_THREADS, P_HANDLES, P_SESSION, P_PRIO, P_CTIME, P_CPU, P_WSPRIV, P_WS, P_PRIV, P_IOR, P_IOW, P_IOO = range(15)


class ProcessSnapshotter:
    """Reusable buffer around NtQuerySystemInformation(SystemProcessInformation)."""

    def __init__(self) -> None:
        self._size = 1 << 20
        self._buf = ctypes.create_string_buffer(self._size)

    def snapshot(self) -> list[tuple]:
        need = wt.ULONG(0)
        for _ in range(12):
            st = _NtQSI(5, self._buf, self._size, ctypes.byref(need))
            if st == _STATUS_INFO_LENGTH_MISMATCH:
                self._size = max(need.value + (256 << 10), self._size * 2)
                self._buf = ctypes.create_string_buffer(self._size)
                continue
            if st < 0:
                raise OSError(f"NtQuerySystemInformation failed 0x{st & 0xFFFFFFFF:08X}")
            break
        buf = self._buf
        unpack = _SPI.unpack_from
        wstr = ctypes.wstring_at
        out = []
        off = 0
        while True:
            f = unpack(buf, off)
            pid = f[15]
            if f[12] and f[9]:
                name = wstr(f[12], f[9] // 2)
            else:
                name = "System Idle Process" if pid == 0 else "?"
            # pid, ppid, name, threads, handles, session, prio, ctime, cpu(100ns), ws_private, ws, private, io r/w/other
            out.append((pid, f[16], name, f[1], f[17], f[18], f[13], f[6], f[7] + f[8], f[2], f[25], f[30], f[36], f[37], f[38]))
            if not f[0]:
                break
            off += f[0]
        return out


_OpenProcess = _k32.OpenProcess
_OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_OpenProcess.restype = wt.HANDLE
_CloseHandle = _k32.CloseHandle
_CloseHandle.argtypes = [wt.HANDLE]
_QFPIN = _k32.QueryFullProcessImageNameW
_QFPIN.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_QFPIN.restype = wt.BOOL
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def process_image_path(pid: int) -> str | None:
    """Full exe path - for every process, even without admin: if Windows won't let us open the process,
    ask the kernel's process list instead (it knows every image path and needs no access rights)."""
    h = _OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            size = wt.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if _QFPIN(h, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            _CloseHandle(h)
    return _image_by_pid(pid)


class _USTR(ctypes.Structure):
    _fields_ = [("Length", wt.USHORT), ("MaximumLength", wt.USHORT), ("Buffer", ctypes.c_void_p)]


class _SPIDI(ctypes.Structure):  # SYSTEM_PROCESS_ID_INFORMATION
    _fields_ = [("ProcessId", ctypes.c_void_p), ("ImageName", _USTR)]


_QDD = _k32.QueryDosDeviceW
_QDD.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD]
_QDD.restype = wt.DWORD
_devmap: dict[str, str] = {}
_devmap_t = 0.0


def _dos_path(nt: str) -> str:
    """'\\Device\\HarddiskVolume3\\Windows\\x.exe' -> 'C:\\Windows\\x.exe'"""
    global _devmap_t
    import time
    for attempt in (0, 1):
        low = nt.lower()
        for dev, drive in _devmap.items():
            if low.startswith(dev + "\\"):
                return drive + nt[len(dev):]
        if attempt or time.time() - _devmap_t < 30:
            break
        _devmap_t = time.time()  # a drive may have been plugged in - rebuild the map (at most every 30 s)
        _devmap.clear()
        buf = ctypes.create_unicode_buffer(1024)
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if _QDD(letter + ":", buf, 1024):
                _devmap[buf.value.lower()] = letter + ":"
    if nt.lower().startswith("\\systemroot\\"):
        return os.environ.get("SystemRoot", r"C:\Windows") + nt[11:]
    return nt


def _image_by_pid(pid: int) -> str | None:
    if pid <= 4:
        return None
    for size in (1024, 32768):
        buf = ctypes.create_unicode_buffer(size)
        info = _SPIDI(pid, _USTR(0, ctypes.sizeof(buf) - 2, ctypes.cast(buf, ctypes.c_void_p)))
        st = _NtQSI(88, ctypes.addressof(info), ctypes.sizeof(info), None)  # 88 = SystemProcessIdInformation
        if st == 0:
            nt = ctypes.wstring_at(info.ImageName.Buffer, info.ImageName.Length // 2)
            return _dos_path(nt) if nt else None
        if st != _STATUS_INFO_LENGTH_MISMATCH:
            return None
    return None


# ======================================================================= file version info
_GFVIS = _ver.GetFileVersionInfoSizeW
_GFVIS.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.DWORD)]
_GFVIS.restype = wt.DWORD
_GFVI = _ver.GetFileVersionInfoW
_GFVI.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]
_GFVI.restype = wt.BOOL
_VQV = _ver.VerQueryValueW
_VQV.argtypes = [ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.UINT)]
_VQV.restype = wt.BOOL


def file_version_info(path: str) -> dict:
    """FileDescription / CompanyName / ProductName - what Task Manager shows."""
    try:
        size = _GFVIS(path, None)
        if not size:
            return {}
        buf = ctypes.create_string_buffer(size)
        if not _GFVI(path, 0, size, buf):
            return {}
        ptr = ctypes.c_void_p()
        ln = wt.UINT()
        langs = []
        if _VQV(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(ln)) and ln.value >= 4:
            n = ln.value // 4
            arr = (ctypes.c_ushort * (n * 2)).from_address(ptr.value)
            langs = [(arr[i * 2], arr[i * 2 + 1]) for i in range(n)]
        langs += [(0x0409, 0x04B0), (0x0409, 0x04E4), (0x0000, 0x04B0)]
        out = {}
        for key in ("FileDescription", "CompanyName", "ProductName"):
            for lang, cp in langs:
                sub = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\{key}"
                if _VQV(buf, sub, ctypes.byref(ptr), ctypes.byref(ln)) and ln.value > 1 and ptr.value:
                    val = ctypes.wstring_at(ptr.value).strip()
                    if val:
                        out[key] = val[:120]
                        break
        return out
    except OSError:
        return {}


# ======================================================================= services
class _SSP(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("state", wt.DWORD), ("accepted", wt.DWORD), ("exit", wt.DWORD),
                ("svc_exit", wt.DWORD), ("checkpoint", wt.DWORD), ("wait", wt.DWORD), ("pid", wt.DWORD),
                ("flags", wt.DWORD)]


class _ESSP(ctypes.Structure):
    _fields_ = [("name", wt.LPWSTR), ("display", wt.LPWSTR), ("status", _SSP)]


_OpenSCM = _adv.OpenSCManagerW
_OpenSCM.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD]
_OpenSCM.restype = ctypes.c_void_p
_EnumSvc = _adv.EnumServicesStatusExW
_EnumSvc.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                     ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), wt.LPCWSTR]
_EnumSvc.restype = wt.BOOL
_CloseSvc = _adv.CloseServiceHandle
_CloseSvc.argtypes = [ctypes.c_void_p]

SERVICE_STATES = {1: "stopped", 2: "starting", 3: "stopping", 4: "running", 5: "resuming", 6: "pausing", 7: "paused"}


def enum_services() -> list[dict]:
    """Every service with its state and PID, in a single API call."""
    scm = _OpenSCM(None, None, 0x0004)  # SC_MANAGER_ENUMERATE_SERVICE
    if not scm:
        return []
    try:
        for stype in (0x30 | 0x40 | 0x80, 0x30):  # win32 + per-user services, then plain win32
            out: list[dict] = []
            resume = wt.DWORD(0)
            failed = False
            for _ in range(64):
                need = wt.DWORD(0)
                count = wt.DWORD(0)
                _EnumSvc(scm, 0, stype, 3, None, 0, ctypes.byref(need), ctypes.byref(count), ctypes.byref(resume), None)
                if not need.value:
                    failed = ctypes.get_last_error() != 0 and not out
                    break
                size = need.value + 8192
                buf = ctypes.create_string_buffer(size)
                ok = _EnumSvc(scm, 0, stype, 3, buf, size, ctypes.byref(need), ctypes.byref(count), ctypes.byref(resume), None)
                err = ctypes.get_last_error()
                arr = ctypes.cast(buf, ctypes.POINTER(_ESSP))
                for i in range(count.value):
                    e = arr[i]
                    out.append({"name": e.name or "", "display": e.display or e.name or "", "state": e.status.state,
                                "pid": e.status.pid, "type": e.status.type})
                if ok:
                    break
                if err != 234:  # ERROR_MORE_DATA
                    failed = not out
                    break
            if out and not failed:
                return out
        return []
    finally:
        _CloseSvc(scm)


# ======================================================================= ICMP ping
class _ICMP_ECHO_REPLY(ctypes.Structure):
    _fields_ = [("Address", wt.ULONG), ("Status", wt.ULONG), ("RoundTripTime", wt.ULONG), ("DataSize", wt.USHORT),
                ("Reserved", wt.USHORT), ("Data", ctypes.c_void_p), ("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte),
                ("Flags", ctypes.c_ubyte), ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


_IcmpCreateFile = _iphlp.IcmpCreateFile
_IcmpCreateFile.argtypes = []
_IcmpCreateFile.restype = wt.HANDLE
_IcmpSendEcho = _iphlp.IcmpSendEcho
_IcmpSendEcho.argtypes = [wt.HANDLE, wt.ULONG, ctypes.c_void_p, wt.WORD, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, wt.DWORD]
_IcmpSendEcho.restype = wt.DWORD
_IcmpCloseHandle = _iphlp.IcmpCloseHandle
_IcmpCloseHandle.argtypes = [wt.HANDLE]


class Pinger:
    """ICMP echo via iphlpapi - works without admin rights."""

    def __init__(self) -> None:
        self.h = _IcmpCreateFile()
        self.payload = ctypes.create_string_buffer(b"FullSight-ping!!", 16)
        self.reply = ctypes.create_string_buffer(ctypes.sizeof(_ICMP_ECHO_REPLY) + 16 + 64)

    def ping(self, ip: str, timeout_ms: int = 1000) -> float | None:
        if not self.h or self.h == wt.HANDLE(-1).value:
            return None
        try:
            addr = struct.unpack("<I", socket.inet_aton(ip))[0]
        except OSError:
            return None
        n = _IcmpSendEcho(self.h, addr, ctypes.addressof(self.payload), 16, None,
                          ctypes.addressof(self.reply), len(self.reply), timeout_ms)
        if not n:
            return None
        r = _ICMP_ECHO_REPLY.from_buffer(self.reply)
        if r.Status != 0:
            return None
        return float(r.RoundTripTime)

    def close(self) -> None:
        if self.h:
            _IcmpCloseHandle(self.h)
            self.h = None


# ======================================================================= routing
class _MIB_IPFORWARDROW(ctypes.Structure):
    _fields_ = [(n, wt.DWORD) for n in ("dest", "mask", "policy", "nexthop", "ifindex", "type", "proto", "age",
                                         "nexthopas", "m1", "m2", "m3", "m4", "m5")]


_GetBestRoute = _iphlp.GetBestRoute
_GetBestRoute.argtypes = [wt.DWORD, wt.DWORD, ctypes.POINTER(_MIB_IPFORWARDROW)]
_GetBestRoute.restype = wt.DWORD


def default_gateway(probe: str = "8.8.8.8") -> str | None:
    row = _MIB_IPFORWARDROW()
    dest = struct.unpack("<I", socket.inet_aton(probe))[0]
    if _GetBestRoute(dest, 0, ctypes.byref(row)) != 0:
        return None
    nh = socket.inet_ntoa(struct.pack("<I", row.nexthop))
    return None if nh == "0.0.0.0" else nh


def primary_ipv4() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))  # UDP connect sends nothing; it just picks the route
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


# ======================================================================= DNS client cache
class _DNS_CACHE_ENTRY(ctypes.Structure):
    _fields_ = [("pNext", ctypes.c_void_p), ("pszName", ctypes.c_void_p), ("wType", wt.WORD),
                ("wDataLength", wt.WORD), ("dwFlags", wt.DWORD)]


try:
    _DnsGetCacheDataTable = _dns.DnsGetCacheDataTable
    _DnsGetCacheDataTable.argtypes = [ctypes.POINTER(_DNS_CACHE_ENTRY)]
    _DnsGetCacheDataTable.restype = wt.BOOL
    _DnsQuery = _dns.DnsQuery_W
    _DnsQuery.argtypes = [wt.LPCWSTR, wt.WORD, wt.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    _DnsQuery.restype = ctypes.c_long
    _DnsFree = _dns.DnsFree
    _DnsFree.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _DnsFree.restype = None
    HAVE_DNS_CACHE = True
except AttributeError:
    HAVE_DNS_CACHE = False


def dns_cache_names() -> list[tuple[str, int]]:
    """Names currently in the Windows DNS cache (what this PC looked up recently)."""
    if not HAVE_DNS_CACHE:
        return []
    head = _DNS_CACHE_ENTRY()
    if not _DnsGetCacheDataTable(ctypes.byref(head)):
        return []
    out = []
    p = head.pNext
    while p:
        e = _DNS_CACHE_ENTRY.from_address(p)
        nxt = e.pNext
        if e.pszName:
            out.append((ctypes.wstring_at(e.pszName), e.wType))
            _DnsFree(e.pszName, 0)
        _DnsFree(p, 0)
        p = nxt
    return out


def dns_cache_resolve(name: str, qtype: int) -> list[str]:
    """Resolve a name from the local cache ONLY (no network query)."""
    res = ctypes.c_void_p()
    if _DnsQuery(name, qtype, 0x10, None, ctypes.byref(res), None) != 0 or not res.value:
        return []
    ips = []
    p = res.value
    try:
        while p:
            nxt = ctypes.c_void_p.from_address(p).value
            wtype = ctypes.c_ushort.from_address(p + 16).value
            if wtype == 1:
                ips.append(socket.inet_ntoa(ctypes.string_at(p + 32, 4)))
            elif wtype == 28:
                ips.append(socket.inet_ntop(socket.AF_INET6, ctypes.string_at(p + 32, 16)))
            p = nxt
    finally:
        _DnsFree(res, 1)
    return ips


# ======================================================================= local accounts
class _USER_INFO_2(ctypes.Structure):
    _fields_ = [("name", wt.LPWSTR), ("password", wt.LPWSTR), ("password_age", wt.DWORD), ("priv", wt.DWORD),
                ("home_dir", wt.LPWSTR), ("comment", wt.LPWSTR), ("flags", wt.DWORD), ("script_path", wt.LPWSTR),
                ("auth_flags", wt.DWORD), ("full_name", wt.LPWSTR), ("usr_comment", wt.LPWSTR), ("parms", wt.LPWSTR),
                ("workstations", wt.LPWSTR), ("last_logon", wt.DWORD), ("last_logoff", wt.DWORD),
                ("acct_expires", wt.DWORD), ("max_storage", wt.DWORD), ("units_per_week", wt.DWORD),
                ("logon_hours", ctypes.c_void_p), ("bad_pw_count", wt.DWORD), ("num_logons", wt.DWORD),
                ("logon_server", wt.LPWSTR), ("country_code", wt.DWORD), ("code_page", wt.DWORD)]


_NetUserEnum = _net.NetUserEnum
_NetUserEnum.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_void_p), wt.DWORD,
                         ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD)]
_NetUserEnum.restype = wt.DWORD
_NetApiBufferFree = _net.NetApiBufferFree
_NetApiBufferFree.argtypes = [ctypes.c_void_p]


def local_accounts() -> list[dict]:
    buf = ctypes.c_void_p()
    read = wt.DWORD()
    total = wt.DWORD()
    resume = wt.DWORD(0)
    st = _NetUserEnum(None, 2, 2, ctypes.byref(buf), 0xFFFFFFFF, ctypes.byref(read), ctypes.byref(total), ctypes.byref(resume))
    if st not in (0, 234) or not buf.value:
        return []
    try:
        arr = (_USER_INFO_2 * read.value).from_address(buf.value)
        out = []
        for u in arr:
            out.append({
                "name": u.name, "full": u.full_name or "", "comment": (u.comment or "")[:120],
                "admin": u.priv == 2, "guest": u.priv == 0, "disabled": bool(u.flags & 0x2),
                "locked": bool(u.flags & 0x10), "no_pw_needed": bool(u.flags & 0x20),
                "pw_never_expires": bool(u.flags & 0x10000), "last_logon": u.last_logon,
                "logons": u.num_logons, "bad_pw": u.bad_pw_count, "pw_age_days": u.password_age // 86400,
            })
        return out
    finally:
        _NetApiBufferFree(buf)


# ======================================================================= registry helpers
_KEY_READ = winreg.KEY_READ | winreg.KEY_WOW64_64KEY


def reg_get(root, path: str, name: str, default=None):
    try:
        with winreg.OpenKey(root, path, 0, _KEY_READ) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def reg_values(root, path: str) -> list[tuple]:
    out = []
    try:
        with winreg.OpenKey(root, path, 0, _KEY_READ) as k:
            i = 0
            while True:
                try:
                    out.append(winreg.EnumValue(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return out


def reg_subkeys(root, path: str) -> list[str]:
    out = []
    try:
        with winreg.OpenKey(root, path, 0, _KEY_READ) as k:
            i = 0
            while True:
                try:
                    out.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return out


def reg_has_value(root, path: str, name: str) -> bool:
    """True if the value exists. The value itself is read and dropped immediately."""
    try:
        with winreg.OpenKey(root, path, 0, _KEY_READ) as k:
            v = winreg.QueryValueEx(k, name)[0]
            return v not in (None, "")
    except OSError:
        return False


def machine_info() -> dict:
    cv = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    bios = r"HARDWARE\DESCRIPTION\System\BIOS"
    cpu0 = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    gpus = []
    gclass = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for sub in reg_subkeys(HKLM, gclass):
        if not sub.isdigit():
            continue
        desc = reg_get(HKLM, gclass + "\\" + sub, "DriverDesc")
        if desc and desc not in [g["name"] for g in gpus]:
            mem = reg_get(HKLM, gclass + "\\" + sub, "HardwareInformation.qwMemorySize")
            if isinstance(mem, bytes):
                mem = int.from_bytes(mem[:8], "little")
            gpus.append({"name": desc, "vram": mem if isinstance(mem, int) else None,
                         "driver": reg_get(HKLM, gclass + "\\" + sub, "DriverVersion")})
    build = reg_get(HKLM, cv, "CurrentBuild", "")
    ubr = reg_get(HKLM, cv, "UBR")
    return {
        "cpu": (reg_get(HKLM, cpu0, "ProcessorNameString", "") or "").strip(),
        "cpu_mhz": reg_get(HKLM, cpu0, "~MHz"),
        "os": reg_get(HKLM, cv, "ProductName", "Windows"),
        "os_ver": reg_get(HKLM, cv, "DisplayVersion") or reg_get(HKLM, cv, "ReleaseId") or "",
        "build": f"{build}.{ubr}" if ubr is not None else str(build),
        "installed": reg_get(HKLM, cv, "InstallDate"),
        "owner": reg_get(HKLM, cv, "RegisteredOwner"),
        "org": reg_get(HKLM, cv, "RegisteredOrganization"),
        "maker": reg_get(HKLM, bios, "SystemManufacturer"),
        "model": reg_get(HKLM, bios, "SystemProductName"),
        "board": " ".join(x for x in (reg_get(HKLM, bios, "BaseBoardManufacturer"), reg_get(HKLM, bios, "BaseBoardProduct")) if x),
        "bios": reg_get(HKLM, bios, "BIOSVersion"),
        "bios_date": reg_get(HKLM, bios, "BIOSReleaseDate"),
        "gpus": gpus,
        "hostname": socket.gethostname(),
        "user": os.environ.get("USERNAME", ""),
    }


# ======================================================================= indirect strings
# Windows stores most service names and descriptions as '@%SystemRoot%\system32\x.dll,-101' -
# a pointer into a DLL's string table. This turns them back into readable text.
_shlwapi = ctypes.WinDLL("shlwapi")
_SHLoadIndirectString = _shlwapi.SHLoadIndirectString
_SHLoadIndirectString.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.UINT, ctypes.c_void_p]
_SHLoadIndirectString.restype = ctypes.c_long


def load_indirect(s):
    if not isinstance(s, str) or not s.startswith("@"):
        return s
    buf = ctypes.create_unicode_buffer(2048)
    try:
        hr = _SHLoadIndirectString(os.path.expandvars(s), buf, 2048, None)
    except OSError:
        return None
    return buf.value if hr == 0 and buf.value else None
