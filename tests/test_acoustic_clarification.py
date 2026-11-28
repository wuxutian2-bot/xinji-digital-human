import importlib.util
from pathlib import Path
import unittest

from open_llm_vtuber.asr.acoustic import AcousticEvidence
from open_llm_vtuber.mental_health.clarification import (
    apply_bounded_multimodal_nudge,
    voice_check_in,
)
from open_llm_vtuber.mental_health.schemas import PsychologicalState, RiskLevel

spec = importlib.util.spec_from_file_location(
    "evaluate_acoustic_clarification",
    Path(__file__).resolve().parents[1] / "scripts/evaluate_acoustic_clarification.py",
)
eval_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_mod)


class AcousticClarificationTests(unittest.TestCase):
    def test_anti_examples_and_visual_boundary(self):
        sad_slow = AcousticEvidence("sad", "speech", 0.9, None, 0.65)
        self.assertTrue(voice_check_in("我没事", sad_slow))
        self.assertFalse(voice_check_in("朋友跟我说我没事", sad_slow, visual_cue="gaze_averted"))
        self.assertFalse(voice_check_in("我没事", AcousticEvidence("neutral", "speech", 0.9, None, 0.65)))
        self.assertTrue(
            voice_check_in(
                "我没事",
                AcousticEvidence("neutral", "speech", 0.9, None, 0.65),
                visual_cue="gaze_averted",
            )
        )
        self.assertFalse(voice_check_in("我没事", AcousticEvidence("sad", "bgm", 0.9, None, 0.65)))

    def test_bounded_nudge_never_escalates_risk_and_is_capped(self):
        state = PsychologicalState(
            risk_level=RiskLevel.LOW,
            observed_dimensions=["low_mood"],
            emotion={"low_mood": 0.4},
        )
        ac = AcousticEvidence("cry", "cry", 1.0, None, 0.5)
        unchanged = apply_bounded_multimodal_nudge(state, ac, visual_cue="head_down", enabled=False)
        self.assertEqual(unchanged.emotion.low_mood, 0.4)
        nudged = apply_bounded_multimodal_nudge(state, ac, visual_cue="head_down", enabled=True, max_delta=0.10)
        self.assertEqual(nudged.risk_level, RiskLevel.LOW)
        self.assertAlmostEqual(nudged.emotion.low_mood, 0.5, places=4)

    def test_evaluation_script_runs_cleanly(self):
        res = eval_mod.evaluate()
        self.assertEqual(res["arms"]["text_plus_acoustic_plus_visual"]["false_followup_hits"], 0)
        self.assertEqual(res["arms"]["text_plus_acoustic_plus_visual"]["effective_clarification_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
