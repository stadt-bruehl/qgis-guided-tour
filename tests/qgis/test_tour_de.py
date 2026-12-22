# SPDX-License-Identifier: GPL-2.0-or-later
"""The complete German tour."""
import tour_walk


class German(tour_walk.TourWalk):
    LANGUAGE = "de"
    REPEAT = "Tour wiederholen"

    def test_complete_tour(self):
        self.walk()
