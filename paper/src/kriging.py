"""Single measured parent as the trend in Han–Görtz Eq. (15). Times are seconds."""

import math
from statistics import fmean

import numpy as np


class SingleParentKriging:
    def __init__(self, old, requested, *, length=0.25, nugget=0.01, trend="gls"):
        self.old = dict(old)
        self.requested = frozenset(requested)
        if not self.requested or not length > 0 or not nugget > 0:
            raise ValueError("Need a nonempty public frame range and positive length and nugget")
        if trend not in ("gls", "sum_ratio", "constant"):
            raise ValueError("Unknown trend")
        if any(not math.isfinite(t) or t <= 0 for t in self.old.values()):
            raise ValueError("Invalid OLD timing")
        self.origin = min(self.requested)
        self.span = max(self.requested) - self.origin
        self.length = length
        self.nugget = nugget
        self.trend = trend
        self.observed = {}
        self.old_mean = fmean(self.old.values()) if self.old else None

    def observe(self, completed):
        for frame, value in completed.items():
            if frame not in self.requested or not math.isfinite(value) or value <= 0:
                raise ValueError("Invalid revealed NEW time")
            if frame in self.observed and self.observed[frame] != value:
                raise ValueError("Conflicting repeated report")
        self.observed.update(completed)

    def coordinates(self, frames):
        return (np.asarray(frames, dtype=float) - self.origin) / (self.span or 1)

    def predict(self, frames):
        frames = tuple(frames)
        if not set(frames) <= self.requested:
            raise ValueError("Query outside the submitted frame IDs")
        fallback = fmean(self.observed.values()) if self.observed else self.old_mean
        result = {f: self.old.get(f, fallback) for f in frames}
        paired = [f for f in self.observed if f in self.old]
        query = [f for f in frames if f in self.old]
        if paired and query:
            a = self.coordinates(paired)
            z = self.coordinates(query)
            covariance = np.exp(-np.square((a[:, None] - a) / self.length))
            covariance[np.diag_indices_from(covariance)] += self.nugget
            cross = np.exp(-np.square((z[:, None] - a) / self.length))
            x = np.asarray([self.old[f] for f in paired])
            x_query = np.asarray([self.old[f] for f in query])
            y = np.asarray([self.observed[f] for f in paired])
            if self.trend == "constant":
                x = np.ones_like(x)
                x_query = np.ones_like(x_query)
            chol = np.linalg.cholesky(covariance)
            wx, wy = np.linalg.solve(chol, np.column_stack((x, y))).T
            if self.trend == "sum_ratio":
                rho = y.sum() / x.sum()
            else:
                rho = (wx @ wy) / (wx @ wx)
            weights = np.linalg.solve(chol.T, wy - rho * wx)
            prediction = rho * x_query + cross @ weights
            if not np.all(np.isfinite(prediction)):
                raise ArithmeticError("Nonfinite kriging prediction")
            result.update(zip(query, prediction.tolist(), strict=True))
        return {f: max(1e-9, v) if v is not None else None for f, v in result.items()}
