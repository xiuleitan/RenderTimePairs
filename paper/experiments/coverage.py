"""Nested history visibility and the two-job reversal (Table 4)."""

from dataclasses import replace
from statistics import fmean

from src.scheduler import Config
from src.simulator import simulate

from . import common as c
from .scheduling import arrivals, queues


def replay(task):
    q, repeats = task
    level, name, _ = q

    def jct(batch):
        return simulate(c.TRACES, batch, Config("H1", 1)).mean_jct_s / 60

    gains = []
    for pct in (0, 25, 50, 75, 100):
        for mask in range(1, 2 if pct in (0, 100) else repeats + 1):
            batch = arrivals(*q, mask, coverage=pct)
            value = jct(batch)
            if pct == 0:
                baseline = value
            gains.append(
                {
                    "queue": name,
                    "load": level,
                    "coverage": pct,
                    "mask": mask,
                    "mean_jct": value,
                    "net_pct": c.gain(baseline, value),
                }
            )
    toggles = []
    if name == "Singularity_T026B":
        original = arrivals(*q, 1)
        for x, y in [(0, 0), (1, 0), (0, 1), (1, 1)]:
            show = {"J18": bool(x), "J19": bool(y)}
            batch = [replace(a, share=show.get(a.job_id, a.share)) for a in original]
            toggles.append((x, y, level, jct(batch)))
    return gains, toggles


def run(out, quick, workers):
    results = c.parallel(replay, [(q, 1 if quick else 20) for q in queues()], workers)
    data = [r for gains, _ in results for r in gains]
    table = []
    for (pct,), g in c.group(data, "coverage").items():
        table.append(
            {
                "coverage": pct,
                "net_pct": fmean(r["net_pct"] for r in g),
                "faster": sum(r["net_pct"] > 1e-8 for r in g),
                "runs": len(g),
            }
        )
    switches = {}
    for _, toggles in results:
        for x, y, level, t in toggles:
            switches.setdefault((x, y), {"J18": x, "J19": y})[level] = t
    c.write(out / "coverage_runs.csv", data)
    c.write(out / "table4a.csv", table)
    c.write(out / "table4b.csv", switches.values())
    if not quick:
        c.check("table4a", table)
        c.check("table4b", switches.values())
