# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
"""Loads the tour content (topics and steps) from content/<tour>_<language>.json.

There can be several tours (e.g. ``tour_de.json`` for QGIS and
``my_plugin_de.json`` for another plugin). Each file is a
separate tour; the dock widget offers a selection at the top.

JSON file structure::

    {
      "tour": {                          # optional – information about the tour itself
        "id": "qgis",                    # unique ID (default: file name)
        "title": "QGIS basics",          # name in the tour selection
        "welcome_title": "Welcome …",    # heading of the start page
        "order": 10,                     # order in the selection
        "requires_plugin": "my_plugin"  # only offer if the plugin is installed
      },
      "welcome": "<html>…",              # start page text in the dock widget
      "finished": "<html>…",             # text shown after the complete tour
      "topics": [
        {
          "id": "navigation",
          "title": "Navigating the map",
          "description": "Short description (tooltip)",
          "steps": [
            {
              "id": "navigation.pan",
              "title": "Pan the map",
              "text": "<p>Explanation (HTML allowed)</p>",
              "targets": [ {"type": "action", "name": "actionPan"} ],
              "task": "Optional task for the user",
              "complete_on": {"type": "map_tool", "action": "actionPan"},
              "helpers": ["load_osm"],
              "keywords": ["pan", "move"]
            }
          ]
        }
      ]
    }

``targets`` is a list of alternatives – the first one found in the current
interface is highlighted (see targets.py).
``complete_on`` describes how to detect that the task is done
(see watchers.py). ``helpers`` are buttons that e.g. load sample data or call a method of
another plugin (see helpers.py).
"""

import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Union

from .compat import WARNING, log
from .translate import language

logger = logging.getLogger(__name__)


@dataclass
class Step:
    id: str
    title: str
    text: str
    topic_id: str
    targets: List[dict] = field(default_factory=list)
    task: str = ""
    complete_on: Optional[dict] = None
    helpers: List[Union[str, dict]] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)

    def search_text(self):
        plain = re.sub(r"<[^>]+>", " ", self.text)
        return " ".join([self.title, plain, self.task, " ".join(self.keywords)]).lower()


@dataclass
class Topic:
    id: str
    title: str
    description: str = ""
    steps: List[Step] = field(default_factory=list)

    def search_text(self):
        return (self.title + " " + self.description).lower()


def _typed(node, key, kind, where):
    """``node[key]`` – a missing or null value gives an empty ``kind``, a wrong type an error."""
    value = node.get(key)
    if value is None:
        return kind()
    if not isinstance(value, kind):
        raise ValueError("\"{}\" in {} must be of type {}".format(key, where, kind.__name__))
    return value


def _objects(node, key, where):
    """List of JSON objects."""
    values = _typed(node, key, list, where)
    if not all(isinstance(v, dict) for v in values):
        raise ValueError("\"{}\" in {} must contain only objects".format(key, where))
    return values


class TourContent:
    """Raises KeyError, TypeError or ValueError if the tour file has a wrong structure."""

    def __init__(self, data, default_id="tour", language="de"):
        if not isinstance(data, dict):
            raise ValueError("a tour file must contain a JSON object")
        meta = _typed(data, "tour", dict, "the tour file")
        self.id = meta.get("id") or default_id
        # language of the loaded file (e.g. "de", "en") – helpers use it for the sample data
        self.language = language
        self.title = meta.get("title") or "QGIS basics"
        self.welcome_title = meta.get("welcome_title") or "Welcome to QGIS!"
        self.order = int(meta.get("order", 50))
        self.requires_plugin = meta.get("requires_plugin") or ""
        self.welcome = _typed(data, "welcome", str, "the tour file")
        self.finished = _typed(data, "finished", str, "the tour file")
        self.topics = []
        self._steps = {}
        for t in _objects(data, "topics", "the tour file"):
            topic = Topic(id=str(t["id"]), title=str(t["title"]))
            where = "topic " + topic.id
            topic.description = _typed(t, "description", str, where)
            for s in _objects(t, "steps", where):
                where = "step {}".format(s["id"])
                step = Step(
                    id=str(s["id"]),
                    title=str(s["title"]),
                    text=_typed(s, "text", str, where),
                    topic_id=topic.id,
                    targets=_objects(s, "targets", where),
                    task=_typed(s, "task", str, where),
                    complete_on=_typed(s, "complete_on", dict, where) or None,
                    helpers=_typed(s, "helpers", list, where),
                    keywords=[str(k) for k in _typed(s, "keywords", list, where)],
                )
                if step.id in self._steps:
                    log("Duplicate step ID in the tour content: {}".format(step.id), WARNING)
                self._steps[step.id] = step
                topic.steps.append(step)
            if topic.steps:
                self.topics.append(topic)
        if not self.topics:
            raise ValueError("the tour has no steps")

    def all_steps(self):
        return [s for t in self.topics for s in t.steps]

    def step(self, step_id):
        return self._steps.get(step_id)

    def topic(self, topic_id):
        for t in self.topics:
            if t.id == topic_id:
                return t
        return None


