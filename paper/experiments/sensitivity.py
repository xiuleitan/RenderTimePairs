"""Extended queue grid, including global priors, bursts and light loads (Section 7.7)."""

from dataclasses import replace
from statistics import fmean

import numpy as np

from src.data import ROOT, rows
from src.scheduler import Config, Prior
from src.simulator import simulate

from . import common as c
from .scalability import workload

BASE = ("H0", "H1", "H100", "B1", "B2")
CORE = ("A2", "A6", "A9", "B3", "B5", "B4", "B6-60", "B7-60")
AGE = ("B6-30", "B6-120", "B7-30", "B7-120")


def grid(quick):
    for t in range(1, 2 if quick else 11):
        for m in (5, 10, 20):
            for load in (0.5, 0.9):
                yield ("scale", "mixed", 2, t, m, load, 1)
            yield ("wideanon", "mixed", 2, t, m, 0.9, 1)
            for load in (0.1, 0.25):
                yield ("lighter", "mixed", 2, t, m, load, 1)
            if t <= 5:
                for p in ("Charge", "Singularity"):
                    yield ("anchor", p, 3, t, m, 0.9, 1)
        for load in (0.5, 0.9):
            for tag in ("mixed", "anon"):
                yield (tag, "mixed", 1, t, 5, load, 1 if quick else 5)
        for m in (5, 10):
            yield ("burst", "mixed", 1, t, m, 0.9, 1 if quick else 3)
        yield ("paired", "mixed", 1, t, 10, 0.9, 1 if quick else 3)


def configurations(tag):
    if tag in ("burst", "paired", "anchor"):
        return [(k, 1) for k in ("H0", "H1", "B1", "B2")] + [
            (k, 2) for k in ("A2", "A9", "B3", "B5", "B7-60")
        ]
    weights = (2,) if tag in ("anon", "wideanon", "lighter") else (1.5, 2)
    arms = CORE + AGE if tag in ("mixed", "anon") else CORE
    return [(k, 1) for k in BASE] + [(k, w) for w in weights for k in arms]


def global_prior():
    """Pair-balanced OLD prior, using the 46 development pairs without project labels."""
    ids = {r["pair_id"] for r in rows(ROOT / "pairs.csv") if r["split"] == "development"}
    prep = {
        r["pair_id"]: float(r["preparation_s"])
        for r in rows(ROOT / "runs.csv")
        if r["role"] == "old"
    }
    traces = c.group(
        (r for r in rows(ROOT / "frames.csv") if r["role"] == "old" and r["pair_id"] in ids),
        "pair_id",
    )
    vals = []
    for (pid,), rs in traces.items():
        rs.sort(key=lambda r: int(r["order"]))
        call = [float(r["render_call_s"]) for r in rs]
        vals.append(
            (
                fmean(call[1:]),
                fmean(float(r["frame_wall_s"]) - t for r, t in zip(rs[1:], call[1:], strict=True)),
                prep[pid] + max(0, call[0] - call[1]),
            )
        )
    return Prior(*map(fmean, zip(*vals, strict=True)))


def replay(task):
    tag, pool, n, t, m, rho, k = task
    anonymous = tag in ("anon", "wideanon")
    prior = global_prior() if anonymous else None
    common = {}
    records = []
    for mask in range(1, k + 1):
        batch = workload(c.TRACES, n, t, m, rho, mask, burst=tag == "burst", pool=pool)
        providers = {a.job_id for a in batch if a.share}
        # The second copy of a pair can have a different sharing decision.
        if anonymous:
            local = {a.job_id: c.TRACES[a.pair_id] for a in batch}
            batch = [replace(a, pair_id=a.job_id) for a in batch]
        for arm, w in configurations(tag):
            shared = arm in ("H0", "H100", "B1")
            if shared and mask > 1:
                result = common[arm]
            else:
                traces = c.TRACES
                if anonymous:
                    traces = {
                        j: (
                            v
                            if arm == "H100" or (j in providers and arm not in ("H0", "B1"))
                            else replace(v, prior=prior)
                        )
                        for j, v in local.items()
                    }
                result = simulate(traces, batch, Config(arm, w, m, scale_proxy=True))
                if shared:
                    common[arm] = result
            stats = c.stats(result, providers)
            cold = [r for j, r in result.jobs.items() if j not in providers]
            middle = list(result.jobs.values())[24:120] if len(batch) == 146 else []
            records.append(
                dict(
                    experiment=tag,
                    pool=pool,
                    m=m,
                    N=len(batch),
                    rho=rho,
                    trace=t,
                    mask=mask,
                    arm=arm,
                    weight=w,
                    reused=int(shared and mask > 1),
                    **stats,
                    nohist_max_jct=max(r.jct_s for r in cold) / 60,
                    middle_jct=fmean(r.jct_s for r in middle) / 60 if middle else None,
                    gpu_utilization=100
                    * sum(b.busy_s for b in result.blocks)
                    / (m * max(r.finish_s for r in result.jobs.values())),
                    blocks=len(result.blocks),
                    **c.budget(result),
                )
            )
    for group in c.group(records, "mask").values():
        refs = {r["arm"]: r for r in group if r["weight"] == 1}
        for r in group:
            r["gain"] = c.gain(refs["H0"]["all_mean_jct"], r["all_mean_jct"])
            r["middle_gain"] = (
                c.gain(refs["H0"]["middle_jct"], r["middle_jct"]) if r["middle_jct"] else None
            )
    return records


