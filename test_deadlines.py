import json
from pathlib import Path
import subprocess
import sys
import unittest

from deadlines import analyse, compare_rates, frame_bits


def frame(identifier, data_bytes=8, period_us=1000, deadline_us=500):
    return dict(id=identifier, data_bytes=data_bytes, period_us=period_us, deadline_us=deadline_us)


def schedule(*frames, bitrate=500000):
    return analyse(dict(frames=list(frames), bitrate_bps=bitrate))["frames"]


class DeadlineTests(unittest.TestCase):
    def test_frame_stuffing_and_intermission(self):
        self.assertEqual(frame_bits(0), 55)
        self.assertEqual(frame_bits(8), 135)

    def test_largest_lower_priority_frame_can_already_be_on_wire(self):
        high, medium, low = schedule(frame(8, 1), frame(9, 8), frame(2, 0))
        self.assertEqual([f["id"] for f in (high, medium, low)], [2, 8, 9])
        self.assertEqual(high["lower_priority_blocking_bits"], 135)
        self.assertEqual(high["response_bound_us"], 380)
        self.assertEqual(low["lower_priority_blocking_bits"], 0)
        self.assertEqual(low["queue_blocking_bits"], 135)

    def test_periodic_interference_keeps_releasing_during_wait(self):
        # At 1 Mbit/s, the 55-bit high priority frame releases every 80 us.
        # 135 us of blocking admits releases at 0, 80, 160, 240 and 320 us.
        _, target, _ = schedule(
            frame(1, 0, period_us=80, deadline_us=80),
            frame(2, 8, period_us=10000, deadline_us=800),
            frame(3), bitrate=1000000,
        )
        # The recurrence reaches 410, which then admits a sixth release at 400.
        self.assertEqual(target["response_bound_us"], 600)

    def test_release_at_arbitration_boundary_counts(self):
        # Lower priority frame blocks exactly 55 us. The higher priority frame
        # is released both at 0 and at subsequent arbitration boundaries.
        _, target, _ = schedule(
            frame(1, 0, period_us=55, deadline_us=55),
            frame(2, 0, period_us=400, deadline_us=400),
            frame(3, 0), bitrate=1000000,
        )
        self.assertEqual(target["status"], "unproven")
        self.assertIsNone(target["response_bound_us"])

    def test_fractional_microseconds_round_once(self):
        target, = schedule(frame(1, 0), bitrate=420000)
        self.assertEqual(target["response_bound_us"], 262)

    def test_deadline_equality_and_duplicate_identifier(self):
        target, = schedule(frame(1, 0, deadline_us=220))
        self.assertEqual(target["status"], "covered")
        with self.assertRaises(ValueError):
            schedule(frame(1), frame(1))
        with self.assertRaises(ValueError):
            schedule(frame(1, period_us=499))

    def test_rate_comparison_keeps_only_distinct_rates_and_reports_failures(self):
        model = json.loads(Path("synthetic.json").read_text())
        result = compare_rates(model, [1000000, 500000, 500000, 750000], analyse(model))
        self.assertEqual(result["candidates"], [
            {"bitrate_bps": 500000, "unproven_ids": [16, 64]},
            {"bitrate_bps": 750000, "unproven_ids": []},
            {"bitrate_bps": 1000000, "unproven_ids": []},
        ])
        self.assertEqual(result["lowest_passing_bitrate_bps"], 750000)
        self.assertIsNone(compare_rates(model, [500000], analyse(model))["lowest_passing_bitrate_bps"])

    def test_cli_returns_unproven_and_machine_readable_evidence(self):
        result = subprocess.run([sys.executable, "deadlines.py", str(Path("synthetic.json"))],
                                capture_output=True, text=True, check=False, timeout=5)
        self.assertEqual(result.returncode, 1, result.stderr)
        outcomes = json.loads(result.stdout)["frames"]
        self.assertEqual([(row["id"], row["status"]) for row in outcomes],
                         [(16, "unproven"), (64, "unproven"), (512, "covered")])
