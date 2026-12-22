# SPDX-License-Identifier: GPL-2.0-or-later
"""Loading, unloading, settings, dock widget, public API."""
import json
import os
import shutil

from base import ROOT, WORK, PluginCase, flush_deleted, iface, module, wait, wait_until
from qgis.core import QgsProject, QgsSettings
from qgis.PyQt.QtCore import QRect, QTimer
from qgis.PyQt.QtWidgets import QApplication, QDockWidget, QMessageBox, QToolBar


def set_raw(key, value):
    QgsSettings().setValue("guided_tour/" + key, value)


class Lifecycle(PluginCase):
    def leftovers(self):
        flush_deleted()
        main = iface.mainWindow()
        overlay = module("highlight").SpotlightOverlay
        return {
            "docks": len(main.findChildren(QDockWidget, "GuidedTourDock")),
            "overlays": len([w for w in main.findChildren(overlay)]),
            "help": len(iface.helpMenu().actions()),
            "menu": len([a for a in iface.pluginMenu().actions() if "Guided Tour" in a.text()]),
            "toolbar": sum(len(t.actions()) for t in main.findChildren(QToolBar)),
        }

    def test_reload_leaves_nothing_behind(self):
        self.plugin.unload()
        wait(100)
        before = self.leftovers()
        self.assertEqual(before["docks"], 0)
        for _ in range(3):
            self.load()
            self.dock.show()
            self.engine.start_full()
            wait(400)
            self.plugin.unload()
            wait(100)
        self.assertEqual(self.leftovers(), before)

    def test_unload_twice(self):
        self.plugin.unload()
        self.plugin.unload()

    def test_unload_before_init(self):
        self.plugin.unload()
        self.plugin = None
        import sys
        plugin = sys.modules[os.path.basename(ROOT)].classFactory(iface)
        plugin.unload()

    def test_unload_during_floating_and_pending_timers(self):
        self.dock.show()
        self.dock.toggle_window_mode()
        self.engine.start_full()
        self.plugin.unload()
        wait(2500)


class PublicApi(PluginCase):
    def test_start_tour(self):
        self.assertTrue(self.plugin.start_tour("qgis"))
        self.assertTrue(self.engine.is_running)
        self.assertTrue(self.plugin.action.isChecked())
        self.assertTrue(self.plugin.start_tour("qgis", "filter"))
        self.assertEqual(self.engine.current_step.topic_id, "filter")

    def test_start_tour_with_wrong_names(self):
        self.assertFalse(self.plugin.start_tour("nope"))
        self.assertFalse(self.plugin.start_tour("qgis", "nope"))
        self.assertFalse(self.engine.is_running)


class Dock(PluginCase):
    def test_action_shows_and_hides(self):
        self.plugin.action.setChecked(True)
        self.assertTrue(self.dock.isVisible())
        self.engine.start_full()
        self.dock.close()
        self.assertFalse(self.engine.is_running)
        self.assertFalse(self.plugin.action.isChecked())

    def test_search(self):
        self.dock.search.setText("puffer")
        shown = [i for i in self.dock._step_items.values() if not i.isHidden()]
        self.assertTrue(0 < len(shown) < 82)
        self.dock.search.setText("xyzxyz")
        self.assertFalse([i for i in self.dock._step_items.values() if not i.isHidden()])
        self.dock.search.setText("")
        self.assertEqual(len([i for i in self.dock._step_items.values() if not i.isHidden()]), 82)

    def test_separate_window_and_back(self):
        self.dock.show()
        self.dock.toggle_window_mode()
        wait(200)
        self.assertTrue(self.dock.isFloating() and self.dock.isVisible())
        self.dock.chk_on_top.setChecked(True)
        wait(100)
        self.assertTrue(self.dock.isVisible())
        self.dock.toggle_window_mode()
        wait(200)
        self.assertFalse(self.dock.isFloating())
        self.assertTrue(self.dock.isVisible())

    def test_font_size_limits(self):
        for _ in range(15):
            self.dock.btn_bigger.click()
        self.assertAlmostEqual(self.dock.font_scale, 2.0)
        for _ in range(15):
            self.dock.btn_smaller.click()
        self.assertAlmostEqual(self.dock.font_scale, 1.0)

    def answer(self, button):
        def click():
            box = QApplication.activeModalWidget()
            if isinstance(box, QMessageBox):
                box.button(button).click()
            else:
                QTimer.singleShot(50, click)
        QTimer.singleShot(50, click)

    def test_reset_progress(self):
        self.plugin.progress.mark("start.menue")
        self.answer(QMessageBox.StandardButton.No)
        self.dock.btn_reset.click()
        self.assertTrue(self.plugin.progress.is_done("start.menue"))
        self.answer(QMessageBox.StandardButton.Yes)
        self.dock.btn_reset.click()
        self.assertFalse(self.plugin.progress.is_done("start.menue"))


