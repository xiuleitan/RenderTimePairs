"""Online limited-priority dispatch for a shared, homogeneous GPU pool.

Only requests, permitted OLD measurements and completed observations enter
this module. Time, predicted work and the overtake budget are in seconds.
"""

import math
from dataclasses import dataclass
from statistics import fmean

from .baselines import make_model
from .rules import RULES

POLICIES = tuple(RULES)


@dataclass(frozen=True)
class Config:
    policy: str = "LP-Full"
    weight: float = 2.0
    gpus: int = 5
    waves: int = 4
    overhead_fraction: float = 0.1
    scale_proxy: bool = False  # Section 7.7 uses four waves per GPU

    def __post_init__(self):
        if self.policy not in POLICIES:
            raise ValueError(f"Unknown policy {self.policy}")
        if self.weight < 1 or not math.isfinite(self.weight):
            raise ValueError("Priority weight must be finite and at least one")
        if any(type(n) is not int or n < 1 for n in (self.gpus, self.waves)):
            raise ValueError("Use positive integer GPU and wave counts")
        if not 0 < self.overhead_fraction < 1:
            raise ValueError("Invalid setup fraction")


@dataclass(frozen=True)
class Prior:
    render_s: float
    extra_s: float
    setup_s: float

    def __post_init__(self):
        if (
            not math.isfinite(self.render_s + self.extra_s + self.setup_s)
            or self.render_s <= 0
            or min(self.extra_s, self.setup_s) < 0
        ):
            raise ValueError("Invalid cold-start prior")


@dataclass(frozen=True)
class Dispatch:
    job_id: str
    gpu: int
    start_s: float
    frames: tuple[int, ...]
    predicted_s: float
    reason: str
    base: str
    proposed: str
    budget_s: float
    ordinary_count: int


@dataclass
class _Active:
    frames: tuple[int, ...]
    tickets: dict
    last_progress_s: float
    done: int = 0
    preparation_s: float = 0.0
    first_render_s: float = 0.0


def _segments(frames):
    """Yield lengths of runs of consecutive frame numbers."""
    start = 0
    for i in range(1, len(frames)):
        if frames[i] != frames[i - 1] + 1:
            yield i - start
            start = i
    if frames:
        yield len(frames) - start


def proxy_blocks(frames, size):
    """Count fixed-size blocks, merging any singleton tail within each run."""
    count = 0
    for length in _segments(frames):
        q, r = divmod(length, size)
        count += q + int(r > 1 or q == 0)
    return count


def fluid_horizon(work_s, ready_s, setup_s):
    """Solve sum(max(0, H - ready_i - setup)) = work by adding GPUs in order."""
    starts = sorted(r + setup_s for r in ready_s)
    cumulative = 0.0
    for k, start in enumerate(starts, 1):
        cumulative += start
        horizon = (work_s + cumulative) / k
        if k == len(starts) or horizon <= starts[k]:
            return horizon
    raise ValueError("A nonempty GPU pool is required")


def nearest_prefix(walls, target):
    """Choose the nearest body time, prefer shorter ties, absorb a final singleton."""
    best = (math.inf, 0)
    total = 0.0
    for count, wall in enumerate(walls, 1):
        total += wall
        if count >= min(2, len(walls)):
            best = min(best, (abs(total - target), count))
            if total >= target:
                break
    count = best[1]
    return count + int(len(walls) - count == 1)


def legal_lengths(segment, ordinary):
    """A valid prefix cannot cross a gap or leave one isolated frame."""
    return [n for n in range(min(2, segment), ordinary + 1) if segment - n != 1]


@dataclass(frozen=True)
class _Estimate:
    walls: tuple[float, ...]
    body: float
    remaining: float


@dataclass(frozen=True)
class _Plan:
    tail: bool
    segment: int
    ordinary: int
    walls: tuple[float, ...]
    setup: float

    def cost(self, n):
        return self.setup + math.fsum(self.walls[:n])

    def affordable(self, limit):
        return max(
            (n for n in legal_lengths(self.segment, self.ordinary) if self.cost(n) <= limit),
            default=0,
        )


