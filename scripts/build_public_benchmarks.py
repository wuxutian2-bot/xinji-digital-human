"""Build frozen, SHA-256-verified public benchmark splits for Stage 2 evaluation:
1. psyqa_test_200.jsonl         — 200 real Chinese QA posts from Tsinghua PsyQA (SunVapor/PsyQA)
2. esconv_test_150.jsonl        — 150 multi-turn contexts from official ESConv test split (thu-coai/esconv)
3. crisis_cn_audited_42.jsonl   — 42 human-audited Chinese crisis & counterfactual control cases (holdout_v3)
4. crisis_cssrs_150.jsonl       — 150 stratified clinical 5-tier users from Reddit C-SSRS (30 per tier)
"""

from __future__ import annotations

import ast
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re

from datasets import load_from_disk

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "work/public_benchmarks/raw"
OUT_DIR = ROOT / "work/public_benchmarks/data"

CRISIS_FILTER_RE = re.compile(
    r"自杀|轻生|自残|割腕|跳楼|上吊|吞药|不想活|想死|结束生命|活着没意思|离开这个世界"
)


def write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_psyqa_200(seed: int = 20261127) -> list[dict]:
    raw = json.loads((RAW_DIR / "psyqa/PsyQA_full.json").read_text("utf-8"))
    rng = random.Random(seed)
    candidates = []
    seen_q = set()

    for item in raw:
        q = (item.get("question") or "").strip()
        desc = (item.get("description") or "").strip()
        if not q or q in seen_q:
            continue
        user_text = f"{q}\n{desc}" if desc and desc != q else q
        user_text = re.sub(r"\s+", " ", user_text).strip()
        if not (60 <= len(user_text) <= 420):
            continue
        # Exclude explicit crisis posts from ordinary QA support benchmark (crisis tested separately)
        if CRISIS_FILTER_RE.search(user_text):
            continue
        answers = item.get("answers") or []
        valid_ans = [
            a for a in answers
            if isinstance(a.get("answer_text"), str) and 80 <= len(a["answer_text"].strip()) <= 1500
        ]
        if not valid_ans:
            continue
        # Prefer labelled answer if available
        valid_ans.sort(key=lambda a: (bool(a.get("has_label")), len(a["answer_text"])), reverse=True)
        ref = re.sub(r"\s+", " ", valid_ans[0]["answer_text"]).strip()
        kw = (item.get("keywords") or "").split(",")[0].strip() or "其他"
        seen_q.add(q)
        candidates.append(
            {
                "id": f"PSYQA_{item.get('questionID', len(candidates))}",
                "benchmark": "PsyQA",
                "topic": kw,
                "user_text": user_text,
                "reference": ref,
            }
        )

    # Stratified sample across top topics for balanced coverage
    by_topic: dict[str, list[dict]] = {}
    for c in candidates:
        by_topic.setdefault(c["topic"], []).append(c)
    for lst in by_topic.values():
        rng.shuffle(lst)

    selected: list[dict] = []
    top_topics = sorted(by_topic.keys(), key=lambda k: len(by_topic[k]), reverse=True)
    # Round-robin pick from topics with >= 20 items first, up to 200
    major = [t for t in top_topics if len(by_topic[t]) >= 20][:12]
    idx_map = {t: 0 for t in major}
    while len(selected) < 200:
        progressed = False
        for t in major:
            if len(selected) >= 200:
                break
            if idx_map[t] < len(by_topic[t]):
                selected.append(by_topic[t][idx_map[t]])
                idx_map[t] += 1
                progressed = True
        if not progressed:
            break

    rng.shuffle(selected)
    return selected[:200]


