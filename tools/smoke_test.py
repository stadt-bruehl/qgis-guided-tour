# SPDX-License-Identifier: GPL-2.0-or-later
"""Smoke test of the plugin inside a real, running QGIS – to check a new QGIS version.

Usage, from the repository root (a throw-away profile keeps the user profile untouched; offscreen = no window):

    QT_QPA_PLATFORM=offscreen qgis --nologo --noversioncheck --noplugins \\
        --profiles-path /tmp/gt-profile --code tools/smoke_test.py

Loads the plugin from this repository, runs the helpers that open no modal dialog,
checks the plugin helper against a fake plugin and the helper entries of all tour files,
resolves the targets and starts the task detection of every step of every tour, and
checks that all actions named in the tours exist. Exceptions and DeprecationWarnings
(candidates for breakage in the next major QGIS version) are reported.
Writes the report to stdout and to $GT_SMOKE_REPORT (default: smoke_report.json in the
current directory), then quits QGIS. Exit status of QGIS is not meaningful: some QGIS
versions crash on quit offscreen once a memory layer was added, without the plugin too.
"""
import glob
import importlib
import json
import os
import re
import sys
import traceback
import warnings

from qgis.core import Qgis, QgsApplication
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QApplication
from qgis.utils import iface

# qgis --code runs the script via exec() without __file__: run it from the repository root
ROOT = os.path.abspath(os.environ.get("GT_PLUGIN_DIR", os.getcwd()))
REPORT = os.environ.get("GT_SMOKE_REPORT", "smoke_report.json")
# helpers that open no modal dialog and need no network
HELPERS = ["load_sample_points", "enable_labels", "zoom_full", "open_styling", "clear_filters"]


def _steps(node, found):
    if isinstance(node, dict):
        if "targets" in node or "complete_on" in node:
            found.append(node)
        for value in node.values():
            _steps(value, found)
    elif isinstance(node, list):
        for value in node:
            _steps(value, found)
    return found


def _helper_entries(node, found):
    if isinstance(node, dict):
        if isinstance(node.get("helpers"), list):
            found.extend(node["helpers"])
        for value in node.values():
            _helper_entries(value, found)
    elif isinstance(node, list):
        for value in node:
            _helper_entries(value, found)
    return found


class _FakePlugin:
    """Stands in for another plugin to check the plugin helper."""

    def __init__(self):
        self.calls = []

    def open_for_tour(self, *args):
        self.calls.append(("open_for_tour", args))

    def broken(self):
        raise RuntimeError("expected test error")

    def _private(self):
        self.calls.append(("_private", ()))


def _check_plugin_helper(package, engine, report):
    """Calls a fake plugin through the plugin helper: allowed call, private method, missing
    method, missing plugin and an exception in the plugin must all be handled."""
    utils = importlib.import_module("qgis.utils")
    helpers = importlib.import_module(package.__name__ + ".helpers")
    fake = _FakePlugin()
    utils.plugins["gt_smoke_fake"] = fake
    try:
        engine.run_helper({"plugin": "GT Smoke-Fake", "method": "open_for_tour", "args": [True, 2, "x"]})
        engine.run_helper({"plugin": "gt_smoke_fake", "method": "_private"})
        engine.run_helper({"plugin": "gt_smoke_fake", "method": "missing"})
        engine.run_helper({"plugin": "gt_smoke_fake", "method": "broken"})
        engine.run_helper({"plugin": "gt_smoke_not_installed", "method": "open_for_tour"})
    finally:
        del utils.plugins["gt_smoke_fake"]
    if fake.calls != [("open_for_tour", (True, 2, "x"))]:
        report["errors"].append("plugin helper: unexpected calls {}".format(fake.calls))
    bad = [({"plugin": "p", "method": "_x"}, "private method"), ({"plugin": "p"}, "missing method"),
           ({"plugin": "p", "method": "m", "args": [{}]}, "nested args"), ({"plugin": "p", "method": "m", "x": 1},
           "unknown key"), ("no_such_helper", "unknown ID")]
    for entry, why in bad:
        if helpers.check_entry(entry) is None:
            report["errors"].append("plugin helper: {} not rejected: {!r}".format(why, entry))
    if helpers.check_entry({"plugin": "p", "method": "m", "args": [True], "label": "L", "opens_dialog": True}):
        report["errors"].append("plugin helper: valid entry rejected")


def run():
    report = {"qgis": Qgis.QGIS_VERSION, "errors": [], "deprecations": [], "plugin_log": []}

    def guarded(label, fn):
        try:
            fn()
        except Exception:
            report["errors"].append("{}: {}".format(label, traceback.format_exc(limit=4)))

    def on_log(message, tag, level):
        if tag == "Guided Tour":
            report["plugin_log"].append(message)

    QgsApplication.messageLog().messageReceived.connect(on_log)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        sys.path.insert(0, os.path.dirname(ROOT))
        package = importlib.import_module(os.path.basename(ROOT))
        compat = importlib.import_module(package.__name__ + ".compat")
        plugin = package.classFactory(iface)
        guarded("initGui", plugin.initGui)
        engine = plugin.engine
        for name in HELPERS:
            guarded("helper " + name, lambda n=name: engine.run_helper(n))
        guarded("plugin helper", lambda: _check_plugin_helper(package, engine, report))
        helpers = importlib.import_module(package.__name__ + ".helpers")
        for path in sorted(glob.glob(os.path.join(ROOT, "content", "*.json"))):
            data = json.load(open(path, encoding="utf-8"))
            for entry in _helper_entries(data, []):
                error = helpers.check_entry(entry)
                if error:
                    report["errors"].append("{}: {}".format(os.path.basename(path), error))
        report["steps"] = {}
        for path in sorted(glob.glob(os.path.join(ROOT, "content", "tour_*.json"))):
            text = open(path, encoding="utf-8").read()
            for action in sorted(set(re.findall(r'"(action[A-Z]\w*)"', text))):
                if compat.find_action(iface, action) is None:
                    report["errors"].append("{}: action not found: {}".format(os.path.basename(path), action))
            steps = _steps(json.loads(text), [])
            report["steps"][os.path.basename(path)] = len(steps)
            for step in steps:
                guarded("resolve " + str(step.get("id")),
                        lambda s=step: engine.resolver.resolve_indexed(s.get("targets")))
                if step.get("complete_on"):
                    ok = engine.watcher.start(step["complete_on"], lambda: None)
                    engine.watcher.stop()
                    if not ok:
                        report["errors"].append("task detection not possible: {} {}".format(
                            step.get("id"), step["complete_on"]))
        guarded("unload", plugin.unload)
        report["deprecations"] = sorted({"{}:{} {}".format(os.path.relpath(w.filename, ROOT), w.lineno, w.message)
                                         for w in caught if issubclass(w.category, DeprecationWarning)
                                         and os.path.abspath(w.filename).startswith(ROOT)})
    QgsApplication.messageLog().messageReceived.disconnect(on_log)
    text = json.dumps(report, indent=1, ensure_ascii=False)
    print(text)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    QApplication.exit(0)


QTimer.singleShot(3000, run)  # let QGIS finish starting up