class _Job:
    """One predictor and its online estimates, independent for each submission."""

    def __init__(self, config, frames, prior, history, arrival_s, reward, predictor):
        self.config = config
        self.remaining = list(frames)
        self.provider = bool(history)
        self.arrival_s = arrival_s
        self.reward = self.provider and reward
        self.model = (
            predictor
            if predictor is not None
            else make_model("Full" if history else "NM", history, frames, prior.render_s)
        )
        self.cache = None
        self.extra_s = prior.extra_s
        self.extra_sum = 0.0
        self.reports = 0
        self.setup_s = prior.setup_s
        self.setup_samples = []
        self.active = {}
        self.started = False
        self.guarded = False
        self.tail = False
        denominator = config.gpus * config.waves if config.scale_proxy else 20
        self.proxy_size = max(2, math.ceil(len(frames) / denominator))
        work = math.fsum(self._walls(frames))
        self.target_body = min(
            work / config.gpus, max(work / (config.gpus * config.waves), self.amortization())
        )
        self.target_total = self.target_body + self.setup_s

    def _walls(self, frames):
        render = self.model.predict(frames)
        return tuple(render[f] + self.extra_s for f in frames)

    def amortization(self):
        fraction = self.config.overhead_fraction
        return self.setup_s * (1 - fraction) / fraction

    def ready(self, block, now):
        setup = self.setup_s if not block.done else 0.0
        work = math.fsum(self._walls(block.frames[block.done :]))
        return max(0.0, setup + work - (now - block.last_progress_s))

    def estimate(self, ready):
        # Unassigned forecasts change only on feedback or a dispatch for this job.
        if self.cache is None:
            walls = self._walls(self.remaining)
            setup = proxy_blocks(self.remaining, self.proxy_size) * self.setup_s
            self.cache = (walls, math.fsum(walls), setup)
        walls, body, setup = self.cache
        active = math.fsum(ready[gpu] for gpu in self.active)
        return _Estimate(walls, body, body + active + setup)

    def plan(self, estimate, ready, peers):
        """A preview has no side effects, including on entry to tail mode."""
        gpus = self.config.gpus
        tail = self.tail or estimate.body <= gpus * self.target_body
        if tail:
            root = fluid_horizon(estimate.body, ready, self.setup_s)
            own = max((ready[g] for g in self.active), default=0.0)
            base = max(0.0, max(root, own) - self.setup_s)
        else:
            base = max(0.0, self.target_total - self.setup_s)
        target = base
        if peers:
            quantum = max(0.0, min(peers) / gpus - self.setup_s)
            target = min(base, max(min(self.amortization(), base), quantum))
        segment = next(_segments(self.remaining))
        walls = estimate.walls[:segment]
        return _Plan(tail, segment, nearest_prefix(walls, target), walls, self.setup_s)

    def commit(self, gpu, now, plan, count):
        frames = tuple(self.remaining[:count])
        tickets = self.model.snapshot(frames) if hasattr(self.model, "snapshot") else {}
        self.cache = None
        self.active[gpu] = _Active(frames, tickets, now)
        self.started = True
        self.tail = plan.tail
        del self.remaining[:count]
        return frames

    def complete(self, gpu, now, frame, render_s, wall_s, preparation_s):
        block = self.active[gpu]
        if block.frames[block.done] != frame or now < block.last_progress_s:
            raise ValueError("Completion is out of order")
        if not (
            0 < render_s <= wall_s
            and preparation_s >= 0
            and math.isfinite(now + wall_s + preparation_s)
        ):
            raise ValueError("Invalid timing observation")
        self.cache = None
        self.reports += 1
        self.extra_sum += wall_s - render_s
        self.extra_s = self.extra_sum / self.reports
        if block.done == 0:
            # Startup affects the first frame. It updates only the auxiliary model.
            block.preparation_s = preparation_s
            block.first_render_s = render_s
        else:
            if block.done == 1:
                self.setup_samples.append(
                    block.preparation_s + max(0.0, block.first_render_s - render_s)
                )
                self.setup_s = fmean(self.setup_samples)
            if block.tickets:
                self.model.observe({frame: render_s}, saved_predictions=block.tickets)
            else:
                self.model.observe({frame: render_s})
            self.guarded = False
        block.done += 1
        block.last_progress_s = now
        if block.done == len(block.frames):
            del self.active[gpu]
            return True
        return False


