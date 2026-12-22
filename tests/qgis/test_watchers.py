# SPDX-License-Identifier: GPL-2.0-or-later
"""Task detection: fires on the user's action, not on its own, whatever else is loaded."""
import gc
import unittest

from base import PluginCase, iface, point_layer, raster_layer, wait, wait_until
from qgis.core import QgsProject, QgsVectorLayerSimpleLabeling, QgsPalLayerSettings
from qgis.PyQt.QtWidgets import QDialog, QListWidget, QPushButton, QVBoxLayout


def churn():
    """Make Python reuse the memory of freed wrapper objects."""
    gc.collect()
    return [object() for _ in range(5000)] + [QDialog() for _ in range(20)]


class LayerStates(PluginCase):
    def enable_labels(self, layer):
        settings = QgsPalLayerSettings()
        settings.fieldName = "name"
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)

    def test_labels(self):
        layer = self.add(point_layer())
        self.assertFires({"type": "labels_enabled"}, lambda: self.enable_labels(layer))

    def test_labels_with_raster_background(self):
        layer = self.add(point_layer(), raster_layer())
        self.assertFires({"type": "labels_enabled"}, lambda: self.enable_labels(layer))

    def test_labels_raster_added_while_waiting(self):
        layer = self.add(point_layer())

        def action():
            self.add(raster_layer())
            wait(500)
            self.enable_labels(layer)

        self.assertFires({"type": "labels_enabled"}, action)

    def test_filter_set_and_removed_with_raster(self):
        layer = self.add(point_layer(), raster_layer())
        self.assertFires({"type": "layer_filtered"}, lambda: layer.setSubsetString("name = 'a'"))
        self.assertFires({"type": "layer_filtered", "state": False}, lambda: layer.setSubsetString(""))

    def test_layer_removed_while_waiting(self):
        a, b = point_layer("a"), point_layer("b")
        self.add(a, b)

        def action():
            QgsProject.instance().removeMapLayer(a.id())
            wait(500)
            self.enable_labels(b)

        self.assertFires({"type": "labels_enabled"}, action)


class Signals(PluginCase):
    def test_layer_added(self):
        self.assertFires({"type": "layer_added"}, lambda: self.add(point_layer()))

    def test_map_tool(self):
        self.assertFires({"type": "map_tool", "action": "actionIdentify"}, iface.actionIdentify().trigger)

    def test_visibility(self):
        layer = self.add(point_layer())
        node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
        self.assertFires({"type": "visibility_changed"}, lambda: node.setItemVisibilityChecked(False))

    def test_visibility_after_new_project(self):
        """The project may be replaced while the step is waiting."""
        def action():
            iface.newProject(False)
            layer = self.add(point_layer())
            QgsProject.instance().layerTreeRoot().findLayer(layer.id()).setItemVisibilityChecked(False)

        self.assertFires({"type": "visibility_changed"}, action)

    def test_editing(self):
        layer = self.add(point_layer())
        iface.setActiveLayer(layer)
        self.assertFires({"type": "editing_toggled", "state": True}, layer.startEditing)
        self.assertFires({"type": "editing_toggled", "state": False}, layer.rollBack)

    def test_unknown_type_and_action(self):
        self.assertFalse(self.engine.watcher.start({"type": "nonsense"}, lambda: None))
        self.assertFalse(self.engine.watcher.start({"type": "map_tool", "action": "actionNope"}, lambda: None))

    def test_dock_shown(self):
        dock = self.engine.resolver.find_by_name(type(self.dock).__mro__[2], "LayerStyling")
        self.assertIsNotNone(dock)
        dock.hide()
        self.assertFires({"type": "dock_shown", "name": "LayerStyling"}, dock.show)
        dock.hide()


class Dialogs(PluginCase):
    def dialog(self):
        dlg = QDialog(iface.mainWindow())
        dlg.setObjectName("gtTestDialog")
        lay = QVBoxLayout(dlg)
        self.lists = [QListWidget() for _ in range(3)]
        for w in self.lists:
            w.addItems(["Raster", "Vektor", "Mesh"])
            lay.addWidget(w)
        self.button = QPushButton("Schalter")
        self.button.setCheckable(True)
        lay.addWidget(self.button)
        return dlg

    def test_window_opened_and_closed(self):
        dlg = self.dialog()
        self.assertFires({"type": "window_opened", "window": "gtTestDialog"}, dlg.show)
        self.assertFires({"type": "window_closed", "window": "gtTestDialog"}, dlg.close)

    def test_item_selected(self):
        dlg = self.dialog()
        dlg.show()
        self.assertFires({"type": "item_selected", "window": "gtTestDialog", "texts": ["Vektor"]},
                         lambda: self.lists[2].setCurrentRow(1))

    def test_item_selected_baseline_survives_garbage_collection(self):
        """Baselines must belong to the widget, not to a short-lived Python wrapper."""
        # widgets created by C++ – as in real QGIS dialogs – have no permanent Python wrapper
        self.engine.run_helper("open_dsm")
        spec = {"type": "item_selected", "window": "QgsDataSourceManagerDialog", "texts": ["Vektor", "Vector"]}
        window = self.engine.resolver.find_window("QgsDataSourceManagerDialog")
        self.assertIsNotNone(window)
        entries = window.findChild(QListWidget, "mOptionsListWidget")
        entries.setCurrentRow(0)
        row = next(i for i in range(entries.count())
                   if entries.item(i).text().replace("&", "") in ("Vektor", "Vector"))
        del window
        keep = []
        fired = []
        self.assertTrue(self.engine.watcher.start(spec, lambda: fired.append(1)))
        for _ in range(4):
            keep.append(churn())
            wait(420)
        self.assertEqual(fired, [])
        entries.setCurrentRow(row)
        self.assertTrue(wait_until(lambda: fired, 2500), "selection not detected")

    def test_button(self):
        dlg = self.dialog()
        dlg.show()
        self.assertFires({"type": "button_checked", "window": "gtTestDialog", "texts": ["Schalter"]},
                         lambda: self.button.setChecked(True))

    def test_error_while_polling_is_reported_once(self):
        calls = []

        def broken():
            calls.append(1)
            raise AttributeError("other QGIS version")

        self.engine.watcher._start_polling(broken)
        wait(1500)
        self.engine.watcher.stop()
        self.assertTrue(calls)
        self.assertEqual(self.exceptions, [], "exception reached the user")
        self.assertLessEqual(len([m for m in self.log if "other QGIS version" in m]), 1)


if __name__ == "__main__":
    unittest.main()
