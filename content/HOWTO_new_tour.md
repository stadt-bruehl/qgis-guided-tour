# How to create a new tour package

A tour is one JSON file in this folder. The plugin finds it automatically – no Python code
needs to be changed. The reference documentation lives in the docstrings of `content.py`
(file format), `targets.py` (target types) and `watchers.py` (task types).

## 1. Create the file

File name: `<tourname>_<language>.json`

- `<tourname>`: any name, e.g. `processing`
- `<language>`: two lowercase letters, e.g. `de`, `en`

Other file names (including this `.md` file) are ignored.

Per tour the plugin loads the file in the QGIS user interface language (the QGIS language override
in *Settings → Options → General*, otherwise the system language). If that file does not exist or
cannot be loaded, it falls back to `_en`. Only if there is no `_en` file either, `_de` is used, so
that a tour written only in German is not hidden. So always provide the `_en` file, plus a file for
every other language you want to support.

Files are read once when the plugin starts. Restart QGIS (or reload the plugin) after
adding or changing a file.

## 2. Minimal structure

```json
{
  "tour": {
    "id": "processing",
    "title": "Processing basics",
    "welcome_title": "Welcome to Processing!",
    "order": 20
  },
  "welcome": "<p>HTML shown on the start page.</p>",
  "finished": "<p>HTML shown after the complete tour.</p>",
  "topics": [
    {
      "id": "toolbox",
      "title": "The Processing Toolbox",
      "description": "Short description (tooltip)",
      "steps": [
        {
          "id": "toolbox.open",
          "title": "Open the toolbox",
          "text": "<p>Explanation. <b>HTML</b> is allowed.</p>",
          "targets": [
            {"type": "dock", "name": "ProcessingToolbox"}
          ],
          "task": "Open the Processing Toolbox.",
          "complete_on": {"type": "dock_shown", "name": "ProcessingToolbox"},
          "helpers": [],
          "keywords": ["processing", "toolbox"]
        }
      ]
    }
  ]
}
```

### The `tour` block (optional)

| Key | Meaning | Default |
|---|---|---|
| `id` | Unique ID of the tour | file name without `_<language>.json` |
| `title` | Name in the tour selection | `QGIS basics` |
| `welcome_title` | Heading of the start page | `Welcome to QGIS!` |
| `order` | Position in the selection (lower = earlier) | `50` |
| `requires_plugin` | Only offer the tour if this plugin is installed | none |

`requires_plugin` accepts a plugin folder name or display name. Case, spaces, `_` and `-`
are ignored. Alternatives are separated with `|`, e.g. `"my_plugin|my_plugin_alt"`.

The selection at the top of the dock only appears if more than one tour is available.

### Topics and steps

- Topics group steps. Every topic and step needs a unique `id`. Step IDs must be unique
  across the whole tour (a duplicate is reported in the QGIS log). A common scheme is
  `<topic>.<step>`.
- Required for a step: `id`, `title`. All other keys are optional.

| Step key | Meaning |
|---|---|
| `text` | Explanation (HTML) |
| `targets` | List of alternatives to highlight – the first one found wins |
| `task` | Task shown to the user |
| `complete_on` | How the plugin detects that the task is done |
| `helpers` | Buttons that perform an action (e.g. load sample data) |
| `keywords` | Extra search terms for the search box |

A step without `complete_on` is an info step: it counts as done when the user clicks *Next*.

## 3. Targets (what is highlighted)

`targets` is a list. Put the best candidate first and fallbacks after it. The highlight
jumps to a better alternative as soon as it appears (e.g. when a dialog opens).

| `type` | Finds | Typical keys |
|---|---|---|
| `canvas` | the map view | – |
| `dock` | a panel | `name` = objectName, e.g. `Layers`, `Browser`, `ProcessingToolbox`, `LayerStyling` |
| `toolbar` | a toolbar | `name`, e.g. `mMapNavToolBar` |
| `action` | a tool button | `name` = iface method, e.g. `actionPan` |
| `menu` | a main menu | `name` (objectName) and/or `titles` (visible titles, e.g. `["Projekt", "Project"]`) |
| `menubar`, `statusbar` | the bars | – |
| `object` | any widget | `name` = objectName |
| `class` | first visible widget of a Qt class | `name` = class, optional `texts` |
| `window` | a whole window | `window` |
| `item` | entry in a list/tree | `texts`, optional `depth`, `scroll_to`, `view_class` |
| `button` | a button | `texts` (label or tooltip) |
| `tour_dock` | this plugin's dock | – |

Optional keys for every target:

- `"window": "<Qt class or objectName>"` – search only in that window or dialog. If it is not
  open, the target counts as not found and the next alternative is used.
- `"in_dock": "<objectName>"` – search only inside that panel.
- `"scroll_to": true` (type `item`) – scroll the list to the entry, once per step.
- `"ensure_visible": false` – do not show a hidden panel or toolbar automatically.

Texts are matched exactly first, then as a substring, ignoring case and `&`.
List several spellings in `texts` and `titles` to support several QGIS languages.

