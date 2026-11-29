"""PowerShell in Constrained Language mode, the way App Control or Smart App Control can hold it: the header every
fix script starts with (fixer.PS_HEAD) and the PC doctor's read-only probe must still run there. The copy-paste
setup's bootstrap must parse and stay inside what that mode allows. Changes nothing on this PC."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import balance, fixer  # noqa: E402

CLM = "$ExecutionContext.SessionState.LanguageMode = 'ConstrainedLanguage'\n"
# Anything Constrained Language mode refused, even where the script itself carried on (SilentlyContinue).
REFUSED = ("\n$no = @($Error | Select-Object -First ($Error.Count - $fsSkip) |\n"
           "  Where-Object { \"$($_.FullyQualifiedErrorId)\" -like '*ConstrainedLanguage*' })\n"
           "if ($no.Count) { 'REFUSED: ' + (($no | ForEach-Object { $_.InvocationInfo.Line.Trim() }) -join ' | ') }\n")


def run_clm(body: str, args: dict | None = None) -> tuple[int, str]:
    d = tempfile.mkdtemp(prefix="fullsight-clm-")
    try:
        sp, ap = os.path.join(d, "t.ps1"), os.path.join(d, "a.json")
        with open(ap, "w", encoding="utf-8") as f:
            json.dump(args or {}, f)
        with open(sp, "w", encoding="utf-8-sig") as f:
            # The header's own refusal (the output encoding) is caught on purpose: count only the script's. ($Error is
            # newest first, and $Error.Clear() is itself refused in this mode.)
            f.write(CLM + fixer.PS_HEAD + "$fsSkip = $Error.Count\n" + body + REFUSED)
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", sp, ap],
                           capture_output=True, timeout=120)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# 1. The harness really is in Constrained Language mode: a static .NET call is refused there.
rc, out = run_clm("$ErrorActionPreference = 'SilentlyContinue'\n$x = [math]::Round(1.5)\n'after'")
assert "REFUSED" in out and "after" in out, out

# 2. The fix header runs, and the arguments arrive.
rc, out = run_clm('"mode=$($ExecutionContext.SessionState.LanguageMode) x=$($A.x)"', {"x": "ok"})
assert rc == 0 and "mode=ConstrainedLanguage x=ok" in out and "REFUSED" not in out, out

# 3. The PC doctor's probe (read-only) runs with nothing refused, and still returns its JSON.
rc, out = run_clm(balance.PROBE)
assert rc == 0 and "REFUSED" not in out, out
assert re.search(r'"ram"\s*:', out), out[-1500:]

# 4. The copy-paste bootstrap parses, and uses none of what that mode refuses (COM, .NET calls, Add-Type...).
boot = open(os.path.join(ROOT, "installer", "setup.ps1"), encoding="utf-8").read()
assert boot.isascii(), "setup.ps1 must be plain ASCII: Invoke-RestMethod may decode it as Latin-1"
assert not open(os.path.join(ROOT, "installer", "setup.ps1"), "rb").read().startswith(b"\xef\xbb\xbf"), "setup.ps1 must have no BOM"
for bad in ("-ComObject", "Add-Type", "New-Object", "]::", "Expand-Archive", "ScheduledTask"):
    assert bad not in boot, f"setup.ps1 uses {bad}, which Constrained Language mode refuses"
r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile($env:FS_BOOT, [ref]$null, [ref]$e); "
                    "if ($e) { $e | ForEach-Object { $_.Message } } else { 'parsed' }"],
                   capture_output=True, text=True, timeout=60, env=dict(os.environ, FS_BOOT=os.path.join(ROOT, "installer", "setup.ps1")))
assert r.stdout.strip() == "parsed", r.stdout + r.stderr

print("ALL CONSTRAINED LANGUAGE TESTS PASSED")
