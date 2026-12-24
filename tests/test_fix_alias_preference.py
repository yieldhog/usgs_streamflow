"""Series sharing a canonical code must be chosen the same way every poll."""
import unittest

from custom_components.usgs_streamflow import client as usgs
from tests import _ha  # noqa: F401  (side effect: installs HA stubs)

NOW = usgs._parse_iso_datetime("2026-06-11T04:00:00Z")
HOUR_AGO = usgs._parse_iso_datetime("2026-06-11T03:00:00Z")
DEAD = usgs._parse_iso_datetime("2019-01-01T00:00:00Z")


def pick(*candidates):
    """The value chosen, checked to be the same in either listing order."""
    forward = usgs._pick_reading(list(candidates))
    assert forward == usgs._pick_reading(list(reversed(candidates)))
    return forward.value


class TestPickReading(unittest.TestCase):
    def test_canonical_code_beats_an_alias_slightly_newer(self):
        self.assertEqual(
            pick(
                ("62614", usgs.Reading(660.0, HOUR_AGO)),
                ("62615", usgs.Reading(659.0, NOW)),
            ),
            660.0,
        )

    def test_aliases_have_a_fixed_order(self):
        self.assertEqual(
            pick(
                ("00062", usgs.Reading(1.0, NOW)),
                ("62615", usgs.Reading(2.0, NOW)),
            ),
            1.0,
        )

    def test_a_dead_preferred_series_loses(self):
        self.assertEqual(
            pick(
                ("62614", usgs.Reading(660.0, DEAD)),
                ("62615", usgs.Reading(659.0, NOW)),
            ),
            659.0,
        )

    def test_same_code_takes_the_newest(self):
        self.assertEqual(
            pick(
                ("00060", usgs.Reading(1.0, HOUR_AGO)),
                ("00060", usgs.Reading(2.0, NOW)),
            ),
            2.0,
        )

    def test_exact_tie_is_stable(self):
        self.assertEqual(
            pick(
                ("00010", usgs.Reading(1.0, NOW, time_series_id="b")),
                ("00010", usgs.Reading(2.0, NOW, time_series_id="a")),
            ),
            2.0,
        )

    def test_legacy_parser_uses_it(self):
        def series(code, value):
            return {
                "variable": {"variableCode": [{"value": code}]},
                "values": [
                    {"value": [{"value": value, "dateTime": "2026-06-11T03:00:00Z"}]}
                ],
            }

        for listed in (("62614", "62615"), ("62615", "62614")):
            data = {
                "value": {
                    "timeSeries": [
                        series(code, "660" if code == "62614" else "659")
                        for code in listed
                    ]
                }
            }
            readings = usgs.LegacyClient._parse_latest(data).readings
            self.assertEqual(readings["62614"].value, 660.0)


if __name__ == "__main__":
    unittest.main()
