"""Full Sight - STREAM SETUP: back up OBS Studio and Streamlabs Desktop, and put a backup back.

WHY. A streamer cleared Streamlabs and OBS by accident and lost every overlay. OBS keeps one .bak beside each scene
collection and Streamlabs keeps one per collection, plus a copy on its servers for an account that is signed in. Neither
keeps the pictures, videos and sounds the scenes show, or a dated copy to go back to. This does, on this PC.

WHAT A BACKUP HOLDS. A normal .zip in Documents\\Full Sight\\Stream backups: outside the apps' own folders, so resetting
or uninstalling OBS or Streamlabs does not take the backups with it.
  * OBS Studio (%APPDATA%\\obs-studio): basic\\scenes (every scene collection), basic\\profiles (each profile's
    settings), global.ini and user.ini.
  * Streamlabs Desktop (%APPDATA%\\slobs-client): SceneCollections (every collection and its manifest).
  * Every local file a scene points at: images, videos, sounds, a slideshow's pictures, a local browser-source page.
    Up to 200 MB a file and 2 GB in all; anything left out is named in the backup and on screen.
  * NOT the stream key. Keys, tokens and passwords are blanked in the copy of each profile's settings. After a restore,
    paste the key again from the Twitch, YouTube or Kick dashboard. Alert and widget links stay in, because the
    overlays need them: keep the zip to yourself, as you would the OBS folder.
Where the two apps keep these files was read from their own source code on 2026-12-10: OBS
frontend/widgets/OBSBasic_SceneCollections.cpp and OBSBasic_Profiles.cpp; Streamlabs main.js (app data folder
"slobs-client") and app/services/scene-collections/state.ts ("SceneCollections", manifest.json).

PUTTING ONE BACK (the stream_restore fix, offered on screen and confirmed like every other fix):
  * only a backup this copy of Full Sight made: its SHA-256 is in Full Sight's own data folder, and a zip that doesn't
    match is refused;
  * only while OBS and Streamlabs are closed (both rewrite their scene files as they close);
  * a fresh backup of what is there now comes first, and UNDO in CHANGES puts that one back;
  * settings go back only inside the app's own folder, and only .json and .ini files;
  * pictures and videos go back only where they are missing: never over a file that is there, never into Windows,
    Program Files, ProgramData or a start-up folder, and never a program or a script;
  * a profile's service.json goes back only where there is none, so the key you have now is kept.

Backing up changes nothing on the PC, so it needs no confirm. BACK UP BY ITSELF is off until you turn it on.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import uuid
import zipfile

from . import fixer as fxm
from .fixer import FixError, Fixer, fix, op

APPS = {
    "obs": {"name": "OBS Studio", "dir": "obs-studio",
            # (folder in the app's own folder, which files, look in sub-folders too)
            "keep": (("basic/scenes", ("*.json",), False), ("basic/profiles", ("*.json", "*.ini"), True),
                     ("", ("global.ini", "user.ini"), False))},
    "slobs": {"name": "Streamlabs Desktop", "dir": "slobs-client",
              "keep": (("SceneCollections", ("*.json",), False),)},
}
# Either app open means no restore: OBS rewrites its scene collection as it closes, Streamlabs the same, and Streamlabs
# runs its own OBS engine (obs64.exe) under the hood.
RUNNING = {"obs64.exe", "obs32.exe", "obs.exe", "streamlabs desktop.exe", "streamlabs obs.exe"}

IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tga", ".webp", ".psd", ".svg", ".ico"}
MEDIA = IMAGES | {".mp4", ".mkv", ".mov", ".webm", ".flv", ".avi", ".ts", ".m4v", ".mpg", ".mpeg",
                  ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".opus",
                  ".html", ".htm", ".css", ".cube", ".ttf", ".otf", ".effect", ".shader"}
STORED = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mkv", ".mov", ".webm", ".flv", ".m4v", ".mp3", ".ogg",
          ".m4a", ".flac", ".aac", ".opus"}  # already compressed: zipping them again only costs time
FILE_MAX = 200 * 1024 * 1024
TOTAL_MAX = 2 * 1024 ** 3
KEEP_AUTO = 10
SECRET_JSON = {"key", "stream_key", "streamkey", "password", "token", "access_token", "refresh_token", "bearer_token"}
_ABS = re.compile(r"^[A-Za-z]:[\\/]")
_INI = re.compile(r"^(\s*)([^=;#\[\s][^=]*?)(\s*=\s*)(.+?)\s*$")

WHY_RESTORE = ("Full Sight backs up what is there now first, so UNDO in CHANGES can put it back. OBS and Streamlabs "
               "must be closed. Scene collections and settings are put back; pictures and videos go back only where "
               "they are missing. Your stream key stays as it is now (backups never hold one).")


# ======================================================================= where things are
def _appdata() -> str:
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


def documents() -> str:
    """The Documents folder, wherever it is (OneDrive often moves it): asked of Windows, not guessed."""
    try:
        guid = _GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        p = ctypes.c_wchar_p()
        shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
        if shell.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(p)) == 0 and p.value:
            path = p.value
            ole.CoTaskMemFree(p)
            return path
    except (OSError, AttributeError):
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def _blocked_roots() -> tuple:
    roots = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
                                         "ProgramData")]
    return tuple(os.path.normcase(os.path.normpath(r)) for r in roots if r)


def media_target_ok(path: str) -> bool:
    """May a restore write this picture or video back? Only a media file, only an absolute local path, and never into
    Windows, Program Files, ProgramData or anywhere that starts programs."""
    p = os.path.normpath(str(path or ""))
    if not _ABS.match(p) or os.path.splitext(p)[1].lower() not in MEDIA:
        return False
    low = os.path.normcase(p)
    if any(low == r or low.startswith(r + "\\") for r in _blocked_roots()):
        return False
    return "\\start menu\\" not in low and "\\startup\\" not in low


def config_rel_ok(app: str, rel: str) -> bool:
    """May a restore write this settings file? Only inside one of the app's own kept folders, never above it."""
    r = str(rel or "").replace("\\", "/")
    if not r or r.startswith("/") or _ABS.match(r) or ".." in r.split("/"):
        return False
    if os.path.splitext(r)[1].lower() not in (".json", ".ini"):
        return False
    for sub, pats, deep in APPS[app]["keep"]:
        folder, name = os.path.split(r)
        if (folder == sub or (deep and sub and folder.startswith(sub + "/"))) and any(fnmatch.fnmatch(name.lower(), p) for p in pats):
            return True
    return False


