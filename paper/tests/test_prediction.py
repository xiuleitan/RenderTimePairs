"""Protocol and online-prediction checks. Run from paper/ with unittest."""

import unittest
from collections import Counter
from dataclasses import replace

from experiments.prediction import next_block, random_draw, reveal, sum_error
from src.baselines import METHODS, make_model
from src.data import cold_start_priors, load_pairs, verify_inputs
from src.predictor import AmplitudeResidualPredictor


class PredictorTests(unittest.TestCase):
    def test_full_scores_the_pre_feedback_chord(self):
        model = AmplitudeResidualPredictor({1: 10, 2: 30, 3: 20}, [1, 2, 3])
        model.observe({1: 20, 3: 40})
        ticket = model.snapshot([2])
        self.assertEqual(ticket[2].anchor_frames, (1, 3))
        self.assertEqual(ticket[2].prediction_s, 60)
        model.observe({2: 45}, saved_predictions=ticket)
        # With the old chord, dx = dy = 0.5. The updated mean ratio is 1.75.
        self.assertAlmostEqual(model.alpha, (0.25 + 0.01 * 1.75) / (0.25 + 0.01))

    def test_delayed_observation_keeps_dispatch_snapshot(self):
        model = AmplitudeResidualPredictor({1: 10, 2: 30, 3: 20}, [1, 2, 3])
        model.observe({1: 20})
        saved = model.snapshot([2])
        model.observe({3: 40})
        model.observe({2: 50}, saved_predictions=saved)
        self.assertEqual(model.events[-1]["anchor_frames"], [1])
        self.assertEqual(model.events[-1]["normalization_before_s"], 20)
        before = model.state()
        model.observe({2: 50})
        self.assertEqual(model.state(), before)
        with self.assertRaises(ValueError):
            model.observe({2: 55})

    def test_simplified_and_unpaired_target(self):
        model = make_model("Simplified", {10: 5, 11: 10}, [10, 11, 12], prior_s=3)
        self.assertEqual(model.predict([12])[12], 7.5)
        model.observe({10: 15})
        self.assertEqual(model.predict([11, 12]), {11: 30, 12: 15})
        model.observe({12: 2})
        self.assertEqual(model.alpha, 3)

    def test_future_labels_are_invisible(self):
        old = {1: 12.0, 2: 14.0, 3: 14.0, 4: 12.0}
        for method in METHODS:
            with self.subTest(method=method):
                forecasts = []
                for future in (8.0, 800.0):
                    model = make_model(method, old, list(old), prior_s=5)
                    labels = {1: 10.0, 2: 11.0, 3: future, 4: future}
                    reveal(model, 1, labels)
                    reveal(model, 2, labels)
                    forecasts.append(model.predict([3, 4]))
                self.assertEqual(*forecasts)

    def test_online_controls_never_use_reference_times(self):
        for method in ("NI", "NM"):
            m = make_model(method, {1: 99, 2: 100}, [1, 2], prior_s=7)
            self.assertEqual(m.predict([2])[2], 7)
            m.observe({1: 11})
            self.assertEqual(m.predict([2])[2], 11)

    def test_two_distinct_ratio_baselines(self):
        for method, expected in (("TL", 15), ("GR", 12.5)):
            m = make_model(method, {1: 10, 2: 30, 3: 10}, [1, 2, 3], prior_s=1)
            m.observe({1: 20, 2: 30})
            self.assertAlmostEqual(m.predict([3])[3], expected)


class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        verify_inputs()
        cls.pairs = load_pairs()

    def test_first_frame_excluded_and_split_preserved(self):
        self.assertEqual(
            Counter(p.split for p in self.pairs.values()), {"development": 46, "test": 73}
        )
        for p in self.pairs.values():
            self.assertNotIn(p.requested[0], p.new_s)
            self.assertEqual(list(p.new_s), list(p.requested[1:]))
        self.assertNotIn(101, self.pairs["D01"].old_s)

    def test_prior_excludes_test_and_target_sequence(self):
        priors = cold_start_priors(self.pairs)
        target = self.pairs["D01"]
        altered = {
            pid: replace(p, old_s={1: 1e8}) if p.split == "test" or p.group == target.group else p
            for pid, p in self.pairs.items()
        }
        self.assertEqual(priors[target.pair_id], cold_start_priors(altered)[target.pair_id])

    def test_frozen_draw_and_shared_holdout(self):
        order, held = random_draw(self.pairs["D01"], 0)
        self.assertEqual(order, [117, 107, 123, 102, 121, 111, 125, 113])
        self.assertEqual(set(held), set(range(102, 135)) - set(order))
        counts = Counter()
        for p in self.pairs.values():
            if p.split == "development":
                order, held = random_draw(p, 0)
                self.assertTrue(set(order).isdisjoint(held))
                self.assertEqual(set(order + held), p.old_s.keys() & p.new_s.keys())
                counts.update(k for k in (2, 4, 8) if k <= len(order))
        self.assertEqual(counts, {2: 46, 4: 42, 8: 36})

    def test_block_respects_gaps_and_sum_error_allows_cancellation(self):
        self.assertEqual(next_block([1, 2, 4, 5], 100), [1, 2])
        self.assertEqual(next_block([1, 2, 3, 4], 41), [1, 2, 3])
        self.assertEqual(sum_error({1: 2, 2: 4}, {1: 3, 2: 3}, [1, 2]), 0)


if __name__ == "__main__":
    unittest.main()
