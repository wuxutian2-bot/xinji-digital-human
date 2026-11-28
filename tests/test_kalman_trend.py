from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from open_llm_vtuber.mental_health.long_term import (
    TrendSettings,
    summarize_daily_trend_v3,
    trend_for_model,
)
from open_llm_vtuber.mental_health.product_routes import weekly_review
from open_llm_vtuber.mental_health.schemas import PsychologicalState
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService


TODAY = datetime(2026, 11, 26, 4, tzinfo=timezone.utc)
SETTINGS = TrendSettings(version="daily_v3", daily_v3={"method": "kalman"})


def row(age, source="user_report", **scores):
    return PsychologicalState(
        timestamp=TODAY - timedelta(days=age),
        estimator_source=source,
        observed_dimensions=list(scores),
        emotion=scores,
    )


def calculate(rows, now=TODAY, settings=SETTINGS):
    return summarize_daily_trend_v3(iter(rows), now, settings)


class KalmanTests(unittest.IsolatedAsyncioTestCase):
    def test_source_precision_continuity_and_duplicate_invariance(self):
        def conflicting(report):
            return [
                r
                for i in range(7)
                for r in (row(i, "context_v2", stress=0.8), row(i, stress=report))
            ]

        scores = [calculate(conflicting(v)).means["stress"] for v in (0.49, 0.5, 0.51)]
        self.assertTrue(0.49 < scores[0] < scores[1] < scores[2] < 0.65)
        self.assertLess(scores[2] - scores[0], 0.02)
        rows = conflicting(0.5)
        trend = calculate(rows)
        self.assertEqual(calculate(list(reversed(rows)) + rows).fusion, trend.fusion)
        swapped = TrendSettings(
            version="daily_v3",
            daily_v3={
                "method": "kalman",
                "kalman": {"report_variance": 0.04, "system_variance": 0.01},
            },
        )
        self.assertGreater(calculate(rows, settings=swapped).means["stress"], 0.7)
        payload = trend.model_dump(mode="json")
        projection = trend_for_model(payload)
        self.assertEqual(set(projection["sources"]), {"fusion"})
        self.assertEqual(projection, trend_for_model(projection))
        self.assertIn("融合估计", weekly_review(payload)[0])
        self.assertNotIn("优先参考自报", str(weekly_review(payload)))
        self.assertEqual(summarize_daily_trend_v3(rows, TODAY).means["stress"], 0.8)

    def test_missing_days_forecast_but_do_not_add_evidence(self):
        self.assertTrue(calculate([]).insufficient_data)
        trend = calculate(
            [row(i, stress=0.5) for i in (1, 2, 3)]
            + [row(0, anxiety=0.0), row(-1, low_mood=1.0)]
        )
        stress, anxiety, mood = trend.fusion.dimensions.values()
        self.assertEqual(
            (stress.observed_days, stress.age_days, stress.status), (3, 1, "usable")
        )
        now, before = [
            stress.daily[(TODAY.date() - timedelta(days=i)).isoformat()] for i in (0, 1)
        ]
        self.assertFalse(now.observed)
        self.assertTrue(before.observed)
        self.assertGreater(
            now.interval80[1] - now.interval80[0],
            before.interval80[1] - before.interval80[0],
        )
        self.assertIsNone(stress.alert)
        self.assertEqual(anxiety.observed_days, 1)
        self.assertIsNone(anxiety.mean)
        self.assertTrue(anxiety.daily[TODAY.date().isoformat()].observed)
        self.assertEqual(mood.daily, {})
        self.assertEqual(trend.excluded_records["future"], 1)
        for age in (10, 100):
            old = calculate([row(age, stress=0.8)]).fusion.dimensions["stress"]
            self.assertEqual((old.status, old.age_days, old.mean), ("stale", age, None))

    def test_personal_variability_and_missing_day_change_the_alert(self):
        steady = [row(i, stress=0.4) for i in range(3, 45)]
        variable = [row(i, stress=0.1 if i % 2 else 0.7) for i in range(3, 45)]
        rise = [row(i, stress=0.64) for i in (0, 1, 2)]

        def signal(rows):
            return calculate(rows).fusion.dimensions["stress"].alert

        self.assertEqual(signal(steady + rise), "rising")
        self.assertIsNone(signal(variable + rise))
        self.assertIsNone(signal(steady + rise[1:]))
        self.assertIsNone(signal(steady + [rise[0], rise[2]]))
        self.assertIsNone(signal(steady + [row(i, stress=0.4) for i in range(3)]))

    def test_learns_lagged_association_using_past_observations_only(self):
        rng = Random(83)
        scores = [rng.choice((0.1, 0.9)) for _ in range(54)]
        rows = [
            row(53 - i, stress=scores[i], anxiety=scores[i - 1]) for i in range(1, 54)
        ]
        result = calculate(rows)
        self.assertGreater(result.fusion.transition[1][0], 0.4)
        self.assertEqual(result.fusion.transition[2], [0, 0, 0.85])
        self.assertEqual(calculate(rows[-8:]).fusion.transition[1][0], 0)
        past = TODAY - timedelta(days=4)
        self.assertEqual(
            result.fusion.dimensions["anxiety"].daily[past.date().isoformat()],
            calculate(rows, past)
            .fusion.dimensions["anxiety"]
            .daily[past.date().isoformat()],
        )

        # A change in yesterday's directly observed stress moves today's anxiety forecast.
        def forecast(stress):
            trial = calculate(rows[:-2] + [row(1, stress=stress)])
            return trial.fusion.dimensions["anxiety"].daily[TODAY.date().isoformat()]

        self.assertGreater(forecast(0.9).mean, forecast(0.1).mean)
        self.assertFalse(forecast(0.9).observed)

    async def test_sqlite_correction_deletion_and_user_isolation(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "states.db")
            memory = SqlitePsychologicalMemoryService(
                path, "one", trend_settings=SETTINGS
            )
            other = SqlitePsychologicalMemoryService(
                path, "two", trend_settings=SETTINGS
            )
            for i in range(3):
                await memory.append("demo", row(i, "context_v2", stress=0.7))
            record_id = memory.list_records()[0]["id"]
            original = await memory.retrieve_trend(TODAY)
            self.assertTrue(memory.correct(record_id, {"emotion": {"stress": 0.1}}))
            corrected = await memory.retrieve_trend(TODAY)
            self.assertLess(corrected.means["stress"], original.means["stress"])
            self.assertEqual(
                corrected.sources["system_estimate"].dimensions["stress"].observed_days,
                2,
            )
            self.assertEqual(
                corrected.sources["user_correction"].dimensions["stress"].observed_days,
                1,
            )
            self.assertTrue((await other.retrieve_trend(TODAY)).insufficient_data)
            memory.delete(record_id=record_id)
            self.assertTrue((await memory.retrieve_trend(TODAY)).insufficient_data)

    def test_diagonal_only_disables_cross_dimension_coefficients(self):
        rng = Random(83)
        scores = [rng.choice((0.1, 0.9)) for _ in range(54)]
        rows = [
            row(53 - i, stress=scores[i], anxiety=scores[i - 1]) for i in range(1, 54)
        ]
        diag_settings = TrendSettings(
            version="daily_v3",
            daily_v3={
                "method": "kalman",
                "kalman": {"enable_cross_dimension": False, "alert_mode": "none"},
            },
        )
        result = calculate(rows, settings=diag_settings)
        # Off-diagonal terms remain strictly 0 when cross-dimension transition is disabled
        self.assertEqual(result.fusion.transition[1][0], 0.0)
        self.assertEqual(result.fusion.transition[0][1], 0.0)
        self.assertIsNone(result.fusion.dimensions["stress"].alert)