# ======================================================================= what a scene points at, and what to blank
def paths_in(obj, out: set) -> None:
    """Every absolute local path in a scene collection, wherever a source keeps it: image_source "file", ffmpeg_source
    "local_file", a slideshow's "files" list, VLC's "playlist", a browser source's local page (also as file:///)."""
    if isinstance(obj, dict):
        for v in obj.values():
            paths_in(v, out)
    elif isinstance(obj, list):
        for v in obj:
            paths_in(v, out)
    elif isinstance(obj, str) and len(obj) < 600:
        s = obj
        if s.lower().startswith("file:///"):
            s = urllib.parse.unquote(s[8:])
        if _ABS.match(s):
            out.add(os.path.normpath(s))


def blank_secrets(obj) -> int:
    """Blank every stream key, token and password in a service.json. Returns how many it blanked."""
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in SECRET_JSON and isinstance(v, str) and v:
                obj[k] = ""
                n += 1
            else:
                n += blank_secrets(v)
    elif isinstance(obj, list):
        for v in obj:
            n += blank_secrets(v)
    return n


def blank_ini(data: bytes) -> tuple[bytes, int]:
    """The same for an .ini: a value whose name is a key, a token, a password or a secret is blanked."""
    text = data.decode("utf-8-sig", errors="replace")
    out, n = [], 0
    for line in text.splitlines(keepends=True):
        m = _INI.match(line.rstrip("\r\n"))
        if m:
            name = m.group(2).strip().lower()
            if name in ("key", "streamkey", "stream_key") or name.endswith(("token", "password", "secret")):
                end = line[len(line.rstrip("\r\n")):]
                line = m.group(1) + m.group(2) + m.group(3) + end
                n += 1
        out.append(line)
    return "".join(out).encode("utf-8"), n


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


