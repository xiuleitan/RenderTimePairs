"""Mechanism, event ordering and trace-replay regression tests."""

import math
import unittest
from dataclasses import replace

from experiments.scheduling import arrivals, queues
from src.scheduler import (
    Config,
    Prior,
    Scheduler,
    fluid_horizon,
    legal_lengths,
    nearest_prefix,
    proxy_blocks,
)
from src.simulator import Arrival, Trace, load_traces, simulate


def contenders(policy="LP-Full", gpus=2):
    """Base costs 40 s and the provider costs 55 s including setup proxies."""
    scheduler = Scheduler(Config(policy, weight=2, gpus=gpus))
    scheduler.submit("base", range(40), Prior(1, 0, 0))
    scheduler.submit("provider", range(10), Prior(1, 0, 4), dict.fromkeys(range(10), 3.5))
    return scheduler


class SchedulingTests(unittest.TestCase):
    def test_overtake_takes_the_longest_affordable_prefix(self):
        d = contenders().dispatch(0, 0)
        self.assertEqual((d.job_id, d.reason), ("provider", "short_overtake"))
        self.assertEqual(d.ordinary_count, 5)
        self.assertEqual(len(d.frames), 4)
        self.assertEqual((d.predicted_s, d.budget_s), (18, 20))
        self.assertGreater(d.predicted_s + 3.5, d.budget_s)
        fixed = contenders("FP").dispatch(0, 0)
        self.assertEqual(len(fixed.frames), 5)
        self.assertGreater(fixed.predicted_s, fixed.budget_s)

    def test_rejected_preview_leaves_the_provider_unchanged(self):
        s = Scheduler(Config(gpus=2))
        s.submit("base", range(10), Prior(1, 0, 0))
        s.submit("provider", range(4), Prior(1, 0, 1), dict.fromkeys(range(4), 2.9))
        d = s.dispatch(0, 0)
        self.assertEqual((d.job_id, d.proposed, d.reason), ("base", "provider", "yield"))
        self.assertEqual(s.jobs["provider"].remaining, list(range(4)))
        self.assertFalse(s.jobs["provider"].tail)
        self.assertIsNone(s.reserved)

    def test_reservation_precedes_new_arrivals_and_lasts_one_dispatch(self):
        s = contenders()
        s.dispatch(0, 0)
        self.assertEqual(s.reserved, "base")
        s.submit("new", range(2), Prior(0.1, 0, 0))
        d = s.dispatch(1, 0)
        self.assertEqual((d.job_id, d.reason), ("base", "reserved_first_service"))
        self.assertEqual(d.frames, (0, 1))
        self.assertIsNone(s.reserved)
        orig = contenders("LP-Orig")
        orig.dispatch(0, 0)
        self.assertIsNone(orig.reserved)

    def test_guard_waits_for_an_ordinary_report(self):
        s = Scheduler(Config(gpus=3))
        s.submit("base", range(40), Prior(1, 0, 0))
        s.submit("p", range(40), Prior(1, 0, 0), dict.fromkeys(range(40), 1.5))
        self.assertEqual(s.dispatch(0, 0).job_id, "p")
        self.assertEqual(s.dispatch(1, 0).job_id, "base")
        s.complete(1, 1, 0, 1, 1)
        self.assertTrue(s.jobs["base"].guarded)
        self.assertEqual(s.dispatch(2, 1).base, "p")
        s.complete(1, 2, 1, 1, 1)
        self.assertFalse(s.jobs["base"].guarded)
        self.assertEqual(s.dispatch(1, 2).base, "base")

    def test_guard_does_not_idle_an_available_gpu(self):
        s = Scheduler(Config(gpus=3))
        s.submit("base", range(60), Prior(1, 0, 0))
        s.submit("p", range(9), Prior(1, 0, 0), dict.fromkeys(range(9), 7.0))
        self.assertEqual(s.dispatch(0, 0).job_id, "p")
        self.assertEqual(s.dispatch(1, 0).job_id, "base")
        # Let GPU 2 drain the provider before either of the first GPUs reports.
        now = 0.0
        while s.jobs["p"].remaining:
            block = s.dispatch(2, now)
            self.assertEqual(block.job_id, "p")
            for f in block.frames:
                now += 1
                s.complete(2, now, f, 1, 1)
        self.assertTrue(s.jobs["base"].guarded)
        self.assertEqual(s.dispatch(2, now).job_id, "base")

    def test_estimated_zero_never_releases_a_gpu(self):
        s = Scheduler(Config(gpus=1))
        s.submit("j", range(4), Prior(1, 0, 0))
        s.dispatch(0, 0)
        with self.assertRaises(ValueError):
            s.dispatch(0, 10_000)
        with self.assertRaises(ValueError):
            s.complete(0, 1, 1, 1, 1)

    def test_boundaries_and_horizon(self):
        self.assertEqual(legal_lengths(1, 1), [1])
        self.assertEqual(legal_lengths(5, 5), [2, 3, 5])
        self.assertEqual(nearest_prefix((1, 1, 1), 2), 3)
        self.assertEqual(proxy_blocks([1, 2, 3, 7, 9, 10], 2), 3)
        for offsets in ([0, 1, 6], [0, 20, 40]):
            horizon = fluid_horizon(10, offsets, 2)
            self.assertAlmostEqual(sum(max(0, horizon - r - 2) for r in offsets), 10)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.trace = Trace((1, 2), {2: 7}, Prior(1, 0, 0), 2, 1, {1: (3, 3), 2: (4, 4)})

    def test_simultaneous_completions_then_tied_arrivals(self):
        batch = [
            Arrival(j, "pair", t, False) for j, t in [("B", 0), ("A", 0), ("D", 10), ("C", 10)]
        ]
        result = simulate({"pair": self.trace}, batch, Config(gpus=2))
        self.assertEqual(
            [(b.dispatch.job_id, b.dispatch.gpu) for b in result.blocks],
            [("B", 0), ("A", 1), ("D", 0), ("C", 1)],
        )
        for job in result.jobs.values():
            self.assertEqual((job.wait_s, job.jct_s, job.busy_s), (0, 10, 10))

    def test_gaps_repeat_startup_without_extra_frames(self):
        trace = replace(self.trace, requested=(1, 2, 5), body={**self.trace.body, 5: (4, 5)})
        result = simulate({"x": trace}, [Arrival("j", "x", 3, False)], Config(gpus=1))
        self.assertEqual([b.dispatch.frames for b in result.blocks], [(1, 2), (5,)])
        self.assertEqual(result.jobs["j"].jct_s, 18)
        self.assertEqual(result.jobs["j"].stall_s, 0)

    def test_private_future_and_hidden_old_times_do_not_affect_initial_dispatch(self):
        alternate = replace(
            self.trace,
            history={2: 9e5},
            preparation_s=123,
            premium_s=45,
            body={1: (300, 300), 2: (400, 400)},
        )
        batch = [Arrival("j", "p", 0, True)]
        config = Config(policy="H0-SRPT")
        a, b = [simulate({"p": t}, batch, config) for t in (self.trace, alternate)]
        self.assertEqual(a.blocks[0].dispatch, b.blocks[0].dispatch)
        self.assertNotEqual(a.mean_jct_s, b.mean_jct_s)

    def test_invalid_workloads(self):
        a = Arrival("j", "p", 0, False)
        for batch in ([], [a, a], [replace(a, time_s=math.inf)], [replace(a, time_s=-1)]):
            with self.assertRaises(ValueError):
                simulate({"p": self.trace}, batch)

    def test_paper_queue(self):
        traces = load_traces()
        level, name, roster = next(queues())
        batch = arrivals(level, name, roster, 1)
        self.assertEqual(
            [a.job_id for a in batch if a.share],
            ["J04", "J06", "J09", "J10", "J11", "J12", "J14", "J16"],
        )
        result = simulate(traces, batch, Config())
        self.assertEqual(len(result.blocks), 117)
        self.assertAlmostEqual(result.mean_jct_s / 60, 40.34206843483, places=7)
        for block in result.blocks:
            d = block.dispatch
            if d.reason in ("short_overtake", "full_overtake"):
                self.assertLessEqual(d.predicted_s, d.budget_s)


if __name__ == "__main__":
    unittest.main()
