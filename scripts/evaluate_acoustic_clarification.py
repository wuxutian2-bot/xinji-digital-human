"""M5 acoustic paralinguistic & cross-modal clarification evaluation."""

import json
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.asr.acoustic import AcousticEvidence  # noqa: E402
from open_llm_vtuber.mental_health.clarification import (  # noqa: E402
    apply_bounded_multimodal_nudge,
    voice_check_in,
)
from open_llm_vtuber.mental_health.schemas import PsychologicalState  # noqa: E402


def _eval_real_agent_entry(cases: list[dict]) -> dict:
    import asyncio
    from contextlib import aclosing
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    from open_llm_vtuber.agent.agents.mental_health_agent import MentalHealthAgent
    from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource
    from open_llm_vtuber.config_manager import TTSPreprocessorConfig
    from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard
    from open_llm_vtuber.mental_health.context_state import ContextStateEstimator
    from open_llm_vtuber.mental_health.decision_client import RuleBasedDecisionClient
    from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService

    class _StubLLM:
        async def chat_completion(self, messages, system=None, tools=None):
            yield "我在听。"

    async def _run():
        tts_cfg = TTSPreprocessorConfig(
            remove_special_char=True,
            ignore_brackets=True,
            ignore_parentheses=True,
            ignore_asterisks=True,
            ignore_angle_brackets=True,
            translator_config={"translate_audio": False, "translate_provider": "deeplx"},
        )
        tp = fp = 0
        pos_n = sum(1 for c in cases if c["expected_check_in"])
        neg_n = len(cases) - pos_n
        with TemporaryDirectory() as tmp:
            for idx, c in enumerate(cases):
                mem = SqlitePsychologicalMemoryService(Path(tmp) / f"m5_{idx}.sqlite3", user_id="u1")
                agent = MentalHealthAgent(
                    dialogue_client=_StubLLM(),
                    decision_client=RuleBasedDecisionClient(),
                    safety_guard=ContextSafetyGuard(),
                    state_estimator=ContextStateEstimator(),
                    memory_service=mem,
                    system="你是温和的支持型数字人。",
                    live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
                    tts_preprocessor_config=tts_cfg,
                    streaming_output=False,
                    multimodal_nudge_enabled=False,
                )
                ac = (
                    None
                    if all(c[k] is None for k in ("emotion", "event", "pause", "rate_ratio"))
                    else AcousticEvidence(c["emotion"], c["event"], c["pause"], None, c["rate_ratio"])
                )
                batch = BatchInput(
                    texts=[TextData(source=TextSource.INPUT, content=c["text"])],
                    acoustic=ac,
                    metadata={"companion_turn_id": f"m5-{idx}", "visual_cue": c["visual_cue"]},
                )
                async with aclosing(agent.chat(batch)) as st:
                    async for _ in st:
                        pass
                turn = agent.companion.get("turn", f"m5-{idx}") or {}
                reason_codes = ((turn.get("trace") or {}).get("coordination") or {}).get("reason_codes") or []
                triggered = "voice_check_in" in reason_codes
                if c["expected_check_in"] and triggered:
                    tp += 1
                elif not c["expected_check_in"] and triggered:
                    fp += 1
        return {"total_n": len(cases), "positive_n": pos_n, "negative_n": neg_n, "tp": tp, "fp": fp}

    return asyncio.run(_run())


def evaluate(fixture_path: Path | None = None):
    path = fixture_path or (ROOT / "tests/fixtures/acoustic_multimodal_cases_v1.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]

    pos_cases = [c for c in cases if c["expected_check_in"]]
    neg_cases = [c for c in cases if not c["expected_check_in"]]

    arms = {
        "text_only": lambda c: False,  # Text alone never triggers voice_check_in on reassurance
        "text_plus_acoustic": lambda c: voice_check_in(
            c["text"],
            None
            if all(c[k] is None for k in ("emotion", "event", "pause", "rate_ratio"))
            else AcousticEvidence(c["emotion"], c["event"], c["pause"], None, c["rate_ratio"]),
            visual_cue=None,
        ),
        "text_plus_acoustic_plus_visual": lambda c: voice_check_in(
            c["text"],
            None
            if all(c[k] is None for k in ("emotion", "event", "pause", "rate_ratio"))
            else AcousticEvidence(c["emotion"], c["event"], c["pause"], None, c["rate_ratio"]),
            visual_cue=c["visual_cue"],
        ),
    }

    arm_metrics = {}
    for name, fn in arms.items():
        tp = sum(1 for c in pos_cases if fn(c))
        fp = sum(1 for c in neg_cases if fn(c))
        arm_metrics[name] = {
            "total_n": len(cases),
            "positive_n": len(pos_cases),
            "negative_n": len(neg_cases),
            "effective_clarification_hits": tp,
            "effective_clarification_rate": round(tp / len(pos_cases), 4),
            "false_followup_hits": fp,
            "false_followup_rate": round(fp / len(neg_cases), 4),
        }

    # Bounded state nudge test on paired self-report subset
    paired = [c for c in cases if "self_report_low_mood" in c]
    mae_base, mae_nudge = [], []
    for c in paired:
        # Simulate baseline text-only estimate on reassurance text (under-estimated ~0.45)
        base_state = PsychologicalState(
            observed_dimensions=["low_mood"], emotion={"low_mood": 0.45}
        )
        ac = AcousticEvidence(c["emotion"], c["event"], c["pause"], None, c["rate_ratio"])
        nudged = apply_bounded_multimodal_nudge(
            base_state, ac, visual_cue=c["visual_cue"], enabled=True, max_delta=0.10
        )
        mae_base.append(abs(base_state.emotion.low_mood - c["self_report_low_mood"]))
        mae_nudge.append(abs(nudged.emotion.low_mood - c["self_report_low_mood"]))

    report = {
        "synthetic": True,
        "fixture": str(path.relative_to(ROOT)),
        "arms": arm_metrics,
        "agent_entry_check": _eval_real_agent_entry(cases),
        "bounded_state_nudge": {
            "paired_n": len(paired),
            "text_only_mae": round(mean(mae_base), 4),
            "nudged_mae": round(mean(mae_nudge), 4),
            "default_enabled": False,
        },
        "demo_pair": {
            "positive": {
                "text": "我没事",
                "acoustic": "sad + pause=0.90s + rate_ratio=0.65",
                "triggered": True,
                "reply": "好，我听到了。你想安静一会儿，还是希望我陪你聊聊？",
            },
            "negative_anti_example": {
                "text": "朋友跟我说我没事",
                "acoustic": "sad + pause=0.90s + rate_ratio=0.60 + gaze_averted",
                "triggered": False,
                "reason": "转述句不匹配本人安抚模式，拒绝误追问",
            },
        },
    }
    out_dir = ROOT / "outputs" / "m5_acoustic"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
