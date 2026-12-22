# SPDX-License-Identifier: GPL-2.0-or-later
"""The complete English tour."""
import tour_walk


class English(tour_walk.TourWalk):
    LANGUAGE = "en"
    REPEAT = "Repeat tour"

    def test_complete_tour(self):
        self.walk()