def paired(records):
    """Resample whole arrival traces, keeping paired loads and provider masks together."""
    for key, group in c.group(records, "experiment", "pool", "m", "N").items():
        arms = c.group(group, "arm", "weight")
        for (a, w), left in arms.items():
            for b in {"A9": ("A2", "A6"), "B5": ("B3",), "B4": ("B5",), "B7-60": ("B5",)}.get(
                a, ()
            ):
                if (b, w) not in arms:
                    continue
                right = arms[b, w]
                unit = c.group(left, "trace")
                baseline = c.group(right, "trace")
                k = len(unit)
                boot = (
                    np.random.default_rng(20261212).multinomial(k, np.full(k, 1 / k), size=10000)
                    / k
                )
                for field in ("nohist_p95_wait", "nohist_p95_jct"):
                    x = np.array([fmean(r[field] for r in unit[t]) for t in sorted(unit)])
                    y = np.array([fmean(r[field] for r in baseline[t]) for t in sorted(unit)])
                    if min(y) <= 0:
                        continue
                    lo, hi = np.quantile(100 * (1 - (boot @ x) / (boot @ y)), [0.025, 0.975])
                    yield {
                        "experiment": key[0],
                        "pool": key[1],
                        "m": key[2],
                        "N": key[3],
                        "arm": a,
                        "baseline": b,
                        "weight": w,
                        "metric": field,
                        "saving_pct": c.gain(y.mean(), x.mean()),
                        "lo": lo,
                        "hi": hi,
                    }


def run(out, quick, workers):
    records = [r for block in c.parallel(replay, list(grid(quick)), workers) for r in block]
    main = [r for r in records if r["experiment"] not in ("anchor", "lighter")]
    mixed_runs = sum(not r["reused"] for r in main)
    project_controls = sum(r["experiment"] == "anchor" for r in records)
    light_runs = sum(r["experiment"] == "lighter" for r in records)
    c.write(out / "sensitivity_runs.csv", records)
    groups = c.group(records, "experiment", "pool", "m", "rho", "arm", "weight")
    summary = [
        dict(
            zip(("experiment", "pool", "m", "rho", "arm", "weight"), k, strict=True),
            **c.means(g, ("gain", "nohist_p95_wait", "nohist_p95_jct", "gpu_utilization")),
        )
        for k, g in groups.items()
    ]
    c.write(out / "sensitivity.csv", summary)
    if not quick:
        if (len(main), mixed_runs, project_controls, light_runs) != (7060, 6460, 270, 780):
            raise ValueError("Incomplete mixed-queue grid")
        if any(
            r["nohist_p95_wait"] >= r["nohist_max_wait"] - 1e-8
            or r["nohist_p95_jct"] >= r["nohist_max_jct"] - 1e-8
            for r in main
        ):
            raise ValueError("Check nearest-rank P95 against subgroup maximum")
        c.write(out / "sensitivity_paired.csv", paired(main))
        physical = [r for r in records if r["experiment"] != "lighter" and not r["reused"]]
        if (
            sum(r["N"] for r in physical) != 621595
            or sum(r["blocks"] for r in physical) != 14121930
        ):
            raise ValueError("Unexpected job or dispatch total")
        print(
            f"PASS: {len(main)} mixed records from {mixed_runs} simulations, "
            f"{project_controls} single-project controls and {light_runs} lighter-load runs."
        )