class DamagedSettings(PluginCase):
    def reload_with(self, **values):
        self.plugin.unload()
        for key, value in values.items():
            set_raw(key, value)
        self.load()
        self.plugin.action.setChecked(True)
        self.plugin.progress.mark("start.menue")
        self.engine.start_full()
        self.assertTrue(self.engine.is_running)

    def test_progress(self):
        for raw in ("{broken", "5", "null", "[1, \"a\", null]", "[[1]]", "{\"a\": 1}", "\"abc\""):
            with self.subTest(raw=raw):
                self.reload_with(completed_steps=raw)
                self.assertEqual(self.plugin.progress.count(["start.menue"]), 1)

    def test_font_scale(self):
        for raw in ("abc", "", "nan", "inf", "-3", "0", "900"):
            with self.subTest(raw=raw):
                self.reload_with(font_scale=raw)
                self.assertTrue(1.0 <= self.dock.font_scale <= 2.0, self.dock.font_scale)

    def test_window(self):
        self.reload_with(window_mode="true", window_geometry="ä$%&", current_tour="gone")
        wait(200)
        self.assertTrue(self.dock.isVisible())


class DamagedTourFiles(PluginCase):
    """Extra tour files come from users: a broken one must not take the plugin down."""

    def tours(self, files, lang="de"):
        base = os.path.join(WORK, "tours")
        shutil.rmtree(base, ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, "content"), os.path.join(base, "content"))
        for name, data in files.items():
            with open(os.path.join(base, "content", name), "w", encoding="utf-8") as f:
                f.write(data if isinstance(data, str) else json.dumps(data))
        QgsSettings().setValue("locale/userLocale", lang)
        return module("content").load_tours(base)

    def test_broken_files_are_skipped(self):
        step = {"id": "a", "title": "A"}
        broken = {
            "syntax": "{", "empty": "", "a_list": [], "text": "\"x\"", "number": "5",
            "meta_list": {"tour": [1], "topics": []},
            "order": {"tour": {"order": "first"}, "topics": [{"id": "t", "title": "T", "steps": [step]}]},
            "topics_text": {"topics": "x"}, "topics_null": {"topics": None}, "no_topics": {},
            "step_text": {"topics": [{"id": "t", "title": "T", "steps": ["x"]}]},
            "no_title": {"topics": [{"id": "t", "title": "T", "steps": [{"id": "a"}]}]},
        }
        for name, data in broken.items():
            with self.subTest(name=name):
                self.log.clear()
                self.assertEqual([t.id for t in self.tours({name + "_de.json": data})], ["qgis"])
                self.assertTrue([m for m in self.log if name in m], "not reported")

    def test_null_values_are_tolerated(self):
        data = {"tour": {"title": "N"}, "topics": [{"id": "t", "title": "T", "description": None, "steps": [
            {"id": "a", "title": "A", "text": None, "targets": None, "task": None, "helpers": None,
             "keywords": None}]}]}
        tour = [t for t in self.tours({"nulls_de.json": data}) if t.id == "nulls"][0]
        self.plugin.tours.append(tour)
        self.dock.tours.append(tour)
        self.dock.tour_combo.addItem(tour.title, tour.id)
        self.assertTrue(self.plugin.start_tour("nulls"))
        self.dock.search.setText("a")
        wait(300)
        self.assertEqual(self.engine.current_step.id, "a")

    def test_duplicate_tour_id_is_reported(self):
        data = {"tour": {"id": "qgis", "order": 99}, "topics": [{"id": "t", "title": "T", "steps": [
            {"id": "a", "title": "A"}]}]}
        tours = self.tours({"copy_de.json": data})
        self.assertEqual([t.id for t in tours], ["qgis"])
        self.assertEqual(len(tours[0].all_steps()), 82)
        self.assertTrue([m for m in self.log if "qgis" in m])

    def test_languages(self):
        for lang, expected in (("de", "de"), ("de_AT", "de"), ("en_US", "en"), ("fr", "en"), ("nl", "en")):
            self.assertEqual(self.tours({}, lang)[0].language, expected, lang)

    def test_language_fallback_order(self):
        def tour(title):
            return {"tour": {"title": title}, "topics": [{"id": "t", "title": "T", "steps": [
                {"id": "a", "title": "A"}]}]}

        def title(files, lang):
            return next(t.title for t in self.tours(files, lang) if t.id == "x")

        full = {"x_{}.json".format(code): tour(code) for code in ("de", "en", "fr")}
        self.assertEqual(title(full, "fr"), "fr")
        self.assertEqual(title(full, "nl"), "en")
        self.assertEqual(title(dict(full, **{"x_fr.json": "{"}), "fr"), "en")  # damaged file
        self.assertEqual(title(dict(full, **{"x_de.json": "{"}), "de"), "en")
        self.assertEqual(title({"x_de.json": tour("de")}, "fr"), "de")  # only German: better than no tour


