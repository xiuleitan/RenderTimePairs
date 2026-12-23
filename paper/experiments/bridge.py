"""Evaluate provider forecasts after replay, keeping provider eligibility fixed (Fig. 4)."""

import math
from collections import defaultdict
from statistics import fmean

import numpy as np

from src.scheduler import Config
from src.simulator import simulate

from . import common as c
from .scheduling import arrivals, queues

MODELS = ("NM", "FR", "HK", "GR", "TL", "Simplified", "Full", "Oracle-V")


def errors(result, estimates, providers):
    # Compare a saved dispatch forecast to all future blocks and the unexpired
    # part of previous commitments. These retrospective labels never enter dispatch.
    future = {j: r.busy_s for j, r in result.jobs.items()}
    active = defaultdict(list)
    occ_abs = occ_true = rem_abs = rem_true = 0.0
    for block, scores in zip(result.blocks, estimates, strict=True):
        d = block.dispatch
        if len(scores) > 1:
            for j, forecast in scores.items():
                if j in providers:
                    active[j] = [t for t in active[j] if t > d.start_s]
                    exact = future[j] + math.fsum(t - d.start_s for t in active[j])
                    rem_abs += abs(forecast - exact)
                    rem_true += exact
        if d.job_id in providers:
            occ_abs += abs(d.predicted_s - block.busy_s)
            occ_true += block.busy_s
        future[d.job_id] -= block.busy_s
        active[d.job_id].append(block.finish_s)
    return c.ratio(occ_abs, occ_true), c.ratio(rem_abs, rem_true)


def replay(task):
    level, name, _, mask = task
    batch = arrivals(*task)
    providers = {a.job_id for a in batch if a.share}
    data = []
    for model in MODELS:
        for pol in ("Unweighted", "LP-Full"):
            snapshots = []
            cfg = Config("H1", 1) if pol == "Unweighted" else Config("LP-Full", 2)
            result = simulate(c.TRACES, batch, cfg, provider_model=model, estimates=snapshots)
            occ, rem = errors(result, snapshots, providers)
            data.append(
                dict(
                    queue=name + "_" + level,
                    mask=mask,
                    model=model,
                    scheduler=pol,
                    all_mean_jct=result.mean_jct_s / 60,
                    block_occ_nmae_pct=occ,
                    rem_work_nmae_pct=rem,
                    **c.budget(result),
                )
            )
    h0 = data[0]["all_mean_jct"]
    for r in data:
        r["net_vs_h0_pct"] = c.gain(h0, r["all_mean_jct"])
    return data


def contrasts(groups):
    for (reference, policy), group in groups.items():
        if reference == "Full":
            continue
        matched = defaultdict(lambda: defaultdict(list))
        wins = 0
        for a, b in zip(groups["Full", policy], group, strict=True):
            if (a["queue"], a["mask"]) != (b["queue"], b["mask"]):
                raise ValueError("Unpaired comparison")
            gain = c.gain(b["all_mean_jct"], a["all_mean_jct"])
            matched[a["queue"].rsplit("_", 1)[0]][a["mask"]].append(gain)
            wins += int(b["all_mean_jct"] - a["all_mean_jct"] > 1e-8)
        rng = np.random.default_rng(20261212)
        boot = np.zeros(10000)
        mean = 0.0
        for roster in sorted(matched):
            means = [fmean(pair) for pair in matched[roster].values()]
            mean += fmean(means) / len(matched)
            boot += rng.choice(means, size=(10000, len(means))).mean(axis=1) / len(matched)
        lo, hi = np.quantile(boot, [0.025, 0.975])
        yield {
            "reference": reference,
            "scheduler": policy,
            "n": len(group),
            "wins": wins,
            "mean_pct": mean,
            "lo": lo,
            "hi": hi,
        }


def run(out, quick, workers):
    tasks = [(*q, i) for q in queues() for i in range(1, 2 if quick else 21)]
    data = [r for batch in c.parallel(replay, tasks, workers) for r in batch]
    groups = c.group(data, "model", "scheduler")
    summary = []
    for (model, pol), g in groups.items():
        nm = fmean(x["all_mean_jct"] for x in groups["NM", pol])
        oracle = fmean(x["all_mean_jct"] for x in groups["Oracle-V", pol])
        row = dict(
            model=model,
            scheduler=pol,
            **c.means(g, ["all_mean_jct", "block_occ_nmae_pct", "net_vs_h0_pct"]),
        )
        valid = [x["rem_work_nmae_pct"] for x in g if x["rem_work_nmae_pct"] is not None]
        row["rem_work_nmae_pct"] = fmean(valid) if valid else None
        row["budget_violation_rate"] = c.ratio(
            sum(x["over"] for x in g), sum(x["admitted"] for x in g)
        )
        row["oracle_capture_pct"] = c.ratio(nm - row["all_mean_jct"], nm - oracle)
        summary.append(row)
    c.write(out / "bridge_runs.csv", data)
    c.write(out / "figure4.csv", summary)
    if not quick:
        c.check("figure4", summary)
        c.write(out / "bridge_contrasts.csv", contrasts(groups))
