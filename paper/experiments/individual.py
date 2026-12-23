"""Individual delivery changes with peer choices held fixed (Table 6, Fig. 5)."""

from dataclasses import replace
from statistics import fmean, median

import numpy as np

from src.scheduler import Config, Scheduler
from src.simulator import simulate

from . import common as c
from .scheduling import arrivals, queues

EPS = 0.01
WEIGHTS = (1.0, 1.5, 2.0, 4.0)


def initial_ratio(trace):
    estimates = []
    for old in (None, trace.history):
        scheduler = Scheduler()
        scheduler.submit("target", trace.requested, trace.prior, old)
        estimates.append(scheduler.jobs["target"].estimate([]).remaining)
    return estimates[1] / estimates[0]


def replay(task):
    q, weight, quick = task
    level, name, _ = q
    batch = arrivals(*q, 1)
    config = Config("LP-Full", weight)
    all_shared = simulate(c.TRACES, batch, config)
    records = []
    for a in batch:
        if not a.share:
            continue
        j = a.job_id
        hidden = [replace(b, share=False) if b.job_id == j else b for b in batch]
        h = simulate(c.TRACES, hidden, config).jobs[j].jct_s / 60
        r = all_shared.jobs[j].jct_s / 60
        i = simulate(c.TRACES, batch, config, no_reward={j}).jobs[j].jct_s / 60 if weight > 1 else r
        records.append(
            {
                "roster": name,
                "project": name.split("_")[0],
                "load": level,
                "weight": weight,
                "job_id": j,
                "pair_id": a.pair_id,
                "r_prior": initial_ratio(c.TRACES[a.pair_id]),
                "hidden_min": h,
                "shared_min": i,
                "rewarded_min": r,
                "prio_gain_min": i - r,
                "prio_gain_pct": c.gain(i, r),
                "net_gain_min": h - r,
                "net_gain_pct": c.gain(h, r),
            }
        )
        if quick:
            break
    return records


def loss(records):
    return sum(-r["net_gain_min"] for r in records if r["net_gain_min"] < -EPS)


def summarize(records):
    delay = recovered = 0.0
    for r in records:
        harm = r["shared_min"] - r["hidden_min"]
        if harm > EPS:
            delay += harm
            recovered += max(0, min(harm, r["prio_gain_min"]))
    row = {
        "weight": records[0]["weight"],
        "n": len(records),
        "net_mean": fmean(r["net_gain_min"] for r in records),
        "offset": c.ratio(recovered, delay),
        "residual": loss(records),
    }
    for tag in ("prio_gain", "net_gain"):
        for label, v in zip(
            ("p25", "median", "p75"),
            np.quantile([r[tag + "_pct"] for r in records], [0.25, 0.5, 0.75]),
            strict=True,
        ):
            row[tag + "_pct_" + label] = v
        row[tag + "_nonloss_n"] = sum(r[tag + "_min"] >= -EPS for r in records)
    return row


def run(out, quick, workers):
    data = [
        r
        for block in c.parallel(replay, [(q, w, quick) for q in queues() for w in WEIGHTS], workers)
        for r in block
    ]
    table = [summarize([r for r in data if r["weight"] == w]) for w in WEIGHTS]
    focus = [r for r in data if r["weight"] == 2]
    groups = []
    for label, match in [
        ("<1", lambda x: x < 1),
        ("[1,2]", lambda x: 1 <= x <= 2),
        (">2", lambda x: x > 2),
    ]:
        a = [r for r in focus if match(r["r_prior"])]
        if a:
            n = sum(r["net_gain_min"] >= -EPS for r in a)
            groups.append(
                {
                    "group": label,
                    "n": len(a),
                    "no_later": n,
                    "pct": c.ratio(n, len(a)),
                    "net_min": median(r["net_gain_min"] for r in a),
                    "net_pct": median(r["net_gain_pct"] for r in a),
                    "residual": loss(a),
                    "share": c.ratio(loss(a), loss(focus)),
                }
            )
    c.write(out / "individual_runs.csv", data)
    c.write(out / "table6a.csv", table)
    c.write(out / "table6b.csv", groups)
    if not quick:
        c.check("table6a", table)
        c.check("table6b", groups)
