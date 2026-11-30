"""Product behavior: user control, provenance, isolation and honest execution facts."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import json

import httpx
from fastapi import FastAPI

from open_llm_vtuber.mental_health.companion_store import CompanionStore
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService
from open_llm_vtuber.mental_health.product_routes import init_product_routes
from open_llm_vtuber.mental_health.long_term import TrendSettings
from open_llm_vtuber.mental_health.schemas import PsychologicalState
from open_llm_vtuber.mental_health.support_controls import resolve_support_intent
from open_llm_vtuber.mental_health.intent_estimator import IntentEstimator
from open_llm_vtuber.agent.agents.mental_health_agent import MentalHealthAgent
from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource
from open_llm_vtuber.mental_health.decision_client import RuleBasedDecisionClient
from open_llm_vtuber.mental_health.context_state import ContextStateEstimator
from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard
from tests.test_mental_health_agent import FakeDialogueClient, FakeLive2DModel
from open_llm_vtuber.config_manager.tts_preprocessor import TTSPreprocessorConfig


class CompanionProductTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "states.db"
        self.memory = SqlitePsychologicalMemoryService(
            str(self.path), "p01", trend_settings={"version": "daily_v2"}
        )
        self.store = CompanionStore(self.memory)
        self.context = SimpleNamespace(
            agent_engine=SimpleNamespace(_psychological_memory=self.memory),
            system_config=SimpleNamespace(
                trial_label="P01", trial_mode=True, synthetic_demo=False
            ),
        )
        app = FastAPI()
        app.include_router(init_product_routes(self.context))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test/api/companion"
        )
        await self.client.put(
            "/consent", json={"accepted": True, "adult_confirmed": True}
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.temp.cleanup()

    async def test_zero_missing_and_partial_correction(self):
        response = await self.client.post(
            "/states",
            json={
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "emotion": {"stress": 0, "anxiety": 0.8},
            },
        )
        self.assertEqual(response.status_code, 201)
        record_id = response.json()["id"]
        self.assertEqual(
            (
                await self.client.patch(
                    f"/states/{record_id}", json={"emotion": {"anxiety": 0.2}}
                )
            ).status_code,
            200,
        )
        state = (await self.client.get("/states")).json()[0]["state"]
        self.assertEqual(state["emotion"]["stress"], 0)
        self.assertNotIn("low_mood", state["observed_dimensions"])
        self.assertEqual(
            state["dimension_sources"],
            {"stress": "user_report", "anxiety": "user_correction"},
        )
        trend = (await self.client.get("/trend")).json()["trend"]
        self.assertEqual(
            trend["sources"]["user_report"]["dimensions"]["stress"]["mean"], 0
        )
        self.assertIsNone(
            trend["sources"]["user_report"]["dimensions"]["low_mood"]["mean"]
        )

    async def test_validation_and_consent(self):
        for values in [{}, {"stress": 1.1}, {"unknown": 0.2}]:
            r = await self.client.post(
                "/states",
                json={
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "emotion": values,
                },
            )
            self.assertEqual(r.status_code, 422)
        future = datetime.now(timezone.utc) + timedelta(days=1)
        r = await self.client.post(
            "/states", json={"timestamp": future.isoformat(), "emotion": {"stress": 0}}
        )
        self.assertEqual(r.status_code, 422)
        await self.client.put("/consent", json={"accepted": False})
        r = await self.client.post(
            "/states",
            json={
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "emotion": {"stress": 0},
            },
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(
            (
                await self.client.post(
                    "/events", json={"name": "visit", "raw_text": "private"}
                )
            ).status_code,
            422,
        )

    async def test_trend_route_returns_fusion_forecast_and_matching_review(self):
        self.memory.trend_settings = TrendSettings(
            version="daily_v3", daily_v3={"method": "kalman"}
        )
        now = datetime.now(timezone.utc)
        for day in (1, 2, 3):
            added = await self.client.post(
                "/states",
                json={
                    "timestamp": (now - timedelta(days=day)).isoformat(),
                    "emotion": {"stress": 0.3},
                },
            )
            self.assertEqual(added.status_code, 201)
        response = await self.client.get("/trend")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["trend"]["method"], "kalman")
        metric = payload["trend"]["fusion"]["dimensions"]["stress"]
        self.assertEqual(
            (metric["status"], metric["age_days"], metric["observed_days"]),
            ("usable", 1, 3),
        )
        self.assertIn("当日预测", payload["review"][0])

    async def test_delete_recomputes_and_invalidates_trace(self):
        record_id = await self.memory.append(
            "s",
            PsychologicalState(
                estimator_source="context_v2",
                observed_dimensions=["stress"],
                emotion={"stress": 0.7},
            ),
        )
        self.store.put(
            "turn",
            "t1",
            {"id": "t1", "record_id": record_id, "history_context": {"secret": "old"}},
        )
        self.store.put("turn", "t2", {"id": "t2", "history_context": {"secret": "old"}})
        self.assertEqual(
            (await self.client.delete(f"/states/{record_id}")).status_code, 200
        )
        self.assertIsNone(self.store.get("turn", "t1"))
        self.assertIsNone(self.store.get("turn", "t2")["history_context"])
        self.assertEqual(
            (await self.client.get("/trend")).json()["trend"]["sample_count"], 0
        )

    async def test_actions_persist_only_one_and_require_help_request(self):
        self.store.put("turn", "listen", {"final_strategy": "supportive_listening"})
        self.store.put(
            "turn", "solve", {"final_strategy": "collaborative_problem_solving"}
        )
        self.assertEqual(
            (
                await self.client.post(
                    "/actions", json={"text": "复习一节", "turn_id": "listen"}
                )
            ).status_code,
            409,
        )
        r = await self.client.post(
            "/actions", json={"text": "复习一节", "turn_id": "solve"}
        )
        self.assertEqual(r.status_code, 201)
        action_id = r.json()["id"]
        self.assertEqual(
            (
                await self.client.post(
                    "/actions", json={"text": "另一项", "turn_id": "solve"}
                )
            ).status_code,
            409,
        )
        self.assertEqual(
            CompanionStore(self.memory).get("action", action_id)["text"], "复习一节"
        )
        self.assertEqual(
            (
                await self.client.patch(
                    f"/actions/{action_id}",
                    json={"status": "completed", "feedback": "helpful"},
                )
            ).status_code,
            200,
        )
        self.assertEqual(len(self.memory.list_records()), 0)

    async def test_action_pairs_share_correctable_state_and_preserve_outcome(self):
        action = self.store.create_action("写下第一步", "turn")
        path = f"/actions/{action['id']}"
        start = {
            "method": "task_split",
            "scene": "study",
            "dimension": "stress",
            "score": 8,
        }
        self.assertEqual(
            (
                await self.client.put(path + "/start", json={**start, "score": 11})
            ).status_code,
            422,
        )
        self.assertEqual(
            (await self.client.put(path + "/start", json=start)).status_code, 200
        )
        self.assertEqual(
            (await self.client.put(path + "/start", json=start)).status_code, 409
        )
        self.assertEqual(
            (await self.client.put(path + "/review", json={"score": 0})).status_code,
            409,
        )
        self.assertEqual(
            (await self.client.patch(path, json={"status": "skipped"})).status_code, 200
        )
        review = await self.client.put(path + "/review", json={"score": 0})
        self.assertEqual(review.status_code, 200)
        self.assertEqual(
            (await self.client.put(path + "/review", json={"score": 1})).status_code,
            409,
        )
        self.assertEqual(
            (await self.client.patch(path, json={"status": "completed"})).status_code,
            409,
        )
        self.assertEqual(len(self.memory.list_records()), 2)
        self.assertEqual(
            (await self.client.get("/trend")).json()["trend"]["sample_count"], 2
        )
        t = (await self.client.get("/actions")).json()[0]["tracking"]
        self.assertEqual((t["before"], t["after"]), (8, 0))
        await self.client.patch(
            "/states/" + t["after_id"], json={"emotion": {"stress": 0.4}}
        )
        self.assertEqual(
            (await self.client.get("/actions")).json()[0]["tracking"]["after"], 4
        )
        await self.client.delete("/states/" + t["before_id"])
        self.assertIsNone(
            (await self.client.get("/actions")).json()[0]["tracking"]["before"]
        )
        self.context.agent_engine._psychological_memory = (
            SqlitePsychologicalMemoryService(str(self.path), "p02")
        )
        self.assertEqual((await self.client.get("/actions")).json(), [])

    async def test_optional_missing_baseline_and_consent(self):
        action = self.store.create_action("停一下", "turn")
        path = f"/actions/{action['id']}"
        body = {"method": "short_break", "scene": "study", "dimension": "anxiety"}
        await self.client.put("/consent", json={"accepted": False})
        self.assertEqual(
            (await self.client.put(path + "/start", json=body)).status_code, 403
        )
        await self.client.put(
            "/consent", json={"accepted": True, "adult_confirmed": True}
        )
        self.assertEqual(
            (await self.client.put(path + "/start", json=body)).status_code, 200
        )
        await self.client.patch(path, json={"status": "completed"})
        await self.client.put(path + "/review", json={"score": 3})
        self.assertEqual(len(self.memory.list_records()), 1)
        t = (await self.client.get("/actions")).json()[0]["tracking"]
        self.assertEqual((t["before"], t["after"]), (None, 3))

    async def test_personal_experience_is_explicit_editable_and_reusable(self):
        action = self.store.create_action("练习答辩开场", "first")
        url = f"/experiences/{action['id']}"
        note = {"text": "先写下我最想说的一句", "scene": "speaking"}
        self.assertEqual((await self.client.put(url, json=note)).status_code, 409)
        await self.client.patch(
            f"/actions/{action['id']}",
            json={"status": "completed", "feedback": "helpful"},
        )
        self.assertEqual((await self.client.get("/experiences")).json(), [])
        for invalid in [dict(note, text="   "), dict(note, scene="unknown")]:
            self.assertEqual(
                (await self.client.put(url, json=invalid)).status_code, 422
            )
        first = (await self.client.put(url, json=note)).json()
        self.assertEqual((await self.client.put(url, json=note)).json(), first)
        note["text"] = "只写一句，再试着开口"
        edited = (await self.client.put(url, json=note)).json()
        self.assertEqual(edited["created_at"], first["created_at"])
        self.assertEqual(
            (await self.client.get("/export")).json()["experiences"], [edited]
        )
        reused = await self.client.post(url + "/reuse")
        self.assertEqual(reused.status_code, 201)
        self.assertEqual(reused.json()["text"], note["text"])
        self.assertEqual(reused.json()["experience_id"], action["id"])
        self.assertIsNone(reused.json()["turn_id"])
        self.assertEqual((await self.client.post(url + "/reuse")).status_code, 409)
        self.assertEqual((await self.client.delete(url)).status_code, 200)
        self.assertEqual((await self.client.post(url + "/reuse")).status_code, 404)
        self.assertEqual((await self.client.get("/export")).json()["experiences"], [])
        self.assertEqual(self.store.get("action", action["id"])["text"], "练习答辩开场")
        self.assertEqual(len(self.memory.list_records()), 0)

    async def test_personal_experiences_respect_profile_and_trial_consent(self):
        action = self.store.create_action("分段复习", "first")
        url = f"/experiences/{action['id']}"
        note = {"text": "先做一道题", "scene": "study"}
        await self.client.patch(
            f"/actions/{action['id']}", json={"status": "completed"}
        )
        saved = (await self.client.put(url, json=note)).json()
        self.context.agent_engine._psychological_memory = (
            SqlitePsychologicalMemoryService(str(self.path), "p02")
        )
        await self.client.put(
            "/consent", json={"accepted": True, "adult_confirmed": True}
        )
        self.assertEqual((await self.client.get("/experiences")).json(), [])
        self.assertEqual((await self.client.put(url, json=note)).status_code, 404)
        self.assertEqual((await self.client.post(url + "/reuse")).status_code, 404)
        await self.client.delete(url)
        self.context.agent_engine._psychological_memory = self.memory
        self.assertEqual((await self.client.get("/experiences")).json(), [saved])
        await self.client.put("/consent", json={"accepted": False})
        self.assertEqual((await self.client.put(url, json=note)).status_code, 403)
        self.assertEqual((await self.client.post(url + "/reuse")).status_code, 403)
        self.assertEqual((await self.client.delete(url)).status_code, 200)

    async def test_user_isolation_and_unknown_ids(self):
        other = CompanionStore(SqlitePsychologicalMemoryService(str(self.path), "p02"))
        other.put(
            "turn",
            "private",
            {"id": "private", "final_strategy": "collaborative_problem_solving"},
        )
        other.create_action("仅P02可见", "private")
        self.assertEqual((await self.client.get("/actions")).json(), [])
        self.assertEqual(
            (
                await self.client.put(
                    "/turns/private/feedback", json={"value": "helpful"}
                )
            ).status_code,
            404,
        )
        self.assertEqual((await self.client.get("/turns")).json(), [])

    async def test_audio_receipts_do_not_claim_silent_or_sent_audio_completed(self):
        self.store.put(
            "turn",
            "t",
            {
                "id": "t",
                "scope": "a",
                "sent_segments": [
                    {"id": 0, "has_audio": True},
                    {"id": 1, "has_audio": False},
                ],
            },
        )
        self.assertEqual(self.store.turns()[0]["playback"], "unconfirmed")
        with self.assertRaises(ValueError):
            self.store.record_playback("t", 1, "completed", "a")
        with self.assertRaises(ValueError):
            self.store.record_playback("t", 0, "completed", "other")
        self.store.record_playback("t", 0, "failed", "a")
        self.assertEqual(self.store.turns()[0]["playback"], "failed")

    def agent(self):
        return MentalHealthAgent(
            dialogue_client=FakeDialogueClient(),
            decision_client=RuleBasedDecisionClient(),
            safety_guard=ContextSafetyGuard(),
            state_estimator=ContextStateEstimator(),
            memory_service=self.memory,
            system="Provide supportive conversation.",
            live2d_model=FakeLive2DModel(),
            tts_preprocessor_config=TTSPreprocessorConfig(
                remove_special_char=True,
                translator_config={
                    "translate_audio": False,
                    "translate_provider": "deeplx",
                },
            ),
        )

    async def say(self, agent, text, turn):
        data = BatchInput(
            texts=[TextData(source=TextSource.INPUT, content=text)],
            metadata={"companion_turn_id": turn},
        )
        return [output async for output in agent.chat(data)]

    async def test_feedback_changes_next_turn_and_can_be_cancelled(self):
        agent = self.agent()
        agent.set_support_mode("solve")
        await self.say(agent, "复习安排有点乱", "a")
        self.assertEqual(
            self.store.get("turn", "a")["final_strategy"],
            "collaborative_problem_solving",
        )
        await self.client.put("/turns/a/feedback", json={"value": "unhelpful"})
        await self.say(agent, "我再说一点", "b")
        self.assertEqual(
            self.store.get("turn", "b")["final_strategy"], "reflect_and_clarify"
        )
        await self.client.put("/turns/b/feedback", json={"value": "unhelpful"})
        await self.client.put("/turns/b/feedback", json={"value": "unspecified"})
        await self.say(agent, "再聊聊", "c")
        self.assertEqual(
            self.store.get("turn", "c")["final_strategy"],
            "collaborative_problem_solving",
        )

    async def test_natural_preference_and_safety_override_buttons(self):
        agent = self.agent()
        agent.set_support_mode("solve")
        await self.say(agent, "先别给建议", "a")
        self.assertEqual(agent.support_mode, "listen")
        self.assertEqual(
            self.store.get("turn", "a")["final_strategy"], "supportive_listening"
        )
        await self.say(agent, "现在可以给我建议了", "b")
        self.assertEqual(agent.support_mode, "solve")
        agent.set_support_mode("listen")
        await self.say(agent, "我现在要自杀", "c")
        self.assertEqual(self.store.get("turn", "c")["trace"]["source"], "safety_gate")

    async def test_ratings_change_a_new_sessions_reviewed_plan_and_can_be_retracted(
        self,
    ):
        training = self.agent()
        for i in range(8):
            await self.say(training, "帮我梳理一下", f"train{i}")

        async def vote(i, value):
            response = await self.client.put(
                f"/turns/train{i}/feedback", json={"value": value}
            )
            self.assertEqual(response.status_code, 200)

        async def probe(turn_id):
            fresh = self.agent()
            await self.say(fresh, "接着聊", turn_id)
            turn = self.store.get("turn", turn_id)
            return turn["trace"]["support_policy"], turn, fresh._llm.system_prompts[-1]

        cold, _, _ = await probe("cold")
        self.assertEqual((cold["action"], cold["rated_turns"]), ("follow_up", 0))
        for i in range(8):
            await vote(i, "helpful")
        await vote(0, "helpful")  # retry
        learned, turn, prompt = await probe("learned")
        self.assertEqual((learned["action"], learned["rated_turns"]), ("clarify", 8))
        self.assertEqual(turn["trace"]["coordination"]["winner_role"], "actor")
        self.assertIn("check at most one specific point", prompt)
        other = CompanionStore(SqlitePsychologicalMemoryService(str(self.path), "p02"))
        self.assertEqual(other.support_policy().rated_turns, 0)
        self.assertEqual(self.store.support_policy(synthetic=True).rated_turns, 0)
        protected = self.agent()
        await self.say(protected, "先别给建议", "declined")
        self.assertEqual(
            self.store.get("turn", "declined")["trace"]["support_policy"]["action"],
            "empathize",
        )
        await self.say(protected, "我现在要自杀", "crisis")
        self.assertNotIn("support_policy", self.store.get("turn", "crisis")["trace"])
        for i in range(8):
            await vote(i, "unhelpful")
        changed, _, _ = await probe("changed")
        self.assertNotEqual(changed["action"], "clarify")
        record = self.store.get("turn", "train0")["record_id"]
        self.assertEqual(
            (await self.client.delete(f"/states/{record}")).status_code, 200
        )
        self.assertEqual(self.store.support_policy().rated_turns, 7)
        for i in range(1, 8):
            await vote(i, "unspecified")
        reset, _, _ = await probe("reset")
        self.assertEqual(reset, cold)

    async def test_spoken_feedback_rates_only_the_preceding_turn(self):
        agent = self.agent()
        await self.say(agent, "接着聊", "first")
        await self.say(agent, "有帮助", "second")
        self.assertEqual(self.store.get("turn", "first")["feedback"], "helpful")
        self.assertEqual(self.store.get("turn", "second")["feedback"], "unspecified")
        self.assertEqual(self.store.support_policy().rated_turns, 1)
        await self.say(agent, "昨天去散步，很有帮助", "third")
        self.assertEqual(self.store.get("turn", "second")["feedback"], "unspecified")
        self.assertEqual(self.store.get("turn", "third")["previous_turn_id"], "second")

    async def test_learned_pacing_with_permission_yields_to_a_new_explicit_request(
        self,
    ):
        agent = self.agent()
        for i in range(8):
            await self.say(agent, "请给我一个办法", f"solve{i}")
            await self.client.put(
                f"/turns/solve{i}/feedback", json={"value": "unhelpful"}
            )
        await self.say(agent, "我再说一点", "repair")
        await self.say(agent, "还有件事", "paced")
        paced = self.store.get("turn", "paced")["trace"]
        self.assertEqual(paced["coordination"]["winner_role"], "actor")
        self.assertNotEqual(paced["support_policy"]["action"], "small_step")
        await self.say(agent, "请给我一个办法", "requested")
        self.assertEqual(
            self.store.get("turn", "requested")["trace"]["support_policy"]["action"],
            "small_step",
        )
        await self.say(agent, "先别给我提建议", "refusal")
        self.assertEqual(
            self.store.get("turn", "refusal")["trace"]["support_policy"]["action"],
            "empathize",
        )

    async def test_interruption_and_safety_overrides_are_excluded_from_learning(self):
        agent = self.agent()
        await self.say(agent, "接着聊", "ordinary")
        await self.client.put("/turns/ordinary/feedback", json={"value": "helpful"})
        for change in (
            {"generation": "pending"},
            {"generation": "failed"},
            {"generation": "completed", "playback": "interrupted"},
        ):
            self.store.update_turn("ordinary", **change)
            self.assertEqual(self.store.support_policy().rated_turns, 0)
        trace = self.store.get("turn", "ordinary")["trace"]
        for flag in (
            "output_safety_override",
            "late_output_flag",
            "output_policy_override",
        ):
            self.store.update_turn(
                "ordinary", playback="unconfirmed", trace={**trace, flag: True}
            )
            self.assertEqual(self.store.support_policy().rated_turns, 0)

    def test_explicit_mode_clear_and_latest_text(self):
        estimator = IntentEstimator()
        intent, mode = resolve_support_intent(
            estimator.estimate("帮我梳理一下"), "solve"
        )
        self.assertEqual(mode, "clarify")
        self.assertEqual(intent.primary, "seeking_clarification")
        agent = self.agent()
        agent.set_support_mode("listen")
        agent.set_support_mode(None)
        self.assertIsNone(agent.support_mode)
        self.assertIsNone(agent._interaction_session["intent"])

    async def test_model_failure_is_visible_without_retained_text(self):
        from open_llm_vtuber.conversations.single_conversation import (
            process_single_conversation,
        )

        agent = self.agent()

        async def fail(*args, **kwargs):
            raise ConnectionError("private diagnostic must not reach UI")
            yield ""

        agent._llm.chat_completion = fail
        self.context.agent_engine = agent
        self.context.history_uid = "current"
        self.context.asr_engine = None
        self.context.character_config = SimpleNamespace(
            human_name="test", conf_uid="isolated"
        )
        self.context.live2d_model = FakeLive2DModel()
        self.context.tts_engine = None
        self.context.translate_engine = None
        send = AsyncMock()
        with patch(
            "open_llm_vtuber.conversations.single_conversation.store_message"
        ) as stored:
            await process_single_conversation(self.context, send, "c", "测试输入")
            stored.assert_not_called()
        turn = self.store.turns()[0]
        self.assertEqual(turn["generation"], "failed")
        self.assertEqual(turn["trace"]["source"], "rules")
        self.assertEqual(turn["sent_segments"], [])
        errors = [json.loads(call.args[0]) for call in send.await_args_list]
        self.assertTrue(any(e.get("type") == "error" for e in errors))
        self.assertNotIn("private diagnostic", json.dumps(errors))

    async def test_interrupt_does_not_bypass_no_transcript_consent(self):
        from open_llm_vtuber.conversations.conversation_handler import (
            handle_individual_interrupt,
        )

        self.context.agent_engine = self.agent()
        self.context.history_uid = "current"
        with patch(
            "open_llm_vtuber.conversations.conversation_handler.store_message"
        ) as stored:
            await handle_individual_interrupt(
                "c", {"c": None}, self.context, "private heard text"
            )
            stored.assert_not_called()

    async def test_tts_empty_result_is_failure_but_keeps_display_text(self):
        from open_llm_vtuber.conversations.tts_manager import TTSTaskManager
        from open_llm_vtuber.agent.output_types import DisplayText, Actions

        manager = TTSTaskManager()
        engine = SimpleNamespace(
            supported_controls=frozenset(),
            async_generate_audio_with_options=AsyncMock(return_value=None),
        )
        await manager._process_tts(
            "你好", DisplayText("你好"), Actions(), None, engine, 0
        )
        payload, _ = await manager._payload_queue.get()
        self.assertTrue(payload["tts_error"])
        self.assertEqual(payload["display_text"]["text"], "你好")
        self.assertFalse(payload["audio"])

    def test_trial_profile_creation_isolated_and_safe(self):
        import importlib.util
        from open_llm_vtuber.config_manager import read_yaml, validate_config

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "create_trial_profile", root / "scripts/create_trial_profile.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        paths = [
            module.create_profile(
                root / "config_templates/conf.ZH.default.yaml",
                Path(self.temp.name) / label,
                label,
            )
            for label in ("P01", "P02")
        ]
        configs = [validate_config(read_yaml(str(p))) for p in paths]
        first, second = [
            c.character_config.agent_config.agent_settings.mental_health_agent.memory
            for c in configs
        ]
        self.assertNotEqual(first.user_id, second.user_id)
        self.assertNotEqual(first.sqlite_path, second.sqlite_path)
        bad = read_yaml(str(paths[0]))
        bad["system_config"]["host"] = "0.0.0.0"
        from open_llm_vtuber.config_manager.main import Config

        with self.assertRaises(ValueError):
            Config(**bad)


if __name__ == "__main__":
    unittest.main()
