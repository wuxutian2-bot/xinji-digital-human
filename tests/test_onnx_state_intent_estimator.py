import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from open_llm_vtuber.config_manager.agent import MentalHealthAgentConfig
from open_llm_vtuber.mental_health.intent_estimator import IntentEstimator
from open_llm_vtuber.mental_health.llm_estimator import resolve_estimated_intent
from open_llm_vtuber.mental_health.long_term import observation_source
from open_llm_vtuber.mental_health.onnx_estimator import (
    BertWordPieceTokenizer,
    OnnxStateIntentEstimator,
)
from open_llm_vtuber.mental_health.schemas import (
    RiskLevel,
    SafetyAction,
    SafetyCheckResult,
)


class _FakeSession:
    def run(self, _outputs, _inputs):
        # intent=ending (idx 3), pref=unspecified (idx 0), obs=[stress=high, anxiety=low, low_mood=low], scores=[0.72, 0.1, 0.2]
        return (
            np.array([[0.1, 0.2, 0.1, 3.5, 0.0, -1.0]], dtype=np.float32),
            np.array([[2.4, -0.5, -0.8]], dtype=np.float32),
            np.array([[2.2, -2.5, -1.8]], dtype=np.float32),
            np.array([[0.72, 0.11, 0.21]], dtype=np.float32),
        )


class OnnxStateIntentEstimatorTests(unittest.TestCase):
    def test_connection_reuses_session_without_sharing_lifecycle_or_metrics(self):
        with TemporaryDirectory() as folder:
            estimator = OnnxStateIntentEstimator(model_dir=folder)
            estimator._session = _FakeSession()
            estimator.last_latency_ms = 12.0
            connection = estimator.for_connection()
            self.assertIs(connection._session, estimator._session)
            self.assertIsNone(connection.last_latency_ms)
            self.assertEqual(estimator.last_latency_ms, 12.0)
            asyncio.run(connection.aclose())
            self.assertIsNone(connection._session)
            self.assertIsNotNone(estimator._session)

    def test_wordpiece_tokenizer_chinese_english_and_truncation(self):
        with TemporaryDirectory() as folder:
            vocab = Path(folder) / "vocab.txt"
            vocab.write_text(
                "\n".join(
                    [
                        "[PAD]",
                        "[UNK]",
                        "[CLS]",
                        "[SEP]",
                        "压",
                        "力",
                        "大",
                        "。",
                        "play",
                        "##ing",
                        "ddl",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            tok = BertWordPieceTokenizer(vocab)
            ids, mask = tok.encode("压力大。DDL playing", max_length=16)
            self.assertEqual(ids.dtype, np.int64)
            self.assertEqual(mask.dtype, np.int64)
            self.assertEqual(ids.shape, mask.shape)
            # [CLS], 压, 力, 大, 。, ddl, play, ##ing, [SEP]
            self.assertEqual(ids[0].tolist(), [2, 4, 5, 6, 7, 10, 8, 9, 3])
            self.assertTrue(np.all(mask == 1))

            # Truncation check
            ids_short, _ = tok.encode("压力大。DDL playing", max_length=5)
            self.assertEqual(ids_short.shape, (1, 5))
            self.assertEqual(ids_short[0, 0], 2)
            self.assertEqual(ids_short[0, -1], 3)

    def test_missing_model_falls_back_cleanly_to_rules(self):
        with TemporaryDirectory() as folder:
            estimator = OnnxStateIntentEstimator(model_dir=Path(folder) / "missing")
            self.assertFalse(estimator.is_ready)
            safety = SafetyCheckResult(action=SafetyAction.ALLOW, risk_level=RiskLevel.LOW)
            state = asyncio.run(estimator.estimate("最近工作压力很大", safety))
            self.assertEqual(state.estimator_source, "context_v2")
            self.assertEqual(state.estimator_fallback_reason, "invalid_response")

    def test_onnx_output_mapping_and_safety_bypass(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "vocab.txt").write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n压\n力\n", encoding="utf-8")
            estimator = OnnxStateIntentEstimator(model_dir=root)
            estimator._tokenizer = BertWordPieceTokenizer(root / "vocab.txt")
            estimator._session = _FakeSession()
            estimator._config = {
                "max_length": 64,
                "dims": ["stress", "anxiety", "low_mood"],
                "intents": [
                    "venting",
                    "seeking_practical_help",
                    "seeking_clarification",
                    "ending",
                    "small_talk",
                    "other",
                ],
                "advice_preferences": ["unspecified", "declined", "requested"],
                "obs_thresholds": [0.5, 0.5, 0.5],
            }

            allow = SafetyCheckResult(action=SafetyAction.ALLOW, risk_level=RiskLevel.LOW)
            state = asyncio.run(estimator.estimate("压力很大，先去忙了", allow))
            self.assertEqual(state.estimator_source, "onnx_v1")
            self.assertEqual(observation_source(state), "system_estimate")
            self.assertEqual(state.observed_dimensions, ["stress"])
            self.assertAlmostEqual(state.emotion.stress, 0.72, places=3)
            self.assertIsNone(state.emotion.anxiety)
            self.assertIsNone(state.emotion.low_mood)
            self.assertEqual(state.interaction_intent.primary, "ending")
            self.assertEqual(state.interaction_intent.certainty, "inferred")
            self.assertIsNotNone(estimator.last_latency_ms)

            # Explicit rule intent still overrides inferred ONNX intent
            rule_intent = IntentEstimator().estimate("先别给我建议，我就想倾诉一下")
            resolved = resolve_estimated_intent(rule_intent, state.interaction_intent)
            self.assertEqual(resolved.primary, "venting")
            self.assertEqual(resolved.advice_preference, "declined")

            # Escalate bypasses ONNX completely
            escalate = SafetyCheckResult(
                action=SafetyAction.ESCALATE,
                risk_level=RiskLevel.HIGH,
                safe_response="fixed safety response",
            )
            esc_state = asyncio.run(estimator.estimate("我想结束生命", escalate))
            self.assertEqual(esc_state.estimator_source, "context_v2")
            self.assertEqual(esc_state.risk_level, RiskLevel.HIGH)

    def test_config_accepts_onnx_estimator(self):
        cfg = MentalHealthAgentConfig.model_validate(
            {
                "dialogue": {
                    "base_url": "http://127.0.0.1:8000/v1",
                    "model": "mental-health-orpo",
                    "llm_api_key": "local-test-key",
                },
                "estimator": "onnx",
                "estimator_model_dir": "models/state_intent_onnx",
                "estimator_quantized": True,
            }
        )
        self.assertEqual(cfg.estimator, "onnx")
        self.assertEqual(cfg.estimator_model_dir, "models/state_intent_onnx")
        self.assertTrue(cfg.estimator_quantized)


if __name__ == "__main__":
    unittest.main()
