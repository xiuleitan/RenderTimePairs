"""Reconstruct prediction inputs from the public RenderTimePairs CSVs."""

import csv
import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean, median

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Pair:
    """The evaluator holds the NEW labels. Models only receive old_s and requested."""

    pair_id: str
    project: str
    group: str
    split: str
    requested: tuple[int, ...]  # Full NEW range, including the startup frame
    old_s: dict[int, float]  # Ordinary OLD render-call times
    new_s: dict[int, float]  # Ordinary NEW render-call times


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def verify_inputs(root=ROOT):
    """Check archived bytes before running the paper protocol."""
    checksums = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split()
        checksums[name] = digest
    for name in ("pairs.csv", "runs.csv", "frames.csv"):
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != checksums[name]:
            raise ValueError(f"{name} differs from SHA256SUMS. Check the dataset version.")


def load_pairs(root=ROOT):
    """Use order and startup flags independently for each OLD and NEW process."""
    runs = {}
    for row in rows(root / "runs.csv"):
        key = (row["pair_id"], row["role"])
        if key in runs or key[1] not in {"old", "new"}:
            raise ValueError(f"Invalid run key {key}")
        runs[key] = (row["revision"], int(row["frame_count"]))

    traces = defaultdict(list)
    for row in rows(root / "frames.csv"):
        key = (row["pair_id"], row["role"])
        order = int(row["order"])
        seconds = float(row["render_call_s"])
        if (
            runs[key][0] != row["revision"]
            or row["status"] != "OK"
            or row["first_frame_in_process"] != str(order == 0)
            or not math.isfinite(seconds)
            or seconds <= 0
        ):
            raise ValueError(f"Invalid frame for {key} at order {order}")
        traces[key].append((order, int(row["frame"]), seconds))

    pairs = {}
    for row in rows(root / "pairs.csv"):
        pid = row["pair_id"]
        if pid in pairs or row["split"] not in {"development", "test"}:
            raise ValueError(f"Invalid pair {pid}")
        times = {}
        for role in ("old", "new"):
            key = (pid, role)
            trace = sorted(traces.pop(key))
            n = int(row[f"{role}_frames"])
            if (
                runs.pop(key) != (row[f"{role}_revision"], n)
                or [i for i, _, _ in trace] != list(range(n))
                or len({f for _, f, _ in trace}) != n
            ):
                raise ValueError(f"Inconsistent run for {key}")
            times[role] = {f: t for _, f, t in trace[1:]}
            if role == "new":
                requested = tuple(f for _, f, _ in trace)
        pairs[pid] = Pair(
            pid,
            row["project"],
            row["shot"].split("_")[0],
            row["split"],
            requested,
            times["old"],
            times["new"],
        )
    if runs or traces:
        raise ValueError("Found runs without a pair")
    return pairs


def cold_start_priors(pairs):
    """Project-specific OLD development data with the target sequence excluded."""
    groups = defaultdict(list)
    for p in pairs.values():
        if p.split == "development":
            groups[p.project, p.group].append(fmean(p.old_s.values()))
    donors = {key: median(means) for key, means in groups.items()}
    return {
        p.pair_id: median(
            v for (project, group), v in donors.items() if project == p.project and group != p.group
        )
        for p in pairs.values()
    }
