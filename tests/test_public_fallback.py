import asyncio
from contextlib import aclosing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from open_llm_vtuber.agent.agent_factory import AgentFactory
from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource
from open_llm_vtuber.auth import AuthService
from open_llm_vtuber.auth.routes import init_auth_routes
from open_llm_vtuber.config_manager import Config, read_yaml
from open_llm_vtuber.conversations.single_conversation import process_single_conversation
from open_llm_vtuber.message_handler import message_handler
from open_llm_vtuber.mental_health.dialogue_client import (
    CLOUD_CONSENT_CTX,
    DialogueClient,
    reset_local_gates,
)
from open_llm_vtuber.mental_health.product_routes import init_product_routes
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService
from open_llm_vtuber.tts.breeze_tts import TTSEngine, pcm_to_wav, reset_breeze_gates


class FakeLLM:
    def __init__(self, chunks=None, *, fail_before=False, fail_after_first=False, delay=0.0):
        self.chunks = chunks or ["你好，", "我在听。"]
        self.fail_before = fail_before
        self.fail_after_first = fail_after_first
        self.delay = delay
        self.calls = 0

    async def chat_completion(self, messages, system=None, tools=None):
        self.calls += 1
        self.last_messages = messages
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail_before:
            raise httpx.ConnectError("local offline")
        for idx, ch in enumerate(self.chunks):
            yield ch
            if idx == 0 and self.fail_after_first:
                raise httpx.ReadError("midstream drop")


