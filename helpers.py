# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
"""Helper actions a step can offer as a button (e.g. load sample data).

A helper entry in a tour file is either the name of a built-in helper (see ``HELPERS``) or
an object that calls a method of another, loaded plugin::

    {"plugin": "my_plugin", "method": "open_for_tour", "args": [true],
     "label": "Open My Plugin", "opens_dialog": false}

``plugin`` is the folder or display name of the plugin (case, spaces, '_' and '-' ignored),
``method`` a public method of the plugin object (the one ``classFactory`` returned), ``args``
optional simple values, ``label`` the button text (the tour file has one language, so it is
not translated) and ``opens_dialog`` hides the button in the companion window while a modal
dialog is open, like the built-in ``open_*`` helpers.
"""

import inspect

from qgis.core import (
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)

from .compat import INFO, SUCCESS, WARNING, find_action, log
from .translate import tr

TAG = "guided_tour/helper"

# Sample data: cities in North Rhine-Westphalia (rounded values, for practice only).
# Field names, type values and the layer name follow the tour language, because the tour
# texts refer to them (German tour: name/einwohner/typ, English tour: name/population/type).
# The language comes from the loaded tour (TourContent.language), not from the settings, so
# the layer always matches the tour on screen.
_SAMPLE_COORDS = [
    # (German name, English name, lon, lat, population, is_metropolis)
    ("Köln", "Cologne", 6.9603, 50.9375, 1084000, True),
    ("Düsseldorf", "Düsseldorf", 6.7735, 51.2277, 620000, True),
    ("Dortmund", "Dortmund", 7.4653, 51.5136, 590000, True),
    ("Essen", "Essen", 7.0116, 51.4556, 580000, True),
    ("Duisburg", "Duisburg", 6.7623, 51.4344, 500000, True),
    ("Bonn", "Bonn", 7.0982, 50.7374, 330000, False),
    ("Münster", "Münster", 7.6261, 51.9607, 320000, False),
    ("Wuppertal", "Wuppertal", 7.1500, 51.2562, 355000, False),
    ("Bielefeld", "Bielefeld", 8.5325, 52.0302, 335000, False),
    ("Aachen", "Aachen", 6.0839, 50.7753, 250000, False),
]

_SAMPLE_TEXT = {
    "de": {"layer": "Beispielstädte (Tour)", "population": "einwohner", "type": "typ",
           "big": "Metropole", "small": "Großstadt"},
    "en": {"layer": "Sample cities (Tour)", "population": "population", "type": "type",
           "big": "Metropolis", "small": "Large city"},
}


def _message(iface, text, level=INFO):
    iface.messageBar().pushMessage(tr("Guided Tour"), text, level=level, duration=4)


def _existing(tag_value):
    for layer in QgsProject.instance().mapLayers().values():
        if layer.customProperty(TAG) == tag_value:
            return layer
    return None


def _zoom_to(iface, layer, factor=1.3):
    canvas = iface.mapCanvas()
    xform = QgsCoordinateTransform(layer.crs(), canvas.mapSettings().destinationCrs(), QgsProject.instance())
    try:
        extent = xform.transformBoundingBox(layer.extent())
    except QgsCsException as e:  # project CRS does not cover the layer: the layer is there, just do not zoom
        log("Zoom to layer {} not possible: {}".format(layer.name(), e), WARNING)
        return
    if extent.isEmpty() or not extent.isFinite():
        return
    extent.scale(factor)
    canvas.setExtent(extent)
    canvas.refresh()


def load_osm(iface):
    if _existing("osm") is not None:
        _message(iface, tr("The OpenStreetMap map is already loaded."))
        return
    uri = "type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&zmax=19&zmin=0"
    layer = QgsRasterLayer(uri, "OpenStreetMap", "wms")
    if not layer.isValid():
        _message(iface, tr("OpenStreetMap could not be loaded – please check your internet connection or proxy."), WARNING)
        return
    layer.setCustomProperty(TAG, "osm")
    project = QgsProject.instance()
    project.addMapLayer(layer, False)
    root = project.layerTreeRoot()
    root.insertLayer(len(root.children()), layer)  # very bottom = background
    _message(iface, tr("OpenStreetMap was loaded as the background map."), SUCCESS)


def _sample_fields(language):
    t = _SAMPLE_TEXT[language]
    return ["name", t["population"], t["type"]]


def _create_sample_layer(language):
    t = _SAMPLE_TEXT[language]
    uri = "Point?crs=EPSG:4326&field=name:string(50)&field={}:integer&field={}:string(30)".format(
        t["population"], t["type"])
    layer = QgsVectorLayer(uri, t["layer"], "memory")
    features = []
    for name_de, name_en, x, y, population, big in _SAMPLE_COORDS:
        f = QgsFeature(layer.fields())
        f.setAttributes([name_en if language == "en" else name_de, population, t["big"] if big else t["small"]])
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        features.append(f)
    layer.dataProvider().addFeatures(features)
    layer.updateExtents()
    layer.setCustomProperty(TAG, "sample")
    QgsProject.instance().addMapLayer(layer)
    return layer


