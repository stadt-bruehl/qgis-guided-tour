# SPDX-License-Identifier: GPL-2.0-or-later
"""Flow control: navigation, progress, automatic advance, highlighting."""
from base import PluginCase, module, point_layer, wait, wait_until
from qgis.PyQt.QtWidgets import QDialog, QDockWidget, QListWidget, QPushButton, QVBoxLayout


class Flow(PluginCase):
    def content(self, *steps):
        data = {"tour": {"id": "test"}, "topics": [{"id": "t", "title": "T", "steps": [
            dict({"title": s["id"], "text": "x"}, **s) for s in steps]}]}
        content = module("content").TourContent(data)
        self.dock.tours.append(content)
        self.dock.tour_combo.addItem(content.title, content.id)
        self.assertTrue(self.dock.select_tour("test"))
        return content

    def current(self):
        step = self.engine.current_step
        return step.id if step else None

    def test_next_back_finish(self):
        self.content({"id": "a"}, {"id": "b"})
        finished = []
        self.engine.tourFinished.connect(finished.append)
        self.engine.start_full()
        self.assertEqual(self.current(), "a")
        self.engine.prev()
        self.assertEqual(self.current(), "a")
        self.engine.next()
        self.assertEqual(self.current(), "b")
        self.engine.prev()
        self.engine.next()
        self.engine.next()
        self.assertEqual(finished, ["full"])
        self.assertFalse(self.engine.is_running)
        for call in (self.engine.next, self.engine.prev, self.engine.reshow, self.engine.stop):
            call()  # harmless without a running tour

    def test_resume_at_first_open_step(self):
        self.content({"id": "a"}, {"id": "b"}, {"id": "c"})
        self.engine.start_full()
        self.engine.next()
        self.engine.stop()
        self.engine.start_full()
        self.assertEqual(self.current(), "b")

    def test_task_advances_automatically(self):
        self.content({"id": "a", "task": "x", "complete_on": {"type": "layer_added"}}, {"id": "b"})
        self.engine.set_auto_advance(True)
        self.engine.start_full()
        self.add(point_layer())
        self.assertTrue(wait_until(lambda: self.current() == "b", 3000))
        self.assertTrue(self.plugin.progress.is_done("a"))

    def test_returning_to_a_step_cancels_pending_advance(self):
        """Task done, Next, Back within 1.8 s: the step must stay open for reading."""
        self.content({"id": "a", "task": "x", "complete_on": {"type": "layer_added"}}, {"id": "b"})
        self.engine.set_auto_advance(True)
        self.engine.start_full()
        self.add(point_layer())
        self.assertTrue(wait_until(lambda: self.plugin.progress.is_done("a")))
        self.engine.next()
        self.engine.prev()
        self.assertEqual(self.current(), "a")
        wait(2200)
        self.assertEqual(self.current(), "a")

    def test_switching_auto_advance_off_cancels_pending_advance(self):
        self.content({"id": "a", "task": "x", "complete_on": {"type": "layer_added"}}, {"id": "b"})
        self.engine.set_auto_advance(True)
        self.engine.start_full()
        self.add(point_layer())
        self.assertTrue(wait_until(lambda: self.plugin.progress.is_done("a")))
        self.dock.chk_auto.setChecked(False)
        wait(2200)
        self.assertEqual(self.current(), "a")

    def test_already_fulfilled_task_is_done_but_waits_for_the_reader(self):
        """Panel already open: the task counts as done, without rushing on to the next step."""
        dock = self.engine.resolver.find_by_name(QDockWidget, "LayerStyling")
        dock.show()
        try:
            self.content({"id": "a", "task": "x", "complete_on": {"type": "dock_shown", "name": "LayerStyling"}},
                         {"id": "b"})
            self.engine.set_auto_advance(True)
            self.engine.start_full()
            self.assertTrue(wait_until(lambda: self.plugin.progress.is_done("a"), 1500), "task can never be done")
            wait(2200)
            self.assertEqual(self.current(), "a")
        finally:
            dock.hide()

    def test_missing_target_is_reported_and_found_later(self):
        self.content({"id": "a", "targets": [{"type": "window", "window": "gtLater"}]})
        self.dock.show()
        self.engine.start_full()
        self.assertTrue(wait_until(lambda: self.dock.lbl_missing.isVisibleTo(self.dock), 4000))
        dlg = QDialog()
        dlg.setObjectName("gtLater")
        dlg.resize(300, 200)
        dlg.show()
        self.assertTrue(wait_until(lambda: self.engine.overlay.target() is not None, 2000))
        self.assertFalse(self.dock.lbl_missing.isVisibleTo(self.dock))
        dlg.close()
        wait(700)
        self.assertIsNone(self.engine.overlay.target())

    def test_scroll_to_target_leaves_the_user_in_control(self):
        self.content({"id": "a", "targets": [{"type": "item", "window": "gtList", "texts": ["Eintrag 90"],
                                              "scroll_to": True}]})
        dlg = QDialog()
        dlg.setObjectName("gtList")
        entries = QListWidget()
        entries.addItems(["Eintrag {}".format(i) for i in range(100)])
        QVBoxLayout(dlg).addWidget(entries)
        dlg.resize(300, 200)
        dlg.show()
        self.engine.start_full()
        self.assertTrue(wait_until(lambda: self.engine.overlay.target() is not None))
        self.assertGreater(entries.verticalScrollBar().value(), 0)
        entries.scrollToTop()  # the user looks around: do not pull the list back
        wait(1500)
        self.assertEqual(entries.verticalScrollBar().value(), 0)
        dlg.close()

    def test_target_deleted_while_highlighted(self):
        self.content({"id": "a", "targets": [{"type": "button", "window": "gtGone", "texts": ["Knopf"]},
                                             {"type": "canvas"}]})
        dlg = QDialog()
        dlg.setObjectName("gtGone")
        QVBoxLayout(dlg).addWidget(QPushButton("Knopf"))
        dlg.show()
        self.engine.start_full()
        self.assertTrue(wait_until(lambda: self.engine.overlay.target() is not None))
        from qgis.PyQt import sip
        sip.delete(dlg)
        wait(1500)
        self.assertIsNotNone(self.engine.overlay.target(), "no fallback to the next alternative")

    def test_broken_target_does_not_flood_the_log(self):
        self.content({"id": "a", "targets": [{"type": "item", "texts": ["zzz"], "depth": "deep"}]})
        self.engine.start_full()
        wait(4500)
        self.assertGreaterEqual(len(self.log), 1)
        self.assertLessEqual(len(self.log), 3, "log is flooded")
