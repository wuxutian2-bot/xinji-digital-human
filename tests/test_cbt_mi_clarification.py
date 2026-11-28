import importlib.util
import json
from pathlib import Path
import unittest

from open_llm_vtuber.mental_health.clarification import detect_focus_with_semantic_fallback

spec = importlib.util.spec_from_file_location(
    "evaluate_cbt_mi", Path(__file__).resolve().parents[1] / "scripts/evaluate_cbt_mi.py"
)
eval_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_mod)


class CbtMiClarificationTests(unittest.TestCase):
    def test_benchmark_split_has_zero_template_leakage(self):
        data = json.loads(
            (Path(__file__).resolve().parents[1] / "tests/fixtures/cbt_mi_benchmark_v1.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(len(data["cases"]), 80)
        dev_g = {c["template_group_id"] for c in data["cases"] if c["split"] == "dev"}
        test_g = {c["template_group_id"] for c in data["cases"] if c["split"] == "test"}
        self.assertEqual(dev_g & test_g, set())

    def test_quoted_or_disowned_never_triggered_by_semantic_fallback(self):
        self.assertIsNone(
            detect_focus_with_semantic_fallback(
                "朋友跟我说“这下肯定彻底完蛋了”，其实只是小问题。",
                enable_semantic=True,
            )
        )
        self.assertIsNone(
            detect_focus_with_semantic_fallback(
                "我已经不再相信“大家肯定会看不起我”这种想法了。",
                enable_semantic=True,
            )
        )

    def test_evaluate_cbt_mi_runs_cleanly(self):
        res = eval_mod.run_all()
        self.assertGreaterEqual(
            res["test_rule_plus_semantic"]["macro_f1_6class"],
            res["test_rule_only"]["macro_f1_6class"],
        )


if __name__ == "__main__":
    unittest.main()
