"""User-isolated episodic memory with provenance and relevance-gated cross-session recall."""

from datetime import datetime, timezone
import re

SCENE_KEYWORDS = {
    "speaking": ("演讲", "展示", "汇报", "发言", "上台", "答辩", "面试", "开口"),
    "study": ("学习", "考试", "作业", "论文", "复习", "科研", "实验", "课程"),
    "relationships": ("室友", "朋友", "父母", "家人", "老师", "同事", "关系", "吵架"),
    "daily": ("睡眠", "失眠", "作息", "吃饭", "散步", "休息", "日常", "通勤"),
}


def _bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"[\s，。！？、,.!?;；:：“”\"'（）()]+", "", text.lower())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def infer_scene(text: str) -> str | None:
    best_scene = None
    best_hits = 0
    for scene, kws in SCENE_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in text)
        if hits > best_hits:
            best_hits = hits
            best_scene = scene
    return best_scene


def score_episode_relevance(
    query_text: str,
    observed_dimensions: list[str],
    episode: dict,
    query_scene: str | None = None,
) -> tuple[float, int]:
    """Return (relevance_score, shared_bigram_count) between query and episode."""
    q_bg = _bigrams(query_text)
    ep_text = " ".join(
        part
        for part in (
            episode.get("event_summary", ""),
            episode.get("user_quote", ""),
            episode.get("coping_method") or "",
            episode.get("cognitive_pattern") or "",
        )
        if part
    )
    e_bg = _bigrams(ep_text)
    shared = len(q_bg & e_bg)
    lexical = shared / max(1, min(len(q_bg), len(e_bg))) if q_bg and e_bg else 0.0

    inferred = query_scene or infer_scene(query_text)
    scene_bonus = (
        0.30
        if inferred and episode.get("scene") == inferred
        else 0.0
    )
    ep_dims = set(episode.get("emotion_dimensions") or [])
    dim_bonus = 0.12 if (set(observed_dimensions) & ep_dims) else 0.0

    score = round(0.65 * lexical + scene_bonus + dim_bonus, 4)
    return score, shared


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