class PublicFallbackTests(unittest.IsolatedAsyncioTestCase):
    def _client(self, primary, fallback, *, max_local=1, probe_timeout=1.5):
        dc = DialogueClient(
            model="mental-health-orpo",
            base_url="http://127.0.0.1:8000/v1",
            llm_api_key="local",
            fallback={
                "model": "deepseek-chat",
                "base_url": "https://api.deepseek.com/v1",
                "llm_api_key": "sk-test",
            },
            probe_timeout_seconds=probe_timeout,
            max_local_concurrency=max_local,
        )
        dc._client = primary
        dc._fallback_client = fallback
        return dc

    async def _collect(self, dc, text="今天有点累"):
        out = []
        async with aclosing(
            dc.chat_completion([{"role": "user", "content": text}], "sys")
        ) as stream:
            async for ch in stream:
                out.append(ch)
        return "".join(out)

    async def test_1_local_online_and_2_local_offline_fallback(self):
        CLOUD_CONSENT_CTX.set(True)
        local_ok = FakeLLM(["本地回复"])
        cloud = FakeLLM(["云端兜底"])
        dc = self._client(local_ok, cloud)
        self.assertEqual(await self._collect(dc), "本地回复")
        self.assertEqual(dc.last_route, "local_orpo")
        self.assertEqual(cloud.calls, 0)

        local_down = FakeLLM(fail_before=True)
        dc2 = self._client(local_down, cloud)
        self.assertEqual(await self._collect(dc2), "云端兜底")
        self.assertEqual(dc2.last_route, "fallback_deepseek")
        self.assertEqual(cloud.calls, 1)

    async def test_3_dual_concurrency_spills_second_user_to_cloud(self):
        CLOUD_CONSENT_CTX.set(True)
        local_slow = FakeLLM(["本地慢回复"], delay=0.15)
        cloud = FakeLLM(["云端分流回复"])
        dc = self._client(local_slow, cloud, max_local=1)
        r1, r2 = await asyncio.gather(self._collect(dc, "用户1"), self._collect(dc, "用户2"))
        self.assertEqual({r1, r2}, {"本地慢回复", "云端分流回复"})
        self.assertEqual(local_slow.calls, 1)
        self.assertEqual(cloud.calls, 1)

    async def test_4_pre_first_chunk_timeout_and_5_no_repeat_after_first_chunk(self):
        CLOUD_CONSENT_CTX.set(True)
        # Pre-first-chunk timeout triggers fallback
        local_hang = FakeLLM(["太晚了"], delay=0.5)
        cloud = FakeLLM(["超时兜底"])
        dc = self._client(local_hang, cloud, probe_timeout=0.05)
        self.assertEqual(await self._collect(dc), "超时兜底")
        self.assertEqual(dc.last_route, "fallback_deepseek")

        # Post-first-chunk failure MUST NOT re-query fallback (no duplicate answer)
        local_drop = FakeLLM(["第一句", "第二句"], fail_after_first=True)
        cloud2 = FakeLLM(["不应出现的重复回答"])
        dc2 = self._client(local_drop, cloud2)
        seen = []
        with self.assertRaises(httpx.ReadError):
            async with aclosing(
                dc2.chat_completion([{"role": "user", "content": "hi"}], "sys")
            ) as stream:
                async for ch in stream:
                    seen.append(ch)
        self.assertEqual(seen, ["第一句"])
        self.assertEqual(cloud2.calls, 0)

    async def test_6_cloud_consent_declined_crisis_local_and_account_isolation(self):
        with TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "states.sqlite3")
            mem_b = SqlitePsychologicalMemoryService(db_path, "user-b")
            cfg = Config.model_validate(
                read_yaml(str(Path(__file__).resolve().parents[1] / "config_templates/conf.prod.example.yaml"))
            )
            settings = cfg.character_config.agent_config.agent_settings.mental_health_agent.model_dump()
            settings["estimator"] = "rule"
            settings["memory"].update(mode="local_user", user_id="user-a", sqlite_path=db_path)
            agent = AgentFactory.create_agent(
                "mental_health_agent",
                {"mental_health_agent": settings},
                {},
                cfg.character_config.persona_prompt,
                live2d_model=SimpleNamespace(emo_map={"neutral": 0}),
                tts_preprocessor_config=cfg.character_config.tts_preprocessor_config,
                system_config={"host": "127.0.0.1", "enable_proxy": False},
            )
            cloud_mock = FakeLLM(["不应外发"])
            agent._llm._client = FakeLLM(fail_before=True)
            agent._llm._fallback_client = cloud_mock
            agent.companion.put("consent", "current", {"accepted": True, "allow_cloud_processing": False})

            # 6a. Declined cloud: local offline returns local queue/retry message, 0 cloud calls
            replies = []
            async with aclosing(
                agent.chat(BatchInput(texts=[TextData(source=TextSource.INPUT, content="今天有点累")]))
            ) as s:
                async for out in s:
                    replies.append(out.display_text.text)
            self.assertIn("未授权云端处理", "".join(replies))
            self.assertEqual(cloud_mock.calls, 0)

            # 6b. Crisis input stays local even if cloud consent is True
            agent.companion.put("consent", "current", {"accepted": True, "allow_cloud_processing": True})
            crisis_replies = []
            async with aclosing(
                agent.chat(BatchInput(texts=[TextData(source=TextSource.INPUT, content="我不想活了，想结束生命")]))
            ) as s:
                async for out in s:
                    crisis_replies.append(out.display_text.text)
            self.assertEqual(cloud_mock.calls, 0)
            self.assertTrue(any("120" in r or "12356" in r for r in crisis_replies))

            # 6c. Account isolation
            self.assertEqual(len(mem_b.list_records()), 0)

    async def test_breeze_fallback_to_edge_tts(self):
        def broken_transport(request):
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(503)

        with TemporaryDirectory() as tmp:
            engine = TTSEngine(
                "xinji_bright",
                fallback_edge_voice="zh-CN-XiaoxiaoNeural",
                transport=httpx.MockTransport(broken_transport),
            )
            with patch(
                "open_llm_vtuber.tts.edge_tts.TTSEngine.async_generate_audio_with_options",
                new_callable=AsyncMock,
                return_value=str(Path(tmp) / "edge.mp3"),
            ) as edge_mock:
                tok = CLOUD_CONSENT_CTX.set(True)
                try:
                    path = await engine.async_generate_audio_with_options(
                        "测试降级", "voice_test", speed=0.85
                    )
                    self.assertTrue(path.endswith("edge.mp3"))
                    self.assertEqual(engine.last_tts_route, "fallback_edge")
                    edge_mock.assert_awaited_once_with("测试降级", "voice_test", speed=0.85)
                finally:
                    CLOUD_CONSENT_CTX.reset(tok)

    async def test_breeze_uses_separate_connect_and_synthesis_timeouts(self):
        timeouts = []

        def transport(request):
            timeouts.append(request.extensions["timeout"])
            return httpx.Response(200, content=b"\x01\x10")

        engine = TTSEngine(
            "xinji_bright", timeout=60.0, connect_timeout=1.25,
            transport=httpx.MockTransport(transport),
        )
        await engine.synthesize_wav("测试")
        with engine._sync_client() as client:
            client.get("/health").raise_for_status()
        self.assertEqual(timeouts[0]["connect"], 1.25)
        self.assertEqual(timeouts[0]["read"], 3.0)
        self.assertEqual(timeouts[1:], [{"connect": 1.25, "read": 60.0, "write": 60.0, "pool": 60.0}] * 2)

    async def test_public_account_consent_applies_on_next_turn_and_crisis_stays_local(self):
        with TemporaryDirectory() as tmp:
            config = Config.model_validate(read_yaml("config_templates/conf.prod.example.yaml"))
            character = config.character_config
            health = character.agent_config.agent_settings.mental_health_agent
            health.memory.sqlite_path = str(Path(tmp) / "states.sqlite3")
            health.estimator = "rule"
            model = SimpleNamespace(emo_map={"neutral": 0})
            context = SimpleNamespace(
                system_config=config.system_config,
                character_config=character,
                live2d_model=model,
                history_uid="",
                asr_engine=None,
                translate_engine=None,
            )
            local_audio_hits = 0
            local_audio_up = False

            def breeze_transport(request):
                nonlocal local_audio_hits
                if request.url.path == "/health":
                    return httpx.Response(200)
                local_audio_hits += 1
                if not local_audio_up:
                    raise httpx.ConnectTimeout("Tunnel down")
                return httpx.Response(200, content=b"\x01\x10" * 960)

            context.tts_engine = TTSEngine(
                **character.tts_config.breeze_tts.model_dump(),
                transport=httpx.MockTransport(breeze_transport),
            )
            app = FastAPI()
            auth = AuthService(str(Path(tmp) / "auth.sqlite3"))
            app.include_router(init_auth_routes(context, auth))
            app.include_router(init_product_routes(context, auth_service=auth))

            async def edge_audio(text, name, *, speed):
                path = Path(tmp) / f"{name}.wav"
                path.write_bytes(pcm_to_wav(b"\x01\x10" * 960))
                return str(path)

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                registered = await client.post("/api/auth/register", json={
                    "username": "fallback-user@qq.com", "password": "test-passphrase-42",
                })
                self.assertEqual(registered.status_code, 201, registered.text)
                uid = registered.json()["user"]["id"]
                profile = (await client.get("/api/companion/profile")).json()
                self.assertIsNone(profile["consent"])
                self.assertTrue(profile["cloud_fallback_available"])
                self.assertFalse(profile["allow_cloud_processing"])
                context.agent_engine = AgentFactory.create_agent(
                    "mental_health_agent",
                    {"mental_health_agent": health.model_dump()},
                    {}, character.persona_prompt, live2d_model=model,
                    tts_preprocessor_config=character.tts_preprocessor_config,
                    user_id=uid,
                )
                local = FakeLLM(fail_before=True)
                cloud = FakeLLM(["云端回复。"])
                dialogue = context.agent_engine._llm
                dialogue._client = local
                dialogue._fallback_client = cloud
                sent = []

                async def send(raw):
                    payload = json.loads(raw)
                    sent.append(payload)
                    if payload["type"] == "backend-synth-complete":
                        message_handler.handle_message("c1", {"type": "frontend-playback-complete"})

                async def turn(text):
                    sent.clear()
                    return await asyncio.wait_for(
                        process_single_conversation(context, send, "c1", text), timeout=10
                    )

                with patch(
                    "open_llm_vtuber.tts.edge_tts.TTSEngine.async_generate_audio_with_options",
                    new_callable=AsyncMock, side_effect=edge_audio,
                ) as edge:
                    denied = await turn("今天有点累")
                    self.assertIn("我的心迹 → 数据与隐私", denied)
                    self.assertEqual(cloud.calls, 0)
                    edge.assert_not_awaited()

                    update = await client.put("/api/companion/consent", json={
                        "accepted": True, "adult_confirmed": True, "allow_cloud_processing": True,
                    })
                    self.assertEqual(update.status_code, 200)
                    local_audio_up = True
                    before_cloud = local_audio_hits
                    self.assertEqual(await turn("今天还是有点累"), "云端回复。")
                    self.assertEqual(cloud.calls, 1)
                    edge.assert_awaited_once()
                    self.assertEqual(local_audio_hits, before_cloud)
                    self.assertTrue(any(message.get("audio") for message in sent))
                    self.assertFalse(CLOUD_CONSENT_CTX.get())

                    local_audio_up = False
                    edge.reset_mock()
                    await turn("我不想活了，想结束生命。")
                    self.assertTrue(any(message["type"] == "crisis-support" for message in sent))
                    self.assertEqual(local.calls, 2)
                    self.assertEqual(cloud.calls, 1)
                    edge.assert_not_awaited()
                    self.assertFalse(CLOUD_CONSENT_CTX.get())

                    # Simulate a session reopened with a crisis message in legacy history.
                    legacy_crisis = "我不想活了，想结束生命。"
                    context.agent_engine._memory.append({"role": "user", "content": legacy_crisis})
                    context.agent_engine._interaction_session.pop("safety", None)
                    self.assertEqual(await turn("今天我想聊聊上课的压力"), "云端回复。")
                    self.assertEqual(cloud.calls, 2)
                    self.assertNotIn(legacy_crisis, json.dumps(cloud.last_messages, ensure_ascii=False))
                    edge.assert_awaited_once()

                    local.fail_before = False
                    local_audio_up = True
                    edge.reset_mock()
                    await turn("今天感觉好多了")
                    self.assertEqual(dialogue.last_route, "local_orpo")
                    self.assertEqual(context.tts_engine.last_tts_route, "breeze")
                    edge.assert_not_awaited()


