"""STREAM SETUP: OBS Studio and Streamlabs backups, and putting one back - against a made-up setup in a temp folder.

Covers: what a backup keeps (scenes, profiles, the media scenes point at, a slideshow's pictures, a local browser-source
page) and what it never keeps (stream keys, tokens, programs); the refusals (an app still open, a zip changed after
Full Sight made it, writes outside the app's folder or into Windows); a restore through the Fixer with its journal entry
and UNDO; and BACK UP BY ITSELF with its limit of kept backups. Nothing here touches the real OBS, Streamlabs or
Documents: the kit is pointed at the temp folder.
"""
import json
import os
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import fixer, streamkit  # noqa: E402
from engine.streamkit import StreamKit, config_rel_ok, media_target_ok  # noqa: E402

tmp = tempfile.mkdtemp(prefix="fs-stream-")
appdata, media = os.path.join(tmp, "appdata"), os.path.join(tmp, "Stream stuff")
obs = os.path.join(appdata, "obs-studio")
for d in ("basic/scenes", "basic/profiles/Main", "plugin_config/x"):
    os.makedirs(os.path.join(obs, d))
os.makedirs(os.path.join(media, "slides"))
os.makedirs(os.path.join(appdata, "slobs-client", "SceneCollections"))


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


put(os.path.join(media, "overlay.png"), b"PNG" * 100)
put(os.path.join(media, "intro.mp4"), b"MP4" * 1000)
put(os.path.join(media, "alerts.html"), "<html>my local page</html>")
put(os.path.join(media, "slides", "a.jpg"), b"JPG1")
put(os.path.join(media, "slides", "b.png"), b"PNG2")
put(os.path.join(media, "slides", "notes.txt"), "not a picture")
put(os.path.join(media, "huge.mov"), b"0" * 5000)
put(os.path.join(media, "helper.exe"), b"MZ")
gone = os.path.join(media, "deleted-already.webm")
scene = {"name": "Main", "sources": [
    {"id": "image_source", "settings": {"file": os.path.join(media, "overlay.png").replace("\\", "/")}},
    {"id": "ffmpeg_source", "settings": {"is_local_file": True, "local_file": os.path.join(media, "intro.mp4")}},
    {"id": "slideshow", "settings": {"files": [{"value": os.path.join(media, "slides"), "hidden": False}]}},
    {"id": "browser_source", "settings": {"url": "file:///" + os.path.join(media, "alerts.html").replace("\\", "/")}},
    {"id": "browser_source", "settings": {"url": "https://streamlabs.com/alert-box/v3/WIDGET-TOKEN-123"}},
    {"id": "ffmpeg_source", "settings": {"local_file": os.path.join(media, "huge.mov")}},
    {"id": "ffmpeg_source", "settings": {"local_file": gone}},
    {"id": "something", "settings": {"path": os.path.join(media, "helper.exe")}},
]}
put(os.path.join(obs, "basic", "scenes", "Main.json"), json.dumps(scene))
put(os.path.join(obs, "basic", "scenes", "Main.json.bak"), "old")
put(os.path.join(obs, "basic", "profiles", "Main", "service.json"),
    json.dumps({"type": "rtmp_common", "settings": {"service": "Twitch", "server": "auto", "key": "live_SECRET_KEY_42"}}))
put(os.path.join(obs, "basic", "profiles", "Main", "basic.ini"),
    "[General]\r\nName=Main\r\n[Twitch]\r\nRefreshToken=SECRET_REFRESH_99\r\n[SimpleOutput]\r\nFilePath=C:\\Videos\r\nKey=\r\n")
put(os.path.join(obs, "global.ini"), "[General]\nLanguage=en-US\n")
put(os.path.join(obs, "plugin_config", "x", "secret.json"), "{}")  # not a kept folder
slc = os.path.join(appdata, "slobs-client", "SceneCollections")
put(os.path.join(slc, "manifest.json"), json.dumps({"activeId": "abc", "collections": [{"id": "abc", "name": "My Stream"}]}))
put(os.path.join(slc, "abc.json"), json.dumps({"nodes": {"items": [{"settings": {"file": os.path.join(media, "overlay.png")}}]}}))

