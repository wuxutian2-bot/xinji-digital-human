"""心迹离线回归：只使用合成对话和临时 SQLite，不调用模型或语音服务。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase

import httpx
from fastapi import FastAPI

from scripts.companion_demo import make_agent, say, seed

from open_llm_vtuber.mental_health.product_routes import init_product_routes
from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService


class CompanionDemoTests(IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def memory(self, name):
        return SqlitePsychologicalMemoryService(
            str(self.directory / f"{name}.sqlite3"),
            f"synthetic:{name}",
            trend_settings={"version": "daily_v2"},
        )

    async def assert_strategy(self, agent, message, expected, reason):
        turn = await say(agent, message)
        self.assertIsNotNone(turn, f"{reason}：未保存本轮决策")
        self.assertEqual(turn["final_strategy"], expected, reason)

    async def test_advice_preference_change(self):
        """从只想倾诉切换到明确求助后，下一轮可以给建议。"""
        agent = make_agent(self.memory("preference"))
        await self.assert_strategy(
            agent, "先别给建议，我只想说说", "supportive_listening", "拒绝建议时应先倾听"
        )
        await self.assert_strategy(
            agent, "现在可以给我建议了", "collaborative_problem_solving", "明确求助后应切换策略"
        )

    async def test_next_turn_uses_corrected_history(self):
        """通过产品接口纠正历史后，同一会话下一轮应读取新记录。"""
        memory = self.memory("correction")
        record_ids = await seed(memory, 0.8)
        agent = make_agent(memory)
        message = "今天聊一会儿"
        await self.assert_strategy(agent, message, "reflect_and_clarify", "纠正前应先澄清")

        context = SimpleNamespace(
            agent_engine=agent,
            system_config=SimpleNamespace(
                trial_mode=True, trial_label="合成回归", synthetic_demo=True
            ),
        )
        app = FastAPI()
        app.include_router(init_product_routes(context))
        # ASGITransport 在进程内调用产品路由，不监听端口。
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/companion"
        ) as client:
            response = await client.put(
                "/consent", json={"accepted": True, "adult_confirmed": True}
            )
            self.assertEqual(response.status_code, 200, response.text)
            for record_id in record_ids:
                response = await client.patch(
                    f"/states/{record_id}", json={"emotion": {"stress": 0.2}}
                )
                self.assertEqual(response.status_code, 200, response.text)

        await self.assert_strategy(agent, message, "supportive_listening", "纠正后应切换为倾听")

    async def test_same_input_uses_each_profiles_history(self):
        """文字完全相同，高、低压力历史应分别触发各自的预期策略。"""
        message = "今天聊一会儿"
        for name, stress, expected in (
            ("high", 0.8, "reflect_and_clarify"),
            ("low", 0.2, "supportive_listening"),
        ):
            with self.subTest(历史压力=stress):
                memory = self.memory(name)
                await seed(memory, stress)
                await self.assert_strategy(make_agent(memory), message, expected, "策略应随历史调整")
