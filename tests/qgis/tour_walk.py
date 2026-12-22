# SPDX-License-Identifier: GPL-2.0-or-later
"""Walks through a complete tour like a user: every task is performed and must be detected."""
import os

from base import WORK, PluginCase, iface, point_layer, raster_layer, run_modal, wait, wait_until
from qgis.core import (QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemScaleBar, QgsPalLayerSettings,
                       QgsProject, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtWidgets import QDockWidget, QLineEdit, QListWidget

ITEMS = {c.__name__: c for c in (QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemScaleBar)}
WINDOW_HELPER = {
    "QgsDataSourceManagerDialog": "open_dsm", "QgsQueryBuilder": "open_filter",
    "QgsNewGeoPackageLayerDialog": "open_new_gpkg", "QgsProcessingAlgorithmDialogBase": "open_buffer",
    "QgsVectorLayerSaveAsDialog": "open_save_as",
}


def start_processing():
    """QGIS runs with --noplugins; the tour also needs the bundled Processing plugin."""
    from qgis import utils
    if "processing" not in utils.plugins:
        utils.loadPlugin("processing")
        utils.startPlugin("processing")
    wait(300)


class TourWalk(PluginCase):
    def sample(self):
        return next(lyr for lyr in QgsProject.instance().mapLayers().values()
                    if lyr.customProperty("guided_tour/helper") == "sample")

    def dock_named(self, name):
        return self.engine.resolver.find_by_name(QDockWidget, name)

    def edit_in(self, spec):
        root = self.engine.watcher._root(spec)
        self.assertIsNotNone(root, spec)
        return next(e for e in root.findChildren(QLineEdit) if e.isVisible())

    def perform(self, spec, done):
        """What a user does for this task."""
        kind = spec["type"]
        layer = self.sample()
        if kind == "text_entered":
            self.edit_in(spec).setText(spec["texts"][-1])
        elif kind == "project_saved":
            QgsProject.instance().write(os.path.join(WORK, "walk.qgz"))
        elif kind == "window_opened":
            run_modal(lambda: self.engine.run_helper(WINDOW_HELPER[spec["window"]]), done, 4000)
        elif kind == "window_closed":
            helper = WINDOW_HELPER[spec["window"]]
            find = self.engine.resolver.find_window
            run_modal(lambda: self.engine.run_helper(helper),
                      lambda: find(spec["window"]) is not None and not wait(500), 4000)
            window = find(spec["window"])
            if window is not None:
                window.close()
        elif kind == "item_selected":
            self.engine.run_helper("open_dsm")
            wait(900)
            entries = self.engine.resolver.find_window(spec["window"]).findChild(QListWidget, "mOptionsListWidget")
            row = next(i for i in range(entries.count()) if entries.item(i).text() in spec["texts"])
            entries.setCurrentRow(0)
            wait(500)
            entries.setCurrentRow(row)
        elif kind == "layer_added":
            self.add(point_layer("added"))
        elif kind == "visibility_changed":
            node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
            node.setItemVisibilityChecked(False)  # “hide a layer and show it again”
            node.setItemVisibilityChecked(True)
        elif kind == "current_layer_changed":
            others = [lyr for lyr in QgsProject.instance().mapLayers().values() if lyr != iface.activeLayer()]
            iface.setActiveLayer(others[0])
        elif kind in ("map_tool", "action_triggered"):
            iface.setActiveLayer(layer)
            self.engine.resolver.action(spec["action"]).trigger()
        elif kind == "extent_changed":
            iface.mapCanvas().zoomByFactor(0.7)
        elif kind == "selection_changed":
            layer.selectAll()
        elif kind == "layer_filtered":
            layer.setSubsetString("" if spec.get("state") is False else "name = 'Bonn'")
        elif kind == "dock_shown":
            self.dock_named(spec["name"]).show()
        elif kind == "labels_enabled":
            settings = QgsPalLayerSettings()
            settings.fieldName = "name"
            layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
            layer.setLabelsEnabled(True)
        elif kind == "editing_toggled":
            iface.setActiveLayer(layer)
            iface.actionToggleEditing().trigger()
        elif kind == "layout_opened":
            self.engine.run_helper("open_layout")
        elif kind == "layout_item_added":
            layout = iface.openLayoutDesigners()[-1].layout()
            layout.addLayoutItem(ITEMS[spec["item_type"]](layout))
        else:
            self.fail("no test action for the task type " + kind)

    def walk(self):
        start_processing()
        self.engine.set_auto_advance(False)
        self.engine.run_helper("load_sample_points")
        self.add(raster_layer("Hintergrund"))  # like OpenStreetMap, which the tour loads early on
        self.plugin.action.setChecked(True)
        status, missing = {}, set()
        self.engine.stepStatusChanged.connect(lambda sid, state: status.__setitem__(sid, state))
        self.engine.targetMissing.connect(missing.add)
        self.engine.start_full()
        count, undetected = 0, []
        while self.engine.is_running:
            step = self.engine.current_step
            count += 1
            wait(200)
            if step.complete_on:
                def done(sid=step.id):
                    return status.get(sid) == "done"

                if not done():
                    self.perform(step.complete_on, done)
                    if not wait_until(done, 2500):
                        undetected.append(step.id)
            self.assertIs(self.engine.current_step, step)
            self.engine.next()
        self.assertEqual(count, 82)
        self.assertEqual(undetected, [], "tasks not detected; log: {}".format(self.log))
        self.assertEqual(self.log, [])
        steps = [s.id for s in self.dock.content.all_steps()]
        self.assertEqual(self.plugin.progress.count(steps), len(steps))
        self.assertEqual(self.dock.btn_full.text(), self.REPEAT)
