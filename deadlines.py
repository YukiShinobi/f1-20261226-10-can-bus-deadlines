"""Conservative response-time bounds for periodic Classical CAN frames."""
import argparse
import json
from pathlib import Path
import sys


def bounded_int(value, label, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{label} must be an integer in [{lower}, {upper}]")
    return value


def frame_bits(data_bytes):
    # From SOF through the CRC sequence, including the identifier and control fields.
    stuffable = 34 + 8 * data_bytes
    # CRC delimiter, ACK slot + delimiter, EOF and three intermission bits.
    return stuffable + (stuffable - 1) // 4 + 13


def load_model(model):
    bitrate = bounded_int(model["bitrate_bps"], "bitrate_bps", 1, 1_000_000)
    frames = model["frames"]
    if not isinstance(frames, list) or not 1 <= len(frames) <= 128:
        raise ValueError("frames must be a list of 1 to 128 entries")
    normalized = []
    ids = set()
    for frame in frames:
        identifier = bounded_int(frame["id"], "id", 0, 0x7FF)
        if identifier in ids:
            raise ValueError(f"duplicate identifier: {identifier}")
        ids.add(identifier)
        data_bytes = bounded_int(frame["data_bytes"], "data_bytes", 0, 8)
        period = bounded_int(frame["period_us"], "period_us", 1, 10_000_000)
        deadline = bounded_int(frame["deadline_us"], "deadline_us", 1, period)
        normalized.append((identifier, frame_bits(data_bytes), period, deadline))
    return bitrate, sorted(normalized)


def analyse(model):
    bitrate, frames = load_model(model)
    # Scale time by bitrate so each wire bit is exactly 1_000_000 units.
    # This avoids rounding each frame or shifting release boundaries in the recurrence.
    bit_unit = 1_000_000
    result = []
    higher = []
    lower_max = [0] * len(frames)
    for i in range(len(frames) - 2, -1, -1):
        lower_max[i] = max(frames[i + 1][1], lower_max[i + 1])

    for (identifier, bits, period, deadline), blocking_bits in zip(frames, lower_max):
        transmit = bits * bit_unit
        # A preceding instance can push through the queue even when no lower ID blocks.
        blocking = max(blocking_bits, bits) * bit_unit
        budget = deadline * bitrate
        wait = blocking
        while wait + transmit <= budget:
            # Include one extra bit time to cover release at the arbitration boundary.
            total = blocking + sum(
                ((wait + bit_unit + other_period - 1) // other_period) * duration
                for duration, other_period in higher
            )
            if total == wait:
                break
            wait = total

        span = wait + transmit
        proved = span <= budget
        result.append({
            "id": identifier,
            "frame_bits": bits,
            "lower_priority_blocking_bits": blocking_bits,
            "queue_blocking_bits": blocking // bit_unit,
            "deadline_us": deadline,
            "response_bound_us": (span + bitrate - 1) // bitrate if proved else None,
            "exceeded_at_us": None if proved else (span + bitrate - 1) // bitrate,
            "status": "covered" if proved else "unproven",
        })
        higher.append((transmit, period * bitrate))
    return {"bitrate_bps": bitrate, "frames": result}


def compare_rates(model, rates, baseline):
    results = []
    for rate in sorted(set(rates)):
        report = baseline if rate == baseline["bitrate_bps"] else analyse({**model, "bitrate_bps": rate})
        unproven = [frame["id"] for frame in report["frames"] if frame["status"] == "unproven"]
        results.append({"bitrate_bps": rate, "unproven_ids": unproven})
    return {
        "candidates": results,
        "lowest_passing_bitrate_bps": next((row["bitrate_bps"] for row in results if not row["unproven_ids"]), None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schedule", type=Path)
    parser.add_argument("--candidate-bitrate", type=int, action="append", default=[])
    args = parser.parse_args()
    try:
        model = json.loads(args.schedule.read_text(encoding="utf-8"))
        report = analyse(model)
        if args.candidate_bitrate:
            report["rate_comparison"] = compare_rates(model, args.candidate_bitrate, report)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Invalid schedule: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 1 if any(frame["status"] == "unproven" for frame in report["frames"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
