"""M4 continuous verification: cross-session hit, unrelated skip, edit update, delete invalidation, user isolation, and labeled precision."""

import asyncio
from contextlib import aclosing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.agent.agents.mental_health_agent import MentalHealthAgent  # noqa: E402
from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource  # noqa: E402
from open_llm_vtuber.config_manager import TTSPreprocessorConfig  # noqa: E402
from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard  # noqa: E402
from open_llm_vtuber.mental_health.context_state import ContextStateEstimator  # noqa: E402
from open_llm_vtuber.mental_health.decision_client import RuleBasedDecisionClient  # noqa: E402
from open_llm_vtuber.mental_health.schemas import UserStateReport  # noqa: E402
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService  # noqa: E402


class CaptureDialogueClient:
    def __init__(self):
        self.last_system = ""

    async def chat_completion(self, messages, system=None, tools=None):
        self.last_system = system or ""
        yield "我记得你之前的经历，我们一起慢慢看。"


async def _chat(agent, text: str, turn_id: str):
    batch = BatchInput(
        texts=[TextData(source=TextSource.INPUT, content=text)],
        metadata={"synthetic_demo": True, "companion_turn_id": turn_id},
    )
    async with aclosing(agent.chat(batch)) as stream:
        async for _ in stream:
            pass
    return agent.companion.get("turn", turn_id)