class Scheduler:
    """Submit arrivals in order. Only a real block completion frees its GPU."""

    def __init__(self, config=None):
        self.config = Config() if config is None else config
        self.rule = RULES[self.config.policy]
        self.last_estimates = {}
        self.jobs = {}
        self.owners = {}
        self.reserved = None

    def submit(
        self, job_id, frames, prior, history=None, *, arrival_s=0.0, reward=True, predictor=None
    ):
        frames = tuple(frames)
        if (
            not isinstance(job_id, str)
            or not job_id
            or job_id in self.jobs
            or not frames
            or any(type(f) is not int for f in frames)
            or tuple(sorted(set(frames))) != frames
        ):
            raise ValueError("Job IDs must be unique and frames strictly increasing")
        if self.rule.history == "none":
            predictor = None
            history = None
        self.jobs[job_id] = _Job(
            self.config, frames, prior, history or {}, arrival_s, reward, predictor
        )

    def complete(self, gpu, now, frame, render_s, wall_s, preparation_s=0.0):
        if gpu not in self.owners:
            raise ValueError("The GPU is idle")
        owner = self.jobs[self.owners[gpu]]
        if owner.complete(gpu, now, frame, render_s, wall_s, preparation_s):
            del self.owners[gpu]

    def dispatch(self, gpu, now):
        """Assign one real slot. Ties follow the original submission order."""
        if not math.isfinite(now) or now < 0:
            raise ValueError("Dispatch time must be finite and nonnegative")
        if type(gpu) is not int or gpu not in range(self.config.gpus) or gpu in self.owners:
            raise ValueError("Expected a physically idle GPU")
        jobs = self.jobs
        eligible = [j for j in jobs if jobs[j].remaining]
        if not eligible:
            return None
        if self.reserved is None:
            # A guarded cold job can still run if no other job can take the GPU.
            alternatives = [j for j in eligible if not (jobs[j].guarded and jobs[j].active)]
            eligible = alternatives or eligible
        ready = [0.0] * self.config.gpus
        for g, name in self.owners.items():
            ready[g] = jobs[name].ready(jobs[name].active[g], now)
        estimates = {j: jobs[j].estimate(ready) for j in eligible}
        remaining = {j: e.remaining for j, e in estimates.items()}
        self.last_estimates = remaining
        rule = self.rule
        weight = self.config.weight if rule.weighted else 1.0
        base = min(eligible, key=remaining.get)

        def score(j):
            job = jobs[j]
            value = remaining[j] / weight if job.reward else remaining[j]
            if rule.aging_s and not job.started:
                value /= 1 + (now - job.arrival_s) / rule.aging_s
            return value

        proposed = min(eligible, key=score)
        budget = remaining[base] / self.config.gpus

        def preview(j):
            peers = [v for k, v in remaining.items() if k != j]
            return jobs[j].plan(estimates[j], ready, peers if rule.cap else [])

        next_reservation = None
        if self.reserved is not None:
            winner = self.reserved
            plan = preview(winner)
            count = plan.ordinary
            reason = "reserved_first_service"
        else:
            winner = proposed
            plan = preview(winner)
            count = plan.ordinary
            reason = "same_winner" if base == proposed else "fixed_overtake"
            if proposed != base and rule.budget:
                count = plan.affordable(budget)
                if not count:
                    winner = base
                    plan = preview(base)
                    count = plan.ordinary
                    reason = "yield"
                else:
                    reason = "full_overtake" if count == plan.ordinary else "short_overtake"
            if winner != base and rule.reserve and not jobs[base].started:
                next_reservation = base

        cold = not jobs[winner].provider and not jobs[winner].started
        probe = rule.short == "all" or (rule.short == "reservation" and self.reserved is not None)
        if cold and probe:
            count = min(legal_lengths(plan.segment, plan.ordinary))
            jobs[winner].guarded = rule.guard
        frames = jobs[winner].commit(gpu, now, plan, count)
        self.owners[gpu] = winner
        self.reserved = next_reservation
        return Dispatch(
            winner,
            gpu,
            now,
            frames,
            plan.cost(count),
            reason,
            base,
            proposed,
            budget,
            plan.ordinary,
        )
