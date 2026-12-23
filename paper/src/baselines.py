"""The nine Table 3 controls, with the same observation interface as Full."""

import math
from bisect import bisect_left
from statistics import fmean

from .kriging import SingleParentKriging
from .predictor import AmplitudeResidualPredictor

METHODS = ("Full", "Simplified", "HK", "TL", "GR", "RI", "NI", "NM", "AC", "FR", "PM")


def make_model(method, old_s, requested, prior_s):
    """Create a fresh predictor without access to NEW measurements."""
    if method in ("Full", "Simplified"):
        return AmplitudeResidualPredictor(
            old_s,
            requested,
            mode="learned" if method == "Full" else "ratio",
            prior_mode="ratio",
            ridge=0.01,
            score_scope="all",
            alpha_cap_factor=4.0,
        )
    if method == "HK":
        return SingleParentKriging(old_s, requested, length=0.25, nugget=0.01, trend="gls")
    if method not in METHODS:
        raise ValueError(f"Unknown method {method}")
    return Baseline(method, {} if method in ("NI", "NM") else old_s, requested, prior_s)


def _interpolate(frame, anchors, values):
    """Linear interpolation with constant endpoint extension."""
    i = bisect_left(anchors, frame)
    if i == 0 or i == len(anchors):
        return values[anchors[0 if i == 0 else -1]]
    left, right = anchors[i - 1], anchors[i]
    w = (frame - left) / (right - left)
    return (1 - w) * values[left] + w * values[right]


def _affine(old, new, paired, ratio):
    """Fit y = a*x + b. Use the ratio for sparse or nearly constant x."""
    if len(paired) < 2:
        return ratio, 0.0
    scale = max(old[f] for f in paired)
    xs = [old[f] / scale for f in paired]
    ys = [new[f] for f in paired]
    mx, my = fmean(xs), fmean(ys)
    variance = math.fsum((x - mx) ** 2 for x in xs)
    if variance <= len(xs) * 1e-12:
        return ratio, 0.0
    slope = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / variance
    return slope / scale, my - slope * mx


class Baseline:
    """Simple baselines use completed feedback only. Times are in seconds."""

    def __init__(self, method, old_s, requested, prior_s):
        self.method = method
        self.old = dict(old_s)
        self.requested = frozenset(requested)
        self.initial = fmean(old_s.values()) if old_s else prior_s
        self.observed = {}

    def observe(self, completed):
        for f, t in completed.items():
            if f not in self.requested or not math.isfinite(t) or t <= 0:
                raise ValueError("Invalid completed frame")
            if f in self.observed and self.observed[f] != t:
                raise ValueError("Conflicting feedback")
        self.observed.update(completed)

    def predict(self, frames):
        frames = tuple(frames)
        if not self.requested.issuperset(frames):
            raise ValueError("Unknown target frame")
        old, new = self.old, self.observed
        mean = fmean(new.values()) if new else self.initial
        if self.method == "NM":
            return dict.fromkeys(frames, mean)
        if self.method == "NI":
            anchors = sorted(new)
            return {f: _interpolate(f, anchors, new) if anchors else mean for f in frames}
        if self.method == "PM":
            return dict.fromkeys(frames, self.initial)

        # All other controls use the observed mean if a counterpart is missing.
        paired = sorted(new.keys() & old.keys())
        if self.method == "FR" or not paired:
            return {f: old.get(f, mean) for f in frames}
        if self.method == "RI":
            residuals = {f: new[f] - old[f] for f in paired}
            return {
                f: max(1e-9, old[f] + _interpolate(f, paired, residuals)) if f in old else mean
                for f in frames
            }

        # TL uses the mean of frame ratios. GR uses the ratio of sums.
        if self.method == "TL":
            slope = fmean(new[f] / old[f] for f in paired)
        else:
            slope = math.fsum(new[f] for f in paired) / math.fsum(old[f] for f in paired)
        intercept = 0.0
        if self.method == "AC":
            slope, intercept = _affine(old, new, paired, slope)
        return {f: max(1e-9, slope * old[f] + intercept) if f in old else mean for f in frames}