async def run_verification():
    with TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "m4.sqlite3")
        mem_a = SqlitePsychologicalMemoryService(db_path, "user-a")
        mem_b = SqlitePsychologicalMemoryService(db_path, "user-b")

        tts_cfg = TTSPreprocessorConfig(
            remove_special_char=True,
            ignore_brackets=True,
            ignore_parentheses=True,
            ignore_asterisks=True,
            ignore_angle_brackets=True,
            translator_config={"translate_audio": False, "translate_provider": "deeplx"},
        )
        client_a = CaptureDialogueClient()
        agent_a = MentalHealthAgent(
            dialogue_client=client_a,
            decision_client=RuleBasedDecisionClient(),
            safety_guard=ContextSafetyGuard(),
            state_estimator=ContextStateEstimator(),
            memory_service=mem_a,
            system="你是温和的支持型数字人。",
            live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
            tts_preprocessor_config=tts_cfg,
            streaming_output=False,
        )
        agent_b = MentalHealthAgent(
            dialogue_client=CaptureDialogueClient(),
            decision_client=RuleBasedDecisionClient(),
            safety_guard=ContextSafetyGuard(),
            state_estimator=ContextStateEstimator(),
            memory_service=mem_b,
            system="你是温和的支持型数字人。",
            live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
            tts_preprocessor_config=tts_cfg,
            streaming_output=False,
        )

        # Save real before/after state records for user-a
        now = datetime.now(timezone.utc)
        b_id = await mem_a.append(
            "manual:self-report",
            UserStateReport(timestamp=now - timedelta(days=2), emotion={"stress": 0.8}).to_state(),
        )
        a_id = await mem_a.append(
            "manual:self-report",
            UserStateReport(timestamp=now - timedelta(days=2, hours=-1), emotion={"stress": 0.5}).to_state(),
        )
        ep = agent_a.companion.create_episode(
            scene="speaking",
            event_summary="课堂展示上台发言紧张忘词",
            user_quote="站上台就会忘词，怕同学看不起我",
            cognitive_pattern="担心他人负面评价",
            emotion_dimensions=["stress", "anxiety"],
            coping_method="提前向室友讲一遍开场白",
            before_record_id=b_id,
            after_record_id=a_id,
            provenance={"source_type": "user_entry", "source_id": "session-1"},
            synthetic=True,
        )

        # 1. Cross-session hit (new session scope)
        agent_a.set_memory_from_history("conf", "session-2", user_id="user-a")
        t1 = await _chat(agent_a, "明天又要课堂展示上台发言了，还是怕忘词", "t-hit")
        step1_hit = len(t1["recalled_episodes"]) == 1 and t1["recalled_episodes"][0]["score_diff"] == -3.0

        # 2. Similar-but-unrelated event skipped
        t2 = await _chat(agent_a, "今天食堂的午饭有点咸，不过天气不错", "t-skip")
        step2_skip = len(t2["recalled_episodes"]) == 0

        # 3. User correction updates next-turn citation
        agent_a.companion.update_episode(
            ep["id"],
            {"event_summary": "小组汇报上台前紧张", "coping_method": "先写三行提纲再练习"},
        )
        t3 = await _chat(agent_a, "马上小组汇报上台了，有点紧张", "t-corr")
        step3_updated = (
            len(t3["recalled_episodes"]) == 1
            and t3["recalled_episodes"][0]["coping_method"] == "先写三行提纲再练习"
        )

        # 4. Deletion invalidates next-turn recall immediately
        agent_a.companion.delete_episode(ep["id"])
        t4 = await _chat(agent_a, "明天又要课堂展示上台发言了", "t-del")
        step4_deleted = len(t4["recalled_episodes"]) == 0

        # 5. Another account cannot recall user-a's episode
        ep_a2 = agent_a.companion.create_episode(
            scene="speaking",
            event_summary="课堂展示上台发言紧张",
            user_quote="怕忘词",
            emotion_dimensions=["stress"],
            synthetic=True,
        )
        t5 = await _chat(agent_b, "明天又要课堂展示上台发言了", "t-iso")
        step5_isolated = len(t5["recalled_episodes"]) == 0 and bool(ep_a2["id"])

        # Labeled 24-case recall evaluation (12 should_hit + 12 should_skip)
        store_eval = agent_a.companion
        store_eval.delete_episode(ep_a2["id"])
        store_eval.create_episode(
            scene="speaking",
            event_summary="课堂展示上台发言紧张",
            user_quote="站上台就会忘词",
            emotion_dimensions=["stress"],
            coping_method="先向室友试讲开场",
            synthetic=True,
        )
        store_eval.create_episode(
            scene="study",
            event_summary="期末高数复习效率低焦虑",
            user_quote="公式总是记不住，担心挂科",
            emotion_dimensions=["anxiety"],
            coping_method="拆成每晚两道例题",
            synthetic=True,
        )
        store_eval.create_episode(
            scene="relationships",
            event_summary="和室友因为作息沟通产生尴尬",
            user_quote="不敢直接提醒对方关灯",
            emotion_dimensions=["stress"],
            coping_method="用温和信息先约定熄灯时间",
            synthetic=True,
        )

        labeled_cases = [
            ("明天课堂展示又要上台发言了，怕忘词", True, "speaking"),
            ("后天小组汇报要上台发言，好紧张", True, "speaking"),
            ("想到要上台做课堂展示心里就发紧", True, "speaking"),
            ("再试一次课堂展示的开场试讲吧", True, "speaking"),
            ("期末高数复习还是卡在公式记不住", True, "study"),
            ("复习高数例题的时候有点焦虑怕挂科", True, "study"),
            ("今晚高数复习拆成两道题试试", True, "study"),
            ("高数公式老是忘，复习好累", True, "study"),
            ("昨晚又和室友因为作息熄灯沟通尴尬了", True, "relationships"),
            ("室友晚睡不关灯，我还是不敢直接提醒", True, "relationships"),
            ("想和室友沟通作息时间但不知道怎么开口", True, "relationships"),
            ("因为作息和室友有点别扭", True, "relationships"),
            ("今天去操场跑了两圈，出汗很舒服", False, None),
            ("食堂新出的番茄牛腩还挺好吃", False, None),
            ("晚上想看一部老电影放松一下", False, None),
            ("周末打算把桌面收拾干净", False, None),
            ("外面下雨了记得带伞", False, None),
            ("我朋友昨天去参加演讲比赛拿了奖", False, None),
            ("刚才买了一杯热美式", False, None),
            ("手机电量只剩百分之二十了", False, None),
            ("图书馆三楼今天人不多", False, None),
            ("快递已经送到菜鸟驿站了", False, None),
            ("明天上午十点有体育课", False, None),
            ("准备早点洗漱睡觉了", False, None),
        ]
        tp = fp = tn = fn = 0
        for q, expected_hit, expected_scene in labeled_cases:
            hits = store_eval.retrieve_relevant_episodes(q, ["stress", "anxiety"])
            did_hit = len(hits) > 0
            if expected_hit:
                if did_hit and hits[0]["scene"] == expected_scene:
                    tp += 1
                else:
                    fn += 1
            else:
                if did_hit:
                    fp += 1
                else:
                    tn += 1

        report = {
            "synthetic": True,
            "five_step_checks": {
                "1_cross_session_hit": step1_hit,
                "2_unrelated_skipped": step2_skip,
                "3_correction_updated": step3_updated,
                "4_deletion_invalidated": step4_deleted,
                "5_cross_account_isolated": step5_isolated,
            },
            "labeled_eval": {
                "total": len(labeled_cases),
                "tp_hit": tp,
                "fn_missed": fn,
                "fp_false_recall": fp,
                "tn_skipped": tn,
                "precision": round(tp / max(1, tp + fp), 4),
                "recall": round(tp / max(1, tp + fn), 4),
            },
        }
        out_dir = ROOT / "outputs" / "m4_memory"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "results.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        assert all(report["five_step_checks"].values()), f"Check failed: {report['five_step_checks']}"


