import unittest

from server.camera_layout import clean_layout

FOUR = {1, 2, 3, 4}


class CameraLayoutTest(unittest.TestCase):
    def test_four_lenses_as_on_the_device(self):
        """A four-lens camera: left, middle, right in a row, the lower one under the middle; a cell stays empty."""
        layout = {"columns": 3, "lenses": [{"channel": 2, "x": 0, "y": 0, "w": 1}, {"channel": 1, "x": 1, "y": 0, "w": 1},
                                           {"channel": 3, "x": 2, "y": 0, "w": 1}, {"channel": 4, "x": 1, "y": 1, "w": 1}]}
        self.assertEqual(clean_layout(layout, FOUR), layout)

    def test_two_lenses_wide_and_stacked(self):
        layout = {"columns": 2, "lenses": [{"channel": 2, "x": 0, "y": 0, "w": 2}, {"channel": 1, "x": 0, "y": 1, "w": 2}]}
        self.assertEqual(clean_layout(layout, {1, 2}), layout)

    def test_refused(self):
        lens = lambda channel, x=0, y=0, w=1: {"channel": channel, "x": x, "y": y, "w": w}  # noqa: E731
        for layout, channels in [
            ({"columns": 2, "lenses": [lens(1), lens(2)]}, {1, 2}),  # one place
            ({"columns": 2, "lenses": [lens(1, w=2), lens(2, x=1, y=1, w=2)]}, {1, 2}),  # outside
            ({"columns": 2, "lenses": [lens(1), lens(1, x=1)]}, {1, 2}),  # repeated
            ({"columns": 2, "lenses": [lens(1)]}, {1, 2}),  # one missing
            ({"columns": 2, "lenses": [lens(1), lens(3, x=1)]}, {1, 2}),  # not a lens of it
            ({"columns": 7, "lenses": [lens(1), lens(2, x=1)]}, {1, 2}),  # too many columns
            ({"columns": 2, "lenses": [lens(1), {**lens(2, x=1), "x": "1"}]}, {1, 2}),  # not a number
            ({"columns": 2, "lenses": [lens(1), lens(2, x=1)], "extra": 1}, {1, 2}),
            ({"columns": 1, "lenses": [lens(1)]}, {1}),  # one lens: nothing to arrange
            ({"columns": 2, "lenses": [lens(1), lens(2, y=12)]}, {1, 2}),
            ("2x2", {1, 2}),
        ]:
            with self.subTest(layout=layout), self.assertRaises(ValueError):
                clean_layout(layout, channels)


if __name__ == "__main__":
    unittest.main()
