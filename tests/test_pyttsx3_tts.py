import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from open_llm_vtuber.tts.pyttsx3_tts import TTSEngine


MODULE = "open_llm_vtuber.tts.pyttsx3_tts"
HANG = "import sys,time; sys.stdin.buffer.read(); time.sleep(60)"
SUCCESS = """
import json, sys, wave
request = json.loads(sys.stdin.buffer.read().decode('utf-8'))
with wave.open(request['path'], 'wb') as audio:
    audio.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
    audio.writeframes(b'\\0\\0' * 160)
"""


class OfflineSpeechTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.engine = TTSEngine(timeout=0.3)
        self.path = Path(self.folder.name) / "speech.wav"
        self.cache = patch.object(
            self.engine, "generate_cache_file_name", return_value=str(self.path)
        )
        self.cache.start()
        self.addCleanup(self.cache.stop)

    async def test_hung_driver_times_out_and_next_request_recovers(self):
        with patch(MODULE + ".WORKER", HANG):
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(self.engine.async_generate_audio("你好"), 3)
        self.assertFalse(self.path.exists())
        self.engine.timeout = 3
        with patch(MODULE + ".WORKER", SUCCESS):
            result = await self.engine.async_generate_audio("下一句话")
        self.assertEqual(result, str(self.path.resolve()))
        self.assertGreater(self.path.stat().st_size, 44)

    async def test_interruption_reaps_child_and_releases_slot(self):
        self.engine.timeout = 10
        original = asyncio.create_subprocess_exec
        spawned = []
        ready = asyncio.Event()

        async def capture(*args, **kwargs):
            process = await original(*args, **kwargs)
            spawned.append(process)
            ready.set()
            return process

        with (
            patch(MODULE + ".WORKER", HANG),
            patch(MODULE + ".asyncio.create_subprocess_exec", capture),
        ):
            task = asyncio.create_task(self.engine.async_generate_audio("你好"))
            await asyncio.wait_for(ready.wait(), 3)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 3)
        self.assertIsNotNone(spawned[0].returncode)
        with patch(MODULE + ".WORKER", SUCCESS):
            await asyncio.wait_for(self.engine.async_generate_audio("继续"), 3)

    async def test_speech_does_not_use_shared_executor(self):
        loop = asyncio.get_running_loop()
        with (
            patch(MODULE + ".WORKER", SUCCESS),
            patch.object(
                loop, "run_in_executor", side_effect=AssertionError("Shared pool used")
            ),
        ):
            await asyncio.wait_for(self.engine.async_generate_audio("你好"), 3)


if __name__ == "__main__":
    unittest.main()
