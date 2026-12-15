"""Compare the reference and target by frame number. Uses only the standard library."""

import argparse
import csv
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("old", "new")


def load_pair(pair_id):
    """Return {role: {frame: row}} without dropping unmatched or first frames."""
    series = {role: {} for role in ROLES}
    with (ROOT / "frames.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["pair_id"] != pair_id:
                continue
            role, frame = row["role"], int(row["frame"])
            if frame in series[role]:
                raise ValueError(f"Duplicate {pair_id}/{role} frame {frame}")
            series[role][frame] = row
    if not all(series.values()):
        raise ValueError(f"Missing or incomplete pair {pair_id!r}. See pairs.csv.")
    return series


def aligned(series, metric):
    """Return the union of frame numbers. Missing measurements stay blank."""
    ids = sorted(series["old"].keys() | series["new"].keys())
    for frame in ids:
        yield [frame] + [series[role].get(frame, {}).get(metric, "") for role in ROLES]


def summary(pair_id, series, metric):
    old, new = series["old"], series["new"]
    both = old.keys() & new.keys()
    # Drop either process's first frame from the common-frame comparison.
    common = sorted(f for f in both if all(
        series[role][f]["first_frame_in_process"] == "False" for role in ROLES
    ))
    print(f"{pair_id} | {metric} (seconds)")
    print(f"Common {len(both)} | old only {len(old.keys() - both)} | "
          f"new only {len(new.keys() - both)} | common non-first {len(common)}")
    for role in ROLES:
        run = series[role]
        first, = [r for r in run.values() if r["first_frame_in_process"] == "True"]
        avg = mean(float(r[metric]) for r in run.values())
        matched = f"{mean(float(run[f][metric]) for f in common):.2f}" if common else "n/a"
        print(f"{role} r{first['revision']} | frames {min(run)}-{max(run)} | "
              f"first {float(first[metric]):.2f} | all-frame mean {avg:.2f} | "
              f"common non-first mean {matched}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair_id", nargs="?", default="D04")
    parser.add_argument("--metric", default="frame_wall_s",
                        choices=("frame_wall_s", "render_call_s"))
    parser.add_argument("--csv", action="store_true",
                        help="Print side-by-side times for all frame IDs to stdout")
    args = parser.parse_args()
    try:
        series = load_pair(args.pair_id)
    except ValueError as exc:
        parser.error(str(exc))
    if args.csv:
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(["frame", "old_" + args.metric, "new_" + args.metric])
        out.writerows(aligned(series, args.metric))
    else:
        summary(args.pair_id, series, args.metric)


if __name__ == "__main__":
    main()
