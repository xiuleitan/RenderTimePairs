"""Measure local dispatch latency separately from the simulated GPU clock."""

from functools import wraps
from math import ceil
from time import perf_counter_ns

from src.data import rows
from src.scheduler import Config, Scheduler
from src.simulator import load_traces, simulate

from . import common as c
from .bridge import MODELS
from .scalability import workload
from .scheduling import arrivals, queues


def timed(method, samples, skip_empty=False):
    @wraps(method)
    def invoke(*args, **kwargs):
        start = perf_counter_ns()
        value = method(*args, **kwargs)
        duration = perf_counter_ns() - start
        if not skip_empty or value is not None:
            samples.append(duration)
        return value

    return invoke


def measure(traces, batch, cfg, model):
    control, dispatch, forecast = [], [], []

    class Measured(Scheduler):
        def submit(self, job_id, *args, **kwargs):
            super().submit(job_id, *args, **kwargs)
            predictor = self.jobs[job_id].model
            for name in ("predict", "observe", "snapshot"):
                if hasattr(predictor, name):
                    setattr(predictor, name, timed(getattr(predictor, name), forecast))

    def make(config):
        s = Measured(config)
        s.submit = timed(s.submit, control)
        s.complete = timed(s.complete, control)
        s.dispatch = timed(timed(s.dispatch, dispatch, True), control)
        return s

    result = simulate(traces, batch, cfg, provider_model=model, scheduler_factory=make)
    n = len(result.blocks)
    if len(dispatch) != n:
        raise ValueError("Incorrect dispatch count")
    return {
        "blocks": n,
        "predictor_ms": sum(forecast) / 1e6,
        "controller_ms": sum(control) / 1e6,
        "ms_per_block": sum(control) / 1e6 / n,
        "dispatch_p95_ms": sorted(dispatch)[ceil(n * 0.95) - 1] / 1e6,
    }


def run(out, quick=False, workers=1):
    traces = load_traces()
    rows_out = []
    for r in rows(c.PAPER / "expected/serial_timing.csv"):
        m = int(r["m"])
        batch = workload(traces, 2, 1, m, 0.9, 1)
        measured = measure(traces, batch, Config(r["arm"], 2, m, scale_proxy=True), "Full")
        if measured["blocks"] != int(r["blocks"]):
            raise ValueError("Dispatch count differs from timing reference")
        rows_out.append(dict(gpus=m, arm=r["arm"], **measured))
        if quick:
            break
    c.write(out / "timing.csv", rows_out)
    records = []
    for q in queues():
        batch = arrivals(*q, 1)
        for model in MODELS:
            records.append(
                dict(
                    queue=q[1] + "_" + q[0], model=model, **measure(traces, batch, Config(), model)
                )
            )
        if quick:
            break
    c.write(out / "timing_predictors.csv", records)
    print("Local times are machine-dependent. Dispatch counts checked.")
