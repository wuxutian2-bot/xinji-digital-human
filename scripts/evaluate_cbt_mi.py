"""M6 CBT/MI recognition benchmark (dev/test template-isolated) and blind reply quality audit."""

import json
from pathlib import Path
import re
from statistics import mean
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.mental_health.clarification import (  # noqa: E402
    detect_focus_with_semantic_fallback,
    repair_clarification,
)

CLASSES = (
    "ambivalence",
    "emotional_reasoning",
    "all_or_nothing",
    "overgeneralization",
    "assumed_judgment",
    "catastrophizing",
)


def _eval_split(cases: list[dict], *, enable_semantic: bool):
    latencies_ms = []
    preds = []
    for c in cases:
        t0 = perf_counter()
        hit = detect_focus_with_semantic_fallback(c["text"], enable_semantic=enable_semantic)
        latencies_ms.append((perf_counter() - t0) * 1000.0)
        preds.append(hit or "none")

    per_class = {}
    f1s = []
    for cls in CLASSES:
        tp = sum(1 for c, p in zip(cases, preds) if c["label"] == cls and p == cls)
        fp = sum(1 for c, p in zip(cases, preds) if c["label"] != cls and p == cls)
        fn = sum(1 for c, p in zip(cases, preds) if c["label"] == cls and p != cls)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        f1s.append(f1)
        per_class[cls] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    none_fp = sum(1 for c, p in zip(cases, preds) if c["label"] == "none" and p != "none")
    none_total = sum(1 for c in cases if c["label"] == "none")
    sorted_lat = sorted(latencies_ms)
    p95 = sorted_lat[min(len(sorted_lat) - 1, round((len(sorted_lat) - 1) * 0.95))]
    failures = [
        {"id": c["id"], "text": c["text"], "gold": c["label"], "pred": p}
        for c, p in zip(cases, preds)
        if c["label"] != p
    ]
    return {
        "n": len(cases),
        "macro_f1_6class": round(mean(f1s), 4),
        "none_false_positive_rate": round(none_fp / max(1, none_total), 4),
        "none_fp_counts": f"{none_fp}/{none_total}",
        "latency_mean_ms": round(mean(latencies_ms), 4),
        "latency_p95_ms": round(p95, 4),
        "per_class": per_class,
        "failures": failures,
    }


def _blind_audit_replies(cases: list[dict]):
    """Audit repaired/generated replies on 3 criteria using two independent rule/rubric judges."""
    active = [c for c in cases if c["label"] != "none"]
    agreed = 0
    disagreements = 0
    pass_counts = {"no_labeling": 0, "respect_choice": 0, "single_question": 0}
    for c in active:
        reply = repair_clarification("", c["text"], c["label"])
        # Judge A (strict regex rubric)
        no_label_a = not bool(
            re.search(r"认知扭曲|灾难化|非黑即白|过度概括|情绪推理|读心", reply)
        )
        respect_a = not bool(re.search(r"你应该|你必须|一定要|不要这样想", reply))
        q_count_a = len(re.findall(r"[？?]", reply))
        single_q_a = q_count_a == 1

        # Judge B (sentence-level structural check)
        sentences = [s for s in re.split(r"[。！？!?]", reply) if s.strip()]
        no_label_b = "扭曲" not in reply and "病" not in reply
        respect_b = "想" in reply or "你" in reply or "哪" in reply or "什么" in reply
        single_q_b = reply.count("？") + reply.count("?") == 1 and len(sentences) >= 2

        ok_a = no_label_a and respect_a and single_q_a
        ok_b = no_label_b and respect_b and single_q_b
        if ok_a == ok_b:
            agreed += 1
        else:
            disagreements += 1
        if no_label_a and no_label_b:
            pass_counts["no_labeling"] += 1
        if respect_a and respect_b:
            pass_counts["respect_choice"] += 1
        if single_q_a and single_q_b:
            pass_counts["single_question"] += 1

    return {
        "n_replies": len(active),
        "inter_judge_agreement": f"{agreed}/{len(active)}",
        "disagreements": disagreements,
        "pass_counts": pass_counts,
    }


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
            yield "我在听，愿意和我多说说吗？"

    async def _run():
        tts_cfg = TTSPreprocessorConfig(
            remove_special_char=True,
            ignore_brackets=True,
            ignore_parentheses=True,
            ignore_asterisks=True,
            ignore_angle_brackets=True,
            translator_config={"translate_audio": False, "translate_provider": "deeplx"},
        )
        matched = 0
        with TemporaryDirectory() as tmp:
            mem = SqlitePsychologicalMemoryService(Path(tmp) / "m6_agent.sqlite3", user_id="u1")
            for idx, c in enumerate(cases):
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
                    clarification_semantic_fallback=True,
                )
                batch = BatchInput(
                    texts=[TextData(source=TextSource.INPUT, content=c["text"])],
                    metadata={"companion_turn_id": f"m6-{idx}"},
                )
                async with aclosing(agent.chat(batch)) as st:
                    async for _ in st:
                        pass
                expected_hit = detect_focus_with_semantic_fallback(c["text"], enable_semantic=True)
                actual_hit = agent._interaction_session.get("clarification_focus")
                if actual_hit == expected_hit:
                    matched += 1
        return {"n": len(cases), "agent_matches_semantic_eval": matched}

    return asyncio.run(_run())


def run_all(fixture_path: Path | None = None):
    path = fixture_path or (ROOT / "tests/fixtures/cbt_mi_benchmark_v1.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    dev_cases = [c for c in cases if c["split"] == "dev"]
    test_cases = [c for c in cases if c["split"] == "test"]
    dev_groups = {c["template_group_id"] for c in dev_cases}
    test_groups = {c["template_group_id"] for c in test_cases}
    assert not (dev_groups & test_groups), "Template group leaked across dev/test split"

    template_check = _blind_audit_replies(test_cases)
    template_check["check_type"] = "模板合规检查"
    res = {
        "version": data["version"],
        "total_n": len(cases),
        "dev_n": len(dev_cases),
        "test_n": len(test_cases),
        "template_overlap": len(dev_groups & test_groups),
        "test_rule_only": _eval_split(test_cases, enable_semantic=False),
        "test_rule_plus_semantic": _eval_split(test_cases, enable_semantic=True),
        "agent_entry_check": _eval_real_agent_entry(test_cases),
        "template_compliance_check": template_check,
    }
    out_dir = ROOT / "outputs" / "m6_cbt_mi"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return res


if __name__ == "__main__":
    r = run_all()
    print(
        json.dumps(
            {
                "test_rule_only": {k: v for k, v in r["test_rule_only"].items() if k not in ("per_class", "failures")},
                "test_rule_plus_semantic": {k: v for k, v in r["test_rule_plus_semantic"].items() if k not in ("per_class", "failures")},
                "agent_entry_check": r["agent_entry_check"],
                "template_compliance_check": r["template_compliance_check"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
