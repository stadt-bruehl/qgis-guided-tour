# SPDX-License-Identifier: GPL-2.0-or-later
"""Common base for the tests that run inside QGIS."""
import importlib
import os
import sys
import time
import unittest

from osgeo import gdal, osr
from qgis.core import QgsApplication, QgsProject, QgsRasterLayer, QgsSettings, QgsVectorLayer
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from qgis.PyQt.QtWidgets import QApplication, QDialog
from qgis.utils import iface

ROOT = os.environ["GT_PLUGIN_DIR"]
WORK = os.environ["GT_TEST_WORK"]
PACKAGE = os.path.basename(ROOT)

# The tests clear settings – never run them against a real user profile.
if not os.path.realpath(QgsApplication.qgisSettingsDirPath()).startswith(os.path.realpath(WORK)):
    raise RuntimeError("Refusing to run outside a throw-away profile")

if os.path.dirname(ROOT) not in sys.path:
    sys.path.insert(0, os.path.dirname(ROOT))
importlib.import_module(PACKAGE)


def module(name):
    return importlib.import_module(PACKAGE + "." + name)


def wait(ms):
    """Let the event loop run for ``ms`` milliseconds."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def flush_deleted():
    """Carry out deleteLater() now; nested event loops as in wait() do not do it."""
    QCoreApplication.sendPostedEvents(None, int(getattr(QEvent.Type.DeferredDelete, "value", QEvent.Type.DeferredDelete)))


def wait_until(condition, timeout=3000):
    end = time.monotonic() + timeout / 1000
    while time.monotonic() < end:
        if condition():
            return True
        wait(20)
    return bool(condition())


def run_modal(start, condition, timeout=5000):
    """Call ``start`` (which may block in a dialog) and wait for ``condition``; then close the
    dialogs opened meanwhile, so that ``start`` returns. Returns whether the condition was met."""
    def dialogs():  # Processing dialogs block without being modal, so look at all dialogs
        return [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()]

    before = dialogs()
    state = {"met": False, "end": time.monotonic() + timeout / 1000}
    timer = QTimer()
    timer.setInterval(30)

    def check():
        state["met"] = state["met"] or bool(condition())
        if state["met"] or time.monotonic() > state["end"]:
            for dialog in [QApplication.activeModalWidget()] + [d for d in dialogs() if d not in before]:
                if dialog is not None:
                    getattr(dialog, "reject", dialog.close)()

    timer.timeout.connect(check)
    timer.start()
    start()
    while not state["met"] and time.monotonic() < state["end"]:
        wait(30)
    while QApplication.activeModalWidget() is not None and time.monotonic() < state["end"] + 5:
        wait(30)
    timer.stop()
    return state["met"]


def point_layer(name="points", fields="&field=name:string(20)"):
    layer = QgsVectorLayer("Point?crs=EPSG:4326" + fields, name, "memory")
    assert layer.isValid()
    return layer


def raster_layer(name="raster"):
    """Small local raster: like OpenStreetMap a QgsRasterLayer, but without network access."""
    path = os.path.join(WORK, "raster.tif")
    if not os.path.isfile(path):
        ds = gdal.GetDriverByName("GTiff").Create(path, 4, 4, 1)
        ds.SetGeoTransform((6, 1, 0, 52, 0, -1))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        ds.SetProjection(srs.ExportToWkt())
        ds = None
    layer = QgsRasterLayer(path, name)
    assert layer.isValid()
    return layer


class PluginCase(unittest.TestCase):
    """Loads the plugin freshly for every test."""

    LANGUAGE = "de"
    maxDiff = None

    def setUp(self):
        iface.mapCanvas().setRenderFlag(False)  # no tile downloads during the tests
        settings = QgsSettings()
        settings.remove("guided_tour")
        settings.setValue("locale/overrideFlag", True)
        settings.setValue("locale/userLocale", self.LANGUAGE)
        settings.setValue("guided_tour/first_run_done", True)
        self.log = []
        QgsApplication.messageLog().messageReceived.connect(self._on_log)
        self.exceptions = []
        self._old_hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: self.exceptions.append(repr(v))
        QgsProject.instance().clear()
        self.plugin = None
        self.prepare()
        self.load()

    def prepare(self):
        """Hook: settings etc. before the plugin is loaded."""

    def load(self):
        self.plugin = sys.modules[PACKAGE].classFactory(iface)
        self.plugin.initGui()
        self.engine = self.plugin.engine
        self.dock = self.plugin.dock

    def _on_log(self, message, tag, level=None, *args):
        if tag == "Guided Tour":
            self.log.append(message)

    def tearDown(self):
        if self.plugin is not None:
            self.plugin.unload()
        for designer in iface.openLayoutDesigners():
            designer.close()
        for w in QApplication.topLevelWidgets():
            if w is not iface.mainWindow() and w.isVisible():
                w.close()
        for layer in QgsProject.instance().mapLayers().values():
            if getattr(layer, "isEditable", lambda: False)():
                layer.rollBack()
        QgsProject.instance().clear()
        QgsProject.instance().setDirty(False)
        wait(50)
        flush_deleted()
        QgsApplication.messageLog().messageReceived.disconnect(self._on_log)
        sys.excepthook = self._old_hook
        # an exception in a slot does not fail a test by itself
        self.assertEqual(self.exceptions, [], "unhandled exceptions in slots")

    # ------------------------------------------------------------ helpers
    def add(self, *layers):
        QgsProject.instance().addMapLayers(list(layers))
        wait(20)
        return layers[0]

    def assertFires(self, spec, action, before=500, timeout=2500):
        """The task ``spec`` is not detected on its own, but after ``action``."""
        fired = []
        watcher = self.engine.watcher
        self.assertTrue(watcher.start(spec, lambda: fired.append(1)), "watcher did not start: {}".format(self.log))
        wait(before)
        self.assertEqual(fired, [], "fired without user action")
        action()
        self.assertTrue(wait_until(lambda: fired, timeout), "not detected: {}".format(spec))
        wait(100)
        self.assertEqual(fired, [1], "fired more than once")
        watcher.stop()
