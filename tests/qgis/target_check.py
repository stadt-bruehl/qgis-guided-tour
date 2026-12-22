# SPDX-License-Identifier: GPL-2.0-or-later
"""Looks up every target of a tour while the dialog it belongs to is really open."""
import time

from base import PluginCase, iface, raster_layer, wait
from qgis.core import QgsLayoutItemMap
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QDockWidget, QLineEdit, QListWidget
from tour_walk import WINDOW_HELPER, start_processing

HELPER = dict(WINDOW_HELPER, QgsLayoutDesignerDialog="open_layout", QgsNewVectorLayerDialog="open_new_shp")


class TargetCheck(PluginCase):
    MAX_LOOKUP = 0.1  # seconds – targets are looked up again every 600 ms in the GUI thread

    def user_state(self, step_id):
        """What the user has done before the step, or what its text asks for."""
        dock = self.engine.resolver.find_by_name
        if step_id == "verarbeitung.puffer_finden":  # previous task: search for the tool
            toolbox = dock(QDockWidget, "ProcessingToolbox")
            toolbox.raise_()
            wait(100)
            next(e for e in toolbox.findChildren(QLineEdit) if e.isVisible()).setText(
                "Puffer" if self.LANGUAGE == "de" else "buffer")
            wait(1000)
        elif step_id.startswith("beschriftung."):  # labels page of the Layer Styling panel
            pages = dock(QDockWidget, "LayerStyling").findChild(QListWidget, "mOptionsListWidget")
            pages.setCurrentRow(1)
            wait(400)
            if step_id == "beschriftung.text":  # previous task: enable labels
                self.engine.run_helper("enable_labels")
                wait(400)
        elif step_id == "daten.dsm_vektor":  # previous task: select “Vector”
            window = self.engine.resolver.find_window("QgsDataSourceManagerDialog")
            window.findChild(QListWidget, "mOptionsListWidget").setCurrentRow(1)
            wait(200)

    def lookup(self, steps, problems):
        """Record the steps whose preferred target is not found and lookups that are too slow."""
        resolver = self.engine.resolver
        for step in steps:
            resolver.prepare(step.targets)
            self.user_state(step.id)
            wait(60)
            seconds = []
            for _ in range(3):  # CPU time and best of three: independent of the load by other tests
                start = time.thread_time()
                index = resolver.resolve_indexed(step.targets)[1]
                seconds.append(time.thread_time() - start)
            seconds = min(seconds)
            if index != 0:
                problems[step.id] = "uses alternative {}".format(index) if index > 0 else "nothing found"
            if seconds > self.MAX_LOOKUP:
                problems[step.id + " (time)"] = "{:.2f} s".format(seconds)

    def check(self, expected):
        start_processing()
        self.engine.run_helper("load_sample_points")
        self.add(raster_layer())
        self.engine.run_helper("load_sample_points")  # active layer again
        self.engine.run_helper("open_styling")
        self.plugin.action.setChecked(True)
        by_window = {}
        for step in self.dock.content.all_steps():
            window = next((t["window"] for t in step.targets if t.get("window")), None)
            by_window.setdefault(window, []).append(step)
        problems = {}
        self.lookup(by_window.pop(None), problems)
        for window, steps in by_window.items():
            looked = []

            def inspect():  # runs inside the event loop of the blocking dialog
                dialog = self.engine.resolver.find_window(window)
                if dialog is None:
                    return
                if window == "QgsLayoutDesignerDialog":
                    dialog.resize(1800, 1000)  # else buttons hide in the overflow of the toolbar
                    layout = iface.openLayoutDesigners()[-1].layout()
                    item = QgsLayoutItemMap(layout)
                    layout.addLayoutItem(item)
                    layout.setSelectedItem(item)
                wait(300)
                self.lookup(steps, problems)
                looked.append(True)
                getattr(dialog, "reject", dialog.close)()

            QTimer.singleShot(1200, inspect)
            self.engine.run_helper(HELPER[window])
            wait(1400 if not looked else 50)
            self.assertTrue(looked, "{} did not open".format(window))
        self.engine.resolver.find_by_name(QDockWidget, "LayerStyling").hide()
        self.assertEqual(problems, expected)
        self.assertEqual(self.log, [])