class OtherLanguage(PluginCase):
    """A French QGIS: interface, tour and sample data are all English, nothing is mixed."""

    LANGUAGE = "fr"

    def test_everything_is_english(self):
        self.assertEqual(self.dock.btn_full.text(), "Start complete tour")
        self.assertEqual(self.dock.lbl_title.text(), "Welcome to QGIS!")
        self.engine.run_helper("load_sample_points")
        names = [lyr.name() for lyr in QgsProject.instance().mapLayers().values()]
        self.assertEqual(names, ["Sample cities (Tour)"])


class Companion(PluginCase):
    def test_follows_modal_dialog(self):
        from base import run_modal
        from qgis.PyQt.QtWidgets import QDialog
        self.plugin.start_tour("qgis", "filter")
        dlg = QDialog(iface.mainWindow())
        dlg.resize(300, 200)
        start = getattr(dlg, "exec")
        companion = self.plugin.companion
        self.assertTrue(run_modal(start, lambda: companion._panel is not None and companion._panel.isVisible()))
        self.assertTrue(wait_until(lambda: companion._panel is None, 1500))

    def test_nothing_is_cut_off(self):
        """All texts and buttons of all steps fit into the small window, at every font size."""
        from qgis.PyQt.QtWidgets import QDialog, QPushButton
        host = QDialog(iface.mainWindow())
        panel = module("companion").CompanionPanel(host, self.plugin.companion)
        steps = self.dock.content.all_steps()

        class FullHd:  # the virtual test screen is only 600 px high
            @staticmethod
            def availableGeometry():  # noqa: N802
                return QRect(0, 0, 1920, 1040)

        panel.screen = FullHd
        for scale in (1.0, 1.3, 1.6):
            panel.apply_font_scale(scale)
            panel.show()
            for step in steps:
                panel.show_step(step, 0, len(steps), True, "Thema", "waiting")
                flush_deleted()
                wait(5)
                for label in (panel.lbl_title, panel.lbl_task, panel.lbl_status):
                    if label.isVisible():
                        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()), step.id)
                for button in panel.findChildren(QPushButton):
                    self.assertGreaterEqual(button.width(), button.minimumSizeHint().width(), step.id)
        host.close()
