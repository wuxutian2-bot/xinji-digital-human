"""Causal daily filtering on the 0–1 interaction-score scale."""

from collections import deque
from datetime import date, timedelta
from math import sqrt
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field


FusionHistory = dict[date, dict[str, dict[str, float]]]


class KalmanSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    history_days: int = Field(90, ge=14, le=365)
    system_variance: float = Field(0.04, ge=0.0001, le=1)
    report_variance: float = Field(0.01, ge=0.0001, le=1)
    process_variance: float = Field(0.008, ge=0.0001, le=1)
    cusum_limit: float = Field(4.0, gt=0, le=50)
    enable_cross_dimension: bool = True
    transition_ridge: float = Field(0.25, ge=0.01, le=10.0)
    transition_prior_diag: float = Field(0.85, ge=0.1, le=0.99)
    alert_mode: Literal["cusum", "none"] = "cusum"


class FilterPoint(BaseModel):
    mean: float
    interval80: tuple[float, float]
    observed: bool


class FusedDimension(BaseModel):
    daily: dict[str, FilterPoint] = Field(default_factory=dict)
    observed_days: int = 0
    age_days: int | None = None
    status: Literal["usable", "insufficient", "stale"] = "insufficient"
    mean: float | None = None
    change: float | None = None
    interval80: tuple[float, float] | None = None
    alert: Literal["rising"] | None = None
    alert_started_at: str | None = None


class KalmanTrend(BaseModel):
    dimensions: dict[str, FusedDimension]
    dimension_order: tuple[str, ...]
    transition: list[list[float]]


def fit_transition(
    pairs,
    size,
    *,
    enable_cross_dimension: bool = True,
    transition_ridge: float = 0.25,
    transition_prior_diag: float = 0.85,
):
    """Ridge regression toward persistence, using only adjacent direct observations."""
    prior = np.eye(size) * transition_prior_diag
    if len(pairs) < 12:
        return prior
    lag, current = np.asarray(pairs).transpose(1, 0, 2)
    transition = prior.copy()
    for i in range(size):
        rows = np.isfinite(current[:, i])
        x, y = lag[rows], current[rows, i]
        if enable_cross_dimension:
            columns = np.sum(np.isfinite(x), axis=0) >= 12
        else:
            columns = np.zeros(size, dtype=bool)
            columns[i] = np.sum(np.isfinite(x[:, i])) >= 12
        if not columns.any():
            continue
        x = x[:, columns]
        # Missing predictors contribute zero deviation from their paired-day mean.
        x = np.nan_to_num(x - np.nanmean(x, axis=0))
        y = y - y.mean()
        ridge = transition_ridge * np.eye(x.shape[1])
        transition[i, columns] = np.linalg.solve(
            x.T @ x + ridge, x.T @ y + ridge @ prior[i, columns]
        )
        # Bound the induced infinity norm to keep multi-day forecasts stable.
        transition[i] /= max(1.0, np.abs(transition[i]).sum() / 0.98)
    return transition


class PersonalBaseline:
    """Score direct observations against preceding days before updating the baseline."""

    def __init__(self):
        self.values = deque(maxlen=28)
        self.total = 0.0
        self.run = 0
        self.start = None

    def step(self, day, value, variance, run_days, limit):
        if value is None:
            self.total, self.run, self.start = 0.0, 0, None
            return None
        if len(self.values) >= 5:
            scale = sqrt(max(float(np.var(self.values, ddof=1)), variance, 0.0025))
            increment = (value - np.mean(self.values)) / scale - 0.5
            if self.total == 0 and increment > 0:
                self.start = day
            self.total = max(0.0, self.total + increment)
            self.run = self.run + 1 if increment > 0 else 0
        # Freeze the reference during a sustained positive excursion.
        if self.run < 2:
            self.values.append(value)
        return self.start if self.run >= run_days and self.total > limit else None