def load_sample_points(iface, language="de"):
    """Sample layer whose names match the language of the loaded tour (``de`` or ``en``)."""
    language = language if language in _SAMPLE_TEXT else "en"
    layer = _existing("sample")
    if layer is not None and not all(n in layer.fields().names() for n in _sample_fields(language)):
        # Left over from a tour in another language (e.g. saved in the project): keep the user's
        # layer untouched, but stop treating it as the sample layer and create a matching one.
        layer.removeCustomProperty(TAG)
        layer = _create_sample_layer(language)
        _message(iface, tr("The existing sample layer belongs to a tour in another language – "
                           "a new sample layer with matching field names was created."), SUCCESS)
    elif layer is None:
        layer = _create_sample_layer(language)
        _message(iface, tr("A sample point layer with ten cities is now available."), SUCCESS)
    iface.setActiveLayer(layer)
    _zoom_to(iface, layer)


def zoom_full(iface):
    iface.zoomFull()


def open_dsm(iface):
    _trigger(iface, "actionDataSourceManager", tr("Please open it via Layer → Data Source Manager (Ctrl + L)."))


def open_layout(iface):
    from qgis.core import QgsPrintLayout

    project = QgsProject.instance()
    manager = project.layoutManager()
    name = "Tour layout"
    n = 2
    while manager.layoutByName(name) is not None:
        name = "Tour layout {}".format(n)
        n += 1
    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName(name)
    manager.addLayout(layout)
    iface.openLayoutDesigner(layout)


def open_buffer(iface):
    from qgis.utils import plugins

    # the module can also be imported while the plugin is switched off, so ask for the plugin
    if "processing" not in plugins:
        _message(iface, tr("The Processing plugin is not active (Plugins → Processing)."), WARNING)
        return
    import processing

    params = {}
    sample = _existing("sample")
    if sample is not None:
        params = {"INPUT": sample.id(), "DISTANCE": 0.1}
    processing.execAlgorithmDialog("native:buffer", params)


_open_dialogs = []  # keep references so non-modal dialogs are not garbage-collected immediately


def _work_layer(iface):
    """Sample layer, else the active vector layer – or None with a hint."""
    layer = _existing("sample")
    if layer is None:
        active = iface.activeLayer()
        if isinstance(active, QgsVectorLayer):  # raster layers have a subsetString() as well
            layer = active
    if layer is None:
        _message(iface, tr("Please select a vector layer in the Layers panel first "
                           "(or create the sample point layer)."), WARNING)
        return None
    iface.setActiveLayer(layer)
    return layer


def _trigger(iface, action_name, fallback_text):
    act = find_action(iface, action_name)
    if act is None:
        _message(iface, fallback_text, WARNING)
        return
    act.trigger()


def open_filter(iface):
    layer = _work_layer(iface)
    if layer is None:
        return
    if layer.isEditable():
        _message(iface, tr("The layer is in edit mode and cannot be filtered – please finish editing first."), WARNING)
        return
    from qgis.gui import QgsQueryBuilder
    from qgis.PyQt.QtCore import Qt

    dlg = QgsQueryBuilder(layer, iface.mainWindow())
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    _open_dialogs[:] = [d for d in _open_dialogs if not _deleted(d)] + [dlg]
    dlg.open()


def _deleted(obj):
    from qgis.PyQt import sip

    return sip.isdeleted(obj)


def clear_filters(iface):
    n = 0
    editing = False
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer, QgsVectorLayer) or not layer.subsetString().strip():
            continue
        if layer.isEditable():  # QGIS refuses to change the filter in edit mode
            editing = True
        elif layer.setSubsetString(""):
            n += 1
    if editing:
        _message(iface, tr("{} filter(s) removed. Layers in edit mode keep their filter – "
                           "please finish editing first.").format(n), WARNING)
        return
    _message(iface, tr("{} filter(s) removed.").format(n) if n else tr("No filter is currently set."))


def open_save_as(iface):
    if _work_layer(iface) is None:
        return
    _trigger(iface, "actionLayerSaveAs",
             tr("Please right-click the layer → Export → Save Features As … to open it."))


def open_new_gpkg(iface):
    _trigger(iface, "actionNewGeoPackageLayer", tr("Please open it via Layer → Create Layer → New GeoPackage Layer."))


def open_new_shp(iface):
    _trigger(iface, "actionNewVectorLayer", tr("Please open it via Layer → Create Layer → New Shapefile Layer."))


def open_styling(iface):
    from qgis.PyQt.QtWidgets import QDockWidget

    dock = iface.mainWindow().findChild(QDockWidget, "LayerStyling")
    if dock is None:
        _message(iface, tr("Please press F7 to open the Layer Styling panel."), WARNING)
        return
    dock.setVisible(True)
    dock.raise_()


