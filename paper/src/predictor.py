"""Causal transfer of old-curve deviations from observed endpoint chords.

For the already completed paired anchors, interpolate old and new timings on
the frame-number axis to obtain Lx and Ly.  Predict Ly + alpha * (old[f] - Lx).
Full (learned mode) fits a regularized amplitude using saved forecasts made
before feedback arrives. Simplified (ratio mode) uses the completed-pair ratio.
The fixed-one mode gives additive residual interpolation on paired frames.

Beyond the anchor range both chords use the nearest endpoint, including the
single-anchor case.  No new-frame timings other than completed feedback enter
this module.  The caller selects eligible ordinary frames and feedback order.
"""

import math
from bisect import bisect_left, insort
from dataclasses import dataclass
from statistics import fmean
from types import MappingProxyType


@dataclass(frozen=True)
class AmplitudeSnapshot:
    """Immutable pre-reveal prediction, also usable after other completions."""

    frame: int
    old_s: float | None
    lx_s: float | None
    ly_s: float | None
    amplitude_s: float | None
    normalization_s: float
    alpha: float
    ratio: float
    prior: float
    left_anchor_frame: int | None
    right_anchor_frame: int | None
    anchor_frames: tuple[int, ...]
    interior: bool
    observed_count: int
    prediction_s: float | None
    unclipped_prediction_s: float | None
    owner: int