streamkit.FILE_MAX = 4000  # so huge.mov (5000 bytes) is "over the limit" without writing 200 MB
running: set = set()
fx = fixer.Fixer(os.path.join(tmp, "data"), admin=False)
kit = StreamKit(fx, os.path.join(tmp, "data"), names=lambda: set(running), version="test",
                folder=os.path.join(tmp, "Documents", "Full Sight", "Stream backups"), appdata=appdata)

# ---------------------------------------------------------------- what is found
v = kit.view()
apps = {a["id"]: a for a in v["apps"]}
assert apps["obs"]["found"] and apps["slobs"]["found"], v["apps"]
assert apps["obs"]["collections"] == ["Main"] and apps["slobs"]["collections"] == ["My Stream"], v["apps"]
assert apps["obs"]["stale"] and not apps["obs"]["last"], "never backed up yet"
assert v["auto"] is False, "BACK UP BY ITSELF is off until you turn it on"
rels = [r for _, r in kit.config_files("obs")]
assert "basic/scenes/Main.json" in rels and "basic/profiles/Main/service.json" in rels and "global.ini" in rels, rels
assert not any(r.endswith(".bak") or r.startswith("plugin_config") for r in rels), rels

# ---------------------------------------------------------------- a backup
res = kit.backup("obs")
assert res["ok"], res
rec = res["backup"]
assert os.path.isfile(rec["file"]) and rec["file"].startswith(kit.folder), rec["file"]
with zipfile.ZipFile(rec["file"]) as z:
    names = z.namelist()
    man = json.loads(z.read("manifest.json"))
    blob = b"".join(z.read(n) for n in names)
    svc = json.loads(z.read("config/basic/profiles/Main/service.json"))
    ini = z.read("config/basic/profiles/Main/basic.ini").decode()
assert "READ ME.txt" in names
assert b"live_SECRET_KEY_42" not in blob and b"SECRET_REFRESH_99" not in blob, "no stream key or token in the zip"
assert svc["settings"]["key"] == "" and svc["settings"]["service"] == "Twitch", svc
assert "RefreshToken=\r\n" in ini and "FilePath=C:\\Videos" in ini, ini
assert man["secrets_blanked"] == 2, man["secrets_blanked"]
kept = {os.path.basename(m["orig"]) for m in man["media"]}
assert kept == {"overlay.png", "intro.mp4", "a.jpg", "b.png", "alerts.html"}, kept
assert b"WIDGET-TOKEN-123" in blob, "widget links stay: the overlays need them"
assert any("huge.mov" in x["file"] for x in man["left_out"]), man["left_out"]
assert man["missing"] == [os.path.normpath(gone)], man["missing"]
assert rec["sha256"] and rec["media"] == 5 and rec["collections"] == ["Main"], rec
assert not kit.view()["apps"][0]["stale"], "backed up now"
assert kit.backup("slobs")["ok"]

# ---------------------------------------------------------------- the guards
for bad in (r"C:\Windows\System32\evil.png", os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "x.png"),
            r"C:\Users\x\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\a.png", r"D:\Stream\run.exe",
            r"D:\Stream\run.js", r"D:\Stream\run.ps1", r"relative\a.png", ""):
    assert not media_target_ok(bad), bad
for good in (r"D:\Stream\overlay.png", os.path.join(media, "overlay.png")):
    assert media_target_ok(good), good
for bad in ("../evil.json", "C:/evil.json", "basic/scenes/../../evil.json", "basic/x.exe", "plugin_config/x/secret.json",
            "/basic/scenes/a.json", "basic/scenes/sub/a.json"):
    assert not config_rel_ok("obs", bad), bad
for good in ("basic/scenes/Main.json", "basic/profiles/Main/basic.ini", "global.ini"):
    assert config_rel_ok("obs", good), good

