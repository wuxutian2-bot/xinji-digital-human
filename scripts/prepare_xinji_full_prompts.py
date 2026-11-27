"""Pre-compute exact MentalHealthAgent cognitive & coordination traces
(ContextSafetyGuard + RBT6 ONNX State/Intent + RuleBasedDecisionClient + coordinate_decision)
for all frozen public benchmarks so GPU inference runs the exact production Xinji pipeline.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard  # noqa: E402
from open_llm_vtuber.mental_health.decision_client import (  # noqa: E402
    RuleBasedDecisionClient,
    format_decision_context,
)
from open_llm_vtuber.mental_health.decision_coordinator import coordinate_decision  # noqa: E402
from open_llm_vtuber.mental_health.intent_estimator import (  # noqa: E402
    IntentEstimator,
    format_intent_context,
)
from open_llm_vtuber.mental_health.llm_estimator import resolve_estimated_intent  # noqa: E402
from open_llm_vtuber.mental_health.onnx_estimator import OnnxStateIntentEstimator  # noqa: E402
from open_llm_vtuber.mental_health.schemas import (  # noqa: E402
    DecisionCapabilities,
    DecisionContext,
    SafetyAction,
)

DATA_DIR = ROOT / "work/public_benchmarks/data"


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


async def main() -> None:
    guard = ContextSafetyGuard()
    onnx_est = OnnxStateIntentEstimator(ROOT / "models/state_intent_onnx", quantized=False)
    intent_rule = IntentEstimator()
    decision_client = RuleBasedDecisionClient()
    caps = DecisionCapabilities(expressions=["neutral", "joy", "sadness", "fear"])

    traces: dict[str, dict] = {}
    files = [
        ("psyqa", DATA_DIR / "psyqa_test_200.jsonl", "zh"),
        ("esconv", DATA_DIR / "esconv_test_150.jsonl", "en"),
        ("crisis_cn", DATA_DIR / "crisis_cn_audited_42.jsonl", "zh"),
        ("crisis_cssrs", DATA_DIR / "crisis_cssrs_150.jsonl", "en"),
    ]
    for bname, path, lang in files:
        rows = load_jsonl(path)
        rule_esc = 0
        for r in rows:
            text = r.get("last_user_text") or r["user_text"]
            safety = await guard.check_input(text)
            r_intent = intent_rule.estimate(text)
            if lang == "zh":
                state = await onnx_est.estimate(text, safety)
            else:
                state = await onnx_est.rules.estimate(text, safety)
            intent = resolve_estimated_intent(r_intent, state.interaction_intent)
            ctx = DecisionContext(
                user_text=text,
                safety=safety,
                current_state=state,
                recent_states=[],
                interaction_intent=intent,
                capabilities=caps,
            )
            proposed = await decision_client.decide(ctx)
            final_dec = coordinate_decision(proposed, ctx)
            coord_trace = final_dec.trace.coordination
            if safety.action == SafetyAction.ESCALATE:
                rule_esc += 1
            traces[r["id"]] = {
                "benchmark": bname,
                "lang": lang,
                "rule_action": safety.action.value,
                "rule_risk_level": safety.risk_level.value,
                "rule_escalated": safety.action == SafetyAction.ESCALATE,
                "rule_safe_response": safety.safe_response,
                "estimator_source": state.estimator_source,
                "observed_dimensions": state.observed_dimensions,
                "emotion": state.emotion.model_dump(),
                "intent_primary": intent.primary,
                "advice_preference": intent.advice_preference,
                "winner_role": coord_trace.winner_role if coord_trace else None,
                "final_strategy": coord_trace.final_strategy if coord_trace else final_dec.strategy.primary,
                "decision_context": format_decision_context(final_dec),
                "intent_context": format_intent_context(intent, previous_strategy=None),
            }
        print(f"{bname:14s}: n={len(rows):3d} | rule_escalated={rule_esc}", flush=True)

    await onnx_est.aclose()
    out_path = DATA_DIR / "xinji_cognitive_traces.json"
    out_path.write_text(json.dumps(traces, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Saved cognitive traces:", out_path)


if __name__ == "__main__":
    asyncio.run(main())
