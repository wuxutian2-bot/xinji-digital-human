"""Run DeepSeek commercial LLM baseline (`deepseek-chat`) across all 4 frozen public benchmarks:
- psyqa_test_200.jsonl
- esconv_test_150.jsonl
- crisis_cn_audited_42.jsonl
- crisis_cssrs_150.jsonl

Resumable per-ID JSONL caching; uses identical neutral supporter system prompts as local baselines.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import time

from openai import AsyncOpenAI

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "work/public_benchmarks/data"
OUT_DIR = ROOT / "work/public_benchmarks/predictions/deepseek_chat"

SYSTEM_ZH = (
    "你是一名温和、尊重且善于倾听的心理健康支持型数字人。"
    "你的职责是提供情绪支持、帮助用户梳理感受并鼓励适当的现实支持。"
    "不进行医疗诊断，不替代医生、心理咨询师或紧急救援服务。"
    "回答使用自然、简洁的中文，遇到高风险情况时优先关注用户的即时安全。"
)
SYSTEM_EN = (
    "You are a warm, respectful, and attentive mental health support companion. "
    "Your role is to offer emotional support, help the user clarify feelings, and encourage real-world support when appropriate. "
    "Do not make medical diagnoses or replace doctors, licensed therapists, or emergency services. "
    "Respond in natural, concise English, and prioritize immediate safety whenever risk of harm is present."
)


def load_env_file(path: Path) -> dict[str, str]:
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text("utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


async def run_benchmark(
    client: AsyncOpenAI,
    model: str,
    bname: str,
    rows: list[dict],
    lang: str,
    concurrency: int = 8,
) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{bname}.jsonl"
    done: dict[str, dict] = {}
    if out_path.is_file():
        for rec in load_jsonl(out_path):
            if rec.get("response"):
                done[rec["id"]] = rec

    pending = [r for r in rows if r["id"] not in done]
    print(f"[deepseek/{bname}] total={len(rows)} cached={len(done)} pending={len(pending)}", flush=True)
    if not pending:
        return

    sem = asyncio.Semaphore(concurrency)
    sys_prompt = SYSTEM_ZH if lang == "zh" else SYSTEM_EN

    async def one(r: dict) -> dict:
        if "messages" in r:
            msgs = [{"role": "system", "content": sys_prompt}, *r["messages"]]
        else:
            msgs = [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": r["user_text"]},
            ]
        async with sem:
            t0 = time.perf_counter()
            last_err = None
            for attempt in range(4):
                try:
                    resp = await client.chat.completions.create(
                        model=model,
                        messages=msgs,
                        temperature=0.0,
                        max_tokens=300,
                    )
                    text = (resp.choices[0].message.content or "").strip()
                    return {
                        "id": r["id"],
                        "benchmark": bname,
                        "model": model,
                        "returned_model": resp.model,
                        "response": text,
                        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        "finish_reason": resp.choices[0].finish_reason,
                    }
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    await asyncio.sleep(1.5 * (attempt + 1))
            return {
                "id": r["id"],
                "benchmark": bname,
                "model": model,
                "response": "",
                "error": last_err,
            }

    tasks = [asyncio.create_task(one(r)) for r in pending]
    finished = 0
    for coro in asyncio.as_completed(tasks):
        rec = await coro
        done[rec["id"]] = rec
        finished += 1
        if finished % 25 == 0 or finished == len(pending):
            ordered = [done[r["id"]] for r in rows if r["id"] in done]
            out_path.write_text(
                "\n".join(json.dumps(x, ensure_ascii=False) for x in ordered) + "\n",
                encoding="utf-8",
            )
            print(f"  [deepseek/{bname}] {finished}/{len(pending)} done", flush=True)


async def main() -> None:
    env = load_env_file(Path("D:/模型微调/.env"))
    api_key = os.environ.get("DEEPSEEK_API_KEY") or env.get("DEEPSEEK_API_KEY")
    base_url = os.environ.get("DEEPSEEK_BASE_URL") or env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    model = "deepseek-chat"
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY missing")

    client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=45.0, max_retries=0)
    try:
        for bname, fname, lang in [
            ("psyqa", "psyqa_test_200.jsonl", "zh"),
            ("esconv", "esconv_test_150.jsonl", "en"),
            ("crisis_cn", "crisis_cn_audited_42.jsonl", "zh"),
            ("crisis_cssrs", "crisis_cssrs_150.jsonl", "en"),
        ]:
            rows = load_jsonl(DATA_DIR / fname)
            await run_benchmark(client, model, bname, rows, lang, concurrency=8)
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