READ_ME = """This is a backup of {name}, made by Full Sight {version} on {when}.

What is in it
  config\\   the app's own settings, from {root}
  media\\    the pictures, videos and sounds its scenes show; manifest.json says where each one was
  {keys}

The easy way back: open Full Sight, BALANCE tab, STREAM SETUP, and choose PUT IT BACK beside this backup.

By hand: close {name}, then copy everything in config\\ into {root}, and copy each file in media\\ to the place
manifest.json gives as its "orig". Then paste your stream key again from your Twitch, YouTube or Kick dashboard.
"""


# ======================================================================= the kit
class StreamKit:
    def __init__(self, fx: Fixer, data_dir: str, names=lambda: set(), version: str = "", folder: str | None = None,
                 appdata: str | None = None) -> None:
        self.fx = fx
        fx.streamkit = self
        self.names = names            # lower-case names of the programs running now (from the engine's snapshot)
        self.version = version
        self.appdata = appdata or _appdata()
        self.folder = folder or os.path.join(documents(), "Full Sight", "Stream backups")
        self.index_path = os.path.join(data_dir, "stream_backups.json")
        self.settings_path = os.path.join(data_dir, "stream.json")
        self.lock = threading.RLock()
        self.busy: str | None = None
        self.index: list[dict] = self._load(self.index_path, [])
        self.settings: dict = self._load(self.settings_path, {})

    # ---------------------------------------------------------------- storage
    @staticmethod
    def _load(path: str, default):
        try:
            with open(path, encoding="utf-8-sig") as f:
                d = json.load(f)
            return d if isinstance(d, type(default)) else default
        except (OSError, ValueError):
            return default

    @staticmethod
    def _save(path: str, obj) -> None:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1)
        os.replace(path + ".tmp", path)

    def set_auto(self, on: bool) -> dict:
        with self.lock:
            self.settings["auto"] = bool(on)
            self._save(self.settings_path, self.settings)
        return {"ok": True, "msg": ("Full Sight backs up your stream setup by itself when it changes, and keeps the last "
                                    f"{KEEP_AUTO} of each." if on else "Automatic stream backups are off.")}

    # ---------------------------------------------------------------- what is on this PC
    def root(self, app: str) -> str:
        return os.path.join(self.appdata, APPS[app]["dir"])

    def config_files(self, app: str) -> list[tuple[str, str]]:
        """(full path, path inside the app's folder) for every settings file a backup keeps."""
        root, out = self.root(app), []
        for sub, pats, deep in APPS[app]["keep"]:
            base = os.path.join(root, *sub.split("/")) if sub else root
            if not os.path.isdir(base):
                continue
            walker = os.walk(base) if deep else [(base, [], os.listdir(base))]
            for d, _dirs, files in walker:
                for f in sorted(files):
                    full = os.path.join(d, f)
                    if os.path.isfile(full) and any(fnmatch.fnmatch(f.lower(), p) for p in pats):
                        out.append((full, os.path.relpath(full, root).replace("\\", "/")))
        return out

    def collections(self, app: str) -> list[str]:
        """The scene collections' names, as the app shows them."""
        root = self.root(app)
        if app == "slobs":
            m = self._load(os.path.join(root, "SceneCollections", "manifest.json"), {})
            names = [str(c.get("name")) for c in m.get("collections", []) if isinstance(c, dict) and c.get("name")
                     and not c.get("deleted")]
            if names:
                return names
        scenes = os.path.join(root, "basic", "scenes") if app == "obs" else os.path.join(root, "SceneCollections")
        try:
            return [os.path.splitext(f)[0] for f in sorted(os.listdir(scenes))
                    if f.lower().endswith(".json") and f.lower() != "manifest.json"]
        except OSError:
            return []

    def running(self) -> list[str]:
        return sorted(RUNNING & set(self.names()))

    # ---------------------------------------------------------------- the panel
    def view(self) -> dict:
        apps = []
        for key, a in APPS.items():
            files = self.config_files(key)
            if not files:
                apps.append({"id": key, "name": a["name"], "found": False})
                continue
            changed = max(os.path.getmtime(f) for f, _ in files)
            last = max((r["t"] for r in self.index if r.get("app") == key), default=0)
            apps.append({"id": key, "name": a["name"], "found": True, "root": self.root(key),
                         "collections": self.collections(key), "changed": round(changed), "last": last,
                         "stale": changed > last + 2})
        backups = []
        with self.lock:
            for r in reversed(self.index[-40:]):
                ok = os.path.isfile(r.get("file", ""))
                backups.append(dict(r, exists=ok, fixes=[fix(
                    "stream_restore", "PUT IT BACK", WHY_RESTORE, "careful", True, id=r["id"])] if ok else []))
        return {"apps": apps, "backups": backups, "folder": self.folder, "auto": bool(self.settings.get("auto")),
                "busy": self.busy, "running": self.running(), "keep_auto": KEEP_AUTO}

    # ---------------------------------------------------------------- back up
    def backup(self, app: str, why: str = "manual") -> dict:
        a = APPS.get(app)
        if not a:
            return {"ok": False, "msg": "Unknown app."}
        with self.lock:
            files = self.config_files(app)
            if not files:
                return {"ok": False, "msg": f"No {a['name']} settings on this PC to back up."}
            self.busy = a["name"]
            try:
                return self._backup(app, a, files, why)
            except OSError as e:
                return {"ok": False, "msg": f"Could not write the backup: {e}"}
            finally:
                self.busy = None

    def _backup(self, app: str, a: dict, files: list, why: str) -> dict:
        os.makedirs(self.folder, exist_ok=True)
        made = time.time()
        tag = {"auto": " (auto)", "before restore": " (before restore)"}.get(why, "")
        base = f"{a['name']} {time.strftime('%Y-%m-%d %H%M%S', time.localtime(made))}{tag}"
        path, n = os.path.join(self.folder, base + ".zip"), 2
        while os.path.exists(path):
            path, n = os.path.join(self.folder, f"{base} ({n}).zip"), n + 1
        man = {"app": app, "name": a["name"], "made": int(made), "by": f"Full Sight {self.version}".strip(),
               "root": self.root(app), "why": why, "config": [], "media": [], "left_out": [], "missing": [],
               "secrets_blanked": 0}
        found: set = set()
        tmp = path + ".part"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                for full, rel in files:
                    with open(full, "rb") as f:
                        data = f.read()
                    low = rel.lower()
                    if low.endswith(".json"):
                        try:
                            obj = json.loads(data.decode("utf-8-sig"))
                        except ValueError:
                            obj = None
                        if os.path.basename(low) == "service.json":
                            if obj is None:  # unreadable, so its key can't be blanked: it stays behind
                                man["left_out"].append({"file": full, "why": "could not read it, and it may hold your stream key"})
                                continue
                            man["secrets_blanked"] += blank_secrets(obj)
                            data = json.dumps(obj, indent=1).encode("utf-8")
                        elif obj is not None:
                            paths_in(obj, found)
                    elif low.endswith(".ini"):
                        data, k = blank_ini(data)
                        man["secrets_blanked"] += k
                    z.writestr("config/" + rel, data)
                    man["config"].append(rel)
                for i, (src, size) in enumerate(self._media(found, man)):
                    arc = f"media/{i:04d}/{os.path.basename(src)}"
                    ext = os.path.splitext(src)[1].lower()
                    z.write(src, arc, compress_type=zipfile.ZIP_STORED if ext in STORED else zipfile.ZIP_DEFLATED)
                    man["media"].append({"arc": arc, "orig": src, "size": size})
                z.writestr("manifest.json", json.dumps(man, indent=1))
                keys = ("Your stream key is NOT in here: paste it again after putting this back."
                        if app == "obs" else "Stream keys are not kept in Streamlabs' scene collections.")
                z.writestr("READ ME.txt", READ_ME.format(name=a["name"], version=self.version, root=man["root"], keys=keys,
                                                         when=time.strftime("%d %B %Y at %H:%M", time.localtime(made))))
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        rec = {"id": time.strftime("%Y%m%d-%H%M%S", time.localtime(made)) + "-" + uuid.uuid4().hex[:4], "app": app,
               "name": a["name"], "file": path, "sha256": _sha256(path), "t": int(made), "size": os.path.getsize(path),
               "why": why, "collections": self.collections(app), "config": len(man["config"]),
               "media": len(man["media"]), "media_bytes": sum(m["size"] for m in man["media"]),
               "left_out": man["left_out"][:20], "missing": man["missing"][:20], "secrets_blanked": man["secrets_blanked"]}
        self.index.append(rec)
        self._prune(app)
        self._save(self.index_path, self.index)
        bits = [f"{len(rec['collections'])} scene collection{'s' if len(rec['collections']) != 1 else ''}",
                f"{rec['media']} picture/video/sound file{'s' if rec['media'] != 1 else ''}"]
        msg = f"Backed up {a['name']}: {', '.join(bits)}."
        if man["left_out"]:
            msg += f" {len(man['left_out'])} left out (too big, or unreadable) - see the list."
        if man["missing"]:
            msg += f" {len(man['missing'])} file{'s' if len(man['missing']) != 1 else ''} your scenes point at {'are' if len(man['missing']) != 1 else 'is'} already gone."
        return {"ok": True, "msg": msg, "backup": rec}

    def _media(self, found: set, man: dict) -> list[tuple[str, int]]:
        """The media files to keep, biggest-risk-first rules: under 200 MB each, 2 GB in all. A folder (a slideshow) gives
        its pictures, not its sub-folders."""
        out, total, seen = [], 0, set()
        for p in sorted(found):
            if os.path.isfile(p):
                cands = [p]
            elif os.path.isdir(p):
                try:
                    cands = [os.path.join(p, f) for f in sorted(os.listdir(p))[:500]
                             if os.path.splitext(f)[1].lower() in IMAGES and os.path.isfile(os.path.join(p, f))]
                except OSError:
                    cands = []
            else:
                if os.path.splitext(p)[1].lower() in MEDIA:
                    man["missing"].append(p)
                continue
            for f in cands:
                k = os.path.normcase(f)
                if k in seen or os.path.splitext(f)[1].lower() not in MEDIA:
                    continue
                seen.add(k)
                try:
                    size = os.path.getsize(f)
                except OSError:
                    continue
                if size > FILE_MAX:
                    man["left_out"].append({"file": f, "why": "over 200 MB - copy it yourself"})
                elif total + size > TOTAL_MAX:
                    man["left_out"].append({"file": f, "why": "the backup reached 2 GB - copy it yourself"})
                else:
                    total += size
                    out.append((f, size))
        return out

    def _prune(self, app: str) -> None:
        """Keep the last KEEP_AUTO automatic backups of each app. Only zips Full Sight made and recorded go."""
        autos = [r for r in self.index if r.get("app") == app and r.get("why") == "auto"]
        for r in autos[:-KEEP_AUTO]:
            try:
                if os.path.isfile(r["file"]) and os.path.dirname(os.path.normcase(r["file"])) == os.path.normcase(self.folder):
                    os.remove(r["file"])
            except OSError:
                continue
            self.index.remove(r)

    def auto_tick(self) -> list[dict]:
        """BACK UP BY ITSELF: a backup of each app whose settings changed since its last backup, once they've been
        still for a minute. The engine calls this every ten minutes; it does nothing while the switch is off."""
        if not self.settings.get("auto"):
            return []
        done = []
        for key in APPS:
            files = self.config_files(key)
            if not files:
                continue
            changed = max(os.path.getmtime(f) for f, _ in files)
            last = max((r["t"] for r in self.index if r.get("app") == key), default=0)
            if changed > last + 2 and time.time() - changed > 60:
                done.append(self.backup(key, "auto"))
        return done

    def record(self, bid: str) -> dict | None:
        with self.lock:
            return next((r for r in self.index if r.get("id") == bid), None)

    def reveal(self, bid: str) -> dict:
        r = self.record(str(bid))
        if not r or not os.path.isfile(r.get("file", "")):
            return {"ok": False, "msg": "That backup isn't there any more."}
        subprocess.Popen(f'explorer.exe /select,"{r["file"]}"')
        return {"ok": True, "msg": "Shown in Explorer."}

    def open_folder(self) -> dict:
        os.makedirs(self.folder, exist_ok=True)
        subprocess.Popen(["explorer.exe", self.folder])
        return {"ok": True, "msg": "Opened the backups folder."}

    # ---------------------------------------------------------------- put back
    def put_back(self, bid: str, snapshot: bool = True) -> dict:
        """Put a recorded backup back. Raises FixError with the reason when it refuses."""
        r = self.record(bid)
        if not r:
            raise FixError("Full Sight has no record of that backup.")
        path, app = r.get("file", ""), r.get("app")
        if app not in APPS:
            raise FixError("That backup is for an app Full Sight doesn't know.")
        if not os.path.isfile(path):
            raise FixError("That backup's file isn't there any more.")
        if _sha256(path) != r.get("sha256"):
            raise FixError("Refused: that zip has changed since Full Sight made it, so it isn't put back.")
        open_now = self.running()
        if open_now:
            raise FixError(f"Close {' and '.join(sorted({'OBS Studio' if n.startswith('obs') else 'Streamlabs Desktop' for n in open_now}))} first: it rewrites its scenes as it closes.")
        with self.lock:
            pre = None
            if snapshot and self.config_files(app):
                res = self.backup(app, "before restore")
                if not res.get("ok"):
                    raise FixError("Could not back up what is there now, so nothing was changed: " + res.get("msg", ""))
                pre = res["backup"]["id"]
            root = self.root(app)
            wrote = kept = media = media_kept = 0
            with zipfile.ZipFile(path) as z:
                try:
                    man = json.loads(z.read("manifest.json").decode("utf-8"))
                except (KeyError, ValueError):
                    raise FixError("That backup has no readable manifest.")
                for rel in man.get("config", []):
                    if not config_rel_ok(app, rel):
                        continue
                    dest = os.path.join(root, *rel.split("/"))
                    if os.path.basename(rel).lower() == "service.json" and os.path.exists(dest):
                        kept += 1  # the key you have now stays
                        continue
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with open(dest + ".fs-tmp", "wb") as f:
                        f.write(z.read("config/" + rel))
                    os.replace(dest + ".fs-tmp", dest)
                    wrote += 1
                for m in man.get("media", []):
                    orig, arc = str(m.get("orig", "")), str(m.get("arc", ""))
                    if not arc.startswith("media/") or not media_target_ok(orig) or os.path.exists(orig):
                        media_kept += 1
                        continue
                    os.makedirs(os.path.dirname(orig), exist_ok=True)
                    with z.open(arc) as src, open(orig, "wb") as f:
                        while chunk := src.read(1 << 20):
                            f.write(chunk)
                    media += 1
        when = time.strftime("%d %b %Y %H:%M", time.localtime(r["t"]))
        detail = (f"{wrote} settings file{'s' if wrote != 1 else ''} and {media} picture/video file{'s' if media != 1 else ''} "
                  f"put back" + (f"; {media_kept} already there, left as they are" if media_kept else "") + ".")
        note = ("A backup of what was there before is in the backups folder." if pre else
                "There was nothing to back up first (a fresh install), so UNDO has nothing to go back to.")
        return {"app": app, "name": r["name"], "when": when, "pre": pre, "detail": detail, "note": note,
                "msg": f"{r['name']} is back as it was on {when}: {detail} Paste your stream key again if it asks."}


# ======================================================================= the fix and its undo
@op("stream_restore", admin=False)
def op_stream_restore(fx: Fixer, id: str, label: str = "") -> dict:
    kit = getattr(fx, "streamkit", None)
    if kit is None:
        raise FixError("Stream setup isn't running in this copy of Full Sight.")
    res = kit.put_back(str(id))
    undo = {"op": "stream_restore_undo", "id": res["pre"]} if res["pre"] else None
    e = fx.journal.add("stream_restore", res["app"], label or f"Put back {res['name']} from {res['when']}", undo,
                       note=res["note"])
    return fx.done(e, res["msg"])


def undo_stream_restore(fx: Fixer, u: dict, e: dict) -> str:
    kit = getattr(fx, "streamkit", None)
    if kit is None:
        raise FixError("Stream setup isn't running in this copy of Full Sight.")
    res = kit.put_back(str(u.get("id")), snapshot=False)
    return f"Back to how {res['name']} was before the restore: {res['detail']}"


fxm.UNDO["stream_restore_undo"] = undo_stream_restore
fxm.UNDO_NO_ADMIN.add("stream_restore_undo")
