# SPDX-License-Identifier: GPL-2.0-or-later
"""Targets of the English tour in a QGIS of the same language."""
import target_check


class Targets(target_check.TargetCheck):
    LANGUAGE = "en"

    def test_targets(self):
        # “OpenStreetMap” is inside a collapsed Browser entry until the user opens it
        self.check({"daten.osm": "uses alternative 1"})
