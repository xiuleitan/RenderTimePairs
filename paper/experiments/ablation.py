"""Mechanism contrasts and matched fair baselines at w=2 (Fig. 6, Table 7)."""

from statistics import fmean

import numpy as np

from src.scheduler import Config
from src.simulator import simulate

from . import common as c
from .scheduling import arrivals, queues

TABLE = ("B1", "B2", "A2", "A9", "B3", "B5", "B4", "B6-60", "B7-60")
ARMS = (
    "H0",
    "H1",
    *(f"A{i}" for i in range(1, 10)),
    "B1",
    "B2",
    "B3",
    "B4",
    "B5",
    "B6-30",
    "B6-60",
    "B6-120",
    "B7-30",
    "B7-60",
    "B7-120",
)
CONTRASTS = (
    ("A1", "A2"),
    ("A2", "A3"),
    ("A3", "A7"),
    ("A7", "A8"),
    ("A8", "A9"),
    ("A6", "A9"),
    ("B3", "B5"),
    ("B5", "B4"),
)


def replay(task):
    level, name, _, repeat = task
    batch = arrivals(*task)
    providers = {a.job_id for a in batch if a.share}
    baselines = ("H0", "H1", "B1", "B2")
    cases = [(arm, 1.0) for arm in baselines]
    cases.extend(
        (arm, w)
        for w in (1.5, 2.0)
        for arm in (*ARMS, "X1", "X2", "X3", "X4", "X5")
        if arm not in baselines
    )
    if repeat == 1:
        cases.extend(
            (arm, w) for w in (1.25, 3.0, 4.0, 8.0) for arm in ("A1", "A2", "A3", "A6", "A9")
        )
    refs = {}
    data = []
    for arm, w in cases:
        result = simulate(c.TRACES, batch, Config(arm, w))
        row = c.stats(result, providers)
        if arm in baselines:
            refs[arm] = row
        data.append(
            dict(load=level, roster=name, mask=repeat, arm=arm, weight=w, **row, **c.budget(result))
        )
    for row in data:
        for base in ("H0", "B1", "B2"):
            field = "prov_mean_jct" if base == "B2" else "all_mean_jct"
            row["net_vs_" + base.lower() + "_pct"] = c.gain(refs[base][field], row[field])
    return data


def contrasts(records, repeats):
    # One resampling unit retains both loads for a given roster and provider mask.
    pairs = c.group(records, "roster", "mask", "arm")
    rng = np.random.default_rng(20261212)
    sample = rng.multinomial(repeats, np.repeat(1 / repeats, repeats), size=(10000, 4))
    weights = sample.reshape(10000, 4 * repeats) / (4 * repeats)
    keys = sorted({(r["roster"], r["mask"]) for r in records})
    result = []
    for a, b in CONTRASTS:
        changes = [
            fmean(
                y["net_vs_h0_pct"] - x["net_vs_h0_pct"]
                for x, y in zip(pairs[q, m, a], pairs[q, m, b], strict=True)
            )
            for q, m in keys
        ]
        low, high = np.quantile(weights @ changes, [0.025, 0.975])
        result.append(
            {
                "baseline": a,
                "candidate": b,
                "d_net_pp": fmean(changes),
                "d_net_pp_lo": low,
                "d_net_pp_hi": high,
            }
        )
    return result


def run(out, quick, workers):
    repeats = 1 if quick else 20
    tasks = [(*q, r) for q in queues() for r in range(1, repeats + 1)]
    records = [row for block in c.parallel(replay, tasks, workers) for row in block]
    if not quick and (
        len(records) != 8160 or sum(r["arm"].startswith("X") for r in records) != 1600
    ):
        raise ValueError("Incomplete ablation grid")
    primary = [r for r in records if r["weight"] in (1, 2) and r["arm"] in ARMS]
    groups = c.group(primary, "arm")
    fields = [
        "all_mean_jct",
        "net_vs_h0_pct",
        "net_vs_b1_pct",
        "net_vs_b2_pct",
        "nohist_p95_wait",
        "nohist_mean_jct",
        "nohist_p95_jct",
        "nohist_post_start_stall",
    ]
    overall = {arm: dict(arm=arm, **c.means(groups[arm,], fields)) for arm in ARMS}
    table = [overall[a] for a in TABLE]
    paired = contrasts(primary, repeats)
    c.write(out / "ablation_runs.csv", records)
    c.write(out / "ablation.csv", overall.values())
    c.write(out / "table7.csv", table)
    c.write(out / "contrasts.csv", paired)
    if not quick:
        c.check("table7", table)
        c.check("contrasts", paired)