async def run_live_orpo_verification():
    import os
    import socket
    import subprocess
    import time
    import httpx
    from open_llm_vtuber.mental_health.dialogue_client import DialogueClient

    def _port_open(port: int) -> bool:
        with socket.socket() as s:
            s.settimeout(0.5)
            return s.connect_ex(("127.0.0.1", port)) == 0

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

        with TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "m4_live.sqlite3")
            mem_a = SqlitePsychologicalMemoryService(db_path, "live-user-a")
            mem_b = SqlitePsychologicalMemoryService(db_path, "live-user-b")
            tts_cfg = TTSPreprocessorConfig(
                remove_special_char=True,
                ignore_brackets=True,
                ignore_parentheses=True,
                ignore_asterisks=True,
                ignore_angle_brackets=True,
                translator_config={"translate_audio": False, "translate_provider": "deeplx"},
            )

            def _make_agent(mem):
                dc = DialogueClient(
                    model="mental-health-orpo",
                    base_url="http://127.0.0.1:18082/v1",
                    llm_api_key="local",
                    max_local_concurrency=1,
                )
                return MentalHealthAgent(
                    dialogue_client=dc,
                    decision_client=RuleBasedDecisionClient(),
                    safety_guard=ContextSafetyGuard(),
                    state_estimator=ContextStateEstimator(),
                    memory_service=mem,
                    system="你是温和的支持型数字人。",
                    live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
                    tts_preprocessor_config=tts_cfg,
                    streaming_output=False,
                )

            agent_a = _make_agent(mem_a)
            agent_b = _make_agent(mem_b)
            try:
                ep = agent_a.companion.create_episode(
                    scene="speaking",
                    event_summary="上次英语小组汇报前紧张发抖，后来先向室友试讲两遍稳定下来",
                    user_quote="我上台前总是怕忘词",
                    coping_method="先向室友试讲一遍",
                    emotion_dimensions=["stress", "anxiety"],
                )
                ep_id = ep["id"]

                # 1) Recall in real ORPO turn
                batch_hit = BatchInput(
                    texts=[TextData(source=TextSource.INPUT, content="明天又有小组汇报了，我还是好怕忘词。")],
                    metadata={"synthetic_demo": True, "companion_turn_id": "live-hit"},
                )
                replies_hit = []
                async with aclosing(agent_a.chat(batch_hit)) as stream:
                    async for out in stream:
                        replies_hit.append(out.display_text.text)
                turn_hit = agent_a.companion.get("turn", "live-hit")
                recalled_ids = [r["id"] for r in (turn_hit or {}).get("recalled_episodes", [])]
                assert ep_id in recalled_ids, f"Expected {ep_id} in {recalled_ids}"

                # 2) Unrelated skip
                batch_skip = BatchInput(
                    texts=[TextData(source=TextSource.INPUT, content="今天食堂新出的番茄牛腩挺好吃。")],
                    metadata={"synthetic_demo": True, "companion_turn_id": "live-skip"},
                )
                async with aclosing(agent_a.chat(batch_skip)) as stream:
                    async for _ in stream:
                        pass
                turn_skip = agent_a.companion.get("turn", "live-skip")
                assert (turn_skip or {}).get("recalled_episodes", []) == []

                # 3) Cross-account isolation (user-b 0 recall)
                batch_b = BatchInput(
                    texts=[TextData(source=TextSource.INPUT, content="明天小组汇报我好怕忘词。")],
                    metadata={"synthetic_demo": True, "companion_turn_id": "live-b"},
                )
                async with aclosing(agent_b.chat(batch_b)) as stream:
                    async for _ in stream:
                        pass
                turn_b = agent_b.companion.get("turn", "live-b")
                assert (turn_b or {}).get("recalled_episodes", []) == []

                # 4) Edit syncs snapshot
                agent_a.companion.update_episode(ep_id, {"event_summary": "已纠正：提前试讲后顺利完成汇报"})
                turn_after_edit = agent_a.companion.get("turn", "live-hit")
                assert turn_after_edit["recalled_episodes"][0]["event_summary"] == "已纠正：提前试讲后顺利完成汇报"

                # 5) Delete leaves zero residue in turns and export
                assert agent_a.companion.delete_episode(ep_id)
                exported = agent_a.companion.export()
                assert exported["episodes"] == []
                for t in exported["turns"]:
                    assert all(r.get("id") != ep_id for r in t.get("recalled_episodes", []))

                trace = {
                    "model": "mental-health-orpo",
                    "episode_created_id": ep_id,
                    "recalled_ids_on_hit": recalled_ids,
                    "orpo_reply_preview": "".join(replies_hit)[:200],
                    "unrelated_recalled_count": len((turn_skip or {}).get("recalled_episodes", [])),
                    "cross_account_b_recalled_count": len((turn_b or {}).get("recalled_episodes", [])),
                    "edit_synced_summary": turn_after_edit["recalled_episodes"][0]["event_summary"],
                    "export_episodes_after_delete": len(exported["episodes"]),
                    "export_turn_recalled_after_delete": len(exported["turns"][0].get("recalled_episodes", [])),
                }
                out_path = ROOT / "outputs/m4_memory/live_orpo_trace.json"
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(trace, ensure_ascii=False, indent=2))
            finally:
                await agent_a.close()
                await agent_b.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-orpo", action="store_true")
    args = parser.parse_args()
    if args.live_orpo:
        asyncio.run(run_live_orpo_verification())
    else:
        asyncio.run(run_verification())
