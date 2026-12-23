"""Shared observation and validation helpers. Reference files are read after replay."""

import csv
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from src.data import rows
from src.scheduler import Config
from src.simulator import load_traces, simulate

PAPER = Path(__file__).resolve().parents[1]


def write(path, records):
    records = list(records)
    if not records:
        raise ValueError(f"No data for {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=records[0], lineterminator="\n")
        w.writeheader()
        w.writerows(records)


def check(name, actual):
    """Compare each reported cell with the corresponding rounded reference."""
    ref = list(rows(PAPER / "expected" / (name + ".csv")))
    checked = 0
    for index, (row, expected) in enumerate(zip(actual, ref, strict=True), 1):
        for field, text in expected.items():
            if not text:
                continue
            value = row[field]
            if isinstance(value, str):
                ok = value == text
            else:
                places = len(text.partition(".")[2])
                ok = value is not None and abs(value - float(text)) < 0.5 * 10 ** (-places) + 1e-10
            if not ok:
                raise ValueError(f"{name} row {index} {field}: {value} vs {text}")
            checked += 1
    print(f"PASS {name}: {len(ref)} rows, {checked} fields")


def group(records, *keys):
    groups = defaultdict(list)
    for r in records:
        groups[tuple(r[k] for k in keys)].append(r)
    return groups


def gain(before, after):
    return 100 * (before - after) / before


def ratio(n, d):
    return 100 * n / d if d else None


def budget(result):
    attempts = [
        b
        for b in result.blocks
        if b.dispatch.base != b.dispatch.proposed and b.dispatch.reason != "reserved_first_service"
    ]
    admitted = [b for b in attempts if b.dispatch.reason != "yield"]
    return {
        "attempts": len(attempts),
        "admitted": len(admitted),
        "over": sum(b.busy_s > b.dispatch.budget_s + 1e-7 for b in admitted),
        "trimmed": sum(b.dispatch.reason == "short_overtake" for b in attempts),
        "yielded": len(attempts) - len(admitted),
    }


def stats(replay, providers):
    # Keep the original mask for group statistics, even under H0 and H100.
    cold = [r for j, r in replay.jobs.items() if j not in providers]
    p95 = math.ceil(0.95 * len(cold)) - 1
    waits = sorted(r.wait_s / 60 for r in cold)
    times = sorted(r.jct_s / 60 for r in cold)
    return {
        "all_mean_jct": replay.mean_jct_s / 60,
        "prov_mean_jct": fmean(replay.jobs[j].jct_s for j in providers) / 60,
        "nohist_mean_jct": fmean(times),
        "nohist_p95_wait": waits[p95],
        "nohist_max_wait": waits[-1],
        "nohist_p95_jct": times[p95],
        "nohist_post_start_stall": fmean(r.stall_s for r in cold) / 60,
    }


def comparisons(traces, batch, arms, m=5, scale=False):
    results = {}
    providers = {a.job_id for a in batch if a.share}
    for arm in arms:
        weight = 1 if arm in ("H0", "H1", "H100", "B1", "B2") else 2
        result = simulate(traces, batch, Config(arm, weight, m, scale_proxy=scale))
        row = stats(result, providers)
        if scale:
            for code, label in [("C", "charge"), ("S", "sing")]:
                row[label + "_nohist_jct"] = (
                    fmean(
                        r.jct_s
                        for r in result.jobs.values()
                        if not r.arrival.share and r.arrival.pair_id.startswith(code + "-")
                    )
                    / 60
                )
            row.update(budget(result))
            span = max(r.finish_s for r in result.jobs.values()) - batch[0].time_s
            row["utilization_pct"] = 100 * math.fsum(b.busy_s for b in result.blocks) / (m * span)
        results[arm] = row
    for arm, row in results.items():
        for base in ("H0", "B1", "B2"):
            if base in results:
                key = "prov_mean_jct" if base == "B2" else "all_mean_jct"
                row["net_vs_" + base.lower() + "_pct"] = gain(results[base][key], row[key])
        yield {"arm": arm, **row}


def means(records, fields):
    return {k: fmean(r[k] for r in records) for k in fields}


def _init():
    global TRACES
    TRACES = load_traces()


def parallel(fn, tasks, workers):
    if workers < 1:
        raise ValueError("Use at least one worker")
    if workers == 1:
        _init()
        return list(map(fn, tasks))
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as pool:
        return list(pool.map(fn, tasks))
