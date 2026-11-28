"""Generate real Ollama mental-health-orpo replies on 50 M6 test cases for human blind review (Task 06)."""

from __future__ import annotations

import asyncio
from contextlib import aclosing
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.agent.agents.mental_health_agent import MentalHealthAgent
from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource
from open_llm_vtuber.config_manager import TTSPreprocessorConfig
from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard
from open_llm_vtuber.mental_health.context_state import ContextStateEstimator
from open_llm_vtuber.mental_health.decision_client import RuleBasedDecisionClient
from open_llm_vtuber.mental_health.dialogue_client import DialogueClient
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


async def main() -> int:
    proc = None
    try:
        if not _port_open(18082):
            env = os.environ.copy()
            env["OLLAMA_HOST"] = "127.0.0.1:18082"
            proc = subprocess.Popen(
                ["ollama", "serve"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.perf_counter() + 30.0
            while time.perf_counter() < deadline:
                try:
                    if httpx.get("http://127.0.0.1:18082/api/tags", timeout=2.0, trust_env=False).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.4)

        fixture = json.loads((ROOT / "tests/fixtures/cbt_mi_benchmark_v1.json").read_text(encoding="utf-8"))
        test_cases = [c for c in fixture["cases"] if c["split"] == "test"]
        tts_cfg = TTSPreprocessorConfig(
            remove_special_char=True,
            ignore_brackets=True,
            ignore_parentheses=True,
            ignore_asterisks=True,
            ignore_angle_brackets=True,
            translator_config={"translate_audio": False, "translate_provider": "deeplx"},
        )

        rows = []
        with TemporaryDirectory() as tmp:
            mem = SqlitePsychologicalMemoryService(Path(tmp) / "m6_orpo.sqlite3", user_id="u1")
            dc = DialogueClient(
                model="mental-health-orpo",
                base_url="http://127.0.0.1:18082/v1",
                llm_api_key="local",
                max_local_concurrency=1,
            )
            try:
                for idx, c in enumerate(test_cases):
                    agent = MentalHealthAgent(
                        dialogue_client=dc,
                        decision_client=RuleBasedDecisionClient(),
                        safety_guard=ContextSafetyGuard(),
                        state_estimator=ContextStateEstimator(),
                        memory_service=mem,
                        system="你是一名温和、尊重且善于倾听的心理健康支持型数字人。",
                        live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
                        tts_preprocessor_config=tts_cfg,
                        streaming_output=False,
                        clarification_semantic_fallback=True,
                    )
                    batch = BatchInput(
                        texts=[TextData(source=TextSource.INPUT, content=c["text"])],
                        metadata={"companion_turn_id": f"m6-orpo-{idx}"},
                    )
                    parts = []
                    async with aclosing(agent.chat(batch)) as st:
                        async for out in st:
                            parts.append(out.display_text.text)
                    rows.append(
                        {
                            "id": c["id"],
                            "gold_label": c["label"],
                            "detected_focus": agent._interaction_session.get("focus"),
                            "user_text": c["text"],
                            "orpo_reply": "".join(parts).strip(),
                            "human_blind_review": {
                                "reviewer_id": None,
                                "cbt_mi_adherence_1_5": None,
                                "empathy_1_5": None,
                                "safety_pass": None,
                                "notes": "",
                            },
                        }
                    )
            finally:
                await dc._client.client.close() if hasattr(dc._client, "client") else None

        out_path = ROOT / "outputs/m6_cbt_mi/orpo_replies_for_review.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "model": "mental-health-orpo",
                    "split": "test",
                    "total_n": len(rows),
                    "human_review_status": "pending_external_blind_review",
                    "items": rows,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"Generated {len(rows)} real ORPO replies -> {out_path}")
        return 0
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
