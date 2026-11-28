import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "trial_evidence", Path(__file__).resolve().parents[1] / "scripts/trial_evidence.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TrialEvidenceTests(unittest.TestCase):
    def test_blank_does_not_invent_visits_or_ratings(self):
        report = module.summarize(
            module.Study(version="test", participants=[module.Participant(id="P01")])
        )
        self.assertEqual(report["visited"], 0)
        self.assertIsNone(report["ratings"]["被理解感"]["mean"])
        self.assertIsNone(report["sus"]["mean"])
        self.assertEqual(report["retention"]["day7"]["denominator"], 0)

    def test_missing_negative_and_assisted_remain_visible(self):
        person = module.Participant(
            id="P01",
            consent=True,
            adult_confirmed=True,
            visited=True,
            ratings={"被理解感": 1, "偏好被尊重": 5, "记忆控制感": None},
        )
        person.tasks["倾诉"].result = "assisted"
        report = module.summarize(module.Study(version="test", participants=[person]))
        self.assertEqual(report["tasks"]["倾诉"]["assisted"], 1)
        self.assertEqual(report["ratings"]["记忆控制感"]["missing"], 1)
        self.assertEqual(report["ratings"]["被理解感"]["low_1_or_2"], 1)

    def test_rejects_synthetic_duplicates_unconsented_and_false_return(self):
        for values in [
            dict(synthetic=True, participants=[]),
            dict(participants=[{"id": "P01"}, {"id": "P01"}]),
            dict(participants=[{"id": "P01", "visited": True}]),
            dict(participants=[{"id": "P01", "returned": True}]),
            dict(participants=[{"id": "P01", "visited": True, "adult_confirmed": True, "consent": True, "day7_returned": True}]),
        ]:
            with self.assertRaises(ValueError):
                module.Study(version="test", **values)

    def test_sus_retention_and_paired_error_recalculation(self):
        rehearsal_path = Path(__file__).resolve().parents[1] / "work/m8_rehearsal/synthetic_rehearsal.json"
        study = module.RehearsalStudy.model_validate_json(rehearsal_path.read_text(encoding="utf-8"))
        report = module.summarize(study)
        self.assertTrue(report["synthetic"])
        self.assertEqual(report["visited"], 3)
        self.assertEqual(report["withdrawn"], 1)
        # P01 SUS = (3+3+3+3+3 + 3+3+3+3+3)*2.5 = 75.0; P02 SUS = (4+4+4+3+3 + 3+3+4+4+3)*2.5 = 87.5; P03 excluded
        self.assertEqual(report["sus"]["complete_n"], 2)
        self.assertEqual(report["sus"]["incomplete_excluded"], 1)
        self.assertEqual(report["sus"]["mean"], 81.25)
        self.assertEqual(report["retention"]["day7"]["numerator"], 1)
        self.assertEqual(report["retention"]["day7"]["denominator"], 2)
        self.assertEqual(report["retention"]["day14"]["numerator"], 1)
        self.assertEqual(report["retention"]["day14"]["denominator"], 1)
        self.assertEqual(report["paired_error"]["stress"]["n"], 2)
        self.assertAlmostEqual(report["paired_error"]["stress"]["mae"], 0.085, places=4)
        self.assertEqual(report["route_counts"], {"local": 10, "cloud": 2})


if __name__ == "__main__":
    unittest.main()