def summarize_dimension(metric, today, last_day, alert_start, minimum_days, stale_days):
    week = today - timedelta(days=6)
    metric.age_days = (today - last_day).days
    metric.observed_days = sum(
        p.observed for d, p in metric.daily.items() if d >= week.isoformat()
    )
    if metric.age_days > stale_days:
        metric.status = "stale"
        return
    if metric.observed_days < minimum_days:
        return
    point = metric.daily[today.isoformat()]
    metric.status = "usable"
    metric.mean, metric.interval80 = point.mean, point.interval80
    prior_days = [
        date.fromisoformat(d)
        for d, p in metric.daily.items()
        if d < week.isoformat() and p.observed
    ]
    prior_end = week - timedelta(days=1)
    if (
        len(prior_days) >= minimum_days
        and (prior_end - max(prior_days)).days <= stale_days
    ):
        metric.change = round(point.mean - metric.daily[prior_end.isoformat()].mean, 6)
    if alert_start is not None:
        metric.alert, metric.alert_started_at = "rising", alert_start.isoformat()


def filter_history(
    history: FusionHistory,
    today: date,
    dimensions: tuple[str, ...],
    options: KalmanSettings,
    minimum_days: int,
    stale_days: int,
    run_days: int,
) -> KalmanTrend:
    size = len(dimensions)
    first = max(
        today - timedelta(days=options.history_days - 1), min(history, default=today)
    )
    window = today - timedelta(days=13)
    identity = np.eye(size)
    transition = options.transition_prior_diag * identity
    mean = np.full(size, 0.5)
    cov = identity * 0.25
    process = identity * options.process_variance
    sums, counts = np.zeros(size), np.zeros(size)
    variances = {
        "system_estimate": options.system_variance,
        "user_report": options.report_variance,
        "user_correction": options.report_variance,
    }
    metrics = {dim: FusedDimension() for dim in dimensions}
    baselines = [PersonalBaseline() for _ in dimensions]
    previous = np.full(size, np.nan)
    last = {}
    pairs = []
    for offset in range((today - first).days + 1):
        day = first + timedelta(days=offset)
        center = np.divide(sums, counts, out=np.full(size, 0.5), where=counts > 0)
        mean = center + transition @ (mean - center)
        cov = transition @ cov @ transition.T + process
        direct = np.full(size, np.nan)
        observations = history.get(day, {})
        alerts = {}
        for i, dim in enumerate(dimensions):
            scores = observations.get(dim, {})
            value, variance = None, 0.0
            if scores:
                # Sufficient statistic for independent Gaussian source-day measurements.
                variance = 1 / sum(1 / variances[s] for s in scores)
                value = variance * sum(v / variances[s] for s, v in scores.items())
                direct[i] = value
                gain = cov[:, i] / (cov[i, i] + variance)
                mean += gain * (value - mean[i])
                cov -= np.outer(gain, cov[i].copy())
                last[dim] = day
            alerts[dim] = baselines[i].step(
                day, value, variance, run_days, options.cusum_limit
            )
        for i, dim in enumerate(dimensions):
            if dim not in last or day < window:
                continue
            metric = metrics[dim]
            radius = 1.281551565545 * sqrt(max(cov[i, i], 0))
            # Gaussian approximation reported on the bounded display scale.
            limits = np.clip([mean[i] - radius, mean[i] + radius], 0, 1)
            point = FilterPoint(
                mean=round(float(np.clip(mean[i], 0, 1)), 6),
                interval80=tuple(np.round(limits, 6)),
                observed=dim in observations,
            )
            metric.daily[day.isoformat()] = point
        mask = np.isfinite(direct)
        sums[mask] += direct[mask]
        counts[mask] += 1
        if np.any(np.isfinite(previous)) and mask.any():
            pairs.append((previous, direct))
            transition = fit_transition(
                pairs,
                size,
                enable_cross_dimension=options.enable_cross_dimension,
                transition_ridge=options.transition_ridge,
                transition_prior_diag=options.transition_prior_diag,
            )
        previous = direct
    for dim, last_day in last.items():
        summarize_dimension(
            metrics[dim],
            today,
            last_day,
            alerts[dim] if options.alert_mode == "cusum" else None,
            minimum_days,
            stale_days,
        )
    return KalmanTrend(
        dimensions=metrics,
        dimension_order=dimensions,
        transition=np.round(transition, 6).tolist(),
    )