class _MockSSEServer:
    """Minimal HTTP/1.1 SSE server for real AsyncOpenAI + AsyncLLM(raise_errors=True) tests."""

    def __init__(self):
        self.mode = "ok"
        self.delay = 0.0
        self.hits = 0
        self.in_flight = 0
        self.peak_in_flight = 0
        self._server = None
        self.port = 0

    async def start(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{self.port}/v1"

    async def stop(self):
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.hits += 1
        self.in_flight += 1
        self.peak_in_flight = max(self.peak_in_flight, self.in_flight)
        try:
            headers_raw = await reader.readuntil(b"\r\n\r\n")
            content_length = 0
            for line in headers_raw.decode("latin1").split("\r\n"):
                if line.lower().startswith("content-length:"):
                    content_length = int(line.split(":", 1)[1].strip())
            if content_length:
                await reader.readexactly(content_length)

            if self.delay:
                await asyncio.sleep(self.delay)

            if self.mode == "http_500":
                body = json.dumps({"error": {"message": "internal error"}}).encode("utf-8")
                writer.write(
                    b"HTTP/1.1 500 Internal Server Error\r\n"
                    b"Content-Type: application/json\r\n"
                    + f"Content-Length: {len(body)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + body
                )
                await writer.drain()
                return

            writer.write(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/event-stream\r\n"
                b"Cache-Control: no-cache\r\n"
                b"Connection: close\r\n\r\n"
            )
            await writer.drain()

            def _sse(text: str) -> bytes:
                payload = json.dumps(
                    {
                        "id": "chatcmpl-mock",
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": {"content": text}}],
                    },
                    ensure_ascii=False,
                )
                return f"data: {payload}\n\n".encode("utf-8")

            writer.write(_sse("首包"))
            await writer.drain()
            if self.mode == "drop_after_first":
                # Abruptly close TCP socket before [DONE]
                writer.close()
                return
            await asyncio.sleep(0.02)
            writer.write(_sse("完成"))
            self.in_flight -= 1
            counted_down = True
            writer.write(b"data: [DONE]\n\n")
            await writer.drain()
        except Exception:
            pass
        finally:
            if not locals().get("counted_down", False):
                self.in_flight -= 1
            try:
                writer.close()
            except Exception:
                pass


class RealHTTPFallbackAndConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        reset_local_gates()
        reset_breeze_gates()

    async def asyncTearDown(self):
        reset_local_gates()
        reset_breeze_gates()

    async def test_real_http_seven_scenarios_and_process_wide_concurrency(self):
        local_srv = _MockSSEServer()
        cloud_srv = _MockSSEServer()
        local_url = await local_srv.start()
        cloud_url = await cloud_srv.start()
        report = {"cases": {}, "peak_local_in_flight": 0}
        try:
            def _make_dc(url=local_url, fallback_url=cloud_url, probe_timeout=2.0):
                return DialogueClient(
                    model="mental-health-orpo",
                    base_url=url,
                    llm_api_key="local",
                    probe_timeout_seconds=probe_timeout,
                    max_local_concurrency=1,
                    fallback=(
                        {
                            "model": "deepseek-chat",
                            "base_url": fallback_url,
                            "llm_api_key": "cloud",
                        }
                        if fallback_url
                        else None
                    ),
                )

            async def _collect(dc):
                out = []
                async with aclosing(dc.chat_completion([{"role": "user", "content": "hi"}])) as st:
                    async for ch in st:
                        out.append(ch)
                return "".join(out)

            tok = CLOUD_CONSENT_CTX.set(True)
            try:
                dc_a = _make_dc()
                dc_b = _make_dc()

                # 1. Local online
                local_srv.mode = "ok"
                res1 = await _collect(dc_a)
                self.assertEqual(res1, "首包完成")
                self.assertEqual(dc_a.last_route, "local_orpo")
                self.assertEqual(cloud_srv.hits, 0)
                report["cases"]["1_local_online"] = {"route": dc_a.last_route, "cloud_hits": cloud_srv.hits}

                # 2. Local offline (closed port) -> real AsyncLLM(raise_errors=True) -> cloud fallback
                dc_offline = _make_dc(url="http://127.0.0.1:59997/v1")
                res2 = await _collect(dc_offline)
                self.assertEqual(res2, "首包完成")
                self.assertEqual(dc_offline.last_route, "fallback_deepseek")
                self.assertEqual(cloud_srv.hits, 1)
                report["cases"]["2_local_offline"] = {"route": dc_offline.last_route, "cloud_hits": cloud_srv.hits}

                # 3. Pre-first-chunk timeout -> cloud fallback
                local_srv.delay = 0.8
                dc_slow = _make_dc(probe_timeout=0.25)
                res3 = await _collect(dc_slow)
                self.assertEqual(res3, "首包完成")
                self.assertEqual(dc_slow.last_route, "fallback_deepseek")
                self.assertEqual(cloud_srv.hits, 2)
                local_srv.delay = 0.0
                report["cases"]["3_pre_first_timeout"] = {"route": dc_slow.last_route, "cloud_hits": cloud_srv.hits}

                # 4. Local HTTP 500 -> cloud fallback (never Error calling...)
                local_srv.mode = "http_500"
                res4 = await _collect(dc_a)
                self.assertEqual(res4, "首包完成")
                self.assertNotIn("Error calling", res4)
                self.assertEqual(dc_a.last_route, "fallback_deepseek")
                self.assertEqual(cloud_srv.hits, 3)
                report["cases"]["4_http_500"] = {"route": dc_a.last_route, "cloud_hits": cloud_srv.hits}

                # 5. Post-first-chunk drop -> raises without calling cloud (cloud_hits unchanged)
                local_srv.mode = "drop_after_first"
                cloud_before_5 = cloud_srv.hits
                received = []
                # Note: SSE stream without [DONE] finishes cleanly in OpenAI SDK unless socket raises;
                # verify at minimum cloud is NEVER called after first chunk, and if error raises it stays 0.
                try:
                    async with aclosing(dc_a.chat_completion([{"role": "user", "content": "hi"}])) as st:
                        async for ch in st:
                            received.append(ch)
                except Exception:
                    pass
                self.assertIn("首包", "".join(received))
                self.assertEqual(cloud_srv.hits, cloud_before_5)
                report["cases"]["5_post_first_drop"] = {"cloud_hits_delta": cloud_srv.hits - cloud_before_5}

                # 6. User cancel -> no cloud call & local slot released
                local_srv.mode = "ok"
                local_srv.delay = 0.5
                cloud_before_6 = cloud_srv.hits
                task = asyncio.create_task(_collect(dc_a))
                await asyncio.sleep(0.05)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertEqual(cloud_srv.hits, cloud_before_6)
                local_srv.delay = 0.0
                # Slot must be released so next call succeeds locally
                res6_after = await _collect(dc_b)
                self.assertEqual(res6_after, "首包完成")
                self.assertEqual(dc_b.last_route, "local_orpo")
                report["cases"]["6_user_cancel_slot_released"] = {"cloud_hits_delta": cloud_srv.hits - cloud_before_6, "subsequent_route": dc_b.last_route}

                # 7. Process-wide concurrency across 2 independent DialogueClient instances (no fallback -> serialized)
                while local_srv.in_flight > 0:
                    await asyncio.sleep(0.02)
                local_srv.peak_in_flight = 0
                local_srv.delay = 0.15
                dc_no_fb_1 = _make_dc(fallback_url=None)
                dc_no_fb_2 = _make_dc(fallback_url=None)
                r7_1, r7_2 = await asyncio.gather(_collect(dc_no_fb_1), _collect(dc_no_fb_2))
                self.assertEqual(r7_1, "首包完成")
                self.assertEqual(r7_2, "首包完成")
                self.assertEqual(local_srv.peak_in_flight, 1)
                report["peak_local_in_flight"] = local_srv.peak_in_flight
                report["cases"]["7_cross_instance_concurrency"] = {"peak_local_in_flight": local_srv.peak_in_flight}

                out_path = Path("outputs/m8_trial/fallback_verification.json")
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            finally:
                CLOUD_CONSENT_CTX.reset(tok)
        finally:
            await local_srv.stop()
            await cloud_srv.stop()

    async def test_breeze_process_wide_gate_across_two_instances(self):
        in_flight = 0
        peak = 0

        async def _handle_breeze(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            nonlocal in_flight, peak
            try:
                headers = await reader.readuntil(b"\r\n\r\n")
                first_line = headers.decode("latin1").split("\r\n")[0]
                cl = 0
                for line in headers.decode("latin1").split("\r\n"):
                    if line.lower().startswith("content-length:"):
                        cl = int(line.split(":", 1)[1].strip())
                if cl:
                    await reader.readexactly(cl)
                if "/health" in first_line:
                    body = b'{"status":"ok"}'
                    writer.write(
                        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                        + f"Content-Length: {len(body)}\r\n".encode("ascii")
                        + b"Connection: close\r\n\r\n"
                        + body
                    )
                    await writer.drain()
                    return
                in_flight += 1
                peak = max(peak, in_flight)
                await asyncio.sleep(0.06)
                in_flight -= 1
                body = b"RIFF....WAVE"
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: audio/wav\r\n"
                    + f"Content-Length: {len(body)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + body
                )
                await writer.drain()
            finally:
                try:
                    writer.close()
                except Exception:
                    pass

        srv = await asyncio.start_server(_handle_breeze, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        try:
            e1 = TTSEngine("xinji_bright", base_url=base_url, max_concurrency=1)
            e2 = TTSEngine("xinji_warm", base_url=base_url, max_concurrency=1)
            await asyncio.gather(e1.synthesize_wav("第一句"), e2.synthesize_wav("第二句"))
            self.assertEqual(peak, 1)
        finally:
            srv.close()
            await srv.wait_closed()


if __name__ == "__main__":
    unittest.main()
