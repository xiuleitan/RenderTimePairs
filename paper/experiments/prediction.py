"""Reproduce Table 3 and the matched-frame comparison in Section 7.2."""

import csv
import hashlib
import math
from collections import Counter
from pathlib import Path
from statistics import fmean

from src.baselines import METHODS, make_model
from src.data import cold_start_priors, load_pairs, rows, verify_inputs
from src.predictor import AmplitudeResidualPredictor

PAPER = Path(__file__).resolve().parents[1]
BUDGETS = (2, 4, 8)
SEEDS = range(30)


def random_draw(pair, seed):
    """Select the largest eligible pool once. Every budget uses the same holdout."""
    shared = pair.old_s.keys() & pair.new_s.keys()
    maximum = max(k for k in BUDGETS if 4 * k <= len(shared))

    def priority(frame):
        # Keep the original protocol namespace so the published draws are exact.
        payload = f"topic2-d-feedback-v1|{pair.pair_id}|{seed}|{frame}".encode()
        return hashlib.sha256(payload).digest(), frame

    order = sorted(shared, key=priority)[:maximum]
    return order, sorted(shared.difference(order))


def reveal(model, frame, labels):
    """Capture the forecast before looking up one completed render-call time."""
    if isinstance(model, AmplitudeResidualPredictor):
        saved = model.snapshot([frame])
        model.observe({frame: labels[frame]}, saved_predictions=saved)
    else:
        model.observe({frame: labels[frame]})


def forecast(model, frames):
    predicted = model.predict(frames)
    if any(not math.isfinite(predicted[f]) or predicted[f] <= 0 for f in frames):
        raise ArithmeticError("Expected finite, positive predictions")
    return predicted


def frame_error(predicted, labels, frames):
    error = math.fsum(abs(predicted[f] - labels[f]) for f in frames)
    return 100 * error / math.fsum(labels[f] for f in frames)


def sum_error(predicted, labels, frames):
    actual = math.fsum(labels[f] for f in frames)
    return 100 * abs(math.fsum(predicted[f] for f in frames) - actual) / actual


def next_block(remaining, total_requested):
    """Use the five-GPU reference size and stop at the first gap in frame IDs."""
    block = [remaining[0]]
    for f in remaining[1 : max(2, math.ceil(total_requested / 20))]:
        if f != block[-1] + 1:
            break
        block.append(f)
    return block


def prefix_scores(pair, method, prior):
    model = make_model(method, pair.old_s, pair.requested, prior)
    labels = pair.new_s
    frames = sorted(labels)
    scores, snapshots = [], {}
    observed = 0
    for k in (0, *BUDGETS):
        for f in frames[observed:k]:
            reveal(model, f, labels)
        observed = k
        remaining = frames[k:]
        block = next_block(remaining, len(pair.requested))
        predicted = forecast(model, remaining)
        snapshots[k] = predicted
        scores.append(
            {
                "split": pair.split,
                "project": pair.project,
                "pair_id": pair.pair_id,
                "method": method,
                "k": k,
                "remaining_n": len(remaining),
                "next_block_n": len(block),
                "frame_nmae_pct": frame_error(predicted, labels, remaining),
                "next_block_error_pct": sum_error(predicted, labels, block),
                "remaining_work_error_pct": sum_error(predicted, labels, remaining),
            }
        )
    return scores, snapshots


def random_scores(pair, method, prior, draws, prefix):
    """Average draws within a pair before aggregating across eligible pairs."""
    labels = pair.new_s
    scores = {k: [] for k in BUDGETS}
    for order, held in draws:
        model = make_model(method, pair.old_s, pair.requested, prior)
        for k, frame in enumerate(order, 1):
            reveal(model, frame, labels)
            if k not in scores:
                continue
            predicted = forecast(model, held)
            # The text after Table 3 compares both orders on common unseen frames.
            same = [f for f in held if f in prefix[k]]
            scores[k].append(
                (
                    frame_error(predicted, labels, held),
                    frame_error(predicted, labels, same),
                    frame_error(prefix[k], labels, same),
                )
            )
    for k, values in scores.items():
        if values:
            random, matched, sequential = map(fmean, zip(*values, strict=True))
            yield {
                "project": pair.project,
                "pair_id": pair.pair_id,
                "method": method,
                "k": k,
                "draws": len(values),
                "frame_nmae_pct": random,
                "matched_random_pct": matched,
                "matched_prefix_pct": sequential,
            }