## 4. Task detection (`complete_on`)

| `type` | Done when … |
|---|---|
| `action_triggered` | the action `{"action": "…"}` is triggered |
| `map_tool` | the map tool `{"action": "…"}` is active |
| `extent_changed` | the map extent changes |
| `layer_added` | a layer is added |
| `current_layer_changed` | another layer is selected |
| `visibility_changed` | a layer checkbox is toggled |
| `selection_changed` | the feature selection changes |
| `editing_toggled` | editing is toggled; optional `"state": true/false` |
| `project_saved` | the project is saved |
| `dock_shown` | the panel `{"name": "…"}` is shown (at once if already open) |
| `layout_opened` | a print layout window opens |
| `window_opened` / `window_closed` | `{"window": "…"}` opens (at once if already open) / closes |
| `item_selected` | an entry is selected (`window`/`in_dock`, `texts`) |
| `text_entered` | text is typed into an input field (`window`/`in_dock`, `texts`) |
| `button_checked` | a toggle button is switched (`in_dock`, `texts`, `state`) |
| `context_menu` | a context menu opens (`in_dock`) |
| `layout_item_added` | an item is added to the layout (`item_type`, e.g. `QgsLayoutItemMap`) |
| `layer_filtered` | a filter is set; `{"state": false}` = removed |
| `labels_enabled` | labeling is enabled for a layer |

Some types use polling every 400 ms; the exact list is in `watchers.py`.

The polling types accept `"in_class": "<Qt class>"` in addition to `window` and `in_dock`: only
the first visible widget of that class is searched (e.g. `"in_class": "QgsLocatorWidget"` for
the locator bar). Without any of the three, `text_entered` looks at every visible input field of
the main window.

## 5. Helpers

`helpers` is a list of IDs (or objects that call another plugin, see below). Each becomes a button below the step text. Available IDs
(see `helpers.py`):

`load_osm`, `load_sample_points`, `zoom_full`, `open_dsm`, `open_layout`, `open_buffer`,
`open_filter`, `clear_filters`, `open_save_as`, `open_new_gpkg`, `open_new_shp`,
`open_styling`, `enable_labels`

Helpers whose ID starts with `open_` are hidden while a modal dialog is open.
A new helper needs a function and an entry in the `HELPERS` dictionary in `helpers.py`. The function
receives `iface`; if it also accepts a `language` keyword argument, it gets the language of the
loaded tour file (e.g. `de`, `en`).

`load_sample_points` creates the sample layer in the tour language: German tour → `Beispielstädte (Tour)`
with the fields `name`, `einwohner`, `typ`; English tour → `Sample cities (Tour)` with `name`,
`population`, `type`. Use these names in texts and targets of the matching language. For another
language add an entry to `_SAMPLE_TEXT` in `helpers.py` (otherwise the English names are used).

### Calling another plugin

A tour for your own plugin can offer a button that calls a method of that plugin, e.g. to open
its panel. Instead of an ID, put an object into `helpers`:

```json
"helpers": [
  {"plugin": "my_plugin", "method": "open_for_tour", "args": [true],
   "label": "Open My Plugin"}
]
```

| Key | Meaning |
|---|---|
| `plugin` | Folder name or display name of the plugin (case, spaces, `_` and `-` ignored) |
| `method` | Method of the plugin object, i.e. the object your `classFactory` returns |
| `args` | Optional: arguments, only texts, numbers, `true`/`false` and `null` |
| `label` | Button text. Write it in the language of the tour file; it is not translated |
| `opens_dialog` | Optional: `true` hides the button while a modal dialog is open (like the `open_*` helpers) |

Rules:

- The plugin must be loaded. Otherwise the button shows a hint to activate it. Combine the
  helper with `requires_plugin` in the `tour` block so the tour only appears where the plugin
  is installed.
- Methods whose name starts with `_` cannot be called.
- If the method raises an exception, the tour shows a hint and writes the details to the
  QGIS log; the tour continues.
- The method name becomes an interface of your plugin: if you rename the method, the button
  stops working. Best offer a dedicated, stable method for the tour, e.g.:

```python
class MyPlugin:
    def open_for_tour(self):
        """Called by the Guided Tour; keep the name stable."""
        self.dock.show()
        self.dock.raise_()
```

`tools/smoke_test.py` checks the helper entries of all tour files (unknown IDs, missing or
invalid keys).

## 6. Checklist

1. The file name matches `<tourname>_<language>.json` and the JSON is valid. A file with a wrong
   structure is skipped; the reason is in the QGIS log. `python3 tests/run_tests.py content`
   checks all files without QGIS.
2. All `id` values are unique, also the tour `id` across all tours (a second tour with the same
   `id` is skipped).
3. Every target has a fallback if the element may be hidden or in a dialog.
4. Technical names (objectNames, class names) match your QGIS version. Elements that are
   not found are reported in the dock; the tour continues anyway.
5. Restart QGIS and check the QGIS log (message panel, tab *Guided Tour*) for warnings such
   as `Tour … could not be loaded` or `Duplicate step ID`.
