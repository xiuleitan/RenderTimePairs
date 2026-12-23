"""Five-GPU queue replay for the random half-sharing experiment (Table 5)."""

import csv
import hashlib
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import fmean, median

from src.data import rows
from src.scheduler import Config
from src.simulator import Arrival, load_traces, simulate

PAPER = Path(__file__).resolve().parents[1]
CASES = [("H1", 1.0)] + [(p, w) for w in (1.5, 2.0) for p in ("FP", "LP-Orig", "LP-Full")]
REPEATS = 20
EPS = 1e-9


def queues():
    """The same four ordered rosters and arrival draws are used at both loads."""
    rosters = defaultdict(list)
    for row in rows(PAPER / "workloads/arrivals.csv"):
        rosters[row["roster"]].append(row)
    ids = [r["pair_id"] for roster in rosters.values() for r in roster]
    if (
        len(ids) != 73
        or len(set(ids)) != 73
        or sorted(map(len, rosters.values())) != [17, 17, 19, 20]
    ):
        raise ValueError("Unexpected test rosters")
    for level in ("low", "high"):
        for name, roster in rosters.items():
            yield level, name, roster


def arrivals(level, name, roster, repeat, coverage=50):
    """Shuffle job IDs once per roster and repeat, independent of policy and load."""
    project = name.split("_")[0]
    key = f"history-availability-v1|{project}|{name}|{roster[0]['seed']}|{repeat}"
    seed = int(hashlib.sha256(key.encode()).hexdigest()[:16], 16)
    order = [r["job_id"] for r in roster]
    random.Random(seed).shuffle(order)
    visible = set(order[: len(order) * coverage // 100])
    return [
        Arrival(r["job_id"], r["pair_id"], float(r[level + "_s"]), r["job_id"] in visible)
        for r in roster
    ]


def _p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def metrics(result, h0, h1):
    """Ratios use paired runs. Provider benefits use H1 as the reference."""
    providers = [j for j, r in result.jobs.items() if r.arrival.share]
    others = [j for j, r in result.jobs.items() if not r.arrival.share]

    def mean_jct(replay, ids):
        return fmean(replay.jobs[j].jct_s / 60 for j in ids)

    all_min = mean_jct(result, result.jobs)
    base_min = mean_jct(h0, h0.jobs)
    gain = mean_jct(h1, providers) - mean_jct(result, providers)
    loss = mean_jct(result, others) - mean_jct(h1, others)
    gamma = len(others) * loss / (len(providers) * gain) if gain > EPS else None
    return {
        "mean_jct_min": all_min,
        "net_pct": 100 * (base_min - all_min) / base_min,
        "provider_gain_pct": 100 * gain / mean_jct(h1, providers),
        "no_history_p95_wait_min": _p95([result.jobs[j].wait_s / 60 for j in others]),
        "no_history_p95_jct_min": _p95([result.jobs[j].jct_s / 60 for j in others]),
        "no_history_stall_min": fmean(result.jobs[j].stall_s / 60 for j in others),
        "gamma": gamma,
        "h0_mean_jct_min": base_min,
        "blocks": len(result.blocks),
        "gpu_busy_min": math.fsum(b.busy_s for b in result.blocks) / 60,
    }


def aggregate(runs, repeats):
    table = []
    for level in ("low", "high", "pooled"):
        for policy, weight in CASES:
            group = [
                r
                for r in runs
                if (level == "pooled" or r["load"] == level)
                and r["policy"] == policy
                and r["weight"] == weight
            ]
            if len(group) != (8 if level == "pooled" else 4) * repeats:
                raise ValueError("Incomplete replay grid")
            row = {"load": level, "policy": policy, "weight": weight}
            for key in (
                "mean_jct_min",
                "net_pct",
                "provider_gain_pct",
                "no_history_p95_wait_min",
                "no_history_p95_jct_min",
                "no_history_stall_min",
            ):
                row[key] = fmean(r[key] for r in group)
            ratios = [r["gamma"] for r in group if r["gamma"] is not None]
            row["median_gamma"] = median(ratios) if ratios else None
            row["positive"] = sum(r["net_pct"] > EPS for r in group)
            row["runs"] = len(group)
            row["both_positive"] = sum(
                r["net_pct"] > EPS and r["provider_gain_pct"] > EPS for r in group
            )
            table.append(row)
    return table


def verify(table):
    reference = list(rows(PAPER / "expected/table5.csv"))
    checked = 0
    by_load = [r for r in table if r["load"] != "pooled"]
    for r, expected in zip(by_load, reference, strict=True):
        for key, target in expected.items():
            actual = r[key]
            if actual is None:
                printed = ""
            elif isinstance(actual, float) and key != "weight":
                printed = f"{actual:.2f}"
            else:
                printed = str(actual)
            if printed != target:
                raise ValueError(
                    f"{r['load']} {r['policy']} w={r['weight']} "
                    f"{key}: got {printed}, expected {target}"
                )
        checked += 1
    pooled = {r["policy"]: r for r in table if r["load"] == "pooled" and r["weight"] == 2.0}
    for ref in rows(PAPER / "expected/table5_pooled.csv"):
        actual = pooled[ref["policy"]]
        if f"{actual['net_pct']:.2f}" != ref["net_pct"] or any(
            ref[k] and int(ref[k]) != actual[k] for k in ("positive", "both_positive", "runs")
        ):
            raise ValueError(f"Pooled result differs from Table 5: {actual}")
    return checked, pooled["LP-Full"]


def write_csv(path, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def block_rows(replay):
    for block in replay.blocks:
        d = block.dispatch
        yield {
            "start_s": d.start_s,
            "finish_s": block.finish_s,
            "gpu": d.gpu,
            "job_id": d.job_id,
            "base": d.base,
            "proposed": d.proposed,
            "reason": d.reason,
            "budget_s": d.budget_s,
            "ordinary_count": d.ordinary_count,
            "first_frame": d.frames[0],
            "frame_count": len(d.frames),
            "predicted_s": d.predicted_s,
            "actual_s": block.busy_s,
        }


def run(quick=False):
    traces = load_traces()
    repeats = 1 if quick else REPEATS
    out = PAPER / "outputs" / ("scheduling_quick" if quick else "scheduling")
    out.mkdir(parents=True, exist_ok=True)
    runs, jobs = [], []
    for level, name, roster in queues():
        queue = f"{name}_{level}"
        # With all OLD traces hidden, the baseline is invariant to the provider mask.
        h0 = simulate(traces, arrivals(level, name, roster, 1), Config("H0-SRPT", 1.0))
        for repeat in range(1, repeats + 1):
            batch = arrivals(level, name, roster, repeat)
            h1 = simulate(traces, batch, Config("H1", 1.0))
            for policy, weight in CASES:
                result = h1 if policy == "H1" else simulate(traces, batch, Config(policy, weight))
                key = {
                    "queue": queue,
                    "load": level,
                    "mask": repeat,
                    "policy": policy,
                    "weight": weight,
                }
                runs.append({**key, **metrics(result, h0, h1)})
                for a in batch:
                    job = result.jobs[a.job_id]
                    jobs.append(
                        {
                            **key,
                            "job_id": a.job_id,
                            "pair_id": a.pair_id,
                            "provider": int(a.share),
                            "arrival_s": a.time_s,
                            "first_s": job.first_s,
                            "finish_s": job.finish_s,
                            "wait_s": job.wait_s,
                            "stall_s": job.stall_s,
                            "jct_s": job.jct_s,
                            "h0_jct_s": h0.jobs[a.job_id].jct_s,
                        }
                    )
                if (queue, repeat, policy, weight) == ("Singularity_T026B_high", 1, "LP-Full", 2.0):
                    write_csv(out / "example_blocks.csv", list(block_rows(result)))
        print(f"{queue}: {repeats} roster(s) complete", flush=True)
    table = aggregate(runs, repeats)
    write_csv(out / "runs.csv", runs)
    write_csv(out / "jobs.csv", jobs)
    write_csv(out / "table5.csv", [r for r in table if r["load"] != "pooled"])
    write_csv(out / "pooled.csv", [r for r in table if r["load"] == "pooled"])
    print(f"Wrote results to {out}")
    if quick:
        print("Quick replay complete. Run without --quick for the Table 5 comparison.")
    else:
        n, full = verify(table)
        print(
            f"PASS: {n} Table 5 rows. LP-Full (w=2) vs H0-SRPT: "
            f"{full['net_pct']:.2f}% lower mean JCT, {full['positive']}/{full['runs']} positive."
        )
