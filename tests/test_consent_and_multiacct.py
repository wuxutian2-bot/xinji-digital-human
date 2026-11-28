import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from open_llm_vtuber.conversations.single_conversation import process_single_conversation
from open_llm_vtuber.mental_health.companion_store import CompanionStore
from open_llm_vtuber.mental_health.dialogue_client import CLOUD_CONSENT_CTX, DialogueClient
from open_llm_vtuber.mental_health.product_routes import init_product_routes
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService
from open_llm_vtuber.tts.breeze_tts import TTSEngine as BreezeTTSEngine


class _FakeAuthUser(SimpleNamespace):
    pass


def _make_context(db_path: Path, *, trial_mode: bool = True):
    mem_u1 = SqlitePsychologicalMemoryService(db_path, user_id="u1")
    mem_u2 = SqlitePsychologicalMemoryService(db_path, user_id="u2")
    stores = {"u1": CompanionStore(mem_u1), "u2": CompanionStore(mem_u2)}

    agent = MagicMock()
    agent.memory = mem_u1
    agent._psychological_memory_scope = "user_scoped"
    agent.support_mode = "companion"
    agent.close = AsyncMock()
    return SimpleNamespace(
        system_config=SimpleNamespace(
            trial_mode=trial_mode,
            trial_label="测试体验",
            synthetic_demo=False,
        ),
        agent_engine=agent,
        history_uid="hist-1",
        character_config=SimpleNamespace(conf_name="test"),
        _mems={"u1": mem_u1, "u2": mem_u2},
        _stores=stores,
    )