class AmplitudeResidualPredictor:
    """One dynamic amplitude applied to the old curve's local chord residual.

    Learned alpha is clip((ridge * current_prior + B) / (ridge + A),
    0, alpha_cap_factor * max(1, current_paired_ratio)).  The current prior is
    either one or that paired ratio.  It may change when completed feedback is
    revealed. The accumulated A/B always use immutable pre-reveal Lx/Ly/C.

    ``score_scope='all'`` includes single-anchor and endpoint-extension scores.
    ``'interior'`` requires two distinct anchors strictly bracketing the frame.
    ``informative_count`` counts eligible scores with exactly nonzero C.
    Small nonzero amplitudes still contribute to the update.

    Batches are validated atomically and share one pre-batch prediction state.
    Use one frame per observe call for sequential replay, or pass snapshots
    captured at dispatch for delayed feedback.  Exact redelivery is idempotent.
    """

    name = "amplitude_residual"
    MIN_PREDICTION_S = 1e-9

    def __init__(
        self,
        old_times,
        target_frames,
        *,
        mode="learned",
        prior_mode="ratio",
        ridge=0.01,
        score_scope="all",
        alpha_cap_factor=4.0,
    ):
        if mode not in {"learned", "ratio", "fixed_one"}:
            raise ValueError("mode must be learned, ratio, or fixed_one")
        if prior_mode not in {"one", "ratio"}:
            raise ValueError("prior_mode must be one or ratio")
        if score_scope not in {"all", "interior"}:
            raise ValueError("score_scope must be all or interior")
        if not math.isfinite(ridge) or ridge <= 0:
            raise ValueError("ridge must be finite and strictly positive")
        if not math.isfinite(alpha_cap_factor) or alpha_cap_factor <= 0:
            raise ValueError("alpha_cap_factor must be finite and strictly positive")
        frames = list(target_frames)
        if (
            not frames
            or any(type(frame) is not int for frame in frames)
            or len(set(frames)) != len(frames)
        ):
            raise ValueError("target_frames must contain unique integer frame IDs")
        self._frames = frozenset(frames)
        self._old = MappingProxyType(self._validate_values(old_times))
        self.old_mean_s = fmean(self._old.values()) if self._old else None
        self.mode, self.prior_mode, self.score_scope = mode, prior_mode, score_scope
        self.ridge, self.alpha_cap_factor = float(ridge), float(alpha_cap_factor)
        self._completed = {}
        self._completed_sum = 0.0
        self._paired_old_sum = self._paired_new_sum = 0.0
        self._anchors = []
        self.A = self.B = 0.0
        self.scored_completions = self.informative_count = 0
        self.events = []

    @staticmethod
    def _validate_values(values):
        checked = {}
        for frame, value in values.items():
            seconds = float(value)
            if type(frame) is not int or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Frame IDs must be integers and seconds finite and > 0")
            checked[frame] = seconds
        return checked

    def _check_frames(self, frames):
        checked = list(frames)
        if any(type(frame) is not int or frame not in self._frames for frame in checked):
            raise ValueError("Every requested frame must belong to target_frames")
        return checked

    @property
    def mean_s(self):
        return self._completed_sum / len(self._completed) if self._completed else None

    @property
    def ratio(self):
        return self._paired_new_sum / self._paired_old_sum if self._paired_old_sum else 1.0

    @property
    def prior(self):
        return self.ratio if self.prior_mode == "ratio" else 1.0

    @property
    def alpha(self):
        if self.mode == "fixed_one":
            return 1.0
        if self.mode == "ratio":
            return self.ratio
        value = (self.ridge * self.prior + self.B) / (self.ridge + self.A)
        return max(0.0, min(self.alpha_cap_factor * max(1.0, self.ratio), value))

    @classmethod
    def _positive(cls, value):
        return max(cls.MIN_PREDICTION_S, value) if value is not None else None

    def _chord(self, frame):
        """Return causal chord values and anchor context in O(log anchors)."""
        if not self._anchors:
            return None, None, None, None, False
        position = bisect_left(self._anchors, frame)
        if position == len(self._anchors):
            left = right = self._anchors[-1]
        elif self._anchors[position] == frame or position == 0:
            left = right = self._anchors[position]
        else:
            left, right = self._anchors[position - 1 : position + 1]
        if left == right:
            return self._old[left], self._completed[left], left, right, False
        u = (frame - left) / (right - left)
        lx = (1.0 - u) * self._old[left] + u * self._old[right]
        ly = (1.0 - u) * self._completed[left] + u * self._completed[right]
        return lx, ly, left, right, left < frame < right

    def predict(self, frames):
        frames = self._check_frames(frames)
        alpha, mean = self.alpha, self.mean_s
        fallback = mean if mean is not None else self.old_mean_s
        predictions = {}
        for frame in frames:
            old = self._old.get(frame)
            if old is None:
                raw = fallback
            elif not self._anchors:
                raw = old
            else:
                lx, ly, _, _, _ = self._chord(frame)
                raw = ly + alpha * (old - lx)
            predictions[frame] = self._positive(raw)
        return predictions

    def snapshot(self, frames):
        frames = self._check_frames(frames)
        mean, ratio, prior, alpha = self.mean_s, self.ratio, self.prior, self.alpha
        normalization = mean or self.old_mean_s or 1.0
        fallback = mean if mean is not None else self.old_mean_s
        anchor_frames = tuple(self._anchors)
        tickets = {}
        for frame in frames:
            old = self._old.get(frame)
            lx, ly, left, right, interior = self._chord(frame)
            amplitude = old - lx if old is not None and lx is not None else None
            raw = fallback if old is None else old if amplitude is None else ly + alpha * amplitude
            tickets[frame] = AmplitudeSnapshot(
                frame=frame,
                old_s=old,
                lx_s=lx,
                ly_s=ly,
                amplitude_s=amplitude,
                normalization_s=normalization,
                alpha=alpha,
                ratio=ratio,
                prior=prior,
                left_anchor_frame=left,
                right_anchor_frame=right,
                anchor_frames=anchor_frames,
                interior=interior,
                observed_count=len(self._completed),
                prediction_s=self._positive(raw),
                unclipped_prediction_s=raw,
                owner=id(self),
            )
        return tickets

    def branch_prediction(self, frame):
        return self.snapshot([frame])[frame]

    def _validate_snapshot(self, frame, ticket):
        if (
            not isinstance(ticket, AmplitudeSnapshot)
            or ticket.frame != frame
            or ticket.owner != id(self)
            or type(ticket.observed_count) is not int
            or not 0 <= ticket.observed_count <= len(self._completed)
            or type(ticket.interior) is not bool
            or not math.isfinite(ticket.normalization_s)
            or ticket.normalization_s <= 0
            or not math.isfinite(ticket.alpha)
            or ticket.alpha < 0
            or not math.isfinite(ticket.ratio)
            or ticket.ratio <= 0
            or not math.isfinite(ticket.prior)
            or ticket.prior <= 0
            or any(
                value is not None and (not math.isfinite(value) or value <= 0)
                for value in (ticket.old_s, ticket.lx_s, ticket.ly_s, ticket.prediction_s)
            )
            or any(
                value is not None and not math.isfinite(value)
                for value in (ticket.amplitude_s, ticket.unclipped_prediction_s)
            )
        ):
            raise ValueError("Invalid saved amplitude snapshot")
        if ticket.old_s != self._old.get(frame):
            raise ValueError("Saved snapshot old timing does not match immutable history")
        if (
            not isinstance(ticket.anchor_frames, tuple)
            or any(
                type(anchor) is not int or anchor not in self._old or anchor not in self._completed
                for anchor in ticket.anchor_frames
            )
            or tuple(sorted(set(ticket.anchor_frames))) != ticket.anchor_frames
            or len(ticket.anchor_frames) > ticket.observed_count
        ):
            raise ValueError("Invalid saved anchor list")
        if not ticket.anchor_frames:
            if (
                any(
                    value is not None
                    for value in (
                        ticket.lx_s,
                        ticket.ly_s,
                        ticket.amplitude_s,
                        ticket.left_anchor_frame,
                        ticket.right_anchor_frame,
                    )
                )
                or ticket.interior
            ):
                raise ValueError("Anchor-free snapshot cannot contain chord information")
        else:
            if (
                ticket.left_anchor_frame not in ticket.anchor_frames
                or ticket.right_anchor_frame not in ticket.anchor_frames
                or ticket.left_anchor_frame > ticket.right_anchor_frame
                or ticket.lx_s is None
                or ticket.ly_s is None
                or ticket.interior != (ticket.left_anchor_frame < frame < ticket.right_anchor_frame)
                or (ticket.amplitude_s is None) != (ticket.old_s is None)
            ):
                raise ValueError("Invalid saved chord context")

    def observe(self, completed, saved_predictions=None):
        checked = self._validate_values(completed)
        self._check_frames(checked)
        pending = {}
        for frame, seconds in checked.items():
            if frame in self._completed:
                if seconds != self._completed[frame]:
                    raise ValueError(f"Conflicting feedback for frame {frame}")
            else:
                pending[frame] = seconds
        if not pending:
            return
        tickets = (
            self.snapshot(pending)
            if saved_predictions is None
            else {frame: saved_predictions[frame] for frame in pending}
        )
        for frame, ticket in tickets.items():
            self._validate_snapshot(frame, ticket)

        new_events = []
        for frame, seconds in pending.items():
            ticket = tickets[frame]
            eligible = (
                ticket.amplitude_s is not None
                and ticket.ly_s is not None
                and (self.score_scope == "all" or ticket.interior)
            )
            d = e = None
            informative = False
            if eligible:
                d = ticket.amplitude_s / ticket.normalization_s
                e = (seconds - ticket.ly_s) / ticket.normalization_s
                self.A += d * d
                self.B += d * e
                self.scored_completions += 1
                informative = ticket.amplitude_s != 0.0
                self.informative_count += int(informative)
            event = {
                "type": "observation",
                "frame": frame,
                "completed_new_s": seconds,
                "prediction_before_s": ticket.prediction_s,
                "unclipped_prediction_before_s": ticket.unclipped_prediction_s,
                "prediction_clipped": (
                    ticket.unclipped_prediction_s is not None
                    and ticket.unclipped_prediction_s < self.MIN_PREDICTION_S
                ),
                "old_s": ticket.old_s,
                "lx_before_s": ticket.lx_s,
                "ly_before_s": ticket.ly_s,
                "amplitude_before_s": ticket.amplitude_s,
                "normalization_before_s": ticket.normalization_s,
                "alpha_before": ticket.alpha,
                "ratio_before": ticket.ratio,
                "prior_before": ticket.prior,
                "left_anchor_frame": ticket.left_anchor_frame,
                "right_anchor_frame": ticket.right_anchor_frame,
                "anchor_frames": list(ticket.anchor_frames),
                "interior": ticket.interior,
                "prediction_observed_count": ticket.observed_count,
                "eligible_score": eligible,
                "informative_score": informative,
                "normalized_amplitude": d,
                "normalized_response": e,
            }
            self.events.append(event)
            new_events.append(event)

        # New labels become interpolation anchors only after their saved scores.
        for frame, seconds in pending.items():
            self._completed[frame] = seconds
            self._completed_sum += seconds
            if frame in self._old:
                self._paired_old_sum += self._old[frame]
                self._paired_new_sum += seconds
                insort(self._anchors, frame)
        alpha, ratio, prior = self.alpha, self.ratio, self.prior
        for event in new_events:
            event.update(
                alpha_after=alpha,
                ratio_after=ratio,
                prior_after=prior,
                A_after=self.A,
                B_after=self.B,
                observed_count_after=len(self._completed),
                paired_count_after=len(self._anchors),
                scored_completions_after=self.scored_completions,
                informative_count_after=self.informative_count,
            )

    def state(self):
        alpha = self.alpha
        raw_alpha = (
            (self.ridge * self.prior + self.B) / (self.ridge + self.A)
            if self.mode == "learned"
            else alpha
        )
        cap = self.alpha_cap_factor * max(1.0, self.ratio)
        return {
            "alpha": alpha,
            "alpha_unclipped": raw_alpha,
            "alpha_clipped": alpha != raw_alpha,
            "alpha_lower_bound": 0.0 if self.mode == "learned" else None,
            "alpha_upper_bound": cap if self.mode == "learned" else None,
            "ratio": self.ratio,
            "A": self.A,
            "B": self.B,
            "prior": self.prior,
            "observed_count": len(self._completed),
            "paired_count": len(self._anchors),
            "scored_completions": self.scored_completions,
            "informative_count": self.informative_count,
            "anchors": list(self._anchors),
            "mean_s": self.mean_s,
            "old_mean_s": self.old_mean_s,
            "paired_old_sum_s": self._paired_old_sum,
            "paired_new_sum_s": self._paired_new_sum,
            "alpha_cap": cap,
            "config": {
                "mode": self.mode,
                "prior_mode": self.prior_mode,
                "ridge": self.ridge,
                "score_scope": self.score_scope,
                "alpha_cap_factor": self.alpha_cap_factor,
            },
        }