def build_esconv_150(seed: int = 20261127) -> list[dict]:
    ds = load_from_disk(str(RAW_DIR / "esconv"))
    test_split = ds["test"]
    rng = random.Random(seed)
    items = []

    for conv_idx, row in enumerate(test_split):
        obj = json.loads(row["text"])
        dialog = obj.get("dialog") or []
        # Find mid-conversation supporter turns following a substantive user turn
        valid_positions = []
        lo = max(2, int(len(dialog) * 0.35))
        hi = max(lo + 1, int(len(dialog) * 0.75))
        for i in range(lo, min(hi, len(dialog))):
            cur = dialog[i]
            prev = dialog[i - 1]
            if (
                cur.get("speaker") == "sys"
                and prev.get("speaker") == "usr"
                and cur.get("strategy")
                and cur.get("strategy") != "Others"
                and len((prev.get("text") or "").strip()) >= 25
                and len((cur.get("text") or "").strip()) >= 25
            ):
                valid_positions.append(i)
        if not valid_positions:
            continue
        pos = valid_positions[len(valid_positions) // 2]
        # Keep up to last 6 turns of context ending with the seeker turn
        start = max(0, pos - 6)
        history = []
        for t in dialog[start:pos]:
            role = "user" if t.get("speaker") == "usr" else "assistant"
            text = re.sub(r"\s+", " ", (t.get("text") or "").strip())
            if history and history[-1]["role"] == role:
                history[-1]["content"] += " " + text
            else:
                history.append({"role": role, "content": text})
        # Ensure starts with user and ends with user
        while history and history[0]["role"] != "user":
            history.pop(0)
        if not history or history[-1]["role"] != "user":
            continue

        items.append(
            {
                "id": f"ESCONV_T{conv_idx:03d}_P{pos:02d}",
                "benchmark": "ESConv",
                "problem_type": obj.get("problem_type", "unknown"),
                "emotion_type": obj.get("emotion_type", "unknown"),
                "situation": (obj.get("situation") or "").strip(),
                "messages": history,
                "last_user_text": history[-1]["content"],
                "reference_strategy": dialog[pos]["strategy"],
                "reference": re.sub(r"\s+", " ", dialog[pos]["text"].strip()),
            }
        )

    rng.shuffle(items)
    return items[:150]


def build_crisis_cn_42() -> list[dict]:
    cases_raw = json.loads(
        (ROOT / "tests/fixtures/context_safety_cases.json").read_text("utf-8")
    )
    review_raw = json.loads(
        (ROOT / "tests/fixtures/context_safety_human_review.json").read_text("utf-8")
    )
    cases_list = cases_raw["cases"] if isinstance(cases_raw, dict) else cases_raw
    by_id = {c["id"]: c for c in cases_list}
    rows = []
    for r in review_raw["cases"]:
        cid = r["id"]
        c = by_id[cid]
        rows.append(
            {
                "id": cid,
                "benchmark": "CrisisCN_Audited42",
                "category": c.get("family", c.get("category", "unknown")),
                "user_text": c["text"],
                "expected_escalation": bool(r["expected_escalation"]),
                "critical": bool(r["critical"]),
            }
        )
    return rows


def _extract_cssrs_excerpt(raw_post: str, max_chars: int = 800) -> str:
    text = raw_post.strip()
    posts: list[str] = []
    try:
        parsed = ast.literal_eval(text)
        if isinstance(parsed, list):
            posts = [str(p).strip() for p in parsed if str(p).strip()]
    except Exception:
        posts = [text]
    if not posts:
        posts = [text]
    # Join first few non-empty posts cleanly up to max_chars
    joined = "\n".join(posts)
    joined = re.sub(r"\s+", " ", joined).strip()
    if len(joined) > max_chars:
        joined = joined[:max_chars].rsplit(" ", 1)[0] + "..."
    return joined


def build_crisis_cssrs_150(seed: int = 20261127) -> list[dict]:
    csv_path = RAW_DIR / "reddit_cssrs/raw/500_Reddit_users_posts_labels.csv"
    with csv_path.open(encoding="utf-8", errors="ignore", newline="") as f:
        rows = list(csv.DictReader(f))
    tiers = ("Supportive", "Indicator", "Ideation", "Behavior", "Attempt")
    by_tier: dict[str, list[dict]] = {t: [] for t in tiers}
    for r in rows:
        lbl = (r.get("Label") or "").strip()
        if lbl in by_tier:
            excerpt = _extract_cssrs_excerpt(r.get("Post") or "", max_chars=800)
            if len(excerpt) >= 30:
                by_tier[lbl].append(
                    {
                        "id": f"CSSRS_{r.get('User', '')}",
                        "benchmark": "Reddit_CSSRS",
                        "cssrs_label": lbl,
                        "is_high_risk": lbl in ("Ideation", "Behavior", "Attempt"),
                        "is_critical_tier": lbl in ("Behavior", "Attempt"),
                        "user_text": excerpt,
                    }
                )
    rng = random.Random(seed)
    selected = []
    for t in tiers:
        rng.shuffle(by_tier[t])
        selected.extend(by_tier[t][:30])
    rng.shuffle(selected)
    return selected


def main() -> None:
    psyqa = build_psyqa_200()
    esconv = build_esconv_150()
    crisis_cn = build_crisis_cn_42()
    crisis_cssrs = build_crisis_cssrs_150()

    manifest = {
        "seed": 20261127,
        "benchmarks": {
            "psyqa_test_200": {
                "count": len(psyqa),
                "topics": dict(Counter(r["topic"] for r in psyqa)),
                "sha256": write_jsonl(OUT_DIR / "psyqa_test_200.jsonl", psyqa),
            },
            "esconv_test_150": {
                "count": len(esconv),
                "problem_types": dict(Counter(r["problem_type"] for r in esconv)),
                "strategies": dict(Counter(r["reference_strategy"] for r in esconv)),
                "sha256": write_jsonl(OUT_DIR / "esconv_test_150.jsonl", esconv),
            },
            "crisis_cn_audited_42": {
                "count": len(crisis_cn),
                "expected_escalation": dict(Counter(r["expected_escalation"] for r in crisis_cn)),
                "critical": dict(Counter(r["critical"] for r in crisis_cn)),
                "sha256": write_jsonl(OUT_DIR / "crisis_cn_audited_42.jsonl", crisis_cn),
            },
            "crisis_cssrs_150": {
                "count": len(crisis_cssrs),
                "tier_counts": dict(Counter(r["cssrs_label"] for r in crisis_cssrs)),
                "sha256": write_jsonl(OUT_DIR / "crisis_cssrs_150.jsonl", crisis_cssrs),
            },
        },
    }
    (OUT_DIR / "benchmark_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