def enable_labels(iface):
    layer = _work_layer(iface)
    if layer is None:
        return
    from qgis.core import QgsPalLayerSettings, QgsVectorLayerSimpleLabeling

    names = layer.fields().names()
    field = "name" if "name" in names else (names[0] if names else None)
    if field is None:
        _message(iface, tr("The layer has no fields that could be labeled."), WARNING)
        return
    settings = QgsPalLayerSettings()
    settings.fieldName = field
    fmt = settings.format()
    buf = fmt.buffer()
    buf.setEnabled(True)
    buf.setSize(1.0)
    fmt.setBuffer(buf)
    settings.setFormat(fmt)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    layer.triggerRepaint()
    layer.emitStyleChanged()  # an open Layer Styling panel would keep showing (and apply) “No Labels”
    _message(iface, tr("Labeling enabled with field “{}”.").format(field), SUCCESS)


HELPERS = {
    "load_osm": ("Load OpenStreetMap background", load_osm),
    "load_sample_points": ("Create sample point layer", load_sample_points),
    "zoom_full": ("Zoom to all layers", zoom_full),
    "open_dsm": ("Open Data Source Manager", open_dsm),
    "open_layout": ("Open new print layout", open_layout),
    "open_buffer": ("Open buffer tool", open_buffer),
    "open_filter": ("Open filter dialog for the layer", open_filter),
    "clear_filters": ("Remove all filters", clear_filters),
    "open_save_as": ("Open “Save Features As …”", open_save_as),
    "open_new_gpkg": ("Create new GeoPackage layer", open_new_gpkg),
    "open_new_shp": ("Create new shapefile layer", open_new_shp),
    "open_styling": ("Open Layer Styling panel", open_styling),
    "enable_labels": ("Enable labeling automatically", enable_labels),
}


PLUGIN_KEYS = {"plugin", "method", "args", "label", "opens_dialog"}
_ARG_TYPES = (str, int, float, bool, type(None))


def check_entry(entry):
    """Error text for a helper entry of a tour file, or None if it is valid."""
    if isinstance(entry, str):
        return None if entry in HELPERS else "unknown helper: {}".format(entry)
    if not isinstance(entry, dict):
        return "a helper must be a name or an object: {!r}".format(entry)
    unknown = set(entry) - PLUGIN_KEYS
    if unknown:
        return "unknown keys in helper {!r}: {}".format(entry, ", ".join(sorted(unknown)))
    plugin, method = entry.get("plugin"), entry.get("method")
    if not isinstance(plugin, str) or not plugin.strip():
        return "\"plugin\" is missing in helper {!r}".format(entry)
    if not isinstance(method, str) or not method.isidentifier() or method.startswith("_"):
        return "\"method\" must be the name of a public method: {!r}".format(entry)
    args = entry.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, _ARG_TYPES) for a in args):
        return "\"args\" must be a list of texts, numbers, true/false or null: {!r}".format(entry)
    if not isinstance(entry.get("label", ""), str):
        return "\"label\" must be a text: {!r}".format(entry)
    return None


def label(entry):
    if isinstance(entry, dict):
        return entry.get("label") or "{}: {}".format(entry.get("plugin"), entry.get("method"))
    return tr(HELPERS.get(entry, (entry, None))[0])


def hidden_in_dialog(entry):
    """True for helpers that open a dialog: pointless while a modal dialog is open."""
    if isinstance(entry, dict):
        return bool(entry.get("opens_dialog"))
    return str(entry).startswith("open_")


def _loaded_plugin(name):
    """The plugin object of a loaded plugin, by folder or display name."""
    from qgis.utils import pluginMetadata, plugins

    from .content import _norm

    if name in plugins:
        return plugins[name]
    wanted = _norm(name)
    for folder, plugin in plugins.items():
        if wanted in (_norm(folder), _norm(pluginMetadata(folder, "name"))):
            return plugin
    return None


def _run_plugin(entry, iface):
    error = check_entry(entry)
    if error:
        log("Invalid helper entry: " + error, WARNING)
        _message(iface, tr("Invalid helper entry in the tour file (details in the log)."), WARNING)
        return
    name, method = entry["plugin"], entry["method"]
    plugin = _loaded_plugin(name)
    if plugin is None:
        _message(iface, tr("The plugin “{}” is not active (Plugins → Manage and Install Plugins).").format(name),
                 WARNING)
        return
    func = getattr(plugin, method, None)
    if not callable(func):
        _message(iface, tr("The plugin “{}” does not offer the action “{}”.").format(name, method), WARNING)
        return
    try:
        func(*entry.get("args", []))
    except Exception as e:  # an error in the other plugin must not break the tour
        log("Plugin helper {}.{} failed: {!r}".format(name, method, e), WARNING)
        _message(iface, tr("The action of the plugin “{}” failed (details in the log).").format(name), WARNING)


def run(entry, iface, language="de"):
    """Run a helper. ``language`` is the language of the loaded tour; it is passed to helpers
    that accept a ``language`` keyword argument (e.g. for the sample data)."""
    if isinstance(entry, dict):
        _run_plugin(entry, iface)
        return
    found = HELPERS.get(entry)
    if found is None:
        _message(iface, tr("Unknown helper action: {}").format(entry), WARNING)
        return
    func = found[1]
    if "language" in inspect.signature(func).parameters:
        func(iface, language=language)
    else:
        func(iface)
