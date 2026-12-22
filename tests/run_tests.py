# SPDX-License-Identifier: GPL-2.0-or-later
"""Run all tests of the plugin.

Usage, from anywhere (needs the ``qgis`` executable, or the one named in $QGIS_BIN):

    python3 tests/run_tests.py                 # everything
    python3 tests/run_tests.py engine helpers  # only these parts
    python3 tests/run_tests.py content         # static checks only, no QGIS needed

``tests/test_content.py`` runs in plain Python. Every ``tests/qgis/test_*.py`` runs in its own
QGIS process (offscreen, with its own throw-away profile – the user profile is never touched),
several at a time. $GT_PLUGIN_DIR tests another copy of the plugin, $GT_JOBS sets the number
of parallel QGIS processes (default: half the CPU cores, at most 8), $GT_TIMEOUT the seconds allowed per part. Exit status 0 = everything passed.
"""
import concurrent.futures
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("GT_PLUGIN_DIR") or os.path.dirname(HERE))
JOBS = max(1, int(os.environ.get("GT_JOBS") or min(8, (os.cpu_count() or 2) // 2)))
TIMEOUT = float(os.environ.get("GT_TIMEOUT", "120"))  # seconds per part; a hanging part is reported with a stack trace


def run_content():
    env = dict(os.environ, GT_PLUGIN_DIR=ROOT)
    return subprocess.run([sys.executable, os.path.join(HERE, "test_content.py")], env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT)


def run_qgis(part):
    work = tempfile.mkdtemp(prefix="gt-test-{}-".format(part))
    result = os.path.join(work, "result.txt")
    # language of the QGIS user interface: English for the parts test_*_en.py, else German
    ini = os.path.join(work, "profile", "profiles", "default", "QGIS", "QGIS3.ini")
    os.makedirs(os.path.dirname(ini))
    with open(ini, "w", encoding="utf-8") as f:
        f.write("[locale]\noverrideFlag=true\nuserLocale={}\n".format("en_US" if part.endswith("_en") else "de"))
    env = dict(os.environ, GT_PLUGIN_DIR=ROOT, GT_TEST_DIR=os.path.join(HERE, "qgis"), GT_TEST_PART=part,
               GT_TEST_WORK=work, GT_TEST_RESULT=result,
               GT_TEST_TIMEOUT=str(TIMEOUT), PYTHONDONTWRITEBYTECODE="1")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    cmd = [os.environ.get("QGIS_BIN", "qgis"), "--nologo", "--noversioncheck", "--noplugins",
           "--profiles-path", os.path.join(work, "profile"), "--code", os.path.join(HERE, "qgis", "bootstrap.py")]
    try:
        with open(os.path.join(work, "qgis.log"), "w", encoding="utf-8") as log:
            code = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=TIMEOUT + 30).returncode
    except subprocess.TimeoutExpired:
        code = "timeout"
    except OSError as e:
        shutil.rmtree(work, ignore_errors=True)
        return 1, "QGIS could not be started: {}".format(e)
    if os.path.isfile(result):
        with open(result, encoding="utf-8") as f:
            text = f.read()
    else:
        text = ""
    if code != 0 and "FAILED" not in text:  # crash or hang: the QGIS output is all there is
        with open(os.path.join(work, "qgis.log"), encoding="utf-8", errors="replace") as f:
            text += "\nQGIS ended with {} – last output:\n{}".format(code, "".join(f.readlines()[-40:]))
    shutil.rmtree(work, ignore_errors=True)
    return code, text


def main(wanted):
    parts = sorted(re.sub(r"^test_|\.py$", "", os.path.basename(p))
                   for p in glob.glob(os.path.join(HERE, "qgis", "test_*.py")))
    unknown = set(wanted) - set(parts) - {"content"}
    if unknown:
        print("Unknown part(s): {}. Available: content, {}".format(", ".join(sorted(unknown)), ", ".join(parts)))
        return 2
    failed = []

    def report(name, code, text, seconds):
        ok = code == 0
        if not ok:
            failed.append(name)
        ran = re.search(r"Ran (\d+) tests?", text)
        print("{} {:<12} {} tests, {:.0f} s".format("ok    " if ok else "FAILED", name,
                                                    ran.group(1) if ran else "?", seconds), flush=True)
        if not ok:
            print(text, flush=True)

    if not wanted or "content" in wanted:
        start = time.time()
        done = run_content()
        report("content", done.returncode, done.stdout, time.time() - start)
    parts = [p for p in parts if not wanted or p in wanted]
    with concurrent.futures.ThreadPoolExecutor(JOBS) as pool:
        def timed(part):
            start = time.time()
            return run_qgis(part) + (time.time() - start,)

        jobs = {pool.submit(timed, p): p for p in parts}
        for job in concurrent.futures.as_completed(jobs):
            report(jobs[job], *job.result())
    print("FAILED: " + ", ".join(sorted(failed)) if failed else "All passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
