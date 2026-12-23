"""Offline audit of the four measured Mix-10 runs, including Table 9 calibration."""

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import replace
from statistics import fmean, median

from src.data import rows
from src.scheduler import Config, Prior, Scheduler
from src.simulator import Arrival, load_traces, simulate

from . import common as c

DATA = c.PAPER / "prototype"
POLICIES = ("H0-SRPT", "H1", "FP", "LP-Full")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(x, y):
    require(math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-6), f"Trace mismatch: {x} vs {y}")


def read(name):
    data = []
    for r in rows(DATA / (name + ".csv")):
        data.append(
            {
                k: (float(v) if v else None)
                if k.endswith(("_s", "_ms"))
                else int(v)
                if k in ("frame", "order", "block_id", "start_frame", "end_frame", "provider")
                else v
                for k, v in r.items()
            }
        )
    return data


def key(r):
    return r["policy"], r["job_id"], r["block_id"]


def gpu(r):
    return int(r["node_id"][1:]) - 1


def load():
    for line in (DATA / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split()
        require(hashlib.sha256((DATA / filename).read_bytes()).hexdigest() == digest, filename)
    jobs, blocks, frames = map(read, ("jobs", "blocks", "frames"))
    require((len(jobs), len(blocks), len(frames)) == (40, 262, 1056), "Incomplete Mix-10 release")
    params = json.loads((DATA / "calibration.json").read_text())
    measurements = {key(b): b for b in blocks}
    ids = {(j["policy"], j["job_id"]): j["pair_id"] for j in jobs}
    for b in blocks:
        b["pair_id"] = ids[b["policy"], b["job_id"]]
    for f in frames:
        b = measurements[key(f)]
        require(
            b["node_id"] == f["node_id"] and f["frame"] == b["start_frame"] + f["order"],
            "Bad frame assignment",
        )
        f["pair_id"] = b["pair_id"]
    return jobs, blocks, frames, params


def fit(traces, blocks, frames, factors, exclude):
    """Fit each pair from the three other policies on the same set of jobs."""
    selected = {key(b): b for b in blocks if b["policy"] != exclude}
    samples = defaultdict(list)
    for f in frames:
        if f["policy"] == exclude:
            continue
        b = selected[key(f)]
        pid = f["pair_id"]
        factor = factors[pid[0]][gpu(f)]
        first = f["order"] == 0
        premium = b["first_frame_premium_s"] if first else 0.0
        render = (f["render_call_s"] - premium) / factor
        wall = (f["frame_wall_s"] - premium) / factor
        samples[pid, f["frame"]].append((first, render, wall - render))
    calibrated = {}
    for pid, t in traces.items():
        pool = [b for b in selected.values() if b["pair_id"] == pid]
        body = {}
        for f in t.requested:
            vals = samples[pid, f]
            require(vals, f"Missing frame {pid}/{f}")
            use = [v for v in vals if not v[0]] or vals
            call = median(v[1] for v in use)
            body[f] = (call, call + median(v[2] for v in use))
        calibrated[pid] = replace(
            t,
            body=body,
            node_factors=tuple(factors[pid[0]]),
            preparation_s=median(b["proc_launch_to_first_frame_start_s"] for b in pool),
            premium_s=median(b["first_frame_premium_s"] for b in pool),
            release_s=median(b["last_frame_to_release_s"] for b in pool),
        )
    return calibrated


def check_dispatches(traces, config, batch, blocks, frames):
    """Reconstruct decisions using actual reports in controller-clock order."""
    events = [(a.time_s, 0, a) for a in batch]
    events.extend((f["controller_frame_rx_s"], 1, f) for f in frames)
    events.extend((b["block_start_s"], 2, b) for b in blocks)
    scheduler = Scheduler(config)
    lookup = {key(b): b for b in blocks}
    free = [0.0] * 5
    for time, kind, r in sorted(events, key=lambda x: x[:2]):
        if kind == 0:
            trace = traces[r.pair_id]
            scheduler.submit(
                r.job_id,
                trace.requested,
                trace.prior,
                trace.history if r.share else None,
                arrival_s=r.time_s,
            )
        elif kind == 1:
            b = lookup[key(r)]
            require(scheduler.owners[gpu(r)] == r["job_id"], "Frame received on unexpected GPU")
            scheduler.complete(
                gpu(r),
                time,
                r["frame"],
                r["render_call_s"],
                r["frame_wall_s"],
                b["proc_launch_to_first_frame_start_s"] if r["order"] == 0 else 0.0,
            )
        else:
            require(time >= free[gpu(r)] and r["block_end_s"] > time, "Overlapping GPU blocks")
            free[gpu(r)] = r["block_end_s"]
            d = scheduler.dispatch(gpu(r), time)
            require(
                d is not None
                and d.job_id == r["job_id"]
                and d.frames == tuple(range(r["start_frame"], r["end_frame"] + 1)),
                f"Dispatch mismatch {key(r)}",
            )
            close(d.predicted_s, r["predicted_block_s"])
    require(
        not scheduler.owners and all(not j.remaining for j in scheduler.jobs.values()),
        "Incomplete measured replay",
    )


def measured(jobs, blocks):
    duration = []
    providers = []
    waits = []
    for j in jobs:
        local = [b for b in blocks if b["job_id"] == j["job_id"]]
        start = min(b["block_start_s"] for b in local)
        end = max(b["block_end_s"] for b in local)
        close(start, j["first_dispatch_s"])
        close(end, j["finish_s"])
        elapsed = (end - j["arrival_s"]) / 60
        duration.append(elapsed)
        if j["provider"]:
            providers.append(elapsed)
        else:
            waits.append((start - j["arrival_s"]) / 60)
    require(len(duration) == 10 and len(providers) == len(waits) == 5, "Unexpected provider count")
    return {
        "jct": fmean(duration),
        "provider": fmean(providers),
        "wait": fmean(waits),
        "p95": max(waits),
        "busy": math.fsum(b["block_end_s"] - b["block_start_s"] for b in blocks) / 60,
        "decision": fmean(b["controller_decision_ms"] for b in blocks),
        "gap": fmean(
            b["inter_block_gap_ms"] for b in blocks if b["inter_block_gap_ms"] is not None
        ),
    }


def run(out, quick=False, workers=1):
    jobs, blocks, frames, params = load()
    base = load_traces()
    prior = params["global_prior"]
    cold = Prior(prior["render_s"], prior["u_s"], prior["initialization_s"])
    data = {}
    models = []
    for policy in POLICIES:
        group = [j for j in jobs if j["policy"] == policy]
        observed = [b for b in blocks if b["policy"] == policy]
        reports = [f for f in frames if f["policy"] == policy]
        require(len(reports) == 264, "Incomplete policy trace")
        batch = [
            Arrival(j["job_id"], j["pair_id"], j["arrival_s"], bool(j["provider"])) for j in group
        ]
        traces = {
            a.pair_id: base[a.pair_id]
            if a.share and policy != "H0-SRPT"
            else replace(base[a.pair_id], prior=cold)
            for a in batch
        }
        cfg = Config(policy, 1 if policy in ("H0-SRPT", "H1") else 2)
        check_dispatches(traces, cfg, batch, observed, reports)
        row = measured(group, observed)
        calibrated = fit(traces, blocks, frames, params["node_factors"], policy)
        for label, inputs in (("original", traces), ("leave_policy_out", calibrated)):
            sim = simulate(inputs, batch, cfg)
            jct = sim.mean_jct_s / 60
            busy = math.fsum(b.busy_s for b in sim.blocks) / 60
            models.append(
                {
                    "policy": policy,
                    "model": label,
                    "sim_jct": jct,
                    "sim_busy": busy,
                    "jct_error": 100 * abs(row["jct"] / jct - 1),
                    "busy_error": 100 * abs(row["busy"] / busy - 1),
                }
            )
        data[policy] = dict(
            policy=policy,
            **row,
            jct_error=models[-1]["jct_error"],
            busy_error=models[-1]["busy_error"],
        )
    ref = data["H1"]
    for r in data.values():
        r["gain"] = c.gain(data["H0-SRPT"]["jct"], r["jct"])
        saved = ref["provider"] - r["provider"]
        extra = 2 * (r["jct"] - ref["jct"]) + saved
        r["gamma"] = extra / saved if saved > 1e-9 else None
    c.write(out / "table9.csv", data.values())
    c.write(out / "calibrated.csv", models)
    c.check("table9", data.values())
    print("Verified 40 measured jobs, 262 dispatches and 1,056 frame reports.")