def _norm(name):
    """'Layer-Verwaltung', 'layer_verwaltung', 'LayerVerwaltung' -> 'layerverwaltung'."""
    return re.sub(r"[\s_\-]+", "", str(name)).lower()


def _plugin_available(name):
    """True if a plugin with this folder name OR display name is installed.

    Case, spaces, '_' and '-' are ignored. Several alternatives are possible
    with '|', e.g. "my_plugin|my_plugin_alt".
    """
    if not name:
        return True
    try:
        from qgis.utils import available_plugins, pluginMetadata, plugins
    except Exception:
        return True
    installed = set()
    for folder in set(plugins) | set(available_plugins):
        installed.add(_norm(folder))
        meta_name = pluginMetadata(folder, "name")
        if meta_name == "__error__":
            logger.debug("No metadata name for plugin '%s'", folder)
        else:
            installed.add(_norm(meta_name))
    wanted = [_norm(n) for n in str(name).split("|") if n.strip()]
    found = any(w in installed for w in wanted)
    if not found:
        log("Tour skipped: plugin '{}' not found (installed: {})".format(
            name, ", ".join(sorted(set(plugins) | set(available_plugins)))), WARNING)
    return found


def load_tours(plugin_dir):
    """All tours from content/ – per tour the file in the QGIS UI language, else English.

    The language is the same one the UI strings use (see translate.language()). If the file
    in that language cannot be loaded, the English file is tried. A tour that
    exists only in German is still offered to everybody rather than hidden.
    """
    content_dir = os.path.join(plugin_dir, "content")
    lang = language()
    files = {}  # tour name -> {language: path}
    for name in sorted(os.listdir(content_dir)):
        m = re.match(r"^(.+)_([a-z]{2})\.json$", name)
        if m:
            files.setdefault(m.group(1), {})[m.group(2)] = os.path.join(content_dir, name)
    tours = []
    for base, variants in files.items():
        tour = None
        # user language first; if that file is missing or broken, fall back to English
        # (German comes last, for tours without an English file)
        for candidate in dict.fromkeys([lang, "en", "de"]):
            path = variants.get(candidate)
            if path is None:
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    tour = TourContent(json.load(f), default_id=base, language=candidate)
                break
            except (OSError, ValueError, KeyError, TypeError) as e:
                log("Tour {} could not be loaded: {}".format(path, e), WARNING)
        if tour is None:
            continue
        if _plugin_available(tour.requires_plugin):
            tours.append(tour)
    if not tours:
        raise FileNotFoundError("No tour content found in {}".format(content_dir))
    tours.sort(key=lambda t: (t.order, t.title.lower()))
    unique = {}
    for tour in tours:
        if tour.id in unique:  # the tour selection and start_tour() need unique IDs
            log("Tour “{}” skipped: the ID '{}' is already used by “{}”".format(
                tour.title, tour.id, unique[tour.id].title), WARNING)
        else:
            unique[tour.id] = tour
    return list(unique.values())


def load_content(plugin_dir):
    """First (main) tour – for backward compatibility."""
    return load_tours(plugin_dir)[0]
