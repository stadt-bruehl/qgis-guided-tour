# SPDX-License-Identifier: GPL-2.0-or-later
"""Helper buttons: do what they promise, also in unusual projects."""
from base import PluginCase, iface, point_layer, raster_layer, run_modal, wait, wait_until
from qgis.core import QgsCoordinateReferenceSystem, QgsProject
from qgis.PyQt.QtWidgets import QComboBox, QDockWidget, QListWidget


def layers(name=None):
    return [lyr for lyr in QgsProject.instance().mapLayers().values() if name is None or lyr.name() == name]


class Helpers(PluginCase):
    SAMPLE = "Beispielstädte (Tour)"

    def assertNoFailure(self):
        self.assertEqual([m for m in self.log if "failed" in m], [])

    def window(self, name):
        return self.engine.resolver.find_window(name)

    def test_sample_points(self):
        self.engine.run_helper("load_sample_points")
        self.engine.run_helper("load_sample_points")
        self.assertEqual(len(layers(self.SAMPLE)), 1)
        self.assertEqual(layers(self.SAMPLE)[0].featureCount(), 10)
        self.assertNoFailure()

    def test_sample_points_without_usable_project_crs(self):
        """Zooming cannot work here, but the layer is there: no error message."""
        # none, the Moon, and a projection that cannot show the northern hemisphere
        for crs in ("", "IAU_2015:30100", "PROJ:+proj=gnom +lat_0=-90 +datum=WGS84 +type=crs"):
            with self.subTest(crs=crs):
                QgsProject.instance().clear()
                self.add(point_layer())
                QgsProject.instance().setCrs(QgsCoordinateReferenceSystem(crs) if crs
                                             else QgsCoordinateReferenceSystem())
                wait(50)
                self.engine.run_helper("load_sample_points")
                self.assertEqual(len(layers(self.SAMPLE)), 1)
                self.assertNoFailure()

    def test_active_raster_is_no_work_layer(self):
        """With only the background map active, the user gets the hint to select a vector layer."""
        raster = self.add(raster_layer())
        iface.setActiveLayer(raster)
        for name in ("open_filter", "enable_labels", "open_save_as"):
            iface.messageBar().clearWidgets()
            self.engine.run_helper(name)
            self.assertNoFailure()
            self.assertIn("Vektorlayer", iface.messageBar().currentItem().text())

    def test_labels(self):
        self.engine.run_helper("load_sample_points")
        self.engine.run_helper("enable_labels")
        self.assertTrue(layers(self.SAMPLE)[0].labelsEnabled())
        self.assertNoFailure()

    def test_labels_show_up_in_the_open_styling_panel(self):
        self.engine.run_helper("load_sample_points")
        self.engine.run_helper("open_styling")
        panel = iface.mainWindow().findChild(QDockWidget, "LayerStyling")
        wait(300)
        panel.findChild(QListWidget, "mOptionsListWidget").setCurrentRow(1)
        wait(300)
        self.engine.run_helper("enable_labels")
        self.assertTrue(wait_until(lambda: panel.findChild(QComboBox, "mLabelModeComboBox").currentIndex() == 1))
        self.assertTrue(layers(self.SAMPLE)[0].labelsEnabled())
        panel.hide()

    def test_filter_dialog(self):
        self.engine.run_helper("load_sample_points")
        self.engine.run_helper("open_filter")
        self.assertIsNotNone(self.window("QgsQueryBuilder"))
        self.window("QgsQueryBuilder").reject()
        self.assertNoFailure()

    def test_filter_while_editing(self):
        """QGIS cannot filter a layer in edit mode – say so instead of failing at OK."""
        self.engine.run_helper("load_sample_points")
        layer = layers(self.SAMPLE)[0]
        layer.startEditing()
        self.engine.run_helper("open_filter")
        self.assertIsNone(self.window("QgsQueryBuilder"))
        self.assertIn("Bearbeitungsmodus", iface.messageBar().currentItem().text())

    def test_clear_filters(self):
        a, b = point_layer("a"), point_layer("b")
        self.add(a, b, raster_layer())
        a.setSubsetString("name = 'x'")
        self.engine.run_helper("clear_filters")
        self.assertEqual(a.subsetString(), "")
        self.assertNoFailure()

    def test_clear_filters_counts_only_removed_ones(self):
        a = self.add(point_layer("a"))
        a.setSubsetString("name = 'x'")
        a.startEditing()
        self.engine.run_helper("clear_filters")
        self.assertNotEqual(a.subsetString(), "")
        self.assertNotIn("1 ", iface.messageBar().currentItem().text())

    def test_background_map_goes_to_the_bottom(self):
        self.add(point_layer())
        self.engine.run_helper("load_osm")
        self.engine.run_helper("load_osm")
        self.assertEqual(len(layers("OpenStreetMap")), 1)
        self.assertEqual(QgsProject.instance().layerTreeRoot().children()[-1].name(), "OpenStreetMap")

    def test_dialogs(self):
        self.engine.run_helper("load_sample_points")
        for helper, window in (("open_dsm", "QgsDataSourceManagerDialog"),
                               ("open_new_gpkg", "QgsNewGeoPackageLayerDialog"),
                               ("open_new_shp", "QgsNewVectorLayerDialog"),
                               ("open_save_as", "QgsVectorLayerSaveAsDialog")):
            with self.subTest(helper=helper):
                self.assertTrue(run_modal(lambda: self.engine.run_helper(helper),
                                          lambda: self.window(window) is not None))
        self.assertNoFailure()

    def test_layout(self):
        self.engine.run_helper("open_layout")
        self.engine.run_helper("open_layout")
        self.assertEqual(len(QgsProject.instance().layoutManager().layouts()), 2)
        self.assertNoFailure()

    def test_buffer_without_processing(self):
        """Processing not active: a hint, not an error."""
        iface.messageBar().clearWidgets()
        run_modal(lambda: self.engine.run_helper("open_buffer"), lambda: iface.messageBar().currentItem(), 2000)
        self.assertNoFailure()
        self.assertIn("Processing", iface.messageBar().currentItem().text())

    def test_unknown_helper(self):
        self.engine.run_helper("nope")
        self.assertIn("nope", iface.messageBar().currentItem().text())
