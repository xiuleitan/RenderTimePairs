"""Cross-experiment invariants, physical calibration and replay checks."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from experiments import dataset, prototype, scalability, sensitivity
from experiments.individual import summarize
from experiments.scheduling import arrivals, queues
from src.data import rows
from src.scheduler import Config, Prior, Scheduler
from src.simulator import Arrival, Trace, load_traces, simulate


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.traces = load_traces()
        cls.queue = next(queues())

    def test_visibility_masks_are_nested(self):
        previous = set()
        for coverage in (0, 25, 50, 75, 100):
            q = arrivals(*self.queue, 1, coverage=coverage)
            providers = {a.job_id for a in q if a.share}
            self.assertTrue(previous.issubset(providers))
            self.assertEqual(len(providers), len(q) * coverage // 100)
            previous = providers

    def test_unrewarded_provider_keeps_history(self):
        s = Scheduler()
        s.submit("target", range(10), Prior(10, 0, 0), dict.fromkeys(range(10), 3), reward=False)
        self.assertTrue(s.jobs["target"].provider)
        self.assertFalse(s.jobs["target"].reward)
        self.assertEqual(s.jobs["target"].model.predict([2]), {2: 3})

    def test_probe_all_hides_the_reference_for_b1(self):
        s = Scheduler(Config("B1", 1))
        s.submit("cold", range(100), Prior(1, 0, 0), dict.fromkeys(range(100), 12))
        d = s.dispatch(0, 0)
        self.assertFalse(s.jobs["cold"].provider)
        self.assertEqual(len(d.frames), 2)
        self.assertTrue(s.jobs["cold"].guarded)

    def test_aging_only_changes_unstarted_scores(self):
        s = Scheduler(Config("B6-60", 2))
        s.submit("old", range(10), Prior(2, 0, 0))
        s.submit("new", range(10), Prior(1.5, 0, 0), arrival_s=3600)
        d = s.dispatch(0, 3600)
        self.assertEqual((d.base, d.job_id), ("new", "old"))

    def test_capped_offset_is_per_job(self):
        data = []
        for hidden, shared, paid in ((10, 15, 1), (10, 15, 15)):
            data.append(
                {
                    "hidden_min": hidden,
                    "shared_min": shared,
                    "rewarded_min": paid,
                    "weight": 2,
                    "prio_gain_min": shared - paid,
                    "net_gain_min": hidden - paid,
                    "prio_gain_pct": 100 * (1 - paid / shared),
                    "net_gain_pct": 100 * (1 - paid / hidden),
                }
            )
        summary = summarize(data)
        self.assertEqual((summary["offset"], summary["residual"]), (50, 5))

    def test_mixed_arrivals_do_not_use_execution_labels(self):
        altered = {
            p: replace(v, body={f: (1.0, 1.0) for f in v.body}, preparation_s=0.0, premium_s=0.0)
            for p, v in self.traces.items()
        }
        for rounds in (1, 2):
            batch = scalability.workload(self.traces, rounds, 1, 5, 0.9, 1)
            self.assertEqual(batch, scalability.workload(altered, rounds, 1, 5, 0.9, 1))
            self.assertEqual(len(batch), rounds * 73)
            self.assertEqual(sum(a.share for a in batch), len(batch) // 2)

    def test_global_prior_matches_prototype(self):
        prior = sensitivity.global_prior()
        cold = prototype.load()[-1]["global_prior"]
        self.assertAlmostEqual(prior.render_s, cold["render_s"])
        self.assertAlmostEqual(prior.extra_s, cold["u_s"])
        self.assertAlmostEqual(prior.setup_s, cold["initialization_s"])

    def test_policy_under_test_is_excluded_from_calibration(self):
        jobs, blocks, frames, params = prototype.load()
        traces = {j["pair_id"]: self.traces[j["pair_id"]] for j in jobs}
        altered = [dict(r, render_call_s=1e5) if r["policy"] == "FP" else r for r in frames]
        a = prototype.fit(traces, blocks, frames, params["node_factors"], "FP")
        b = prototype.fit(traces, blocks, altered, params["node_factors"], "FP")
        self.assertEqual(a, b)

    def test_release_lag_holds_the_gpu(self):
        trace = Trace((1, 2), {2: 1}, Prior(1, 0, 0), 2, 1, {1: (3, 3), 2: (4, 4)}, (2.0,), 5)
        result = simulate(
            {"p": trace}, [Arrival(j, "p", 0, False) for j in ("a", "b")], Config(gpus=1)
        )
        self.assertEqual(result.jobs["a"].finish_s, 22)
        self.assertEqual(result.jobs["b"].first_s, 22)

    def test_full_prototype_and_dataset(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            prototype.run(out)
            self.assertEqual(len(list(rows(out / "table9.csv"))), 4)
            dataset.run(out)
            for n in (1, 2):
                svg = ElementTree.parse(out / f"figure{n}.svg").getroot()
                self.assertTrue(svg.tag.endswith("svg"))


if __name__ == "__main__":
    unittest.main()