class ConsentAndMultiAccountTests(unittest.TestCase):
    def test_five_consent_states_across_two_accounts_and_tts_egress(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "consent.sqlite3"
            ctx = _make_context(db_path, trial_mode=True)
            active_uid = {"uid": "u1"}

            class _FakeStoreProvider:
                def for_user(self, uid: str):
                    return ctx._stores[uid]

            def _fake_req_user(request, auth_service):
                uid = active_uid["uid"]
                return _FakeAuthUser(id=uid, username=uid, display_name=uid.upper())

            with patch(
                "open_llm_vtuber.mental_health.product_routes.get_memory_mode",
                return_value="multi_user",
            ), patch(
                "open_llm_vtuber.mental_health.product_routes.require_authenticated_user",
                side_effect=_fake_req_user,
            ):
                app = FastAPI()
                app.include_router(init_product_routes(ctx, stores=_FakeStoreProvider()))
                client = TestClient(app)

                # 1) Missing consent -> fail closed
                active_uid["uid"] = "u1"
                prof = client.get("/api/companion/profile").json()
                self.assertFalse(prof["can_participate"])
                self.assertFalse(prof["adult_confirmed"])
                self.assertFalse(prof["allow_cloud_processing"])
                resp = client.post(
                    "/api/companion/states",
                    json={"timestamp": "2026-11-28T10:00:00Z", "emotion": {"stress": 0.5}},
                )
                self.assertEqual(resp.status_code, 403)

                # 2) Legacy record without adult_confirmed -> fail closed
                ctx._stores["u1"].put(
                    "consent",
                    "current",
                    {
                        "accepted": True,
                        "retain_conversation": True,
                        "allow_cloud_processing": True,
                    },
                )
                prof_legacy = client.get("/api/companion/profile").json()
                self.assertFalse(prof_legacy["can_participate"])
                self.assertFalse(prof_legacy["adult_confirmed"])
                self.assertFalse(prof_legacy["allow_cloud_processing"])
                self.assertEqual(
                    client.post(
                        "/api/companion/states",
                        json={"timestamp": "2026-11-28T10:00:00Z", "emotion": {"stress": 0.5}},
                    ).status_code,
                    403,
                )

                # 3) Accepted + adult_confirmed, cloud=False -> can participate, cloud blocked
                put_local = client.put(
                    "/api/companion/consent",
                    json={
                        "accepted": True,
                        "adult_confirmed": True,
                        "retain_conversation": True,
                        "allow_cloud_processing": False,
                    },
                )
                self.assertEqual(put_local.status_code, 200)
                prof_local = client.get("/api/companion/profile").json()
                self.assertTrue(prof_local["can_participate"])
                self.assertTrue(prof_local["adult_confirmed"])
                self.assertFalse(prof_local["allow_cloud_processing"])
                self.assertEqual(
                    client.post(
                        "/api/companion/states",
                        json={"timestamp": "2026-11-28T10:00:00Z", "emotion": {"stress": 0.6}},
                    ).status_code,
                    201,
                )

                # Account u2 stays isolated and still fail-closed
                active_uid["uid"] = "u2"
                prof_u2 = client.get("/api/companion/profile").json()
                self.assertFalse(prof_u2["can_participate"])
                self.assertFalse(prof_u2["allow_cloud_processing"])

                # 4) Account u2 enables accepted + adult_confirmed + cloud=True
                put_u2 = client.put(
                    "/api/companion/consent",
                    json={
                        "accepted": True,
                        "adult_confirmed": True,
                        "retain_conversation": False,
                        "allow_cloud_processing": True,
                    },
                )
                self.assertEqual(put_u2.status_code, 200)
                self.assertTrue(
                    client.get("/api/companion/profile").json()["allow_cloud_processing"]
                )

                # 5) Withdraw consent on u2 -> everything turns False again
                client.put(
                    "/api/companion/consent",
                    json={
                        "accepted": False,
                        "adult_confirmed": True,
                        "retain_conversation": True,
                        "allow_cloud_processing": True,
                    },
                )
                prof_u2_withdrawn = client.get("/api/companion/profile").json()
                self.assertFalse(prof_u2_withdrawn["can_participate"])
                self.assertFalse(prof_u2_withdrawn["allow_cloud_processing"])
                self.assertFalse(
                    prof_u2_withdrawn["consent"]["retain_conversation"]
                )
                self.assertFalse(
                    prof_u2_withdrawn["consent"]["allow_cloud_processing"]
                )

    def test_edge_tts_fallback_respects_cloud_consent_ctx(self):
        async def _run():
            engine = BreezeTTSEngine(
                "xinji_bright",
                base_url="http://127.0.0.1:59999",
                fallback_edge_voice="zh-CN-XiaoxiaoNeural",
            )
            edge_calls = 0

            async def _fake_edge(*args, **kwargs):
                nonlocal edge_calls
                edge_calls += 1
                return "fake_edge.mp3"

            with patch.object(
                engine,
                "synthesize_wav",
                new=AsyncMock(side_effect=OSError("local breeze down")),
            ), patch(
                "open_llm_vtuber.tts.edge_tts.TTSEngine.async_generate_audio",
                new_callable=AsyncMock,
                side_effect=_fake_edge,
            ):
                # Default CLOUD_CONSENT_CTX must be False -> no EdgeTTS egress
                self.assertFalse(CLOUD_CONSENT_CTX.get())
                res_denied = await engine.async_generate_audio("你好", "t1")
                self.assertIsNone(res_denied)
                self.assertEqual(engine.last_tts_route, "silent")
                self.assertEqual(edge_calls, 0)

                # When cloud consent is granted -> EdgeTTS fallback allowed
                tok = CLOUD_CONSENT_CTX.set(True)
                try:
                    res_ok = await engine.async_generate_audio("你好", "t2")
                    self.assertEqual(res_ok, "fake_edge.mp3")
                    self.assertEqual(engine.last_tts_route, "fallback_edge")
                    self.assertEqual(edge_calls, 1)
                finally:
                    CLOUD_CONSENT_CTX.reset(tok)

        asyncio.run(_run())

    def test_single_conversation_blocks_missing_adult_confirmation(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmp:
                mem = SqlitePsychologicalMemoryService(Path(tmp) / "conv.sqlite3", user_id="u1")
                CompanionStore(mem).put(
                    "consent",
                    "current",
                    {"accepted": True, "retain_conversation": True},
                )
                ctx = SimpleNamespace(
                    system_config=SimpleNamespace(trial_mode=True, synthetic_demo=False),
                    agent_engine=SimpleNamespace(
                        memory=mem,
                        _psychological_memory_scope="user_scoped",
                        support_mode="companion",
                        companion=CompanionStore(mem),
                    ),
                    history_uid="h1",
                    character_config=SimpleNamespace(conf_name="c1"),
                )
                sent = []

                async def ws_send(msg):
                    sent.append(json.loads(msg))

                out = await process_single_conversation(
                    context=ctx,
                    websocket_send=ws_send,
                    client_uid="c1",
                    user_input="你好",
                )
                self.assertEqual(out, "")
                self.assertTrue(any(m.get("type") == "error" for m in sent))

        asyncio.run(_run())

    def test_dialogue_client_cloud_egress_counts_across_five_consent_states(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmp:
                mem_u1 = SqlitePsychologicalMemoryService(Path(tmp) / "dc.sqlite3", user_id="u1")
                mem_u2 = SqlitePsychologicalMemoryService(Path(tmp) / "dc.sqlite3", user_id="u2")
                s1 = CompanionStore(mem_u1)
                s2 = CompanionStore(mem_u2)
                cloud_calls = 0

                dc = DialogueClient(
                    model="mental-health-orpo",
                    base_url="http://127.0.0.1:59998/v1",
                    llm_api_key="local",
                    fallback={
                        "model": "deepseek-chat",
                        "base_url": "https://api.deepseek.com/v1",
                        "llm_api_key": "cloud",
                    },
                )

                async def _local_down(*args, **kwargs):
                    raise OSError("local down")
                    yield ""

                async def _cloud_ok(*args, **kwargs):
                    nonlocal cloud_calls
                    cloud_calls += 1
                    yield "cloud-reply"

                with patch.object(dc._client, "chat_completion", side_effect=_local_down), patch.object(
                    dc._fallback_client, "chat_completion", side_effect=_cloud_ok
                ):
                    async def _call_for(store):
                        eff = store.effective_consent()
                        tok = CLOUD_CONSENT_CTX.set(eff["allow_cloud_processing"])
                        try:
                            chunks = []
                            async for c in dc.chat_completion(
                                [{"role": "user", "content": "hi"}]
                            ):
                                chunks.append(c)
                            return "".join(chunks)
                        finally:
                            CLOUD_CONSENT_CTX.reset(tok)

                    # 1. Missing consent -> 0 cloud calls
                    await _call_for(s1)
                    self.assertEqual(cloud_calls, 0)
                    # 2. Legacy consent without adult_confirmed -> 0 cloud calls
                    s1.put("consent", "current", {"accepted": True, "allow_cloud_processing": True})
                    await _call_for(s1)
                    self.assertEqual(cloud_calls, 0)
                    # 3. Accepted + adult, cloud=False -> 0 cloud calls
                    s1.put("consent", "current", {"accepted": True, "adult_confirmed": True, "allow_cloud_processing": False})
                    await _call_for(s1)
                    self.assertEqual(cloud_calls, 0)
                    # 4. u2 accepted + adult + cloud=True -> 1 cloud call
                    s2.put("consent", "current", {"accepted": True, "adult_confirmed": True, "allow_cloud_processing": True})
                    out = await _call_for(s2)
                    self.assertEqual(out, "cloud-reply")
                    self.assertEqual(cloud_calls, 1)
                    # 5. u2 withdrawn -> still 1 cloud call total
                    s2.put("consent", "current", {"accepted": False, "adult_confirmed": True, "allow_cloud_processing": True})
                    await _call_for(s2)
                    self.assertEqual(cloud_calls, 1)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
