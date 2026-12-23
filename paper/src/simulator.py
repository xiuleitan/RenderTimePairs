"""Discrete-event trace replay. Future timings live only in this module."""

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import count
from statistics import fmean, median

from .data import ROOT, cold_start_priors, load_pairs, rows, verify_inputs
from .scheduler import Config, Dispatch, Prior, Scheduler


@dataclass(frozen=True)
class Arrival:
    job_id: str
    pair_id: str
    time_s: float
    share: bool


@dataclass(frozen=True)
class Trace:
    requested: tuple[int, ...]
    history: dict[int, float]
    prior: Prior
    preparation_s: float
    premium_s: float
    body: dict[int, tuple[float, float]]  # Frame -> (render, wall) seconds, excluding startup

    def __post_init__(self):
        if not self.requested or set(self.body) != set(self.requested):
            raise ValueError("Private timing labels must cover the request")
        if (
            min(self.preparation_s, self.premium_s) < 0
            or not math.isfinite(self.preparation_s + self.premium_s)
            or any(not (0 < r <= w and math.isfinite(w)) for r, w in self.body.values())
        ):
            raise ValueError("Invalid trace timings")


def load_traces(root=ROOT):
    """Build per-pair priors and execution costs from the three public timing tables."""
    verify_inputs(root)
    pairs = load_pairs(root)
    render_priors = cold_start_priors(pairs)
    prep = {(r["pair_id"], r["role"]): float(r["preparation_s"]) for r in rows(root / "runs.csv")}
    records = defaultdict(list)
    for r in rows(root / "frames.csv"):
        records[r["pair_id"], r["role"]].append(
            (int(r["order"]), int(r["frame"]), float(r["render_call_s"]), float(r["frame_wall_s"]))
        )
    for trace in records.values():
        trace.sort()

    def premium(trace):
        return max(0.0, trace[0][2] - trace[1][2])

    # The startup and wall-extra models always start with development-only OLD priors.
    groups = defaultdict(list)
    for pid, pair in pairs.items():
        if pair.split == "development":
            old = records[pid, "old"]
            extra = fmean(wall - render for _, _, render, wall in old[1:])
            groups[pair.project, pair.group].append((extra, prep[pid, "old"] + premium(old)))
    donors = {key: tuple(map(median, zip(*values, strict=True))) for key, values in groups.items()}

    result = {}
    for pid, pair in pairs.items():
        other = [
            values
            for (project, group), values in donors.items()
            if project == pair.project and group != pair.group
        ]
        extra, setup = map(median, zip(*other, strict=True))
        prior = Prior(render_priors[pid], extra, setup)
        new = records[pid, "new"]
        startup = premium(new)
        body = {}
        for i, f, render, wall in new:
            # Remove the measured first-call premium once. Each dispatch pays it once.
            offset = startup if i == 0 else 0.0
            body[f] = (render - offset, wall - offset)
        result[pid] = Trace(pair.requested, pair.old_s, prior, prep[pid, "new"], startup, body)
    return result


@dataclass(frozen=True)
class Block:
    dispatch: Dispatch
    finish_s: float

    @property
    def busy_s(self):
        return self.finish_s - self.dispatch.start_s


@dataclass(frozen=True)
class JobResult:
    arrival: Arrival
    first_s: float
    finish_s: float
    stall_s: float
    busy_s: float

    @property
    def jct_s(self):
        return self.finish_s - self.arrival.time_s

    @property
    def wait_s(self):
        return self.first_s - self.arrival.time_s


@dataclass(frozen=True)
class Replay:
    jobs: dict[str, JobResult]
    blocks: list[Block]

    @property
    def mean_jct_s(self):
        return fmean(j.jct_s for j in self.jobs.values())


def _summary(arrival, blocks, requested):
    """Dispatch order defines the frame sequence. Overlapping blocks count once for stall."""
    if tuple(f for b in blocks for f in b.dispatch.frames) != requested:
        raise RuntimeError("Missing, duplicated or out-of-order frame")
    first = end = blocks[0].dispatch.start_s
    gaps = []
    for b in blocks:
        gaps.append(max(0.0, b.dispatch.start_s - end))
        end = max(end, b.finish_s)
    return JobResult(arrival, first, end, math.fsum(gaps), math.fsum(b.busy_s for b in blocks))


def simulate(traces, arrivals, config=None):
    """Run one queue. Each submission gets a new predictor, even for repeated pairs.

    Simultaneous events follow insertion order within each phase. First process
    frame completions, then admit arrivals, then dispatch in ascending GPU order.
    """
    config = Config() if config is None else config
    arrivals = sorted(arrivals, key=lambda a: a.time_s)
    by_id = {a.job_id: a for a in arrivals}
    if not arrivals or len(by_id) != len(arrivals):
        raise ValueError("Use a nonempty queue with unique job IDs")
    if any(
        a.pair_id not in traces
        or a.time_s < 0
        or not math.isfinite(a.time_s)
        or type(a.share) is not bool
        for a in arrivals
    ):
        raise ValueError("Invalid arrival")

    scheduler = Scheduler(config)
    events = []
    serial = count()
    idle = set(range(config.gpus))
    dispatches = []
    finished = {}
    cursor = 0

    def schedule(dispatch, index, start):
        trace = traces[by_id[dispatch.job_id].pair_id]
        frame = dispatch.frames[index]
        render, wall = trace.body[frame]
        if index == 0:
            start += trace.preparation_s
            render += trace.premium_s
            wall += trace.premium_s
        heapq.heappush(events, (start + wall, next(serial), dispatch, index, render, wall))

    while events or cursor < len(arrivals):
        now = min(
            events[0][0] if events else math.inf,
            arrivals[cursor].time_s if cursor < len(arrivals) else math.inf,
        )
        while events and events[0][0] == now:
            _, _, d, index, render, wall = heapq.heappop(events)
            trace = traces[by_id[d.job_id].pair_id]
            scheduler.complete(
                d.gpu,
                now,
                d.frames[index],
                render,
                wall,
                trace.preparation_s if index == 0 else 0.0,
            )
            if index + 1 < len(d.frames):
                schedule(d, index + 1, now)
            else:
                finished[d] = now
                idle.add(d.gpu)
        while cursor < len(arrivals) and arrivals[cursor].time_s == now:
            a = arrivals[cursor]
            trace = traces[a.pair_id]
            visible = a.share and config.policy != "H0-SRPT"
            scheduler.submit(
                a.job_id, trace.requested, trace.prior, trace.history if visible else None
            )
            cursor += 1
        for gpu in sorted(idle):
            d = scheduler.dispatch(gpu, now)
            if d is None:
                break
            idle.remove(gpu)
            dispatches.append(d)
            schedule(d, 0, now)

    blocks = [Block(d, finished[d]) for d in dispatches]
    grouped = defaultdict(list)
    for b in blocks:
        grouped[b.dispatch.job_id].append(b)
    jobs = {a.job_id: _summary(a, grouped[a.job_id], traces[a.pair_id].requested) for a in arrivals}
    return Replay(jobs, blocks)
