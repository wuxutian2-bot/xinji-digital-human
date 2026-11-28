import asyncio
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "verify_episodic_memory",
    Path(__file__).resolve().parents[1] / "scripts/verify_episodic_memory.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class EpisodicMemoryTests(unittest.TestCase):
    def test_five_step_verification_and_labeled_precision(self):
        asyncio.run(module.run_verification())
        results = Path(__file__).resolve().parents[1] / "outputs/m4_memory/results.json"
        self.assertTrue(results.is_file())

    def test_episode_edit_and_delete_syncs_turn_snapshots_and_export(self):
        import tempfile
        from open_llm_vtuber.mental_health.companion_store import CompanionStore
        from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService

        with tempfile.TemporaryDirectory() as tmp:
            mem = SqlitePsychologicalMemoryService(Path(tmp) / "sync.sqlite3", user_id="u1")
            store = CompanionStore(mem)
            ep = store.create_episode(
                scene="study",
                event_summary="原始摘要",
                user_quote="原始原话",
                emotion_dimensions=["stress"],
            )
            ep_id = ep["id"]
            store.put(
                "turn",
                "t1",
                {
                    "id": "t1",
                    "recalled_episodes": [{"id": ep_id, "event_summary": "原始摘要", "user_quote": "原始原话"}],
                    "trace": {
                        "recalled_episodes": [{"id": ep_id, "event_summary": "原始摘要", "user_quote": "原始原话"}]
                    },
                    "sent_segments": [],
                },
            )
            store.update_episode(ep_id, {"event_summary": "已修改摘要"})
            t_after_edit = store.get("turn", "t1")
            self.assertEqual(t_after_edit["recalled_episodes"][0]["event_summary"], "已修改摘要")
            self.assertEqual(t_after_edit["trace"]["recalled_episodes"][0]["event_summary"], "已修改摘要")

            store.delete_episode(ep_id)
            t_after_del = store.get("turn", "t1")
            self.assertEqual(t_after_del["recalled_episodes"], [])
            self.assertEqual(t_after_del["trace"]["recalled_episodes"], [])
            exp = store.export()
            self.assertEqual(exp["episodes"], [])
            self.assertEqual(exp["turns"][0]["recalled_episodes"], [])


if __name__ == "__main__":
    unittest.main()