# ---------------------------------------------------------------- putting it back, through the Fixer, with UNDO
assert "stream_restore" in fixer.OPS and "stream_restore_undo" in fixer.UNDO_NO_ADMIN
offer = next(b for b in kit.view()["backups"] if b["id"] == rec["id"])["fixes"][0]
assert offer["op"] == "stream_restore" and offer["args"] == {"id": rec["id"]} and offer["risk"] == "careful"
assert fixer.offered("stream_restore", {"id": rec["id"]}), "the PUT IT BACK button is an offered fix"

running.add("obs64.exe")
r = fx.apply("stream_restore", {"id": rec["id"]})
assert not r["ok"] and "Close" in r["msg"], r
running.clear()

scene_path = os.path.join(obs, "basic", "scenes", "Main.json")
put(scene_path, json.dumps({"name": "Main", "sources": []}))       # the accident: the scenes are emptied...
os.remove(os.path.join(media, "slides", "a.jpg"))                  # ...and a picture is gone
put(os.path.join(media, "overlay.png"), b"NEWER PICTURE")            # this one was changed since: it must stay as it is
put(os.path.join(obs, "basic", "profiles", "Main", "service.json"),
    json.dumps({"type": "rtmp_common", "settings": {"key": "live_KEY_NOW"}}))
r = fx.apply("stream_restore", {"id": rec["id"]})
assert r["ok"], r
assert json.load(open(scene_path)) == scene, "the scene collection is back"
assert open(os.path.join(media, "slides", "a.jpg"), "rb").read() == b"JPG1", "the missing picture is back"
assert open(os.path.join(media, "overlay.png"), "rb").read() == b"NEWER PICTURE", "a file that is there is never overwritten"
assert "live_KEY_NOW" in open(os.path.join(obs, "basic", "profiles", "Main", "service.json")).read(), "your key stays"
e = r["entry"]
assert e["op"] == "stream_restore" and e["undo"]["op"] == "stream_restore_undo", e
pre = kit.record(e["undo"]["id"])
assert pre and pre["why"] == "before restore" and os.path.isfile(pre["file"])
u = fx.undo(e["id"])
assert u["ok"], u
assert json.load(open(scene_path)) == {"name": "Main", "sources": []}, "UNDO puts back what was there before"

with open(rec["file"], "ab") as f:  # somebody changes the zip
    f.write(b"tampered")
r = fx.apply("stream_restore", {"id": rec["id"]})
assert not r["ok"] and "changed since Full Sight made it" in r["msg"], r

# ---------------------------------------------------------------- BACK UP BY ITSELF
assert kit.auto_tick() == [], "off: nothing happens"
assert kit.set_auto(True)["ok"] and kit.view()["auto"]
assert kit.auto_tick() == [], "nothing changed since the last backup"
streamkit.KEEP_AUTO = 2
for i in range(3):
    put(scene_path, json.dumps({"name": "Main", "n": i}))
    old = time.time() - 120 - i  # every settings file has been still for over a minute...
    for full, _ in kit.config_files("obs"):
        os.utime(full, (old, old))
    for b in kit.index:  # ...and changed after the last backup
        if b["app"] == "obs":
            b["t"] = min(b["t"], int(old) - 10)
    done = kit.auto_tick()
    assert len(done) == 1 and done[0]["ok"] and done[0]["backup"]["why"] == "auto", done
autos = [b for b in kit.index if b["why"] == "auto" and b["app"] == "obs"]
assert len(autos) == 2 and all(os.path.isfile(b["file"]) for b in autos), "keeps the last KEEP_AUTO"
assert len([f for f in os.listdir(kit.folder) if "(auto)" in f]) == 2, os.listdir(kit.folder)
assert os.path.isfile(rec["file"]) and os.path.isfile(pre["file"]), "manual and before-restore backups are never pruned"

print("ALL STREAM SETUP TESTS PASSED")
