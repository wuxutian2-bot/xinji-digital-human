"""M1 Kalman calibration and multi-scenario ablation (synthetic dev/test split)."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from random import Random
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "scripts")]

from evaluate_kalman_trend import holdout as original_72d_holdout  # noqa: E402
from open_llm_vtuber.mental_health.long_term import (  # noqa: E402
    TrendSettings,
    summarize_daily_trend_v3,
    trend_for_model,
)
from open_llm_vtuber.mental_health.schemas import PsychologicalState  # noqa: E402

DEV_SEEDS = tuple(range(101, 106))
TEST_SEEDS = tuple(range(201, 211))


def _clip(value: float) -> float:
    return min(1.0, max(0.0, value))


def _forecast_dim(rows, now, settings, dim):
    result = summarize_daily_trend_v3(rows, now, settings)
    projected = trend_for_model(result.model_dump(mode="json"))
    return projected["decision_dimensions"][dim]


def _simulate_scenario(scenario: str, seed: int):
    rng = Random(seed)
    start = datetime(2026, 8, 1, 4, tzinfo=timezone.utc)
    rows = []
    # Yield (day, now, target_dim, latent_value, rows_before_today, rows_after_today)
    stress_latent = 0.35
    anxiety_latent = 0.35
    timeline = []
    for day in range(72):
        now = start + timedelta(days=day)
        if scenario == "consecutive_missing":
            stress_latent = 0.35 if day < 56 else 0.62
            target_dim, target_latent = "stress", stress_latent
            if not (30 <= day <= 34 or 50 <= day <= 53):
                for source, sigma, avail in (
                    ("context_v2", 0.15, day % 9 != 0),
                    ("user_report", 0.08, day % 3 != 0),
                ):
                    if avail:
                        rows.append(
                            PsychologicalState(
                                timestamp=now,
                                estimator_source=source,
                                observed_dimensions=["stress"],
                                emotion={"stress": _clip(stress_latent + rng.gauss(0, sigma))},
                            )
                        )
        elif scenario == "cross_dim_lead":
            prev_stress = stress_latent
            stress_latent = _clip(0.35 + 0.35 * ((day // 7) % 2) + rng.gauss(0, 0.04))
            anxiety_latent = _clip(0.75 * prev_stress + 0.15 * anxiety_latent + 0.04)
            target_dim, target_latent = "anxiety", anxiety_latent
            if day % 6 != 0:
                rows.append(
                    PsychologicalState(
                        timestamp=now,
                        estimator_source="user_report",
                        observed_dimensions=["stress"],
                        emotion={"stress": _clip(stress_latent + rng.gauss(0, 0.06))},
                    )
                )
            if day % 2 == 0:
                rows.append(
                    PsychologicalState(
                        timestamp=now,
                        estimator_source="user_report",
                        observed_dimensions=["anxiety"],
                        emotion={"anxiety": _clip(anxiety_latent + rng.gauss(0, 0.06))},
                    )
                )
        elif scenario == "source_conflict":
            stress_latent = 0.35 if day < 56 else 0.55
            target_dim, target_latent = "stress", stress_latent
            rows.append(
                PsychologicalState(
                    timestamp=now,
                    estimator_source="context_v2",
                    observed_dimensions=["stress"],
                    emotion={"stress": _clip(stress_latent + 0.30 + rng.gauss(0, 0.12))},
                )
            )
            if day % 3 != 0:
                rows.append(
                    PsychologicalState(
                        timestamp=now,
                        estimator_source="user_report",
                        observed_dimensions=["stress"],
                        emotion={"stress": _clip(stress_latent + rng.gauss(0, 0.07))},
                    )
                )
        elif scenario == "stable_baseline":
            stress_latent = 0.35
            target_dim, target_latent = "stress", stress_latent
            for source, sigma, avail in (
                ("context_v2", 0.15, day % 10 != 0),
                ("user_report", 0.08, day % 3 != 0),
            ):
                if avail:
                    rows.append(
                        PsychologicalState(
                            timestamp=now,
                            estimator_source=source,
                            observed_dimensions=["stress"],
                            emotion={"stress": _clip(stress_latent + rng.gauss(0, sigma))},
                        )
                    )
        elif scenario == "step_shift":
            stress_latent = 0.35 if day < 56 else 0.68
            target_dim, target_latent = "stress", stress_latent
            for source, sigma, avail in (
                ("context_v2", 0.14, day % 11 != 0),
                ("user_report", 0.07, day % 3 != 0),
            ):
                if avail:
                    rows.append(
                        PsychologicalState(
                            timestamp=now,
                            estimator_source=source,
                            observed_dimensions=["stress"],
                            emotion={"stress": _clip(stress_latent + rng.gauss(0, sigma))},
                        )
                    )
        else:
            raise ValueError(f"Unknown scenario: {scenario}")
        timeline.append((day, now, target_dim, target_latent, len(rows)))
    return rows, timeline


def evaluate_method(scenario: str, seeds: tuple[int, ...], settings: TrendSettings):
    maes, coverages, widths = [], [], []
    false_alert_days = []
    detected_flags, delays = [], []

    for seed in seeds:
        rows, timeline = _simulate_scenario(scenario, seed)
        pre_shift_alerts = 0
        first_alert_delay = None
        for idx, (day, now, target_dim, target_latent, end_idx) in enumerate(timeline):
            if day < 48:
                continue
            prev_end_idx = timeline[idx - 1][4] if idx > 0 else 0
            # Causal one-step-ahead forecast: only observations strictly before today.
            fc = _forecast_dim(rows[:prev_end_idx], now, settings, target_dim)
            if fc["mean"] is not None:
                maes.append(abs(fc["mean"] - target_latent))
                if fc["interval80"] is not None:
                    lo, hi = fc["interval80"]
                    coverages.append(float(lo <= target_latent <= hi))
                    widths.append(hi - lo)
            # Alert evaluation after today's observation arrives.
            post = _forecast_dim(rows[:end_idx], now, settings, target_dim)
            is_rising = post["alert"] == "rising"
            if scenario == "stable_baseline":
                if is_rising:
                    pre_shift_alerts += 1
            elif scenario == "step_shift":
                if day < 56 and is_rising:
                    pre_shift_alerts += 1
                elif day >= 56 and is_rising and first_alert_delay is None:
                    first_alert_delay = day - 56
        if scenario in {"stable_baseline", "step_shift"}:
            false_alert_days.append(pre_shift_alerts)
        if scenario == "step_shift":
            detected_flags.append(1.0 if first_alert_delay is not None else 0.0)
            if first_alert_delay is not None:
                delays.append(first_alert_delay)

    out = {
        "n_forecasts": len(maes),
        "mae": round(mean(maes), 4) if maes else None,
        "coverage80": round(mean(coverages), 4) if coverages else None,
        "width80": round(mean(widths), 4) if widths else None,
    }
    if scenario in {"stable_baseline", "step_shift"}:
        out["false_alert_days_mean"] = round(mean(false_alert_days), 3)
    if scenario == "step_shift":
        out["step_detection_rate"] = round(mean(detected_flags), 4)
        out["missed_count"] = int(sum(1 - f for f in detected_flags))
        out["total_runs"] = len(detected_flags)
        out["mean_detection_delay_days"] = round(mean(delays), 2) if delays else None
    return out


def calibrate_on_dev():
    grid = []
    for proc in (0.004, 0.008, 0.015):
        for sys_v in (0.04, 0.08):
            for ridge in (0.25, 0.75):
                for cusum in (3.2, 4.0):
                    cfg = TrendSettings(
                        version="daily_v3",
                        daily_v3={
                            "method": "kalman",
                            "kalman": {
                                "process_variance": proc,
                                "system_variance": sys_v,
                                "report_variance": 0.01,
                                "transition_ridge": ridge,
                                "cusum_limit": cusum,
                                "enable_cross_dimension": True,
                            },
                        },
                    )
                    m_step = evaluate_method("step_shift", DEV_SEEDS, cfg)
                    m_stable = evaluate_method("stable_baseline", DEV_SEEDS, cfg)
                    m_cross = evaluate_method("cross_dim_lead", DEV_SEEDS, cfg)
                    # Objective: minimize MAE + false alerts penalty - detection bonus
                    obj = (
                        (m_step["mae"] or 1.0)
                        + (m_cross["mae"] or 1.0)
                        + 0.02 * m_stable["false_alert_days_mean"]
                        - 0.05 * m_step["step_detection_rate"]
                    )
                    grid.append(
                        {
                            "params": {
                                "process_variance": proc,
                                "system_variance": sys_v,
                                "report_variance": 0.01,
                                "transition_ridge": ridge,
                                "cusum_limit": cusum,
                            },
                            "dev_objective": round(obj, 5),
                            "dev_step_mae": m_step["mae"],
                            "dev_cross_mae": m_cross["mae"],
                            "dev_stable_fa": m_stable["false_alert_days_mean"],
                            "dev_step_detect": m_step["step_detection_rate"],
                        }
                    )
    best = min(grid, key=lambda x: x["dev_objective"])
    return best, sorted(grid, key=lambda x: x["dev_objective"])[:5]


def run_all(output_json: Path | None = None):
    best_dev, top5 = calibrate_on_dev()
    bp = best_dev["params"]
    methods = {
        "weighted": TrendSettings(version="daily_v3", daily_v3={"method": "weighted"}),
        "kalman_diag": TrendSettings(
            version="daily_v3",
            daily_v3={"method": "kalman", "kalman": {"enable_cross_dimension": False}},
        ),
        "kalman_cross_default": TrendSettings(
            version="daily_v3",
            daily_v3={"method": "kalman", "kalman": {"enable_cross_dimension": True}},
        ),
        "kalman_calibrated": TrendSettings(
            version="daily_v3",
            daily_v3={
                "method": "kalman",
                "kalman": {**bp, "enable_cross_dimension": True},
            },
        ),
    }
    scenarios_list = (
        "consecutive_missing",
        "cross_dim_lead",
        "source_conflict",
        "stable_baseline",
        "step_shift",
    )
    frozen_results = {}
    for sc in scenarios_list:
        frozen_results[sc] = {
            name: evaluate_method(sc, TEST_SEEDS, cfg) for name, cfg in methods.items()
        }

    # Decoupled alert ablation on step_shift & stable_baseline
    no_alert_cfg = TrendSettings(
        version="daily_v3",
        daily_v3={
            "method": "kalman",
            "kalman": {**bp, "alert_mode": "none"},
        },
    )
    alert_ablation = {
        "weighted_cusum": {
            "stable_baseline": evaluate_method("stable_baseline", TEST_SEEDS, methods["weighted"]),
            "step_shift": evaluate_method("step_shift", TEST_SEEDS, methods["weighted"]),
        },
        "kalman_default_cusum": {
            "stable_baseline": evaluate_method("stable_baseline", TEST_SEEDS, methods["kalman_cross_default"]),
            "step_shift": evaluate_method("step_shift", TEST_SEEDS, methods["kalman_cross_default"]),
        },
        "kalman_calibrated_cusum": {
            "stable_baseline": evaluate_method("stable_baseline", TEST_SEEDS, methods["kalman_calibrated"]),
            "step_shift": evaluate_method("step_shift", TEST_SEEDS, methods["kalman_calibrated"]),
        },
        "kalman_calibrated_no_alert": {
            "stable_baseline": evaluate_method("stable_baseline", TEST_SEEDS, no_alert_cfg),
            "step_shift": evaluate_method("step_shift", TEST_SEEDS, no_alert_cfg),
        },
    }

    payload = {
        "synthetic": True,
        "dev_seeds": list(DEV_SEEDS),
        "frozen_test_seeds": list(TEST_SEEDS),
        "original_72d_holdout": original_72d_holdout(),
        "dev_calibration_best": best_dev,
        "dev_calibration_top5": top5,
        "frozen_test_results": frozen_results,
        "alert_ablation": alert_ablation,
    }
    if output_json:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return payload


if __name__ == "__main__":
    out_path = ROOT / "outputs" / "m1_kalman" / "results.json"
    res = run_all(out_path)
    print(json.dumps(res["dev_calibration_best"], ensure_ascii=False, indent=2))
    print("=== FROZEN TEST SUMMARY (MAE) ===")
    for sc, mdict in res["frozen_test_results"].items():
        row = {m: v["mae"] for m, v in mdict.items()}
        print(sc, row)
