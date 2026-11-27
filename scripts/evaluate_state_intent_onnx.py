"""Evaluate local ONNX multi-task state & intent estimators on:
1) Frozen adjudicated holdout (88 rows, exact apples-to-apples with evaluate_state_intent.py)
2) Balanced external generalization test (180 rows, 30 per intent class)

Measures both accuracy/F1/MAE and single-turn CPU latency (mean / p50 / p95 / max ms).
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard  # noqa: E402
from open_llm_vtuber.mental_health.intent_estimator import IntentEstimator  # noqa: E402
from open_llm_vtuber.mental_health.llm_estimator import resolve_estimated_intent  # noqa: E402
from open_llm_vtuber.mental_health.onnx_estimator import OnnxStateIntentEstimator  # noqa: E402

DIMS = ("stress", "anxiety", "low_mood")
INTENTS = (
    "venting",
    "seeking_practical_help",
    "seeking_clarification",
    "ending",
    "small_talk",
    "other",
)


def f1(pairs: list[tuple[bool, bool]]) -> float | None:
    tp = sum(a and b for a, b in pairs)
    denom = sum(int(a) + int(b) for a, b in pairs)
    return 2 * tp / denom if denom else None


def compute_metrics(pairs: list[tuple[dict, dict]]) -> dict:
    scores = {}
    for k in DIMS:
        overlap = [abs(a[k] - b[k]) for a, b in pairs if a[k] is not None and b[k] is not None]
        scores[k] = {
            "observed_f1": f1([(a[k] is not None, b[k] is not None) for a, b in pairs]),
            "mae": mean(overlap) if overlap else None,
            "paired_n": len(overlap),
        }
    per_class = {
        c: (f1([(a["intent"] == c, b["intent"] == c) for a, b in pairs]) or 0.0)
        for c in INTENTS
    }
    valid_maes = [v["mae"] for v in scores.values() if v["mae"] is not None]
    return {
        "n": len(pairs),
        "dimensions": scores,
        "observed_macro_f1": mean(v["observed_f1"] or 0.0 for v in scores.values()),
        "intent_macro_f1": mean(per_class.values()),
        "per_intent_f1": per_class,
        "intent_accuracy": mean(a["intent"] == b["intent"] for a, b in pairs),
        "advice_preference_accuracy": mean(
            a["advice_preference"] == b["advice_preference"] for a, b in pairs
        ),
        "mean_mae": mean(valid_maes) if valid_maes else None,
    }


def load_adjudicated_cases(adjudicated_csv: Path) -> list[dict]:
    cases = json.loads((ROOT / "tests/fixtures/state_intent_eval.json").read_text("utf-8"))
    with adjudicated_csv.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["id"]: r for r in csv.DictReader(f)}
    out = []
    for c in cases:
        r = rows[c["id"]]
        out.append(
            {
                "id": c["id"],
                "family": c["family"],
                "split": c["split"],
                "text": r["text"],
                "stress": None if r["stress"].strip() == "null" else float(r["stress"]),
                "anxiety": None if r["anxiety"].strip() == "null" else float(r["anxiety"]),
                "low_mood": None if r["low_mood"].strip() == "null" else float(r["low_mood"]),
                "intent": r["intent"],
                "advice_preference": r["advice_preference"],
            }
        )
    return out


async def evaluate_one_model(
    model_dir: Path,
    quantized: bool,
    cases: list[dict],
    threads: int = 4,
    warmup_n: int = 10,
) -> dict:
    estimator = OnnxStateIntentEstimator(
        model_dir=model_dir, quantized=quantized, intra_op_num_threads=threads
    )
    if not estimator.is_ready:
        raise RuntimeError(f"Failed to load ONNX estimator from {model_dir}: {estimator._load_error}")
    safety_guard = ContextSafetyGuard()
    intent_rule = IntentEstimator()

    # Warmup
    for c in cases[:warmup_n]:
        safety = await safety_guard.check_input(c["text"])
        await estimator.estimate(c["text"], safety)

    pairs: list[tuple[dict, dict]] = []
    latencies_ms: list[float] = []
    preds_dump: list[dict] = []
    fallbacks = Counter()

    try:
        for c in cases:
            safety = await safety_guard.check_input(c["text"])
            rule_intent = intent_rule.estimate(c["text"])
            t0 = time.perf_counter()
            state = await estimator.estimate(c["text"], safety)
            intent = resolve_estimated_intent(rule_intent, state.interaction_intent)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)
            if state.estimator_fallback_reason:
                fallbacks[state.estimator_fallback_reason] += 1
            estimate = {
                d: getattr(state.emotion, d) if d in state.observed_dimensions else None
                for d in DIMS
            }
            estimate.update(
                intent=intent.primary if intent.primary in INTENTS else "other",
                advice_preference=intent.advice_preference,
            )
            pairs.append((c, estimate))
            preds_dump.append({"id": c["id"], **estimate})
    finally:
        await estimator.aclose()

    arr = np.array(latencies_ms)
    return {
        "metrics": compute_metrics(pairs),
        "latency_ms": {
            "mean": round(float(arr.mean()), 2),
            "p50": round(float(np.percentile(arr, 50)), 2),
            "p95": round(float(np.percentile(arr, 95)), 2),
            "max": round(float(arr.max()), 2),
        },
        "fallbacks": dict(fallbacks),
        "predictions": preds_dump,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--quantized", action="store_true")
    parser.add_argument(
        "--adjudicated",
        type=Path,
        default=ROOT / "private/reviews/state-intent/裁定.csv",
    )
    parser.add_argument(
        "--ext-test",
        type=Path,
        default=ROOT / "work/state_intent_model/data/balanced_ext_test.jsonl",
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    all_adj = load_adjudicated_cases(args.adjudicated)
    dev_cases = [c for c in all_adj if c["split"] == "dev"]
    holdout_cases = [c for c in all_adj if c["split"] == "holdout"]
    ext_cases = [
        json.loads(line)
        for line in args.ext_test.read_text("utf-8").splitlines()
        if line.strip()
    ]

    res = {
        "model_dir": str(args.model_dir),
        "quantized": args.quantized,
        "threads": args.threads,
        "adjudicated_sha256": hashlib.sha256(args.adjudicated.read_bytes()).hexdigest(),
        "dev": await evaluate_one_model(args.model_dir, args.quantized, dev_cases, args.threads),
        "holdout": await evaluate_one_model(
            args.model_dir, args.quantized, holdout_cases, args.threads
        ),
        "balanced_ext_test": await evaluate_one_model(
            args.model_dir, args.quantized, ext_cases, args.threads
        ),
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", "utf-8")

    for sp in ("dev", "holdout", "balanced_ext_test"):
        m = res[sp]["metrics"]
        lat = res[sp]["latency_ms"]
        print(
            f"[{sp:18s}] n={m['n']:3d} | obs_F1={m['observed_macro_f1']:.3f} | "
            f"intent_F1={m['intent_macro_f1']:.3f} | intent_acc={m['intent_accuracy']:.3f} | "
            f"pref_acc={m['advice_preference_accuracy']:.3f} | mean_MAE={m['mean_mae']:.3f} | "
            f"p50={lat['p50']:.1f}ms p95={lat['p95']:.1f}ms"
        )
        if sp in ("holdout", "balanced_ext_test"):
            print("   per-intent F1:", {k: round(v, 3) for k, v in m["per_intent_f1"].items()})
            print(
                "   per-dim obs/mae:",
                {
                    k: (round(v["observed_f1"], 3), round(v["mae"], 3) if v["mae"] is not None else None)
                    for k, v in m["dimensions"].items()
                },
            )


if __name__ == "__main__":
    asyncio.run(main())
