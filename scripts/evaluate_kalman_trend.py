"""Reproduce daily_v3 method comparisons using synthetic data only."""

from datetime import datetime, timedelta, timezone
import json
from random import Random
from statistics import mean

from evaluate_daily_v3 import scenarios
from open_llm_vtuber.mental_health.long_term import (
    TrendSettings,
    summarize_daily_trend_v3,
    trend_for_model,
)
from open_llm_vtuber.mental_health.schemas import PsychologicalState


METHODS = {
    name: TrendSettings(version="daily_v3", daily_v3={"method": name})
    for name in ("weighted", "kalman")
}


def summarize(rows, now, settings):
    result = summarize_daily_trend_v3(rows, now, settings)
    return trend_for_model(result.model_dump(mode="json"))["decision_dimensions"][
        "stress"
    ]


def holdout():
    rng = Random(217)
    start = datetime(2026, 8, 1, 4, tzinfo=timezone.utc)
    rows = []
    errors = {method: [] for method in METHODS}
    false_alerts = dict.fromkeys(METHODS, 0)
    first_alert = dict.fromkeys(METHODS)
    covered = []
    # Hold out the last 24 days in chronological order. The final 8 have a known shift.
    for day in range(72):
        now = start + timedelta(days=day)
        latent = 0.35 if day < 64 else 0.65
        if day >= 48:
            forecasts = {m: summarize(rows, now, s) for m, s in METHODS.items()}
            if all(f["mean"] is not None for f in forecasts.values()):
                for method, forecast in forecasts.items():
                    errors[method].append(abs(forecast["mean"] - latent))
                low, high = forecasts["kalman"]["interval80"]
                covered.append(low <= latent <= high)
        for source, sigma, available in (
            ("context_v2", 0.16, day % 11 != 0),
            ("user_report", 0.08, day % 3 != 0),
        ):
            if available:
                rows.append(
                    PsychologicalState(
                        timestamp=now,
                        estimator_source=source,
                        observed_dimensions=["stress"],
                        emotion={
                            "stress": min(1, max(0, latent + rng.gauss(0, sigma)))
                        },
                    )
                )
        if day >= 48:
            for method, settings in METHODS.items():
                if summarize(rows, now, settings)["alert"] == "rising":
                    if day < 64:
                        false_alerts[method] += 1
                    elif first_alert[method] is None:
                        first_alert[method] = day - 64
    return {
        "paired_forecast_days": len(covered),
        "mean_absolute_error": {m: round(mean(e), 4) for m, e in errors.items()},
        "kalman_interval_coverage": round(mean(covered), 4),
        "pre_shift_alert_days_out_of_16": false_alerts,
        "days_from_shift_to_first_alert": first_alert,
    }


if __name__ == "__main__":
    _, cases = scenarios()
    replay = {}
    for name, (rows, now) in cases.items():
        replay[name] = {}
        for method, settings in METHODS.items():
            metric = summarize(rows, now, settings)
            replay[name][method] = {
                key: metric[key] for key in ("mean", "status", "alert")
            }
    print(
        json.dumps(
            {"synthetic": True, "scenarios": replay, "holdout": holdout()},
            indent=2,
            ensure_ascii=False,
        )
    )
