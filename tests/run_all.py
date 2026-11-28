"""Run every Full Sight test: python tests/run_all.py

Each test runs in its own process with its own throwaway temp folder (deleted afterwards). The tests never change
Windows: they use made-up data, a temporary data folder, and fixes that are refused before they could run.
The JavaScript check needs Node.js and is skipped without it."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    failed = []
    tmp = tempfile.mkdtemp(prefix="fullsight-tests-")
    env = dict(os.environ, TEMP=tmp, TMP=tmp, PYTHONDONTWRITEBYTECODE="1")
    try:
        for t in sorted(glob.glob(os.path.join(HERE, "test_*.py"))):
            r = subprocess.run([sys.executable, t], cwd=HERE, env=env, capture_output=True, text=True, timeout=600)
            last = (r.stdout.strip().splitlines() or [""])[-1]
            print(("PASS " if r.returncode == 0 else "FAIL ") + os.path.basename(t) + ("  " + last if r.returncode == 0 else ""))
            if r.returncode:
                failed.append(t)
                print((r.stdout + r.stderr)[-2000:])
        node = shutil.which("node")
        if node:
            r = subprocess.run([node, os.path.join(HERE, "check_js.js")], capture_output=True, text=True, timeout=120)
            out = (r.stdout.strip().splitlines() or [""])[-1]
            print(("PASS " if r.returncode == 0 else "FAIL ") + "check_js.js  " + out)
            if r.returncode:
                failed.append("check_js.js")
        else:
            print("SKIP check_js.js (Node.js not found)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("ALL TESTS PASSED" if not failed else f"{len(failed)} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
