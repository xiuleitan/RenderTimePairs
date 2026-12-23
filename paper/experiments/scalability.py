"""Mixed-queue experiments at 5, 10 and 20 GPUs (Table 8 and Fig. 7)."""

import hashlib
import math
import random
from statistics import fmean

from src.data import ROOT, rows
from src.simulator import Arrival

from . import common as c

SHORT = ("H0", "H100", "B1", "A2", "A9", "B3", "B5", "B4", "B7-60")
LONG = ("H0", "B1", "A9", "B5", "B4", "B7-60")


def rng(*parts):
    key = "M2-mixed-v1|" + "|".join(map(str, parts))
    return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))


def demand(trace, m):
    prior = trace.prior
    n = len(trace.requested)
    body = n * (prior.render_s + prior.extra_s)
    target = min(body / m, max(body / (4 * m), 9 * prior.setup_s))
    size = max(2, math.ceil(n * target / body))
    return body + math.ceil(n / size) * prior.setup_s


def workload(traces, rounds, trace, m, rho, mask, *, burst=False, pool="mixed"):
    """Exogenous arrivals use only OLD-derived priors and requested frame counts."""
    projects = {
        r["pair_id"]: r["project"]
        for r in rows(ROOT / "pairs.csv")
        if r["split"] == "test" and pool in ("mixed", r["project"])
    }
    order = []
    for cycle in range(1, rounds + 1):
        current = sorted(projects)
        rng("order", pool, rounds, trace, cycle).shuffle(current)
        order.extend(current)
    scale = fmean(demand(traces[p], m) for p in order) / (m * rho)
    gaps = rng("gaps", pool, rounds, trace)
    providers = set()
    for project in ("Charge", "Singularity"):
        ids = [i for i, p in enumerate(order) if projects[p] == project]
        rng("mask", pool, rounds, trace, mask, project).shuffle(ids)
        providers.update(ids[: len(ids) // 2])
    batch = []
    now = 0.0
    for i, p in enumerate(order):
        if i:
            gap = gaps.expovariate(1.0)
            now += (gap**2 / 2 if burst else gap) * scale
        batch.append(Arrival(f"J{i + 1:03d}", p, now, i in providers))
    return batch


def replay(task):
    rounds, trace, m, rho, mask = task
    batch = workload(c.TRACES, *task)
    arms = SHORT if rounds == 1 else LONG
    return [
        dict(
            section="a" if rounds == 1 else ("c" if rho == 0.25 else "b"),
            m=m,
            trace=trace,
            rho=rho,
            mask=mask,
            **row,
        )
        for row in c.comparisons(c.TRACES, batch, arms, m, scale=True)
    ]


def summarize(records):
    fields = [
        "net_vs_h0_pct",
        "net_vs_b1_pct",
        "nohist_p95_wait",
        "nohist_max_wait",
        "nohist_p95_jct",
        "nohist_post_start_stall",
        "charge_nohist_jct",
        "sing_nohist_jct",
        "utilization_pct",
    ]
    result = []
    for (part, m, arm), values in c.group(records, "section", "m", "arm").items():
        totals = {
            k: sum(r[k] for r in values)
            for k in ("attempts", "admitted", "over", "trimmed", "yielded")
        }
        result.append(
            dict(
                section=part,
                m=m,
                arm=arm,
                runs=len(values),
                **c.means(values, fields),
                actual_over_pct=c.ratio(totals["over"], totals["admitted"]),
                budget_trim_pct=c.ratio(totals["trimmed"], totals["attempts"]),
                budget_yield_pct=c.ratio(totals["yielded"], totals["attempts"]),
            )
        )
    return result


def run(out, quick, workers):
    tasks = [
        (rounds, t, m, rho, mask)
        for rounds in (1, 2)
        for m in ((5,) if rounds == 1 else (5, 10, 20))
        for rho in ((0.5, 0.9) if rounds == 1 else (0.5, 0.9, 0.25))
        for t in range(1, 2 if quick else 11)
        for mask in range(1, 6 if rounds == 1 and not quick else 2)
    ]
    records = [row for block in c.parallel(replay, tasks, workers) for row in block]
    summary = summarize(records)
    c.write(out / "scaling_runs.csv", records)
    c.write(out / "scaling.csv", summary)
    by_key = {(r["section"], r["m"], r["arm"]): r for r in summary}
    a = [by_key["a", 5, arm] for arm in SHORT[1:]]
    b = [by_key["b", m, arm] for m in (5, 20) for arm in LONG[2:]]
    moderate = []
    for m in (5, 10, 20):
        v = {arm: by_key["c", m, arm] for arm in LONG}
        moderate.append(
            {
                "m": m,
                "utilization_pct": v["H0"]["utilization_pct"],
                **{arm: v[arm]["net_vs_h0_pct"] for arm in LONG[1:]},
                **{arm + "_p95": v[arm]["nohist_p95_jct"] for arm in ("A9", "B4", "B7-60")},
            }
        )
    for name, table in [("table8a", a), ("table8b", b), ("table8c", moderate)]:
        c.write(out / (name + ".csv"), table)
        if not quick:
            c.check(name, table)