def average(records, k, field="frame_nmae_pct", project=None):
    return fmean(
        r[field] for r in records if r["k"] == k and (project is None or r["project"] == project)
    )


def summarize(random, prefix):
    """Table order, including separate columns for Charge and Singularity."""
    table, zero, matched = [], [], []
    for method in METHODS:
        dev = [r for r in random if r["method"] == method]
        test = [r for r in prefix if r["method"] == method and r["split"] == "test"]

        counts = Counter(r["k"] for r in dev)
        if counts != {2: 46, 4: 42, 8: 36} or len(test) != 73 * 4:
            raise ValueError(f"Unexpected evaluation cohort for {method}")
        row = {
            "method": method,
            "random_2": average(dev, 2),
            "random_2_charge": average(dev, 2, project="Charge"),
            "random_2_singularity": average(dev, 2, project="Singularity"),
            "random_4": average(dev, 4),
            "random_8": average(dev, 8),
        }
        cold = {"method": method}
        for name, metric in (
            ("frame", "frame_nmae_pct"),
            ("block", "next_block_error_pct"),
            ("work", "remaining_work_error_pct"),
        ):
            cold[name] = average(test, 0, metric)
            for k in BUDGETS if name == "frame" else (4, 8):
                row[f"{name}_{k}"] = average(test, k, metric)
        table.append(row)
        zero.append(cold)
        for k in BUDGETS:
            matched.append(
                {
                    "method": method,
                    "k": k,
                    "pairs": counts[k],
                    "random_pct": average(dev, k, "matched_random_pct"),
                    "prefix_pct": average(dev, k, "matched_prefix_pct"),
                }
            )
    return table, zero, matched


def write_csv(path, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def compare(records, path):
    """Compare only after recomputation. Reference entries use two decimal places."""
    reference = list(rows(path))
    if [r["method"] for r in reference] != list(METHODS) or [r["method"] for r in records] != list(
        METHODS
    ):
        raise ValueError(f"Missing or misordered methods in {path.name}")
    checked = 0
    for actual, expected in zip(records, reference, strict=True):
        if actual.keys() != expected.keys():
            raise ValueError(f"Unexpected columns in {path.name}")
        for key, value in actual.items():
            if key == "method":
                continue
            if f"{value:.2f}" != expected[key]:
                raise ValueError(
                    f"{path.name} {actual['method']} {key}: "
                    f"got {value:.8f}, expected {expected[key]}"
                )
            checked += 1
    return checked


def run(quick=False):
    verify_inputs()
    pairs = load_pairs()
    priors = cold_start_priors(pairs)
    seeds = range(1) if quick else SEEDS
    prefix, random = [], []
    for pid, pair in sorted(pairs.items()):
        draws = [random_draw(pair, seed) for seed in seeds] if pair.split == "development" else []
        for method in METHODS:
            scores, forecasts = prefix_scores(pair, method, priors[pid])
            prefix.extend(scores)
            if draws:
                random.extend(random_scores(pair, method, priors[pid], draws, forecasts))

    table, zero, matched = summarize(random, prefix)
    out = PAPER / "outputs" / ("quick" if quick else "prediction")
    out.mkdir(parents=True, exist_ok=True)
    for name, records in (
        ("prefix_pairs", prefix),
        ("random_pairs", random),
        ("table3", table),
        ("zero_feedback", zero),
        ("matched", matched),
    ):
        write_csv(out / f"{name}.csv", records)
    print(f"{len(pairs)} pairs, {len(METHODS)} methods, {len(seeds)} draw(s) per dev pair")
    print(f"Wrote five CSVs to {out}")
    cold = compare(zero, PAPER / "expected/zero_feedback.csv")
    if quick:
        print(f"Quick check passed ({cold} cold-start values). Run all 30 draws for Table 3.")
    else:
        count = compare(table, PAPER / "expected/table3.csv")
        print(f"PASS: {count} Table 3 values and {cold} zero-feedback values match at 2 decimals.")
        print(
            "Full: random 2 frames {:.2f}%, sequential 4 frames {:.2f}%".format(
                table[0]["random_2"], table[0]["frame_4"]
            )
        )
