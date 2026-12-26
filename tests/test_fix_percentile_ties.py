"""Percentile of a value that ties with several anchors."""
import unittest

from custom_components.usgs_streamflow import streamflow_stats as st
from tests import _ha  # noqa: F401  (side effect: installs HA stubs)


def anchors(*values):
    return dict(zip(st.ANCHOR_PERCENTILES, values, strict=True))


class TestTies(unittest.TestCase):
    def test_usually_dry_stream_reading_zero_is_normal(self):
        dry = anchors(0, 0, 0, 0, 0, 0, 2, 5, 9)
        pct = st.percentile_of(dry, 0)
        self.assertEqual(pct, 37.5)
        self.assertEqual(st.classify(pct)[0], st.CONDITION_NORMAL)

    def test_flat_run_in_the_middle(self):
        flat = anchors(1, 2, 3, 5, 5, 5, 7, 8, 9)
        self.assertEqual(st.percentile_of(flat, 5), 50.0)

    def test_flat_run_at_the_top(self):
        self.assertEqual(st.percentile_of(anchors(1, 2, 3, 4, 5, 9, 9, 9, 9), 9), 87.5)

    def test_constant_record(self):
        self.assertEqual(st.percentile_of(anchors(*[4] * 9), 4), 50.0)

    def test_values_outside_the_record_still_clamp(self):
        dry = anchors(0, 0, 0, 0, 0, 0, 2, 5, 9)
        self.assertEqual(st.percentile_of(dry, -1), 0.0)
        self.assertEqual(st.percentile_of(dry, 10), 100.0)

    def test_untied_record_extremes_are_unchanged(self):
        plain = anchors(1, 2, 3, 4, 5, 6, 7, 8, 9)
        self.assertEqual(st.percentile_of(plain, 1), 0.0)
        self.assertEqual(st.percentile_of(plain, 9), 100.0)

    def test_inversion_mirrors_the_midpoint(self):
        dry = anchors(0, 0, 0, 0, 0, 0, 2, 5, 9)
        self.assertEqual(st.classify(st.percentile_of(dry, 0), invert=True)[1], 62.5)


if __name__ == "__main__":
    unittest.main()
