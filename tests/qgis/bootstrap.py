# SPDX-License-Identifier: GPL-2.0-or-later
"""Runs one test part inside QGIS (started by tests/run_tests.py via ``qgis --code``)."""
import faulthandler
import os
import sys

from qgis.PyQt.QtCore import QTimer


def _run():
    import traceback
    import unittest

    code = 1
    with open(os.environ["GT_TEST_RESULT"], "w", encoding="utf-8", buffering=1) as out:
        # a hanging test (e.g. an unexpected modal dialog) ends with a stack trace of where it hangs
        faulthandler.dump_traceback_later(float(os.environ["GT_TEST_TIMEOUT"]), exit=True, file=out)
        try:
            sys.path.insert(0, os.environ["GT_TEST_DIR"])
            suite = unittest.defaultTestLoader.loadTestsFromName("test_" + os.environ["GT_TEST_PART"])
            result = unittest.TextTestRunner(stream=out, verbosity=2).run(suite)
            code = 0 if result.wasSuccessful() and result.testsRun else 1
        except BaseException:
            traceback.print_exc(file=out)
    # leave at once: some QGIS versions crash on a regular quit offscreen, without the plugin too
    os._exit(code)


QTimer.singleShot(1500, _run)  # let QGIS finish starting up
