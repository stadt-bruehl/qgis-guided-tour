# SPDX-License-Identifier: GPL-2.0-or-later
"""Static checks of the tour files, metadata and translations (plain Python, no QGIS)."""
import ast
import configparser
import glob
import json
import os
import re
import sys
import unittest
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("GT_PLUGIN_DIR") or os.path.dirname(HERE))
TARGET_KEYS = {"type", "name", "titles", "texts", "window", "in_dock", "ensure_visible", "depth", "scroll_to",
               "view_class"}
STEP_KEYS = {"id", "title", "text", "targets", "task", "complete_on", "helpers", "keywords"}
VOID = {"br", "hr", "img"}


def source(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def tours():
    for path in sorted(glob.glob(os.path.join(ROOT, "content", "*.json"))):
        with open(path, encoding="utf-8") as f:
            yield os.path.basename(path), json.load(f)


def steps(tour):
    return [s for t in tour["topics"] for s in t["steps"]]


class BalancedHtml(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.errors.append("unexpected </{}>".format(tag))


def html_errors(text):
    parser = BalancedHtml()
    parser.feed(text)
    parser.close()
    return parser.errors + ["<{}> not closed".format(t) for t in parser.stack]


class TourFiles(unittest.TestCase):
    def test_file_names(self):
        for name, _ in tours():
            self.assertRegex(name, r"^.+_[a-z]{2}\.json$")

    def test_ids_are_unique(self):
        for name, tour in tours():
            for ids in ([t["id"] for t in tour["topics"]], [s["id"] for s in steps(tour)]):
                self.assertEqual(len(ids), len(set(ids)), name)

    def test_known_keys_and_types(self):
        target_types = set(re.findall(r'kind == "(\w+)"', source("targets.py")))
        task_types = set(re.findall(r"def _w_(\w+)\(", source("watchers.py")))
        helper_names = set()
        for node in ast.walk(ast.parse(source("helpers.py"))):
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "HELPERS" for t in node.targets):
                helper_names = {k.value for k in node.value.keys}
        self.assertTrue(target_types and task_types and helper_names)
        for name, tour in tours():
            for step in steps(tour):
                with self.subTest(file=name, step=step["id"]):
                    self.assertLessEqual(set(step), STEP_KEYS)
                    self.assertTrue(step["title"].strip() and step["text"].strip())
                    for target in step.get("targets", []):
                        self.assertIn(target["type"], target_types)
                        self.assertLessEqual(set(target), TARGET_KEYS)
                    if step.get("complete_on"):
                        self.assertIn(step["complete_on"]["type"], task_types)
                        self.assertTrue(step.get("task"), "detected task without a task text")
                    for helper in step.get("helpers") or []:
                        if isinstance(helper, str):
                            self.assertIn(helper, helper_names)

    def test_html_is_balanced(self):
        for name, tour in tours():
            texts = [("welcome", tour.get("welcome", "")), ("finished", tour.get("finished", ""))]
            for s in steps(tour):
                texts += [(s["id"], s["text"]), (s["id"], s.get("task") or "")]
            for where, text in texts:
                self.assertEqual(html_errors(text), [], "{} {}".format(name, where))

    def test_languages_have_the_same_steps_and_tasks(self):
        by_tour = {}
        for name, tour in tours():
            by_tour.setdefault(name[:-8], []).append((name, tour))
        for variants in by_tour.values():
            first = variants[0][1]
            for name, other in variants[1:]:
                self.assertEqual([t["id"] for t in first["topics"]], [t["id"] for t in other["topics"]], name)
                for a, b in zip(steps(first), steps(other)):
                    for key in ("id", "complete_on", "helpers"):
                        self.assertEqual(a.get(key), b.get(key), "{} {}".format(name, a["id"]))
                    self.assertEqual([t["type"] for t in a.get("targets", [])],
                                     [t["type"] for t in b.get("targets", [])], "{} {}".format(name, a["id"]))


class Package(unittest.TestCase):
    def test_metadata(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(os.path.join(ROOT, "metadata.txt"), encoding="utf-8")
        meta = parser["general"]
        for key in ("name", "description", "about", "version", "author", "email", "qgisMinimumVersion",
                    "homepage", "tracker", "repository", "icon"):
            self.assertTrue(meta.get(key), key)
        self.assertTrue(os.path.isfile(os.path.join(ROOT, meta["icon"])))
        self.assertRegex(meta["version"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(meta["changelog"], r"(?m)^\s*{}\b".format(re.escape(meta["version"])))
        self.assertIn(meta["version"], source("README.md").splitlines()[0])

    def test_translations_are_complete(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
        import extract_strings

        extract_strings.ROOT = ROOT
        sources = extract_strings.extract()
        for path in glob.glob(os.path.join(ROOT, "tools", "translations", "*.json")):
            with open(path, encoding="utf-8") as f:
                translated = json.load(f)
            self.assertEqual(set(sources) - set(translated), set(), "missing in " + path)
            self.assertEqual(set(translated) - set(sources), set(), "obsolete in " + path)
            for text, translation in translated.items():
                self.assertEqual(re.findall(r"\{\w*\}", text), re.findall(r"\{\w*\}", translation), text)
            lang = os.path.splitext(os.path.basename(path))[0]
            # every translation must have reached the generated .ts file
            from xml.etree import ElementTree
            ts = ElementTree.parse(os.path.join(ROOT, "i18n", "guided_tour_{}.ts".format(lang)))
            built = {m.findtext("source"): m.findtext("translation") for m in ts.iter("message")}
            self.assertEqual(built, translated, "run tools/build_translations.py")


if __name__ == "__main__":
    unittest.main(verbosity=1)
